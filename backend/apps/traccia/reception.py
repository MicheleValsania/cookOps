"""Reception from the kitchen phone: the delivery note and the label photos go straight to CookOps.

The person receiving the goods photographs the delivery note (one or more pages) and then the label of each lot
of a sensitive product. Each photo becomes a CookOps document at once, on the receiving site:
- the delivery note is a `goods_receipt` document, read like an uploaded one and reviewed in Purchases;
- each label photo is a `label_capture` document *and* a kitchen lot, created right away with its internal code;
  the reading fills the lot (supplier, lot number, use-by date, weight, product) a little later.

Reading runs in the background (apps/integration/services/background.py), so the phone never waits on the AI.
What a restart interrupts is picked up by `manage.py read_reception_documents` (cron). Photos of one delivery
share a `delivery_id` chosen by the phone. Two photos of the same lot end in one lot with both photos.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from apps.core.models import Site
from apps.integration.models import DocumentStatus, DocumentType, IntegrationDocument
from apps.integration.services import background
from apps.integration.services.document_intake import create_document_from_bytes, extract_and_store

from .kitchen_time import KITCHEN_TZ
from .models import FicheProduct, Lot, LotDateKind, LotStatus, ProductAlias
from .services import next_internal_code, normalize_quantity_unit, parse_date_or_none

SOURCE_APP = "traccia_reception"
MAX_PAGES = 10
MAX_PHOTO_BYTES = 20 * 1024 * 1024
# Long edge of a stored photo: the text of a label or a delivery note stays sharp, and the image stays under the
# size the AI accepts.
MAX_EDGE = 2200


class ReceptionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# --- photos ------------------------------------------------------------------------------------------------------


def _open_photo(binary: bytes) -> Image.Image:
    if not binary:
        raise ReceptionError("empty_photo", "The photo is empty.")
    if len(binary) > MAX_PHOTO_BYTES:
        raise ReceptionError("photo_too_large", "The photo is too large.")
    try:
        image = Image.open(BytesIO(binary))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ReceptionError("invalid_photo", "The file is not a readable photo.") from exc
    image = ImageOps.exif_transpose(image)  # the phone's orientation, so the text is upright
    image = image.convert("RGB")
    image.thumbnail((MAX_EDGE, MAX_EDGE))
    return image


def label_photo_jpeg(binary: bytes) -> bytes:
    out = BytesIO()
    _open_photo(binary).save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def delivery_note_pdf(pages: list[bytes]) -> bytes:
    """The pages of a delivery note, in order, as one PDF: one document, read at once, like a scanned note."""
    if not pages:
        raise ReceptionError("no_pages", "The delivery note has no page.")
    if len(pages) > MAX_PAGES:
        raise ReceptionError("too_many_pages", f"A delivery note has at most {MAX_PAGES} pages.")
    images = [_open_photo(page) for page in pages]
    out = BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=150.0, quality=85)
    return out.getvalue()


# --- recording ---------------------------------------------------------------------------------------------------


def _external_ref(client_ref: str) -> str | None:
    client_ref = (client_ref or "").strip()
    return f"traccia:{client_ref}"[:255] if client_ref else None


def _already_sent(site: Site, client_ref: str) -> IntegrationDocument | None:
    """A photo sent again by the phone's queue (answer lost on the way) is the same document."""
    ref = _external_ref(client_ref)
    if not ref:
        return None
    return IntegrationDocument.objects.filter(site__organization_id=site.organization_id, external_ref=ref).first()


LATE_AFTER = timedelta(hours=1)
MAX_CAPTURE_AGE = timedelta(days=30)


def capture_time(claimed) -> tuple[datetime, dict]:
    """When the photo was taken (sent by the phone, kept in its queue while offline), within limits.

    Returns the time to record and what to add to the metadata: a photo sent late keeps its original time
    (`late_entry`); a time in the future or older than 30 days is not trusted (kept as `captured_at_claimed`)."""
    now = timezone.now()
    if claimed is None:
        return now, {}
    if timezone.is_naive(claimed):
        claimed = timezone.make_aware(claimed, KITCHEN_TZ)
    if claimed > now + timedelta(minutes=5) or claimed < now - MAX_CAPTURE_AGE:
        return now, {"captured_at_claimed": claimed.isoformat()}
    extra = {"late_entry": True, "entered_at": now.isoformat()} if claimed < now - LATE_AFTER else {}
    return claimed, extra


