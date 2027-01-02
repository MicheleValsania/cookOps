"""Printing a kitchen label: use-by date from the profile's rule, production lot, record of the print.

One place for the rule, used by the kitchen app (/api/traccia/labels/print/) and by the CookOps HACCP
screens (label sessions). Every print is recorded (LabelPrintJob) with copies of what was printed.

Use-by rule (decided by the chef in the profile, never guessed by CookOps):
- hours: use-by date AND time = preparation time + N hours;
- days: use-by date = preparation date + N days (J+N);
- months: same day N calendar months later (end of month when that day does not exist).

Production lot: only for profiles marked as sensitive (usually vacuum-packed or frozen). It is a kitchen
lot (traccia.Lot) coded LJDP-YYMMDD-NN (short site mark, date, number of the day: it must fit on a 60 mm
label), with its dates and expiry alerts, linked to the lots it was made from.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import FicheProduct, LabelPrintJob, LabelProfile, LabelShelfLifeUnit, Lot, LotStatus
from .kitchen_time import KITCHEN_TZ
from . import freeze, lot_rules
from .supply import lot_site_ids, supplied_site_ids


class LabelError(ValueError):
    """A label request that cannot be honoured (code for the API, message for the logs)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


PROFILE_SOURCE_FIELDS = ("creates_production_lot", "fiche_product", "supplier_product")


def profile_source_values(site, data: dict) -> dict:
    """
    New-field values of a label profile from validated request data, ready for setattr: the Fiches recipe
    must exist and the purchased product must belong to the site's organization (never trust a client id).
    Only the keys present in ``data`` are returned (partial updates).
    """
    from apps.catalog.models import SupplierProduct

    values: dict = {}
    if "creates_production_lot" in data:
        values["creates_production_lot"] = bool(data["creates_production_lot"])
    if "fiche_product" in data:
        fiche_id = data["fiche_product"]
        fiche = FicheProduct.objects.filter(id=fiche_id).first() if fiche_id else None
        if fiche_id and fiche is None:
            raise LabelError("unknown_fiche_product", "unknown Fiches recipe.")
        values["fiche_product"] = fiche
    if "supplier_product" in data:
        product_id = data["supplier_product"]
        product = (
            SupplierProduct.objects.filter(id=product_id, supplier__organization_id=site.organization_id).first()
            if product_id
            else None
        )
        if product_id and product is None:
            raise LabelError("unknown_supplier_product", "unknown purchased product for this organization.")
        values["supplier_product"] = product
    return values


# Labels are often printed a little after the preparation, never before it.
FUTURE_TOLERANCE = timedelta(minutes=5)
MAX_BACKDATING = timedelta(days=7)


def add_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def compute_use_by(produced_at: datetime, value: int, unit: str) -> tuple[date, datetime | None]:
    """(use-by date, use-by time or None) for a preparation made at ``produced_at`` (aware)."""
    local = timezone.localtime(produced_at, KITCHEN_TZ)
    if unit == LabelShelfLifeUnit.HOURS:
        # Elapsed hours (added before converting): right across the summer/winter time change.
        # (in UTC: Python adds to a zoned time on the wall clock).
        until = timezone.localtime(produced_at.astimezone(dt_timezone.utc) + timedelta(hours=value), KITCHEN_TZ)
        return until.date(), until
    if unit == LabelShelfLifeUnit.MONTHS:
        return add_months(local.date(), value), None
    return local.date() + timedelta(days=value), None


LATE_ENTRY_AFTER = timedelta(hours=1)


def _check_produced_at(produced_at: datetime | None) -> datetime:
    now = timezone.now()
    if produced_at is None:
        return now
    if timezone.is_naive(produced_at):
        produced_at = timezone.make_aware(produced_at)
    if produced_at > now + FUTURE_TOLERANCE:
        raise LabelError("produced_at_in_future", "the preparation time is in the future.")
    if produced_at < now - MAX_BACKDATING:
        raise LabelError("produced_at_too_old", "the preparation time is more than 7 days ago.")
    return produced_at


