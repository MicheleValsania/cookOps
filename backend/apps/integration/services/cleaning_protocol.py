"""Category protocols → cleaning plans.

A category holds its protocol: routines (procedure + frequency + time). Every active element of
the category gets one plan per active routine and per zone of the element. This module keeps those
plans in step with the protocol:

- a missing plan is created;
- an existing plan follows the routine's frequency, procedure and time (unless the element keeps
  its own time: `time_overridden`);
- a plan whose routine or zone is gone is disabled, with the reason recorded, so it can come back
  if the routine or zone returns;
- a plan the person disabled on purpose (an exception for this element) stays disabled.

Plans made by hand (no routine) are never touched. Nothing here talks to Traccia: the caller
syncs the returned plans after the database transaction, or rolls back for a preview.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from django.utils import timezone

from apps.integration.models import CleaningElement, CleaningPlan

PROTOCOL_REASON = "protocol"


@dataclass
class ProtocolChanges:
    created: int = 0
    updated: int = 0
    disabled: int = 0
    plans: list[CleaningPlan] = field(default_factory=list)
    sites: set[str] = field(default_factory=set)
    elements: set[str] = field(default_factory=set)

    def touch(self, plan: CleaningPlan) -> None:
        self.plans.append(plan)
        self.sites.add(str(plan.site_id))
        self.elements.add(str(plan.element_id))

    def as_dict(self) -> dict:
        return {
            "created": self.created,
            "updated": self.updated,
            "disabled": self.disabled,
            "plans": len(self.plans),
            "elements": len(self.elements),
            "sites": len(self.sites),
        }


def _zones(element: CleaningElement) -> list[tuple[str | None, str | None]]:
    zones = [(str(area.sector_id), area.sector_name) for area in element.areas.all() if area.is_active]
    return zones or [(None, None)]


def apply_protocol(elements, *, today: date | None = None, changes: ProtocolChanges | None = None) -> ProtocolChanges:
    changes = changes or ProtocolChanges()
    start = today or timezone.localdate()
    for element in elements:
        routines = []
        if element.is_active and element.category_id and element.category.is_active:
            routines = [routine for routine in element.category.routines.all() if routine.is_active]
        wanted = {(str(routine.id), zone_id): (routine, zone_name) for routine in routines for zone_id, zone_name in _zones(element)}
        existing = {
            (str(plan.routine_id), str(plan.sector_id) if plan.sector_id else None): plan
            for plan in element.plans.filter(routine__isnull=False)
        }

        for key, (routine, zone_name) in wanted.items():
            plan = existing.get(key)
            if plan is None:
                plan = CleaningPlan.objects.create(
                    site_id=element.site_id,
                    element=element,
                    routine=routine,
                    procedure_id=routine.procedure_id,
                    sector_id=key[1],
                    sector_name=zone_name,
                    cadence=routine.cadence,
                    due_time=routine.due_time,
                    start_date=start,
                    is_active=True,
                    metadata={"source": "category_protocol"},
                )
                changes.created += 1
                changes.touch(plan)
                continue
            dirty = False
            metadata = dict(plan.metadata or {})
            if not plan.is_active and metadata.get("inactive_reason") == PROTOCOL_REASON:
                plan.is_active = True
                metadata.pop("inactive_reason", None)
                dirty = True
            for field_name, value in (
                ("cadence", routine.cadence),
                ("procedure_id", routine.procedure_id),
                ("sector_name", zone_name),
            ):
                if getattr(plan, field_name) != value:
                    setattr(plan, field_name, value)
                    dirty = True
            if not plan.time_overridden and plan.due_time != routine.due_time:
                plan.due_time = routine.due_time
                dirty = True
            if dirty:
                plan.metadata = metadata
                plan.save()
                changes.updated += 1
                changes.touch(plan)

        for key, plan in existing.items():
            if key in wanted or not plan.is_active:
                continue
            plan.is_active = False
            plan.metadata = {**(plan.metadata or {}), "inactive_reason": PROTOCOL_REASON}
            plan.save()
            changes.disabled += 1
            changes.touch(plan)
    return changes


def elements_of_category(category) -> list[CleaningElement]:
    return list(
        CleaningElement.objects.select_related("category", "site")
        .prefetch_related("areas", "category__routines")
        .filter(category=category)
    )


def element_with_relations(element: CleaningElement) -> CleaningElement:
    return (
        CleaningElement.objects.select_related("category", "site")
        .prefetch_related("areas", "category__routines")
        .get(pk=element.pk)
    )