def _metadata(*, delivery_id: str, captured_by: str, captured_at, extra: dict | None = None) -> dict:
    captured_at, timing = capture_time(captured_at)
    return {
        "source_app": SOURCE_APP,
        "reception": True,
        "auto_read": True,
        "delivery_id": delivery_id,
        "captured_by": captured_by,
        "captured_at": captured_at.isoformat(),
        **timing,
        **(extra or {}),
    }


@transaction.atomic
def record_delivery_note(*, site: Site, pages: list[bytes], delivery_id: str, client_ref: str = "",
                         captured_by: str = "", captured_at=None) -> tuple[IntegrationDocument, bool]:
    existing = _already_sent(site, client_ref)
    if existing:
        return existing, False
    pdf = delivery_note_pdf(pages)
    stamp = timezone.localtime(capture_time(captured_at)[0], KITCHEN_TZ).strftime("%Y%m%d-%H%M%S")
    document = create_document_from_bytes(
        site=site,
        document_type=DocumentType.GOODS_RECEIPT,
        source="api",
        filename=f"bon-livraison_{site.code}_{stamp}.pdf",
        content_type="application/pdf",
        binary=pdf,
        metadata=_metadata(delivery_id=delivery_id, captured_by=captured_by, captured_at=captured_at,
                           extra={"page_count": len(pages)}),
        external_ref=_external_ref(client_ref),
    )
    schedule_reading(document.id)
    return document, True


@transaction.atomic
def record_label_photo(*, site: Site, photo: bytes, delivery_id: str, client_ref: str = "",
                       captured_by: str = "", captured_at=None) -> tuple[IntegrationDocument, Lot, bool]:
    existing = _already_sent(site, client_ref)
    if existing:
        lot = lot_for_document(existing)
        if lot is not None:
            return existing, lot, False
    jpeg = label_photo_jpeg(photo)
    stamp = timezone.localtime(capture_time(captured_at)[0], KITCHEN_TZ).strftime("%Y%m%d-%H%M%S")
    lot = Lot.objects.create(
        site=site,
        internal_lot_code=next_internal_code(site.code),
        # The day of the photo (a photo sent late from the phone's queue keeps its day).
        received_date=timezone.localtime(capture_time(captured_at)[0], KITCHEN_TZ).date(),
        status=LotStatus.DRAFT,  # until it is read: not offered for labels yet
        ai_suggested=True,
        ai_payload={"delivery_id": delivery_id, "reading": "pending", "captured_by": captured_by},
    )
    document = create_document_from_bytes(
        site=site,
        document_type=DocumentType.LABEL_CAPTURE,
        source="api",
        filename=f"etiquette_{lot.internal_lot_code}_{stamp}.jpg",
        content_type="image/jpeg",
        binary=jpeg,
        metadata=_metadata(delivery_id=delivery_id, captured_by=captured_by, captured_at=captured_at,
                           extra={"lot_id": str(lot.id), "internal_lot_code": lot.internal_lot_code}),
        external_ref=_external_ref(client_ref),
    )
    lot.ai_payload = {**lot.ai_payload, "source_document_id": str(document.id), "source_document_filename": document.filename}
    lot.save(update_fields=["ai_payload", "updated_at"])
    schedule_reading(document.id)
    return document, lot, True


def lot_for_document(document: IntegrationDocument) -> Lot | None:
    lot_id = (document.metadata or {}).get("lot_id")
    lot = Lot.objects.filter(id=lot_id).first() if lot_id else None
    if lot is None:
        lot = Lot.objects.filter(site=document.site, ai_payload__source_document_id=str(document.id)).first()
    if lot is None:
        lot = Lot.objects.filter(site=document.site, ai_payload__source_document_ids__contains=[str(document.id)]).first()
    return lot


# --- reading -----------------------------------------------------------------------------------------------------


def schedule_reading(document_id) -> None:
    """Read the document once the request is saved (reception photos, Drive imports)."""
    background.submit("reading", read_reception_document, document_id)