def site_short_code(site_code: str) -> str:
    """Short site mark for lot codes printed on a 60 mm label: LE_JARDIN_DES_PINS -> LJDP, MAIN -> MAIN."""
    words = [word for word in re.split(r"[^0-9A-Za-z]+", site_code or "") if word]
    if len(words) > 1:
        return "".join(word[0] for word in words)[:4].upper()
    return (words[0] if words else "LOT")[:4].upper()


def _new_production_lot(profile: LabelProfile, label_name: str, produced_on: date, dlc_date: date, origins) -> Lot:
    """Kitchen lot LJDP-YYMMDD-NN for a sensitive product (short enough for the label); numbered per day."""
    prefix = f"{site_short_code(profile.site.code)}-{produced_on.strftime('%y%m%d')}-"
    for _ in range(5):
        # Highest number as a number: in text order «99» comes after «100», and the 101st lot of a day failed
        # (audit 02/01/2027, R14). A few dozen codes per site and day at most.
        suffixes = (code.rsplit("-", 1)[1] for code in Lot.objects.filter(internal_lot_code__startswith=prefix)
                    .values_list("internal_lot_code", flat=True))
        progressive = max((int(suffix) for suffix in suffixes if suffix.isdigit()), default=0) + 1
        try:
            with transaction.atomic():
                lot = Lot.objects.create(
                    site=profile.site,
                    fiche_product=profile.fiche_product,
                    internal_lot_code=f"{prefix}{progressive:02d}",
                    production_date=produced_on,
                    received_date=produced_on,
                    dlc_date=dlc_date,
                    category_snapshot=(profile.category or label_name)[:120],
                    status=LotStatus.ACTIVE,
                    ai_payload={"source": "label_print", "label_name": label_name, "template_type": profile.template_type},
                )
        except IntegrityError:
            continue  # Another print took that number at the same moment: take the next one.
        if origins:
            lot.origin_lots.set(origins)
        lot.schedule_expiry_alerts()
        return lot
    raise LabelError("production_lot_unavailable", "could not allocate a production lot number.")


