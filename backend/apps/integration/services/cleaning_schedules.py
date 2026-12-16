"""Cleaning plans → dated cleaning tasks in Traccia.

One implementation shared by the "generate" button, plan saves and the daily cron:
- due dates follow the plan's own rhythm from its start date (a Monday plan stays on Mondays),
  in the plan's time zone (Europe/Paris by default), never in UTC;
- one task per plan, sector and local day: re-running never creates duplicates;
- future planned tasks that no longer match the plan (time, cadence changed, plan disabled)
  are cancelled, so Traccia shows exactly what the plan says.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apps.integration.services.cleaning_steps import product_types_of, step_texts
from apps.integration.models import CleaningCadence, CleaningPlan, CleaningProductHabit
from apps.integration.services.traccia_client import TracciaClient, TracciaClientError

DEFAULT_TIMEZONE = "Europe/Paris"
DEFAULT_HORIZON_DAYS = 14

_FIXED_STEP_DAYS = {
    CleaningCadence.DAILY: 1,
    CleaningCadence.END_OF_SERVICE: 1,
    CleaningCadence.WEEKLY: 7,
    CleaningCadence.FORTNIGHTLY: 14,
}
_MONTH_STEPS = {
    CleaningCadence.MONTHLY: 1,
    CleaningCadence.QUARTERLY: 3,
    CleaningCadence.SEMIANNUAL: 6,
    CleaningCadence.ANNUAL: 12,
}


@dataclass
class GenerationResult:
    created: int = 0
    cancelled: int = 0
    updated: int = 0
    errors: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"created": self.created, "cancelled": self.cancelled, "updated": self.updated, "errors": self.errors}


def plan_zone(plan: CleaningPlan) -> ZoneInfo:
    try:
        return ZoneInfo(plan.timezone or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_today(plan: CleaningPlan) -> date:
    return datetime.now(plan_zone(plan)).date()


def add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def due_dates(*, cadence: str, start_date: date, first_day: date, last_day: date) -> list[date]:
    """Dates in [first_day, last_day] on the plan's rhythm, counted from start_date."""
    if cadence == CleaningCadence.AFTER_USE or last_day < first_day:
        return []
    lower = max(first_day, start_date)
    if cadence in _FIXED_STEP_DAYS:
        step = _FIXED_STEP_DAYS[cadence]
        offset = (lower - start_date).days
        current = start_date + timedelta(days=-(-offset // step) * step)
        dates = []
        while current <= last_day:
            dates.append(current)
            current += timedelta(days=step)
        return dates
    if cadence == CleaningCadence.TWICE_WEEKLY:
        # Same two weekdays every week: the start day and three days later.
        dates = []
        week_start = start_date + timedelta(days=((lower - start_date).days // 7) * 7)
        while week_start <= last_day:
            for day in (week_start, week_start + timedelta(days=3)):
                if lower <= day <= last_day:
                    dates.append(day)
            week_start += timedelta(days=7)
        return dates
    if cadence in _MONTH_STEPS:
        step = _MONTH_STEPS[cadence]
        dates = []
        n = 0
        while True:
            current = add_months(start_date, n * step)
            if current > last_day:
                return dates
            if current >= lower:
                dates.append(current)
            n += 1
    return []


def _parse_datetime(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _site_products(plan: CleaningPlan, product_types: list[str]) -> dict:
    """The site's product for each kind the task needs, so the phone can name it."""
    if not product_types:
        return {}
    rows = CleaningProductHabit.objects.filter(site_id=plan.site_id, usage__in=product_types)
    return {
        row.usage: {"product": row.product, "dilution": row.dilution, "contact_time": row.contact_time}
        for row in rows
    }


def _schedule_payload(plan: CleaningPlan, starts_at: datetime) -> dict:
    element = plan.element
    sector_name = plan.sector_name or ""
    # A plan from a category protocol says what to do; a plan made by hand uses the element's procedure.
    procedure = plan.procedure if plan.procedure_id else (element.procedure if element.procedure_id else None)
    # With several routines on one element, the title tells the tasks apart ("Hotte · Dégraissage").
    title = f"{element.name} · {procedure.name}" if plan.routine_id and procedure else element.name
    return {
        "site": str(plan.site_id),
        "task_type": "cleaning",
        "title": title,
        "area": sector_name or None,
        "sector": str(plan.sector_id) if plan.sector_id else None,
        "sector_label": sector_name,
        "sector_code": "",
        "starts_at": _iso(starts_at),
        "ends_at": _iso(starts_at + timedelta(hours=1)),
        "status": "planned",
        "recurrence_rule": {},
        "metadata": {
            "cleaning_plan_id": str(plan.id),
            "cleaning_element_id": str(element.id),
            "cleaning_element_name": element.name,
            "cleaning_category": element.category.name if element.category_id else None,
            "cleaning_procedure": procedure.name if procedure else None,
            "cleaning_steps": step_texts(procedure.steps) if procedure else [],
            "cleaning_products": product_types_of(procedure.steps) if procedure else [],
            "cleaning_site_products": _site_products(plan, product_types_of(procedure.steps) if procedure else []),
            "cleaning_routine_id": str(plan.routine_id) if plan.routine_id else None,
            "cleaning_executed_by": plan.routine.executed_by if plan.routine_id else "",
            "cleaning_checked_by": plan.routine.checked_by if plan.routine_id else "",
            "cleaning_cadence": plan.cadence,
            "cleaning_sector_id": str(plan.sector_id) if plan.sector_id else None,
            "cleaning_sector_name": sector_name or None,
        },
    }


def _existing_plan_schedules(client: TracciaClient, plan: CleaningPlan, first_day: date) -> list[dict]:
    _, payload = client.request_json(
        "GET",
        "/api/v1/haccp/schedules/",
        params={"site": str(plan.site_id), "task_type": "cleaning", "from": first_day.isoformat()},
    )
    rows = payload if isinstance(payload, list) else (payload or {}).get("results", [])
    return [
        row
        for row in rows or []
        if isinstance(row, dict) and str((row.get("metadata") or {}).get("cleaning_plan_id", "")) == str(plan.id)
    ]


def sync_plan_schedules(
    plan: CleaningPlan,
    *,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    client: TracciaClient | None = None,
    today: date | None = None,
) -> GenerationResult:
    """Make Traccia's planned tasks for `plan` match the plan from today to today + horizon."""
    result = GenerationResult()
    zone = plan_zone(plan)
    first_day = today or local_today(plan)
    last_day = first_day + timedelta(days=horizon_days)
    wanted: dict[date, datetime] = {}
    if plan.is_active:
        for day in due_dates(cadence=plan.cadence, start_date=plan.start_date, first_day=first_day, last_day=last_day):
            wanted[day] = datetime.combine(day, plan.due_time or time(9, 0), tzinfo=zone)

    client = client or TracciaClient(plan.site.organization_id)
    kept: set[date] = set()
    for row in _existing_plan_schedules(client, plan, first_day):
        starts_at = _parse_datetime(row.get("starts_at"))
        if not starts_at:
            continue
        local_day = starts_at.astimezone(zone).date()
        if local_day < first_day:
            continue  # the past is history, never rewritten
        if row.get("status") == "done":
            kept.add(local_day)  # already cleaned that day: nothing to add
            continue
        if row.get("status") != "planned":
            continue  # cancelled rows are ignored
        matches = local_day in wanted and starts_at == wanted[local_day] and local_day not in kept
        if matches:
            kept.add(local_day)
            # Same task, but the sheet or the site's products may have changed: refresh what the phone shows.
            fresh = _schedule_payload(plan, starts_at)
            current = row.get("metadata") or {}
            if row.get("title") != fresh["title"] or any(current.get(key) != value for key, value in fresh["metadata"].items()):
                try:
                    client.request_json(
                        "PATCH",
                        f"/api/v1/haccp/schedules/{row.get('id')}/",
                        data={"title": fresh["title"], "metadata": {**current, **fresh["metadata"]}},
                    )
                    result.updated += 1
                except TracciaClientError as exc:
                    result.errors.append({"schedule_id": str(row.get("id")), "detail": exc.payload})
            continue
        try:
            client.request_json("PATCH", f"/api/v1/haccp/schedules/{row.get('id')}/", data={"status": "cancelled"})
            result.cancelled += 1
        except TracciaClientError as exc:
            result.errors.append({"schedule_id": str(row.get("id")), "detail": exc.payload})

    for day, starts_at in sorted(wanted.items()):
        if day in kept:
            continue
        try:
            client.request_json("POST", "/api/v1/haccp/schedules/", data=_schedule_payload(plan, starts_at))
            result.created += 1
        except TracciaClientError as exc:
            result.errors.append({"date": day.isoformat(), "detail": exc.payload})
    return result
