"""Where and when a lot was used, read from the internal labels (no transfer is recorded).

Observed: the labels printed at a point naming the lot (as origin, or as the labelled lot), first and last
print, «last pieces». Deduced: the period that may continue after the last label (until the lot is finished
or its date), and the points it reaches without a label (all points supplied by the site holding it), which
a recall includes when in doubt.
"""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.core.models import Site

from .kitchen_time import KITCHEN_TZ
from .models import LabelPrintJob, Lot, LotStatus
from .supply import supplied_site_ids

CLOSED_STATUSES = {LotStatus.CONSUMED, LotStatus.DISCARDED, LotStatus.RETURNED, LotStatus.TRANSFORMED}


def label_jobs(lot: Lot):
    return (
        LabelPrintJob.objects.filter(Q(origin_lots=lot) | Q(lot=lot))
        .select_related("site", "production_lot")
        .distinct()
        .order_by("produced_at", "created_at")
    )


def _site_row(site: Site) -> dict:
    return {"id": str(site.id), "code": site.code, "name": site.name}


def lot_usage(lot: Lot) -> dict:
    lot_key = str(lot.id)
    points: dict[str, dict] = {}
    for job in label_jobs(lot):
        row = points.setdefault(
            str(job.site_id),
            {
                "site": _site_row(job.site),
                "first_label_at": job.produced_at.isoformat(),
                "last_label_at": None,
                "labels": 0,
                "copies": 0,
                "last_pieces_at": None,
                "production_lots": [],
                "destinations": [],
            },
        )
        row["last_label_at"] = job.produced_at.isoformat()
        row["labels"] += 1
        row["copies"] += job.copies
        payload = job.payload or {}
        if lot_key in (payload.get("last_pieces_lot_ids") or []):
            row["last_pieces_at"] = job.produced_at.isoformat()
        if job.production_lot_id and job.production_lot.internal_lot_code not in row["production_lots"]:
            row["production_lots"].append(job.production_lot.internal_lot_code)
        destination = payload.get("destination_site")
        if destination and destination not in row["destinations"]:
            row["destinations"].append(destination)

    finished_on = timezone.localtime(lot.closed_at, KITCHEN_TZ).date().isoformat() if lot.closed_at else None
    # Deduced end of use: finished («terminated») or, failing that, the date on the lot; none if neither.
    deduced_until = finished_on or (lot.dlc_date.isoformat() if lot.dlc_date else None)
    for row in points.values():
        row["deduced_until"] = (row["last_pieces_at"] or "")[:10] or deduced_until

    reached = set(points)
    # A reception site serves the points it supplies; a single restaurant serves itself.
    candidates = Site.objects.filter(id__in=supplied_site_ids(lot.site) or [lot.site_id]).order_by("name")
    unlabelled = [_site_row(site) for site in candidates if str(site.id) not in reached]
    return {
        "lot_id": lot_key,
        "internal_lot_code": lot.internal_lot_code,
        "site": _site_row(lot.site),
        "status": lot.status,
        "finished": lot.status in CLOSED_STATUSES,
        "points": sorted(points.values(), key=lambda row: row["first_label_at"]),
        # Points that may have used it without printing a label: included in a recall when in doubt.
        "possible_points": unlabelled,
    }
