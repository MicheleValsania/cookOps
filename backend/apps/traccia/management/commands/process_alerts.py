from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.traccia.models import Alert, AlertStatus, LotStatus


class Command(BaseCommand):
    help = "Mark due alerts as SENT and auto-resolve alerts for closed lot statuses."

    def handle(self, *args, **options):
        now = timezone.now()
        resolved = (
            Alert.objects.filter(status__in=[AlertStatus.PENDING, AlertStatus.SENT, AlertStatus.ACKED])
            # A blocked lot is still in the cold room (isolated): its date alerts stay.
            .exclude(lot__status__in=[LotStatus.ACTIVE, LotStatus.DRAFT, LotStatus.BLOCKED])
            .update(status=AlertStatus.RESOLVED, resolved_at=now)
        )
        sent = (
            Alert.objects.filter(status=AlertStatus.PENDING, trigger_at__lte=now)
            .update(status=AlertStatus.SENT, sent_at=now)
        )
        self.stdout.write(
            self.style.SUCCESS(f"Processed alerts: sent={sent}, auto_resolved_non_active={resolved}")
        )
