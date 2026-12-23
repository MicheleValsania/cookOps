"""Reception check: for each delivery, the sensitive lines of the delivery note against the photographed lots.

It replaces the manual label ↔ invoice reconciliation. The link is made automatically; the person in charge only
sees the exceptions:
- `missing_photo`: a sensitive line with no lot photographed (find the product and photograph it if still in
  stock, otherwise a non-conformity);
- `photo_without_line`: a lot photographed that no line of the note explains (note missing, product not read);
- `doubtful`: a link that is likely but not certain (one tap to confirm);
- `lot_incomplete`: a lot whose number or use-by date was not read, or whose photo could not be read;
- `note_missing` / `note_not_recorded`: labels without delivery note, or a note not yet recorded in Purchases.

A delivery is what the phone sent under one `delivery_id` (reception.py); a delivery note recorded otherwise
(upload, e-mail) is a delivery of its own, and lots photographed without delivery (Drive import) join the note
of the same day and supplier. The invoice comes later, through the note (Purchases: invoice ↔ delivery note).

What the person in charge decides is kept without a new table: on the lot (`ai_payload.reception_check`: linked to
a line, or not part of this note) and on the note (`GoodsReceipt.metadata.reception_check.lines`: a missing
photo explained). Every decision is also in the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.catalog.categories import PURCHASING_PRODUCT_CATEGORIES
from apps.core import org_settings
from apps.core.models import Site
from apps.integration.models import DocumentType, IntegrationDocument
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, InvoiceLine

from .kitchen_time import KITCHEN_TZ
from .models import LabelProfile, Lot, LotStatus
from .reception import _words, lot_for_document

SURE = 50
LIKELY = 20
STOP_WORDS = {"de", "du", "des", "la", "le", "les", "au", "aux", "en", "et", "kg", "pc", "pce", "piece", "pieces", "colis", "carton",
              "sous", "vide", "frais", "fraiche", "france", "x"}
LINE_RESOLUTIONS = {"not_sensitive", "non_conformity", "photo_elsewhere", "other"}


def sensitive_categories(organization) -> set[str]:
    """Purchase categories traced by the establishment (organization setting, default meat, fish, fresh dairy).
    Frozen goods mix fish and fries: such products are marked one by one (supplier product «traceability» flag)."""
    chosen = org_settings.read(organization)["traceability_sensitive_categories"]
    return {str(item) for item in chosen if item in PURCHASING_PRODUCT_CATEGORIES}


def _code(value) -> str:
    return "".join(str(value or "").upper().split())


def _product_words(text: str) -> set[str]:
    return {word for word in _words(text) if len(word) > 2 and word not in STOP_WORDS and not word.isdigit()}


# --- what is compared ---------------------------------------------------------------------------------------------


@dataclass
class LineView:
    line: GoodsReceiptLine
    name: str
    category: str
    sensitive: bool
    words: set[str]
    product_key: str
    lots: list[dict] = field(default_factory=list)
    resolution: dict | None = None

    def as_dict(self) -> dict:
        line = self.line
        return {
            "id": str(line.id),
            "name": self.name,
            "category": self.category,
            "sensitive": self.sensitive,
            "supplier_lot_code": line.supplier_lot_code or "",
            "dlc_date": line.dlc_date.isoformat() if line.dlc_date else None,
            "qty_value": str(line.qty_value),
            "qty_unit": line.qty_unit,
            "lots": self.lots,
            "resolution": self.resolution,
        }


@dataclass
class LotView:
    lot: Lot
    product: str
    words: set[str]
    decision: dict

    def as_dict(self) -> dict:
        lot = self.lot
        payload = lot.ai_payload or {}
        return {
            "id": str(lot.id),
            "internal_lot_code": lot.internal_lot_code,
            "product": self.product,
            "supplier_name": lot.supplier_name,
            "supplier_lot_code": lot.supplier_lot_code,
            "dlc_date": lot.dlc_date.isoformat() if lot.dlc_date else None,
            "quantity_value": str(lot.quantity_value) if lot.quantity_value is not None else None,
            "quantity_unit": lot.quantity_unit,
            "status": lot.status,
            "to_check": payload.get("to_check") or [],
            "reading": payload.get("reading", ""),
            "document_ids": _photo_document_ids(lot),
            "decision": self.decision or None,
        }


def _photo_document_ids(lot: Lot) -> list[str]:
    payload = lot.ai_payload or {}
    ids = list(payload.get("source_document_ids") or [])
    first = payload.get("source_document_id")
    if first and first not in ids:
        ids.insert(0, first)
    return ids


def _line_categories_from_reading(receipt: GoodsReceipt) -> dict[str, str]:
    """Category read on the note for lines without supplier product, found by the product name read."""
    document = (
        IntegrationDocument.objects.filter(site=receipt.site, metadata__ingest__record_id=str(receipt.id))
        .exclude(metadata__ingest__target="invoice")
        .first()
    )
    extraction = document.extractions.order_by("-created_at").first() if document else None
    read = ((extraction.normalized_payload or {}).get("lines") if extraction else None) or []
    by_name = {_code(row.get("raw_product_name")): str(row.get("product_category") or "") for row in read if isinstance(row, dict)}
    return {str(line.id): by_name.get(_code(line.raw_product_name), "") for line in receipt.lines.all()}


def _line_views(receipt: GoodsReceipt, sensitive: set[str]) -> list[LineView]:
    read_categories = None
    resolutions = ((receipt.metadata or {}).get("reception_check") or {}).get("lines") or {}
    views = []
    for line in receipt.lines.select_related("supplier_product").order_by("created_at", "id"):
        product = line.supplier_product
        category = (product.category if product else "") or ""
        if not category:
            if read_categories is None:
                read_categories = _line_categories_from_reading(receipt)
            category = read_categories.get(str(line.id), "")
        name = (product.name if product else "") or line.raw_product_name or ""
        views.append(
            LineView(
                line=line,
                name=name,
                category=category,
                sensitive=bool(product and product.traceability_flag) or category in sensitive,
                words=_product_words(f"{name} {line.raw_product_name or ''}"),
                product_key=str(line.supplier_product_id or " ".join(sorted(_product_words(name)))),
                resolution=resolutions.get(str(line.id)),
            )
        )
    return views


def _lot_view(lot: Lot) -> LotView:
    payload = lot.ai_payload or {}
    product = lot.fiche_product.title if lot.fiche_product_id else str(payload.get("product_guess") or "")
    return LotView(lot=lot, product=product, words=_product_words(product), decision=payload.get("reception_check") or {})


def _score(line: LineView, lot: LotView, pairs: set[tuple[str, str]]) -> tuple[int, list[str]]:
    score, reasons = 0, []
    if line.line.supplier_lot_code and lot.lot.supplier_lot_code and _code(line.line.supplier_lot_code) == _code(lot.lot.supplier_lot_code):
        score += 60
        reasons.append("lot_code")
    if line.line.supplier_product_id and lot.lot.fiche_product_id and (str(line.line.supplier_product_id), str(lot.lot.fiche_product_id)) in pairs:
        # The chef's own label model says these are the same goods: enough on its own.
        score += SURE
        reasons.append("product")
    else:
        common = line.words & lot.words
        if common:
            # One word in common («dorade») is a hint; two («dorade royale») name the product.
            score += SURE if len(common) > 1 else 25
            reasons.append("name")
    if line.line.dlc_date and lot.lot.dlc_date and line.line.dlc_date == lot.lot.dlc_date:
        score += 15
        reasons.append("dlc")
    if lot.lot.quantity_value and line.line.qty_unit == "kg" and lot.lot.quantity_unit == "kg" and line.line.qty_value:
        if abs(Decimal(lot.lot.quantity_value) - line.line.qty_value) <= line.line.qty_value * Decimal("0.1"):
            score += 10
            reasons.append("weight")
    return score, reasons


def _product_pairs(organization_id) -> set[tuple[str, str]]:
    """(supplier product, kitchen product) of the label models: the same goods seen by Purchases and by the kitchen."""
    rows = LabelProfile.objects.filter(site__organization_id=organization_id, supplier_product__isnull=False, fiche_product__isnull=False)
    return {(str(sp), str(fp)) for sp, fp in rows.values_list("supplier_product_id", "fiche_product_id")}


# --- one delivery -------------------------------------------------------------------------------------------------


def _invoices(receipt: GoodsReceipt) -> list[dict]:
    lines = InvoiceLine.objects.filter(Q(goods_receipt_line__receipt=receipt) | Q(reconciliation_matches__goods_receipt_line__receipt=receipt))
    seen, rows = set(), []
    for line in lines.select_related("invoice").order_by("invoice__invoice_date"):
        if line.invoice_id in seen:
            continue
        seen.add(line.invoice_id)
        rows.append({"id": str(line.invoice_id), "invoice_number": line.invoice.invoice_number, "invoice_date": line.invoice.invoice_date.isoformat()})
    return rows


def check_delivery(*, key: str, site: Site, receipt: GoodsReceipt | None, lots: list[Lot], note_documents: list[IntegrationDocument],
                   delivery_id: str = "", pairs: set | None = None, sensitive: set | None = None) -> dict:
    sensitive = sensitive if sensitive is not None else sensitive_categories(site.organization)
    pairs = pairs if pairs is not None else _product_pairs(site.organization_id)
    lines = _line_views(receipt, sensitive) if receipt else []
    lot_views = [_lot_view(lot) for lot in lots]
    by_line = {str(view.line.id): view for view in lines}
    exceptions: list[dict] = []
    unexplained: list[LotView] = []

    for lot in lot_views:
        decision = lot.decision if lot.decision.get("receipt_id") in (None, str(receipt.id) if receipt else None) else {}
        if decision.get("action") == "link" and decision.get("line_id") in by_line:
            by_line[decision["line_id"]].lots.append({"lot_id": str(lot.lot.id), "how": "confirmed", "score": None, "reasons": []})
            continue
        if decision.get("action") == "no_line":
            continue
        excluded = decision.get("line_id") if decision.get("action") == "unlink" else None
        scored = sorted(
            ((_score(line, lot, pairs), line) for line in lines if str(line.line.id) != excluded),
            key=lambda item: item[0][0],
            reverse=True,
        )
        if scored and scored[0][0][0] >= LIKELY:
            (score, reasons), line = scored[0]
            # Two lines as likely as each other: the person in charge chooses.
            tie = len(scored) > 1 and scored[1][0][0] == score and scored[1][1].product_key != line.product_key
            how = "auto" if score >= SURE and not tie else "doubtful"
            line.lots.append({"lot_id": str(lot.lot.id), "how": how, "score": score, "reasons": reasons})
            if how == "doubtful":
                exceptions.append({"kind": "doubtful", "lot_id": str(lot.lot.id), "line_id": str(line.line.id)})
        else:
            unexplained.append(lot)

    # Two lines of one product (two sizes, two cartons) and one lot photographed: the lot covers both.
    covered_products = {line.product_key for line in lines if line.lots}
    for line in lines:
        if line.sensitive and not line.lots and not line.resolution:
            if line.product_key in covered_products:
                line.resolution = {"reason": "same_product", "auto": True}
                continue
            exceptions.append({"kind": "missing_photo", "line_id": str(line.line.id)})

    if receipt:
        exceptions += [{"kind": "photo_without_line", "lot_id": str(lot.lot.id)} for lot in unexplained]
    elif lot_views:
        exceptions.append({"kind": "note_not_recorded" if note_documents else "note_missing"})
    for lot in lot_views:
        if lot.lot.status == LotStatus.DRAFT or (lot.lot.ai_payload or {}).get("to_check"):
            exceptions.append({"kind": "lot_incomplete", "lot_id": str(lot.lot.id)})

    first_time = min([lot.lot.created_at for lot in lot_views] + [doc.created_at for doc in note_documents]
                     + ([receipt.received_at] if receipt else []), default=None)
    return {
        "key": key,
        "delivery_id": delivery_id,
        "site_id": str(site.id),
        "received_at": first_time.isoformat() if first_time else None,
        "supplier_name": receipt.supplier.name if receipt else next((lot.lot.supplier_name for lot in lot_views if lot.lot.supplier_name), ""),
        "receipt": (
            {"id": str(receipt.id), "delivery_note_number": receipt.delivery_note_number, "invoices": _invoices(receipt)} if receipt else None
        ),
        "note_documents": [{"id": str(doc.id), "status": doc.status, "filename": doc.filename} for doc in note_documents],
        "lines": [line.as_dict() for line in lines],
        "lots": [lot.as_dict() for lot in lot_views],
        "exceptions": exceptions,
        "status": "to_review" if exceptions else "ok",
    }


# --- the deliveries of a period -------------------------------------------------------------------------------------


def _receipt_of_document(document: IntegrationDocument) -> GoodsReceipt | None:
    ingest = (document.metadata or {}).get("ingest") or {}
    if ingest.get("target") != "goods_receipt" or not ingest.get("record_id"):
        return None
    return GoodsReceipt.objects.select_related("supplier").filter(id=ingest["record_id"], site=document.site).first()


def _photo_lots(site: Site):
    return Lot.objects.select_related("fiche_product").filter(site=site, status__in=[LotStatus.ACTIVE, LotStatus.DRAFT, LotStatus.BLOCKED]).filter(
        Q(ai_payload__has_key="source_document_id") | Q(ai_payload__has_key="source_document_ids")
    )


def _same_supplier(lot: Lot, receipt: GoodsReceipt) -> bool:
    if not lot.supplier_name:
        return False
    return bool(_product_words(lot.supplier_name) & _product_words(receipt.supplier.name)) or _code(lot.supplier_name) == _code(receipt.supplier.name)


def deliveries(site: Site, date_from: date, date_to: date) -> list[dict]:
    start = timezone.make_aware(datetime.combine(date_from, time.min), KITCHEN_TZ)
    end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), KITCHEN_TZ)
    sensitive = sensitive_categories(site.organization)
    pairs = _product_pairs(site.organization_id)
    groups: dict[str, dict] = {}
    used_receipts: set = set()
    used_lots: set = set()

    # 1. What the phone sent, delivery by delivery.
    documents = IntegrationDocument.objects.filter(site=site, metadata__reception=True, created_at__gte=start, created_at__lt=end).order_by("created_at")
    for document in documents:
        delivery_id = str((document.metadata or {}).get("delivery_id") or "")
        group = groups.setdefault(f"delivery:{delivery_id}", {"delivery_id": delivery_id, "receipt": None, "lots": [], "notes": []})
        if document.document_type == DocumentType.GOODS_RECEIPT:
            group["notes"].append(document)
            receipt = _receipt_of_document(document)
            if receipt and group["receipt"] is None:
                group["receipt"] = receipt
                used_receipts.add(receipt.id)
            continue
        lot = lot_for_document(document)
        if lot and lot.id not in used_lots and lot.status in (LotStatus.ACTIVE, LotStatus.DRAFT, LotStatus.BLOCKED):
            used_lots.add(lot.id)
            group["lots"].append(lot)

    # 2. Notes recorded otherwise (upload, e-mail): their own delivery.
    receipts = GoodsReceipt.objects.select_related("supplier", "site").filter(site=site, received_at__gte=start, received_at__lt=end).exclude(id__in=used_receipts)
    for receipt in receipts:
        groups[f"receipt:{receipt.id}"] = {"delivery_id": "", "receipt": receipt, "lots": [], "notes": []}

    # 3. Lots photographed outside a delivery (Drive import): with the note of the same day and supplier.
    loose = list(_photo_lots(site).filter(received_date__gte=date_from, received_date__lte=date_to).exclude(id__in=used_lots).order_by("created_at"))
    loose = [lot for lot in loose if not (lot.ai_payload or {}).get("delivery_id")]
    for lot in loose:
        home = next(
            (
                group
                for group in groups.values()
                if group["receipt"] is not None
                and timezone.localtime(group["receipt"].received_at, KITCHEN_TZ).date() == lot.received_date
                and _same_supplier(lot, group["receipt"])
            ),
            None,
        )
        if home is None:
            home = groups.setdefault(f"day:{lot.received_date.isoformat()}", {"delivery_id": "", "receipt": None, "lots": [], "notes": []})
        home["lots"].append(lot)

    rows = [
        check_delivery(key=key, site=site, receipt=group["receipt"], lots=group["lots"], note_documents=group["notes"],
                       delivery_id=group["delivery_id"], pairs=pairs, sensitive=sensitive)
        for key, group in groups.items()
    ]
    return sorted(rows, key=lambda row: row["received_at"] or "", reverse=True)


# --- decisions -------------------------------------------------------------------------------------------------------


class CheckError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def decide_lot(*, site: Site, lot_id, action: str, line_id=None, by: str = "") -> Lot:
    """link (this lot is this line), unlink (not this line), no_line (not part of this note), reset."""
    lot = Lot.objects.filter(site=site, id=lot_id).first()
    if lot is None:
        raise CheckError("unknown_lot", "Unknown lot for this site.")
    payload = dict(lot.ai_payload or {})
    linked = lot.goods_receipt_line_id
    if action == "reset":
        payload.pop("reception_check", None)
        linked = None
    elif action in ("link", "unlink"):
        line = GoodsReceiptLine.objects.select_related("receipt").filter(id=line_id, receipt__site=site).first()
        if line is None:
            raise CheckError("unknown_line", "Unknown delivery note line for this site.")
        payload["reception_check"] = {"action": action, "line_id": str(line.id), "receipt_id": str(line.receipt_id),
                                      "by": by, "at": timezone.now().isoformat()}
        if action == "link":
            linked = line.id
        elif linked == line.id:
            linked = None
    elif action == "no_line":
        payload["reception_check"] = {"action": "no_line", "by": by, "at": timezone.now().isoformat()}
        linked = None
    else:
        raise CheckError("unknown_action", "Unknown action.")
    # The decision stays in ai_payload (who, when, which action); the confirmed link is also a column (M5).
    lot.ai_payload = payload
    lot.goods_receipt_line_id = linked
    lot.save(update_fields=["ai_payload", "goods_receipt_line", "updated_at"])
    return lot


def resolve_line(*, site: Site, line_id, reason: str, note: str = "", by: str = "") -> GoodsReceiptLine:
    """A sensitive line without photo, explained: not sensitive after all, non-conformity opened, photo elsewhere…
    An empty reason removes the explanation."""
    line = GoodsReceiptLine.objects.select_related("receipt").filter(id=line_id, receipt__site=site).first()
    if line is None:
        raise CheckError("unknown_line", "Unknown delivery note line for this site.")
    if reason and reason not in LINE_RESOLUTIONS:
        raise CheckError("unknown_reason", "Unknown reason.")
    receipt = line.receipt
    metadata = dict(receipt.metadata or {})
    check = dict(metadata.get("reception_check") or {})
    lines = dict(check.get("lines") or {})
    if reason:
        lines[str(line.id)] = {"reason": reason, "note": note[:500], "by": by, "at": timezone.now().isoformat()}
    else:
        lines.pop(str(line.id), None)
    metadata["reception_check"] = {**check, "lines": lines}
    receipt.metadata = metadata
    receipt.save(update_fields=["metadata", "updated_at"])
    return line
