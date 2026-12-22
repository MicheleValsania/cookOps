"""Rules on the lots named at the internal label (step 5 of docs/tracciabilita_piano.md).

- Use-by date (DLC): past it the lot is not offered and cannot be named; no bypass. A date read wrong is corrected
  by the person in charge, with history (lot_actions.correct_date).
- Best-before date (DDM): past it the lot is still offered, with a warning (check integrity and storage).
- Blocked lot (isolated: identity or origin to check, recall): not offered, refused at print. Stored in
  `ai_payload.block` until the BLOCKED status is approved (docs/tracciabilita_migrazione.md, M2).
- An older lot of the same product still open at the point: warning, never an automatic closing.
- A sensitive product is not labelled without its origin lot.
"""

from __future__ import annotations

from django.db.models import F, Q

from .models import LabelPrintJob, Lot, LotStatus
from .supply import lot_site_ids


def date_kind(lot: Lot) -> str:
    return "DDM" if (lot.ai_payload or {}).get("date_kind") == "DDM" else "DLC"


def is_blocked(lot: Lot) -> bool:
    return bool(((lot.ai_payload or {}).get("block") or {}).get("active"))


def usable_filter(today) -> Q:
    """Lots that can still be named on a label on ``today`` (date kind and block read from ai_payload)."""
    # JSON containment, never NULL: a key transform would be NULL on lots without the key and drop them.
    in_date = Q(dlc_date__isnull=True) | Q(dlc_date__gte=today) | Q(ai_payload__contains={"date_kind": "DDM"})
    return in_date & ~Q(ai_payload__contains={"block": {"active": True}})


def expired_use_by(origins, day) -> list[str]:
    return [lot.internal_lot_code for lot in origins if lot.dlc_date and lot.dlc_date < day and date_kind(lot) == "DLC"]


def past_best_before(origins, day) -> list[str]:
    return [lot.internal_lot_code for lot in origins if lot.dlc_date and lot.dlc_date < day and date_kind(lot) == "DDM"]


def _finished_at_point(site, lot_ids) -> set[str]:
    """Lots whose last pieces were taken at this point (a label with «last pieces»)."""
    finished = set()
    for payload in LabelPrintJob.objects.filter(site=site, origin_lots__id__in=lot_ids).values_list("payload", flat=True):
        finished.update((payload or {}).get("last_pieces_lot_ids") or [])
    return finished


def older_open_lots(site, origins, day) -> list[dict]:
    """For each origin with a product, the lots of the same product that come first in FEFO order, are still usable
    and not finished at this point. The cook checks: maybe some pieces of the older lot are left."""
    warnings = []
    chosen = {lot.id for lot in origins}
    for origin in origins:
        if not origin.fiche_product_id:
            continue
        older = (
            Lot.objects.filter(site_id__in=lot_site_ids(site), status=LotStatus.ACTIVE, fiche_product_id=origin.fiche_product_id)
            .filter(usable_filter(day))
            .exclude(id__in=chosen)
            .order_by(F("dlc_date").asc(nulls_last=True), "received_date", "created_at")
        )
        candidates = [lot for lot in older if _comes_first(lot, origin)]
        if not candidates:
            continue
        finished = _finished_at_point(site, [lot.id for lot in candidates])
        open_lots = [lot for lot in candidates if str(lot.id) not in finished]
        if open_lots:
            warnings.append({
                "code": "older_lot_open",
                "lot": origin.internal_lot_code,
                "older_lots": [lot.internal_lot_code for lot in open_lots[:5]],
            })
    return warnings


def _comes_first(candidate: Lot, chosen: Lot) -> bool:
    """FEFO order: earlier date first (no date last), then earlier reception."""
    if candidate.dlc_date and chosen.dlc_date and candidate.dlc_date != chosen.dlc_date:
        return candidate.dlc_date < chosen.dlc_date
    if bool(candidate.dlc_date) != bool(chosen.dlc_date):
        return bool(candidate.dlc_date)
    return (candidate.received_date, candidate.created_at) < (chosen.received_date, chosen.created_at)


def profile_is_sensitive(profile) -> bool:
    """A label model linked to a purchased product that the establishment traces (flag or category)."""
    product = profile.supplier_product
    if product is None:
        return False
    if getattr(product, "traceability_flag", False):
        return True
    from .reception_check import sensitive_categories

    return bool(product.category) and product.category in sensitive_categories(profile.site.organization)
