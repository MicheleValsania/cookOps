"""Empty the test data before loading the real data (decided with the chef on 17/12/2026).

KEPT (configuration and work already done): organizations, sites, team, invitations, kitchen phones and PINs;
suppliers and their products (with the links to Fiches); recipe snapshots and ingredient links; menu entries
for orders; invoice connectors; cleaning set-up (categories, procedures, routines, equipment, areas, plans,
site products); inventory places (sectors, stock points); POS sources; kitchen configuration (cold sectors,
cold points with limits, temperature registers and rounds, fryers, label profiles, product names).

EMPTIED (test data): documents and extractions, import batches, traceability decisions; invoices, delivery
notes and their matches, purchase orders; stock lots, movements, inventory sessions and counts; daily sales;
in the kitchen app: lots, label photos, OCR jobs, alerts, label sessions, temperature readings, HACCP tasks
(cleaning, controls), non-conformities, audit log.

Dry run by default (counts only). To delete: --execute --confirm SVUOTA. Back up the database first.
"""

from __future__ import annotations

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# Children before parents. (app_label, model) pairs.
TO_EMPTY = [
    ("purchasing", "InvoiceGoodsReceiptMatch"),
    ("purchasing", "InvoiceLine"),
    ("purchasing", "Invoice"),
    ("purchasing", "GoodsReceiptLine"),
    ("purchasing", "GoodsReceipt"),
    ("purchasing", "PurchaseOrderLine"),
    ("purchasing", "PurchaseOrder"),
    ("inventory", "InventoryCountLine"),
    ("inventory", "InventorySession"),
    ("inventory", "InventoryMovement"),
    ("inventory", "Lot"),
    ("integration", "TraceabilityReconciliationDecision"),
    ("integration", "DocumentExtraction"),
    ("integration", "IntegrationDocument"),
    ("integration", "IntegrationImportBatch"),
    ("pos", "SalesEventDaily"),
]
KITCHEN_KEEP = {
    "ColdSector", "ColdPoint", "ControlPoint", "LabelProfile", "FicheProduct", "ProductAlias",
    "TemperatureRegister", "TemperatureRoute", "TemperatureRouteStep",
}


def _kitchen_models():
    """Kitchen-app models holding records rather than configuration, most dependent first."""
    try:
        config = apps.get_app_config("traccia")
    except LookupError:
        return []
    models = [model for model in config.get_models() if model.__name__ not in KITCHEN_KEEP]

    def depth(model, seen=()):
        parents = [f.related_model for f in model._meta.get_fields() if f.many_to_one and f.related_model in models and f.related_model not in seen]
        return 1 + max((depth(parent, (*seen, model)) for parent in parents), default=0)

    return sorted(models, key=depth, reverse=True)


class Command(BaseCommand):
    help = "Empty test data (dry run unless --execute --confirm SVUOTA)."

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--confirm", default="")

    def handle(self, *args, **options):
        targets = [apps.get_model(app, name) for app, name in TO_EMPTY] + _kitchen_models()
        for model in targets:
            self.stdout.write(f"{model._meta.label:45} {model.objects.count():>7}")
        if not options["execute"]:
            self.stdout.write(self.style.WARNING("Dry run: nothing deleted. Add --execute --confirm SVUOTA after a backup."))
            return
        if options["confirm"] != "SVUOTA":
            raise CommandError("Type --confirm SVUOTA to delete.")
        with transaction.atomic():
            for model in targets:
                deleted, _ = model.objects.all().delete()
                self.stdout.write(f"deleted {model._meta.label}: {deleted}")
        self.stdout.write(self.style.SUCCESS("Test data emptied. Configuration kept."))