@transaction.atomic
def print_label(
    profile: LabelProfile,
    *,
    copies: int = 1,
    produced_at: datetime | None = None,
    label_name: str = "",
    lot: Lot | None = None,
    origin_lots=(),
    created_by=None,
    extra_payload: dict | None = None,
    allocate_production_lot: bool = True,
    destination_site=None,
    last_pieces=(),
    thaw_mode: str = "",
    late_reason: str = "",
) -> LabelPrintJob:
    """Records one print of ``copies`` identical labels and returns it (with its production lot, if any).

    ``allocate_production_lot`` is False for a session only planned in the CookOps screens: the lot number
    is taken when the labels are really printed.
    """
    site = profile.site
    origins = list(origin_lots)
    if lot is not None and lot.site_id != site.id:
        raise LabelError("lot_other_site", "the lot belongs to another site.")
    # Multisite: a point uses the lots of the sites that supply it (all lots enter at the reception site).
    allowed_sites = set(lot_site_ids(site)) if any(origin.site_id != site.id for origin in origins) else {site.id}
    if any(origin.site_id not in allowed_sites for origin in origins):
        raise LabelError("origin_lot_other_site", "an origin lot belongs to a site that does not supply this one.")
    # «Last pieces»: this point has taken the last of these lots (closes them for the point, not everywhere).
    last_pieces_ids = {str(value) for value in last_pieces}
    if not last_pieces_ids <= {str(origin.id) for origin in origins}:
        raise LabelError("last_pieces_not_origin", "«last pieces» names a lot that is not an origin of the label.")
    if destination_site is not None and destination_site.id not in set(supplied_site_ids(site)):
        raise LabelError("destination_not_supplied", "the destination is not a site supplied by this one.")

    produced_at = _check_produced_at(produced_at)
    produced_on = timezone.localtime(produced_at, KITCHEN_TZ).date()
    # A product past its use-by date is not used: an expired origin lot is refused, never "forced". The use-by
    # date is a French date and holds until the end of that day. A date read wrong is corrected in CookOps.
    expired = lot_rules.expired_use_by(origins, produced_on)
    if expired:
        raise LabelError("origin_lot_expired", f"origin lot past its use-by date: {', '.join(expired)}.")
    blocked = [origin.internal_lot_code for origin in origins if lot_rules.is_blocked(origin)]
    if blocked:
        raise LabelError("origin_lot_blocked", f"origin lot blocked (isolated): {', '.join(blocked)}.")
    # A sensitive product is never labelled «without lot»: photo of the label at once (provisional lot), or the
    # product is isolated. A session only planned in CookOps names its lots when it is printed.
    if allocate_production_lot and not origins and lot is None and lot_rules.profile_is_sensitive(profile):
        raise LabelError("origin_lot_required", "a traced product needs its origin lot.")
    # Not blocking: a best-before date past (check integrity and storage), an older lot still open at this point.
    warnings = [{"code": "best_before_passed", "lots": past}] if (past := lot_rules.past_best_before(origins, produced_on)) else []
    warnings += lot_rules.older_open_lots(site, origins, produced_on)
    dlc_date, dlc_at = compute_use_by(produced_at, profile.shelf_life_value, profile.shelf_life_unit)
    name = (label_name or "").strip() or profile.name
    try:
        cycle = freeze.print_payload(profile.template_type, produced_at, origins, thaw_mode=thaw_mode, dlc_date=dlc_date) if allocate_production_lot else {}
    except freeze.FreezeError as exc:
        raise LabelError(exc.code, str(exc)) from exc

    production_lot = (
        _new_production_lot(profile, name, produced_on, dlc_date, origins)
        if profile.creates_production_lot and allocate_production_lot
        else None
    )
    printed_lot_code = production_lot.internal_lot_code if production_lot else (lot.internal_lot_code if lot else "")
    payload = {
        "profile_name": profile.name,
        "label_name": name,
        "template_type": profile.template_type,
        "produced_at": produced_at.isoformat(),
        "production_date": produced_on.isoformat(),
        "dlc_date": dlc_date.isoformat(),
        "dlc_at": dlc_at.isoformat() if dlc_at else None,
        "lot_internal_code": printed_lot_code,
        "origin_lot_codes": [origin.internal_lot_code for origin in origins],
        "packaging": profile.packaging,
        "storage_instructions": profile.storage_instructions,
        "allergen_text": profile.allergen_text,
        **({"last_pieces_lot_ids": sorted(last_pieces_ids)} if last_pieces_ids else {}),
        **({"warnings": warnings} if warnings else {}),
        # Entered later than made (paper record, handwritten label, phone offline): original time kept, entry time noted.
        **({"late_entry": {"entered_at": timezone.now().isoformat(), "reason": late_reason.strip()[:300]}}
           if produced_at < timezone.now() - LATE_ENTRY_AFTER or late_reason.strip() else {}),
        **cycle,
        **(
            {"destination_site": {"id": str(destination_site.id), "code": destination_site.code, "name": destination_site.name}}
            if destination_site is not None
            else {}
        ),
        **(extra_payload or {}),
    }
    job = LabelPrintJob.objects.create(
        site=site,
        profile=profile,
        lot=lot,
        lot_internal_code=printed_lot_code,
        production_date=produced_on,
        dlc_date=dlc_date,
        produced_at=produced_at,
        dlc_at=dlc_at,
        label_name=name[:160],
        template_type=profile.template_type,
        production_lot=production_lot,
        copies=copies,
        payload=payload,
        created_by=created_by,
        cycle_started_at=produced_at if "freeze" in cycle else None,
    )
    if origins:
        job.origin_lots.set(origins)
    return job
