"""Read what is waiting to be read: reception photos from the phone and Drive imports (metadata auto_read), when
the web process restarted or the AI was down."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.integration.models import DocumentStatus, IntegrationDocument
from apps.traccia.reception import read_reception_document


class Command(BaseCommand):
    help = "Read documents left unread: reception photos, Drive imports."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--older-than-minutes", type=int, default=5, help="Leave the newest to the web process.")

    def handle(self, *args, **options):
        stale = timedelta(minutes=max(1, int(options["older_than_minutes"])))
        cutoff = timezone.now() - stale
        documents = (
            IntegrationDocument.objects.filter(Q(metadata__reception=True) | Q(metadata__auto_read=True), updated_at__lt=cutoff)
            .filter(Q(status=DocumentStatus.UPLOADED) | Q(status=DocumentStatus.PROCESSING))
            .order_by("created_at")
            .values_list("id", flat=True)[: max(1, int(options["limit"]))]
        )
        counts: dict[str, int] = {}
        for document_id in documents:
            try:
                outcome = read_reception_document(document_id, stale_after=stale)
            except Exception as exc:  # one bad document does not stop the others
                outcome = "error"
                self.stderr.write(f"{document_id}: {exc}")
            counts[outcome] = counts.get(outcome, 0) + 1
        self.stdout.write(self.style.SUCCESS(f"Reception documents: {counts or 'none'}"))
