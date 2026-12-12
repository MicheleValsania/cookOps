from django.core.management.base import BaseCommand

from apps.integration.models import InvoiceConnector
from apps.integration.services.invoice_connectors import ConnectorBusy, run_connector


class Command(BaseCommand):
    help = (
        "Invoice connectors, for a Railway cron: fetch new documents from mailboxes, and read with the AI the "
        "plain PDFs that arrived at dedicated addresses."
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50, help="Messages per connector and run.")
        parser.add_argument("--no-ai", action="store_true", help="Do not read plain PDFs with the AI.")
        parser.add_argument("--connector", default="", help="Only this connector id.")

    def handle(self, *args, **options):
        connectors = InvoiceConnector.objects.select_related("site").filter(enabled=True)
        if options["connector"]:
            connectors = connectors.filter(id=options["connector"])
        for connector in connectors:
            try:
                result = run_connector(connector, limit=max(1, options["limit"]), allow_ai=not options["no_ai"])
            except ConnectorBusy:
                self.stdout.write(f"{connector.name}: già in esecuzione, saltato.")
                continue
            connector.refresh_from_db()
            line = (
                f"{connector.name}: {connector.last_status} · nuovi {result['created']}, doppioni {result['duplicates']}, "
                f"letti {result['read_structured']} XML + {result['read_ai']} IA, non letti {result['read_failed']}"
            )
            if connector.last_error:
                line += f" · {connector.last_error}"
            self.stdout.write(line)
