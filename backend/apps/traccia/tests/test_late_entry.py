"""Step 8: entries made later keep their original time; retention of the lot records."""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.core import org_settings
from apps.core.models import Site
from apps.integration.models import IntegrationDocument
from apps.traccia import lot_register
from apps.traccia.kitchen_time import KITCHEN_TZ, kitchen_today
from apps.traccia.labels import add_months, print_label
from apps.traccia.models import LabelProfile, Lot, LotStatus
from apps.traccia.reception import capture_time
from apps.traccia.tests.helpers import default_organization
from apps.traccia.tests.test_reception import READER, ReceptionTestCase, photo, read_as


class CaptureTimeTests(TestCase):
    def test_photo_sent_late_keeps_its_time(self):
        taken = timezone.now() - timedelta(hours=20)
        when, extra = capture_time(taken)
        self.assertEqual(when, taken)
        self.assertTrue(extra["late_entry"])

    def test_untrusted_times_are_kept_aside(self):
        for claimed in (timezone.now() + timedelta(hours=2), timezone.now() - timedelta(days=40)):
            when, extra = capture_time(claimed)
            self.assertLess(abs((when - timezone.now()).total_seconds()), 5)
            self.assertEqual(extra["captured_at_claimed"], claimed.isoformat())


class LateReceptionApiTests(ReceptionTestCase):
    def test_label_photo_from_the_queue_is_received_on_the_day_it_was_taken(self):
        taken = timezone.now() - timedelta(days=2)
        with patch(READER, side_effect=read_as({"supplier_lot_code": "L1"})), self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                "/api/traccia/reception/labels",
                {"site_code": "REC", "delivery_id": self.delivery_id, "photo": photo(), "captured_at": taken.isoformat()},
                format="multipart",
            )
        self.assertEqual(resp.status_code, 201, resp.content)
        lot = Lot.objects.get(id=resp.json()["lot_id"])
        self.assertEqual(lot.received_date, timezone.localtime(taken, KITCHEN_TZ).date())
        document = IntegrationDocument.objects.get(id=resp.json()["document_id"])
        self.assertEqual(document.metadata["captured_at"], taken.isoformat())
        self.assertTrue(document.metadata["late_entry"])


class LateLabelTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(organization=default_organization(), code="CUI", name="Cuisine")
        self.profile = LabelProfile.objects.create(site=self.site, name="Sauce", template_type="PREPARATION", shelf_life_value=3, shelf_life_unit="days")

    def test_label_written_later_keeps_its_preparation_time(self):
        made = timezone.now() - timedelta(days=1)
        job = print_label(self.profile, produced_at=made, late_reason="étiquette manuscrite, téléphone en panne")
        self.assertEqual(job.produced_at, made)
        self.assertEqual(job.payload["late_entry"]["reason"], "étiquette manuscrite, téléphone en panne")
        self.assertNotIn("late_entry", print_label(self.profile).payload)


class RetentionTests(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="REC", name="Réception")

    def test_record_kept_months_after_the_date_and_configurable(self):
        dated = Lot.objects.create(site=self.site, internal_lot_code="R-1", status=LotStatus.ACTIVE, dlc_date=kitchen_today())
        undated = Lot.objects.create(site=self.site, internal_lot_code="R-2", status=LotStatus.ACTIVE)
        rows = {row["internal_lot_code"]: row for row in lot_register.register(self.site)}
        self.assertEqual(rows["R-1"]["keep_record_until"], add_months(dated.dlc_date, 6).isoformat())
        self.assertEqual(rows["R-2"]["keep_record_until"], add_months(undated.received_date, 60).isoformat())
        org_settings.update(self.organization, {"traceability_retention": {"months_after_date": 12, "months_without_date": 24}})
        self.organization.refresh_from_db()
        self.site.refresh_from_db()
        rows = {row["internal_lot_code"]: row for row in lot_register.register(self.site)}
        self.assertEqual(rows["R-1"]["keep_record_until"], add_months(dated.dlc_date, 12).isoformat())
        with self.assertRaises(ValueError):
            org_settings.update(self.organization, {"traceability_retention": {"months_after_date": 0}})
