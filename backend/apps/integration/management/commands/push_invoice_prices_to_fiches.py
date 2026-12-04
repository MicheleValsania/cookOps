from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.integration.services.fiches_price_sync import (
    METADATA_KEY,
    build_price_updates,
    push_invoice_prices_to_fiches,
)
from apps.purchasing.models import Invoice


class Command(BaseCommand):
    help = (
        "Invia a Fiches i prezzi delle fatture esistenti, dalla meno recente alla piu recente. "
        "Fiches ignora le righe gia inviate, quindi il comando si puo rieseguire."
    )

    def add_arguments(self, parser):
        parser.add_argument("--since", help="Data fattura minima (YYYY-MM-DD).")
        parser.add_argument("--invoice", action="append", default=[], help="ID fattura (ripetibile).")
        parser.add_argument(
            "--only-pending",
            action="store_true",
            help="Solo fatture mai sincronizzate o fallite.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Mostra cosa verrebbe inviato senza inviare.")

    def handle(self, *args, **options):
        queryset = (
            Invoice.objects.select_related("site", "supplier")
            .filter(site__organization_id=settings.DEFAULT_ORGANIZATION_ID)
            .order_by("invoice_date", "created_at")
        )
        if options["since"]:
            try:
                queryset = queryset.filter(invoice_date__gte=date.fromisoformat(options["since"]))
            except ValueError as exc:
                raise CommandError("--since deve essere nel formato YYYY-MM-DD.") from exc
        if options["invoice"]:
            queryset = queryset.filter(id__in=options["invoice"])

        totals = {"invoices": 0, "completed": 0, "failed": 0, "skipped": 0}
        for invoice in queryset.iterator():
            if options["only_pending"]:
                previous = (invoice.metadata or {}).get(METADATA_KEY) or {}
                if previous.get("status") == "completed":
                    continue
            totals["invoices"] += 1
            if options["dry_run"]:
                updates, skipped = build_price_updates(invoice)
                self.stdout.write(
                    f"{invoice.invoice_date} {invoice.supplier.name} {invoice.invoice_number}: "
                    f"{len(updates)} righe da inviare, {len(skipped)} escluse"
                )
                continue
            result = push_invoice_prices_to_fiches(invoice)
            result_status = result.get("status", "failed")
            totals[result_status] = totals.get(result_status, 0) + 1
            detail = result.get("summary") or result.get("reason") or ""
            self.stdout.write(f"{invoice.invoice_date} {invoice.supplier.name} {invoice.invoice_number}: {result_status} {detail}")

        self.stdout.write(self.style.SUCCESS(f"Totale: {totals}"))
