"""Kitchen dates are French dates although the server runs in UTC (00:30 in France = 22:30 UTC in summer)."""

from datetime import date, datetime, timezone as dt_timezone
from unittest import mock

from django.test import TestCase

from apps.core.models import Site
from apps.traccia.kitchen_time import kitchen_day_end, kitchen_day_start, kitchen_today
from apps.traccia.models import Alert, AlertType, ColdPoint, ColdSector, Lot, LotStatus, TemperatureReading
from apps.traccia.serializers import AlertSerializer
from apps.traccia.services import next_internal_code, temperatures_register_to_csv
from apps.traccia.tests.helpers import default_organization

# 15/07/2026 00:30 in France.
AFTER_MIDNIGHT = datetime(2026, 7, 14, 22, 30, tzinfo=dt_timezone.utc)


class KitchenTimeTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(organization=default_organization(), code="JDP", name="Jardin")
        patcher = mock.patch("django.utils.timezone.now", return_value=AFTER_MIDNIGHT)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_today_is_the_french_day(self):
        self.assertEqual(kitchen_today(), date(2026, 7, 15))

    def test_days_to_expiry_counts_from_the_french_day(self):
        lot = Lot.objects.create(site=self.site, internal_lot_code="JDP-1", status=LotStatus.ACTIVE, dlc_date=date(2026, 7, 15))
        alert = Alert.objects.filter(lot=lot, alert_type=AlertType.EXPIRED).first() or Alert.objects.create(
            lot=lot, alert_type=AlertType.EXPIRED, trigger_at=AFTER_MIDNIGHT
        )
        # Expires today: 0, not 1 (the UTC day was still the 14th).
        self.assertEqual(AlertSerializer(alert).data["days_to_expiry"], 0)

    def test_lot_number_has_the_french_date(self):
        self.assertTrue(next_internal_code("JDP").startswith("JDP-20260715-"))

    def test_expiry_alerts_trigger_at_french_midnight(self):
        lot = Lot.objects.create(site=self.site, internal_lot_code="JDP-2", status=LotStatus.ACTIVE, dlc_date=date(2026, 7, 20))
        lot.schedule_expiry_alerts()
        expired = Alert.objects.get(lot=lot, alert_type=AlertType.EXPIRED)
        self.assertEqual(expired.trigger_at, datetime(2026, 7, 19, 22, 0, tzinfo=dt_timezone.utc))  # 20/07 00:00 in France

    def test_temperature_register_dates_and_filter(self):
        sector = ColdSector.objects.create(site=self.site, name="Cuisine")
        point = ColdPoint.objects.create(site=self.site, sector=sector, name="Frigo 1", device_type="FRIDGE")
        night = TemperatureReading.objects.create(
            site=self.site, cold_point=point, device_type="FRIDGE", device_label="Frigo 1", temperature_celsius="3", observed_at=AFTER_MIDNIGHT
        )
        TemperatureReading.objects.create(  # 16/07 00:30 in France: outside the day
            site=self.site, cold_point=point, device_type="FRIDGE", device_label="Frigo 1", temperature_celsius="4",
            observed_at=datetime(2026, 7, 15, 22, 30, tzinfo=dt_timezone.utc),
        )
        day = date(2026, 7, 15)
        rows = TemperatureReading.objects.filter(observed_at__gte=kitchen_day_start(day), observed_at__lt=kitchen_day_end(day))
        self.assertEqual(list(rows), [night])
        csv = temperatures_register_to_csv(rows)
        self.assertIn("2026-07-15,00:30:00", csv)