def _claim(document_id, *, stale_after: timedelta | None = None) -> bool:
    """Only one reader per document: UPLOADED -> PROCESSING (or a PROCESSING left by a restart)."""
    claim = Q(status=DocumentStatus.UPLOADED)
    if stale_after is not None:
        claim |= Q(status=DocumentStatus.PROCESSING, updated_at__lt=timezone.now() - stale_after)
    return bool(
        IntegrationDocument.objects.filter(claim, id=document_id).update(status=DocumentStatus.PROCESSING, updated_at=timezone.now())
    )


def read_reception_document(document_id, *, stale_after: timedelta | None = None) -> str:
    """Read one document of a reception; for a label, fill its lot. Returns what happened."""
    if not _claim(document_id, stale_after=stale_after):
        return "skipped"
    document = IntegrationDocument.objects.select_related("site").get(id=document_id)
    extraction = extract_and_store(document)
    if document.document_type != DocumentType.LABEL_CAPTURE:
        return extraction.status
    with transaction.atomic():
        lot = lot_for_document(document)
        if lot is None:
            return extraction.status
        lot = Lot.objects.select_for_update().get(id=lot.id)
        if extraction.status != "succeeded":
            lot.ai_payload = {**lot.ai_payload, "reading": "failed", "reading_error": (extraction.error_message or "")[:300]}
            lot.save(update_fields=["ai_payload", "updated_at"])
            return "failed"
        apply_label_reading(lot, document, extraction.normalized_payload or {})
    return "succeeded"


def _text(payload: dict, *keys) -> str:
    for key in keys:
        value = payload.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(",", ".")) if value else None
    except InvalidOperation:
        return None


def _same_lot(lot: Lot, supplier_lot_code: str, dlc_date, supplier_name: str) -> Lot | None:
    """An open lot of the same site with the same supplier lot number (and the same use-by date and supplier when
    both are read): the same goods photographed twice, or two cartons of one lot."""
    if not supplier_lot_code:
        return None
    candidates = (
        Lot.objects.select_for_update()
        .filter(site=lot.site, supplier_lot_code__iexact=supplier_lot_code,
                status__in=[LotStatus.ACTIVE, LotStatus.DRAFT, LotStatus.BLOCKED])
        .exclude(id=lot.id)
        .order_by("created_at")
    )
    for candidate in candidates:
        if dlc_date and candidate.dlc_date and candidate.dlc_date != dlc_date:
            continue
        if supplier_name and candidate.supplier_name and candidate.supplier_name.lower() != supplier_name.lower():
            continue
        return candidate
    return None


def _in_use(lot: Lot) -> bool:
    return lot.derived_lots.exists() or lot.label_print_jobs.exists() or lot.origin_label_jobs.exists()


def apply_label_reading(lot: Lot, document: IntegrationDocument, payload: dict) -> Lot:
    """Fill the lot from what the label says. The lot can be used at once; what is missing is to be checked."""
    supplier_name = _text(payload, "supplier_name")
    supplier_lot_code = _text(payload, "supplier_lot_code", "lot_code", "lot").upper()
    dlc_date = parse_date_or_none(_text(payload, "dlc_date", "expiry_date"))
    production_date = parse_date_or_none(_text(payload, "production_date"))
    product_guess = _text(payload, "product_guess", "product_name")

    same = _same_lot(lot, supplier_lot_code, dlc_date, supplier_name)
    if same is not None and lot.status == LotStatus.DRAFT and not _in_use(lot):
        # One lot, several photos: the photo joins the lot found, the provisional one goes.
        ids = list((same.ai_payload or {}).get("source_document_ids") or [])
        first = (same.ai_payload or {}).get("source_document_id")
        for document_id in (first, str(document.id)):
            if document_id and document_id not in ids:
                ids.append(document_id)
        same.ai_payload = {**(same.ai_payload or {}), "source_document_ids": ids}
        same.save(update_fields=["ai_payload", "updated_at"])
        document.metadata = {**(document.metadata or {}), "lot_id": str(same.id), "internal_lot_code": same.internal_lot_code,
                             "merged_from": lot.internal_lot_code}
        document.save(update_fields=["metadata", "updated_at"])
        lot.delete()
        return same

    lot.supplier_name = supplier_name or lot.supplier_name
    lot.supplier_lot_code = supplier_lot_code or lot.supplier_lot_code
    lot.dlc_date = dlc_date or lot.dlc_date
    lot.production_date = production_date or lot.production_date
    quantity = _decimal(_text(payload, "weight_value", "quantity"))
    if quantity is not None:
        lot.quantity_value = quantity
        lot.quantity_unit = normalize_quantity_unit(_text(payload, "weight_unit", "unit")) or lot.quantity_unit
    if lot.fiche_product_id is None:
        lot.fiche_product = match_fiche_product(lot.site, product_guess)
    to_check = [name for name, value in (("supplier_lot_code", lot.supplier_lot_code), ("dlc_date", lot.dlc_date)) if not value]
    # DLC unless the label says best before (DDM): an unknown kind is treated as a use-by date.
    kind = LotDateKind.DDM if _text(payload, "date_kind").upper() == "DDM" else LotDateKind.DLC
    lot.ai_payload = {
        **(lot.ai_payload or {}),
        "reading": "done",
        "product_guess": product_guess,
        "supplier_lot_code": lot.supplier_lot_code,
        "dlc_date": lot.dlc_date.isoformat() if lot.dlc_date else "",
        "date_kind": kind.value,
        "to_check": to_check,
        "read_payload": payload,
    }
    lot.date_kind = kind
    if lot.status != LotStatus.BLOCKED:  # a blocked lot read again stays isolated
        lot.status = LotStatus.ACTIVE
    lot.save()
    lot.schedule_expiry_alerts()
    return lot


