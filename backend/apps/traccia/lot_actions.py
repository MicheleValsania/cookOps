"""What the person in charge (or the cook, for «finished») records on a kitchen lot, with history.

- finished for every point: status CONSUMED, DISCARDED or RETURNED, with `closed_at`, `closed_by`, `closure_note`;
- isolated: status BLOCKED (not offered, refused at print); the reason is in `ai_payload.block`;
- `date_kind`: DLC or DDM;
- `ai_payload.corrections`: list of {field, before, after, reason, evidence, at, by} (never edited, only appended).

`ai_payload.closure` and `ai_payload.date_kind` are still written, as they were before the migration
(docs/tracciabilita_migrazione.md, M2/M3/M6), until the columns have been checked in production.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import Lot, LotStatus

CLOSE_OUTCOMES = {"consumed": LotStatus.CONSUMED, "discarded": LotStatus.DISCARDED, "returned": LotStatus.RETURNED}
CLOSED = set(CLOSE_OUTCOMES.values())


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
    now = timezone.now()
    payload = dict(lot.ai_payload or {})
    payload["closure"] = {"outcome": outcome, "at": now.isoformat(), "by": by, "note": note[:500]}
    lot.ai_payload = _append_correction(payload, "status", lot.status, CLOSE_OUTCOMES[outcome], reason=f"closed: {outcome}", by=by)
    lot.status = CLOSE_OUTCOMES[outcome]
    lot.closed_at, lot.closed_by, lot.closure_note = now, by[:160], note[:500]
    lot.save(update_fields=["ai_payload", "status", "closed_at", "closed_by", "closure_note", "updated_at"])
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
    if lot.closed_at is None or lot.status not in CLOSED:
        raise LotActionError("lot_not_closed", "the lot was not closed here.")
    payload = dict(lot.ai_payload or {})
    payload.pop("closure", None)
    lot.ai_payload = _append_correction(payload, "status", lot.status, LotStatus.ACTIVE, reason=reason, by=by)
    lot.status = LotStatus.ACTIVE
    lot.closed_at, lot.closed_by, lot.closure_note = None, "", ""
    lot.save(update_fields=["ai_payload", "status", "closed_at", "closed_by", "closure_note", "updated_at"])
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
    if date_kind and date_kind != lot.date_kind:
        payload = _append_correction(payload, "date_kind", lot.date_kind, date_kind, reason=reason, by=by, evidence=evidence)
        payload["date_kind"] = date_kind
        lot.date_kind = date_kind
    lot.ai_payload = payload
    lot.save(update_fields=["ai_payload", "dlc_date", "date_kind", "updated_at"])
    lot.schedule_expiry_alerts()
    return lot


@transaction.atomic
def set_block(lot: Lot, *, blocked: bool, reason: str, by: str) -> Lot:
    """Isolate an active lot (identity or origin to check, recall, non-conformity) or release it, with a reason."""
    if not reason.strip():
        raise LotActionError("reason_required", "a reason is required.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    was = lot.status == LotStatus.BLOCKED
    if was == blocked:
        return lot
    if blocked and lot.status != LotStatus.ACTIVE:
        raise LotActionError("lot_not_active", "only an active lot can be blocked.")
    payload = dict(lot.ai_payload or {})
    payload["block"] = {"active": blocked, "reason": reason[:500], "at": _now(), "by": by}
    lot.ai_payload = _append_correction(payload, "block", was, blocked, reason=reason, by=by)
    lot.status = LotStatus.BLOCKED if blocked else LotStatus.ACTIVE
    lot.save(update_fields=["ai_payload", "status", "updated_at"])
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
