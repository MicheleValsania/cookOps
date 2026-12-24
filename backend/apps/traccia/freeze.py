"""Freezing in the blast chiller and thawing (step 6 of docs/tracciabilita_piano.md).

A FREEZE label opens a cycle at its preparation time; the cook ends it with the core temperature read by hand.
Out of the limits of the establishment (organization setting `traceability_freeze_limits`, from its food safety
plan) a non-conformity opens. A THAW label records start, mode and the frozen lots it comes from; its use-by date
is the new limit, computed from the label model.

Data in `LabelPrintJob.payload` (`freeze`, `thaw`) until block M7 of docs/tracciabilita_migrazione.md is approved.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core import org_settings

from .models import LabelPrintJob, LabelTemplateType, NonConformity, NonConformitySource

THAW_MODES = ("fridge", "cooking", "other")


class FreezeError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def limits(organization) -> dict:
    stored = org_settings.read(organization)["traceability_freeze_limits"]
    return {
        "core_temp_max_c": stored.get("core_temp_max_c", -18),
        "max_cycle_minutes": stored.get("max_cycle_minutes"),
    }


def validate_limits(value: dict) -> dict:
    unknown = sorted(set(value) - {"core_temp_max_c", "max_cycle_minutes"})
    if unknown:
        raise ValueError(f"traceability_freeze_limits: chiavi sconosciute: {', '.join(unknown)}.")
    for key, item in value.items():
        if item is not None and (isinstance(item, bool) or not isinstance(item, (int, float))):
            raise ValueError(f"traceability_freeze_limits.{key}: numero atteso.")
    if value.get("max_cycle_minutes") is not None and (value["max_cycle_minutes"] <= 0 or value["max_cycle_minutes"] != int(value["max_cycle_minutes"])):
        raise ValueError("traceability_freeze_limits.max_cycle_minutes: minuti interi positivi attesi.")
    # A frozen core is below zero: «18» typed for «-18» would accept every cycle.
    if value.get("core_temp_max_c") is not None and not -40 <= value["core_temp_max_c"] <= 0:
        raise ValueError("traceability_freeze_limits.core_temp_max_c: tra -40 e 0 °C.")
    return value


def print_payload(template_type: str, produced_at: datetime, origins, *, thaw_mode: str = "", dlc_date=None) -> dict:
    """What a FREEZE or THAW label adds to its payload when it is really printed."""
    if template_type == LabelTemplateType.FREEZE:
        return {"freeze": {"cycle_start": produced_at.isoformat(), "status": "open"}}
    if template_type == LabelTemplateType.THAW:
        if thaw_mode and thaw_mode not in THAW_MODES:
            raise FreezeError("invalid_thaw_mode", f"thaw_mode: {', '.join(THAW_MODES)}.")
        return {"thaw": {
            "start": produced_at.isoformat(),
            "mode": thaw_mode,
            "frozen_lots": [origin.internal_lot_code for origin in origins],
            "limit_date": dlc_date.isoformat() if dlc_date else None,
        }}
    return {}


def _decimal(value) -> Decimal:
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise FreezeError("invalid_temperature", "core_temp_c: number expected.") from exc


@transaction.atomic
def complete_cycle(job: LabelPrintJob, *, cycle_end: datetime | None, core_temp_c, by: str, user=None, immediate_action: str = "") -> LabelPrintJob:
    """End of the cycle: core temperature read by hand. Out of limits → non-conformity on the lots."""
    job = LabelPrintJob.objects.select_for_update(of=("self",)).select_related("site__organization", "production_lot").get(pk=job.pk)
    freeze = dict((job.payload or {}).get("freeze") or {})
    if not freeze:
        raise FreezeError("not_a_freeze_label", "this label opened no freezing cycle.")
    if freeze.get("status") != "open":
        raise FreezeError("cycle_already_ended", "the cycle is already ended.")
    cycle_end = cycle_end or timezone.now()
    start = datetime.fromisoformat(freeze["cycle_start"])
    if cycle_end <= start:
        raise FreezeError("cycle_end_before_start", "the end is before the start of the cycle.")
    if cycle_end > timezone.now() + timedelta(minutes=5):
        raise FreezeError("cycle_end_in_future", "the end of the cycle is in the future.")
    temperature = _decimal(core_temp_c)
    minutes = int((cycle_end - start).total_seconds() // 60)
    rule = limits(job.site.organization)
    problems = []
    if rule["core_temp_max_c"] is not None and temperature > Decimal(str(rule["core_temp_max_c"])):
        problems.append("core_temperature")
    if rule["max_cycle_minutes"] is not None and minutes > rule["max_cycle_minutes"]:
        problems.append("cycle_duration")
    freeze.update({
        "cycle_end": cycle_end.isoformat(),
        "core_temp_c": str(temperature),
        "minutes": minutes,
        "limits": rule,
        "problems": problems,
        "status": "out_of_limits" if problems else "ok",
        "ended_by": by,
    })
    if problems:
        lot_ids = [str(job.production_lot_id)] if job.production_lot_id else []
        lot_ids += [str(pk) for pk in job.origin_lots.values_list("id", flat=True)]
        nc = NonConformity.objects.create(
            site=job.site,
            source=NonConformitySource.TRACEABILITY,
            severity="major",
            title=f"Congélation hors seuil — {job.label_name}"[:255],
            description=(f"Cycle de {minutes} min, température à cœur {temperature} °C "
                         f"(limites : {rule['core_temp_max_c']} °C, {rule['max_cycle_minutes'] or '—'} min)."),
            immediate_action=str(immediate_action or "").strip()[:2000],
            opened_by=user,
            metadata={
                "kind": "freeze_cycle_out_of_limits",
                "label_job_id": str(job.id),
                "lot_ids": lot_ids,
                "lot_code": job.lot_internal_code,
                "problems": problems,
                "severity": "major",
                "opened_by_name": by,
            },
        )
        nc.lots.set([pk for pk in [job.production_lot_id, *job.origin_lots.values_list("id", flat=True)] if pk])
        freeze["non_conformity_id"] = str(nc.id)
    job.payload = {**(job.payload or {}), "freeze": freeze}  # the register's details (limits, problems, who)
    job.cycle_started_at = job.cycle_started_at or start
    job.cycle_ended_at = cycle_end
    job.core_temperature_c = temperature
    job.save(update_fields=["payload", "cycle_started_at", "cycle_ended_at", "core_temperature_c"])
    return job


def register(site, date_from, date_to) -> list[dict]:
    """Freezing and thawing labels of the period, oldest first (the register of cycles)."""
    from .kitchen_time import kitchen_day_end, kitchen_day_start

    jobs = (
        LabelPrintJob.objects.filter(site=site, template_type__in=[LabelTemplateType.FREEZE, LabelTemplateType.THAW],
                                     produced_at__gte=kitchen_day_start(date_from), produced_at__lt=kitchen_day_end(date_to))
        .select_related("production_lot")
        .prefetch_related("origin_lots")
        .order_by("produced_at")
    )
    rows = []
    for job in jobs:
        payload = job.payload or {}
        rows.append({
            "id": str(job.id),
            "template_type": job.template_type,
            "label_name": job.label_name,
            "produced_at": job.produced_at.isoformat(),
            "dlc_date": job.dlc_date.isoformat() if job.dlc_date else None,
            "copies": job.copies,
            "lot_code": job.lot_internal_code,
            "origin_lot_codes": [lot.internal_lot_code for lot in job.origin_lots.all()],
            "freeze": payload.get("freeze"),
            "thaw": payload.get("thaw"),
        })
    return rows
