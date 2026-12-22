"""What the person in charge (or the cook, for «finished») records on a kitchen lot, with history.

Until the migration is approved (docs/tracciabilita_migrazione.md, M2/M3/M6) the data lives in `Lot.ai_payload`:
- `closure` {outcome, at, by, note}: the lot is finished for every point (status CONSUMED or DISCARDED);
- `block` {active, reason, at, by}: isolated, not offered, refused at print;
- `date_kind`: DLC or DDM;
- `corrections`: list of {field, before, after, reason, evidence, at, by} (never edited, only appended).
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import Lot, LotStatus

CLOSE_OUTCOMES = {"consumed": LotStatus.CONSUMED, "discarded": LotStatus.DISCARDED, "returned": LotStatus.DISCARDED}


class LotActionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _now() -> str:
    return timezone.now().isoformat()


def _append_correction(payload: dict, field: str, before, after, *, reason: str, by: str, evidence: str = "") -> dict:
    corrections = list(payload.get("corrections") or [])
    corrections.append({"field": field, "before": before, "after": after, "reason": reason, "evidence": evidence, "at": _now(), "by": by})
    return {**payload, "corrections": corrections}


@transaction.atomic
def close_lot(lot: Lot, *, outcome: str, by: str, note: str = "") -> Lot:
    """«Finished»: no piece left anywhere (consumed), thrown away (discarded) or sent back (returned)."""
    if outcome not in CLOSE_OUTCOMES:
        raise LotActionError("invalid_outcome", f"outcome: {', '.join(sorted(CLOSE_OUTCOMES))}.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    if lot.status != LotStatus.ACTIVE:
        raise LotActionError("lot_not_active", "only an active lot can be closed.")
    payload = dict(lot.ai_payload or {})
    payload["closure"] = {"outcome": outcome, "at": _now(), "by": by, "note": note[:500]}
    lot.ai_payload = _append_correction(payload, "status", lot.status, CLOSE_OUTCOMES[outcome], reason=f"closed: {outcome}", by=by)
    lot.status = CLOSE_OUTCOMES[outcome]
    lot.save(update_fields=["ai_payload", "status", "updated_at"])
    lot.alerts.filter(status__in=["PENDING", "SENT", "ACKED"]).update(
        status="RESOLVED", resolved_at=timezone.now(), resolved_reason="CONSUMED" if outcome == "consumed" else "DISCARDED"
    )
    return lot


@transaction.atomic
def reopen_lot(lot: Lot, *, by: str, reason: str) -> Lot:
    """A lot closed by mistake (pieces found): back to active, the closing stays in the history."""
    if not reason.strip():
        raise LotActionError("reason_required", "a reason is required.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    if "closure" not in (lot.ai_payload or {}) or lot.status not in {LotStatus.CONSUMED, LotStatus.DISCARDED}:
        raise LotActionError("lot_not_closed", "the lot was not closed here.")
    payload = dict(lot.ai_payload)
    payload.pop("closure")
    lot.ai_payload = _append_correction(payload, "status", lot.status, LotStatus.ACTIVE, reason=reason, by=by)
    lot.status = LotStatus.ACTIVE
    lot.save(update_fields=["ai_payload", "status", "updated_at"])
    lot.schedule_expiry_alerts()
    return lot


@transaction.atomic
def correct_date(lot: Lot, *, dlc_date, date_kind: str | None, reason: str, by: str, evidence: str = "") -> Lot:
    """A date read wrong (OCR) is corrected by the person in charge, with a reason and, if any, the proof."""
    if not reason.strip():
        raise LotActionError("reason_required", "a reason is required.")
    if date_kind not in (None, "", "DLC", "DDM"):
        raise LotActionError("invalid_date_kind", "date_kind: DLC or DDM.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    payload = dict(lot.ai_payload or {})
    before = lot.dlc_date.isoformat() if lot.dlc_date else None
    after = dlc_date.isoformat() if dlc_date else None
    if before != after:
        payload = _append_correction(payload, "dlc_date", before, after, reason=reason, by=by, evidence=evidence)
        lot.dlc_date = dlc_date
        payload["dlc_date"] = after or ""
        payload["to_check"] = [item for item in payload.get("to_check") or [] if item != "dlc_date"] + ([] if dlc_date else ["dlc_date"])
    if date_kind and date_kind != (payload.get("date_kind") or "DLC"):
        payload = _append_correction(payload, "date_kind", payload.get("date_kind") or "DLC", date_kind, reason=reason, by=by, evidence=evidence)
        payload["date_kind"] = date_kind
    lot.ai_payload = payload
    lot.save(update_fields=["ai_payload", "dlc_date", "updated_at"])
    lot.schedule_expiry_alerts()
    return lot


@transaction.atomic
def set_block(lot: Lot, *, blocked: bool, reason: str, by: str) -> Lot:
    """Isolate a lot (identity or origin to check, recall, non-conformity) or release it, with a reason."""
    if not reason.strip():
        raise LotActionError("reason_required", "a reason is required.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    payload = dict(lot.ai_payload or {})
    was = bool((payload.get("block") or {}).get("active"))
    if was == blocked:
        return lot
    payload["block"] = {"active": blocked, "reason": reason[:500], "at": _now(), "by": by}
    lot.ai_payload = _append_correction(payload, "block", was, blocked, reason=reason, by=by)
    lot.save(update_fields=["ai_payload", "updated_at"])
    return lot


@transaction.atomic
def set_live_shellfish(lot: Lot, *, live: bool, by: str) -> Lot:
    """Mark a lot as live bivalve molluscs (original label kept 60 days) when its name does not say it."""
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    payload = dict(lot.ai_payload or {})
    was = bool(payload.get("live_shellfish"))
    if was == live:
        return lot
    payload["live_shellfish"] = live
    lot.ai_payload = _append_correction(payload, "live_shellfish", was, live, reason="marked in the register", by=by)
    lot.save(update_fields=["ai_payload", "updated_at"])
    return lot
