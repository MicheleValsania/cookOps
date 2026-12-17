"""Copy the kitchen configuration from the separate Traccia service into apps.traccia (switch, step 5).

Copied for every active CookOps site, ids kept: cold sectors, cold points (limits included), fryers
(control points) and label profiles. Nothing else: lots, readings, tasks are test data and stay behind.
Read-only on Traccia. Dry run by default: add --execute to write.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import Site
from apps.integration.services.traccia_client import TracciaClient, TracciaClientError
from apps.traccia.models import ColdPoint, ColdSector, ControlPoint, LabelProfile, LabelTemplateType


def _rows(payload):
    if isinstance(payload, dict):
        return payload.get("results") or []
    return payload or []


def _decimal(value):
    try:
        return None if value in (None, "") else Decimal(str(value))
    except InvalidOperation:
        return None


class Command(BaseCommand):
    help = "Copy cold sectors, cold points, fryers and label profiles from the Traccia service (dry run unless --execute)."

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true", help="Write into apps.traccia (default: only show).")

    def _get(self, client, path, site):
        try:
            _code, payload = client.request_json("GET", path, params={"site": str(site.id), "active": "all"}, headers={"X-Organization-ID": str(site.organization_id)})
        except TracciaClientError as exc:
            raise SystemExit(f"Traccia refused {path} for {site.code}: {exc.status_code} {exc.payload}") from exc
        return _rows(payload)

    def handle(self, *args, **options):
        execute = options["execute"]
        totals = {"sectors": 0, "points": 0, "fryers": 0, "labels": 0}
        with transaction.atomic():
            for site in Site.objects.filter(is_active=True).order_by("code"):
                client = TracciaClient(site.organization_id)
                client.in_process = False  # read the separate service, whatever TRACCIA_IN_PROCESS says
                sectors = self._get(client, "/api/v1/haccp/sectors/", site)
                points = self._get(client, "/api/v1/haccp/cold-points/", site)
                fryers = self._get(client, "/api/v1/haccp/control-points/", site)
                labels = self._get(client, "/api/v1/haccp/label-profiles/", site)
                self.stdout.write(f"{site.code}: {len(sectors)} sectors, {len(points)} cold points, {len(fryers)} fryers, {len(labels)} label profiles")
                totals["sectors"] += len(sectors)
                totals["points"] += len(points)
                totals["fryers"] += len(fryers)
                totals["labels"] += len(labels)
                if not execute:
                    continue
                for row in sectors:
                    ColdSector.objects.update_or_create(
                        id=row["id"],
                        defaults={
                            "site": site, "name": row.get("name") or "", "external_id": row.get("external_id") or None,
                            "external_code": row.get("external_code") or "", "sort_order": row.get("sort_order") or 0,
                            "is_active": row.get("is_active", True),
                        },
                    )
                for row in points:
                    ColdPoint.objects.update_or_create(
                        id=row["id"],
                        defaults={
                            "site": site, "sector_id": row.get("sector") or None, "name": row.get("name") or "",
                            "external_id": row.get("external_id") or None, "external_code": row.get("external_code") or "",
                            "device_type": row.get("equipment_type") or "OTHER", "sort_order": row.get("sort_order") or 0,
                            "min_temp_celsius": _decimal(row.get("min_temp_celsius")),
                            "max_temp_celsius": _decimal(row.get("max_temp_celsius")),
                            "is_active": row.get("is_active", True),
                        },
                    )
                for row in fryers:
                    ControlPoint.objects.update_or_create(
                        id=row["id"],
                        defaults={"site": site, "kind": row.get("kind") or "oil", "name": row.get("name") or "", "sort_order": row.get("sort_order") or 0, "is_active": row.get("is_active", True)},
                    )
                for row in labels:
                    LabelProfile.objects.update_or_create(
                        id=row["id"],
                        defaults={
                            "site": site, "name": row.get("name") or "", "category": row.get("category") or "",
                            "template_type": row.get("template_type") or LabelTemplateType.PREPARATION, "shelf_life_value": row.get("shelf_life_value") or 1,
                            "shelf_life_unit": row.get("shelf_life_unit") or "", "packaging": row.get("packaging") or "",
                            "storage_instructions": row.get("storage_hint") or "", "allergen_text": row.get("allergens_text") or "",
                            "is_active": row.get("is_active", True),
                        },
                    )
        verb = "Copied" if execute else "Would copy (dry run, add --execute)"
        self.stdout.write(self.style.SUCCESS(f"{verb}: {totals}"))