# --- product of the lot ------------------------------------------------------------------------------------------


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    return [word for word in re.split(r"[^a-z0-9]+", plain) if len(word) > 1]


def match_fiche_product(site: Site, product_guess: str) -> FicheProduct | None:
    """The product of a label model of this organization that the label names, when exactly one fits.

    Only products used by the organization's label models count: they are the ones a label offers lots for, and
    the catalogue of another organization is never looked at. An alias of the site wins; otherwise every word of
    the product title must appear in what the label says («Dorade» fits «Filets de dorade royale»).
    """
    if not product_guess:
        return None
    aliases = set(
        ProductAlias.objects.filter(site=site, alias_text__iexact=product_guess).values_list("fiche_product_id", flat=True)
    )
    if len(aliases) == 1:
        return FicheProduct.objects.filter(id=aliases.pop()).first()
    guess_words = set(_words(product_guess))
    candidates = FicheProduct.objects.filter(label_profiles__site__organization_id=site.organization_id).distinct()
    fits = [product for product in candidates if _words(product.title) and set(_words(product.title)) <= guess_words]
    if not fits:
        return None
    # «Dorade» and «Filet de dorade» both fit «Filet de dorade royale»: the most precise title wins, if alone.
    longest = max(len(_words(product.title)) for product in fits)
    best = [product for product in fits if len(_words(product.title)) == longest]
    return best[0] if len(best) == 1 else None


# --- what the phone sees -------------------------------------------------------------------------------------------


def delivery_summary(site: Site, delivery_id: str) -> dict:
    documents = IntegrationDocument.objects.filter(site=site, metadata__delivery_id=delivery_id).order_by("created_at")
    notes, labels = [], []
    for document in documents:
        row = {"document_id": str(document.id), "status": document.status, "created_at": document.created_at.isoformat()}
        if document.document_type == DocumentType.GOODS_RECEIPT:
            notes.append({**row, "page_count": (document.metadata or {}).get("page_count", 1)})
            continue
        lot = lot_for_document(document)
        labels.append(
            {
                **row,
                "lot_id": str(lot.id) if lot else None,
                "internal_lot_code": lot.internal_lot_code if lot else "",
                "lot_status": lot.status if lot else "",
                "product": (lot.fiche_product.title if lot and lot.fiche_product_id else (lot.ai_payload or {}).get("product_guess", "")) if lot else "",
                "supplier_lot_code": lot.supplier_lot_code if lot else "",
                "dlc_date": lot.dlc_date.isoformat() if lot and lot.dlc_date else None,
                "to_check": (lot.ai_payload or {}).get("to_check", []) if lot else [],
                "merged_into": (document.metadata or {}).get("internal_lot_code") if (document.metadata or {}).get("merged_from") else "",
            }
        )
    return {"delivery_id": delivery_id, "delivery_notes": notes, "labels": labels}
