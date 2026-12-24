"""Step 6: freezing cycle (start at the label, end with the core temperature) and thawing; limits → non-conformity."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import org_settings
from apps.core.models import Site
from apps.traccia.freeze import FreezeError, complete_cycle
from apps.traccia.labels import LabelError, print_label
from apps.traccia.models import LabelProfile, Lot, LotStatus, MembershipRole, NonConformity
from apps.traccia.tests.helpers import default_organization, grant, login


class FreezeTestCase(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="CUI", name="Cuisine")
        self.freezer = LabelProfile.objects.create(
            site=self.site, name="Congélation agneau", template_type="FREEZE", shelf_life_value=3, shelf_life_unit="months",
            creates_production_lot=True,
        )
        self.thaw = LabelProfile.objects.create(
            site=self.site, name="Décongélation", template_type="THAW", shelf_life_value=3, shelf_life_unit="days",
        )
        self.raw = Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-1", status=LotStatus.ACTIVE)
        self.started = timezone.now() - timedelta(hours=3)


class FreezeCycleTests(FreezeTestCase):
    def test_cycle_within_limits(self):
        job = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        self.assertEqual(job.payload["freeze"]["status"], "open")
        job = complete_cycle(job, cycle_end=self.started + timedelta(hours=2), core_temp_c="-19,5", by="chef")
        self.assertEqual((job.payload["freeze"]["status"], job.payload["freeze"]["minutes"]), ("ok", 120))
        self.assertFalse(NonConformity.objects.exists())
        # M7: the cycle is also in columns.
        job.refresh_from_db()
        self.assertEqual(job.cycle_started_at, self.started)
        self.assertEqual(job.cycle_ended_at, self.started + timedelta(hours=2))
        self.assertEqual(str(job.core_temperature_c), "-19.5")
        with self.assertRaises(FreezeError):
            complete_cycle(job, cycle_end=None, core_temp_c="-20", by="chef")

    def test_out_of_limits_opens_a_non_conformity_on_the_lots(self):
        org_settings.update(self.organization, {"traceability_freeze_limits": {"core_temp_max_c": -18, "max_cycle_minutes": 90}})
        job = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        job = complete_cycle(job, cycle_end=self.started + timedelta(hours=2), core_temp_c="-12", by="chef", immediate_action="recongelé")
        self.assertEqual(job.payload["freeze"]["problems"], ["core_temperature", "cycle_duration"])
        nc = NonConformity.objects.get()
        self.assertEqual(nc.metadata["kind"], "freeze_cycle_out_of_limits")
        self.assertEqual(set(nc.metadata["lot_ids"]), {str(job.production_lot_id), str(self.raw.id)})
        self.assertEqual(nc.immediate_action, "recongelé")

    def test_end_before_start_is_refused(self):
        job = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        with self.assertRaises(FreezeError):
            complete_cycle(job, cycle_end=self.started - timedelta(minutes=1), core_temp_c="-20", by="chef")

    def test_thaw_records_frozen_lot_mode_and_limit(self):
        frozen = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started).production_lot
        job = print_label(self.thaw, origin_lots=[frozen], thaw_mode="fridge")
        self.assertEqual(job.payload["thaw"]["frozen_lots"], [frozen.internal_lot_code])
        self.assertEqual((job.payload["thaw"]["mode"], job.payload["thaw"]["limit_date"]), ("fridge", job.dlc_date.isoformat()))
        with self.assertRaises(LabelError):
            print_label(self.thaw, origin_lots=[frozen], thaw_mode="sun")

    def test_limits_setting_is_checked(self):
        with self.assertRaises(ValueError):
            org_settings.update(self.organization, {"traceability_freeze_limits": {"core_temp_max_c": "cold"}})
        with self.assertRaises(ValueError):
            org_settings.update(self.organization, {"traceability_freeze_limits": {"other": 1}})
        for wrong in ({"core_temp_max_c": 18}, {"max_cycle_minutes": 90.5}, {"max_cycle_minutes": 0}):
            with self.assertRaises(ValueError):
                org_settings.update(self.organization, {"traceability_freeze_limits": wrong})
        values = org_settings.update(self.organization, {"traceability_freeze_limits": {"core_temp_max_c": -18, "max_cycle_minutes": 180}})
        self.assertEqual(values["traceability_freeze_limits"], {"core_temp_max_c": -18, "max_cycle_minutes": 180})


class FreezeApiTests(FreezeTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        user = get_user_model().objects.create_user(username="cook-freeze", password="x")
        grant(user, self.site, MembershipRole.OPERATOR)
        login(self.client, user)

    def test_phone_lists_open_cycles_and_ends_one(self):
        job = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        resp = self.client.get("/api/traccia/labels/freeze-cycles?site_code=CUI")
        self.assertEqual([row["id"] for row in resp.json()["results"]], [str(job.id)])
        resp = self.client.post(f"/api/traccia/labels/jobs/{job.id}/freeze-cycle", {"site_code": "CUI", "core_temp_c": "-21"}, format="json")
        self.assertEqual((resp.status_code, resp.json()["freeze"]["status"]), (200, "ok"), resp.content)
        self.assertEqual(self.client.get("/api/traccia/labels/freeze-cycles?site_code=CUI").json()["results"], [])

    def test_register_in_cookops(self):
        print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        resp = self.client.get(f"/api/v1/haccp/freeze-cycles/?site={self.site.id}")
        self.assertEqual(resp.status_code, 200, resp.content)
        [row] = resp.json()["results"]
        self.assertEqual((row["template_type"], row["origin_lot_codes"]), ("FREEZE", ["CUI-REC-1"]))
        resp = self.client.post(f"/api/v1/haccp/freeze-cycles/{row['id']}/", {"site": str(self.site.id), "core_temp_c": "-10"}, format="json")
        self.assertEqual(resp.json()["freeze"]["status"], "out_of_limits")

    def test_m7_copy_from_payload(self):
        import importlib

        from django.apps import apps as django_apps

        migration = importlib.import_module("apps.traccia.migrations.0007_labelprintjob_freeze_cycle")
        job = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        end = self.started + timedelta(hours=2)
        job.payload = {**job.payload, "freeze": {"cycle_start": self.started.isoformat(), "cycle_end": end.isoformat(),
                                                 "core_temp_c": "-18.0", "status": "ok"}}
        job.cycle_started_at = None
        job.save(update_fields=["payload", "cycle_started_at"])
        bad = print_label(self.freezer, origin_lots=[self.raw], produced_at=self.started)
        bad.payload = {**bad.payload, "freeze": {"cycle_start": "x", "core_temp_c": "abc"}}
        bad.cycle_started_at = None
        bad.save(update_fields=["payload", "cycle_started_at"])
        migration.copy_from_payload(django_apps, None)
        job.refresh_from_db()
        bad.refresh_from_db()
        self.assertEqual((job.cycle_started_at, job.cycle_ended_at, str(job.core_temperature_c)), (self.started, end, "-18.0"))
        self.assertEqual((bad.cycle_started_at, bad.core_temperature_c), (None, None))
