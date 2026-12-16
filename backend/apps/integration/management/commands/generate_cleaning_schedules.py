from django.core.management.base import BaseCommand

from apps.integration.models import CleaningCadence, CleaningPlan
from apps.integration.services.cleaning_schedules import DEFAULT_HORIZON_DAYS, sync_plan_schedules
from apps.integration.services.traccia_client import TracciaClientError


class Command(BaseCommand):
    help = "Keep Traccia cleaning tasks in step with every active cleaning plan (run daily)."

    def add_arguments(self, parser):
        parser.add_argument("--horizon-days", type=int, default=DEFAULT_HORIZON_DAYS)

    def handle(self, *args, **options):
        horizon = max(1, min(int(options["horizon_days"]), 365))
        plans = (
            CleaningPlan.objects.filter(is_active=True)
            .exclude(cadence=CleaningCadence.AFTER_USE)
            .select_related("site", "element", "element__category", "element__procedure")
        )
        created = cancelled = updated = failed = 0
        for plan in plans:
            try:
                result = sync_plan_schedules(plan, horizon_days=horizon)
            except TracciaClientError as exc:
                failed += 1
                self.stderr.write(f"plan {plan.id}: {exc.payload}")
                continue
            created += result.created
            cancelled += result.cancelled
            updated += result.updated
            if result.errors:
                failed += 1
                self.stderr.write(f"plan {plan.id}: {result.errors}")
        self.stdout.write(f"cleaning schedules: created={created} cancelled={cancelled} updated={updated} plans_with_errors={failed}")
