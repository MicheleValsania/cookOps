"""Step 7: register (observed / deduced), recall over points and transformations, lots in use on day D, shellfish."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import org_settings
from apps.core.models import Site
from apps.traccia import lot_register
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.labels import print_label
from apps.traccia.lot_actions import close_lot
from apps.traccia.models import LabelProfile, Lot, LotStatus, MembershipRole, NonConformity
from apps.traccia.tests.helpers import default_organization, grant, login


class RegisterTestCase(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.central = Site.objects.create(organization=self.organization, code="COMPTA", name="Compta")
        self.jardin = Site.objects.create(organization=self.organization, code="JDP", name="Jardin")
        self.snack = Site.objects.create(organization=self.organization, code="SNACK", name="Snack")
        org_settings.update(self.organization, {"traceability_supply": {
            str(self.jardin.id): [str(self.central.id)], str(self.snack.id): [str(self.central.id), str(self.jardin.id)],
        }})
        self.organization.refresh_from_db()
        self.today = kitchen_today()
        self.bream = Lot.objects.create(
            site=self.central, internal_lot_code="COMPTA-1", status=LotStatus.ACTIVE, supplier_name="Marée", supplier_lot_code="L77",
            received_date=self.today - timedelta(days=2), dlc_date=self.today + timedelta(days=3),
            ai_payload={"reading": "done", "product_guess": "Dorade royale", "read_payload": {"health_mark": "FR 83.118.001 CE"}},
        )
        self.vacuum = LabelProfile.objects.create(site=self.jardin, name="Dorade sous vide", template_type="VACUUM",
                                                  shelf_life_value=6, shelf_life_unit="days", creates_production_lot=True)
        self.opening = LabelProfile.objects.create(site=self.snack, name="Dorade ouverte", template_type="OPENING",
                                                   shelf_life_value=2, shelf_life_unit="days")


class RegisterTests(RegisterTestCase):
    def test_observed_and_deduced_are_apart_and_search_by_health_mark(self):
        [row] = lot_register.register(self.central, q="83.118")
        self.assertEqual(row["observed"]["health_mark"], "FR 83.118.001 CE")
        self.assertEqual(row["observed"]["product_on_label"], "Dorade royale")
        self.assertEqual(row["deduced"]["points"], 0)

    def test_register_by_point_and_csv(self):
        print_label(self.opening, origin_lots=[self.bream])
        rows = lot_register.register(self.central, point_id=self.snack.id)
        self.assertEqual([row["internal_lot_code"] for row in rows], ["COMPTA-1"])
        self.assertEqual(rows[0]["deduced"]["points"], 1)
        self.assertEqual(lot_register.register(self.central, point_id=self.jardin.id), [])
        text = lot_register.register_csv(rows)
        self.assertIn("Estampille", text.splitlines()[0])
        self.assertIn("FR 83.118.001 CE", text)


class RecallTests(RegisterTestCase):
    def test_recall_covers_points_and_transformed_lots(self):
        now = timezone.now()
        vacuum_job = print_label(self.vacuum, origin_lots=[self.bream], produced_at=now - timedelta(hours=4))
        print_label(self.opening, origin_lots=[vacuum_job.production_lot], produced_at=now - timedelta(hours=1))
        result = lot_register.recall(self.bream)
        self.assertEqual([row["internal_lot_code"] for row in result["derived"]], [vacuum_job.production_lot.internal_lot_code])
        points = {row["site"]["code"]: row for row in result["points"]}
        self.assertTrue(points["JDP"]["observed"])
        self.assertTrue(points["SNACK"]["observed"])  # reached through the vacuum-packed lot
        self.assertEqual(len(result["preparations"]), 2)

    def test_start_recall_blocks_everything_and_opens_a_non_conformity(self):
        vacuum_job = print_label(self.vacuum, origin_lots=[self.bream])
        nc = lot_register.start_recall(self.bream, reason="alerte fournisseur", severity="critical", by="chef")
        self.assertEqual(set(nc.metadata["lot_ids"]), {str(self.bream.id), str(vacuum_job.production_lot_id)})
        self.bream.refresh_from_db()
        self.assertEqual(self.bream.status, LotStatus.BLOCKED)
        self.assertEqual(lot_register.recall(self.bream)["non_conformities"][0]["severity"], "critical")
        with self.assertRaises(ValueError):
            lot_register.start_recall(self.bream, reason="x", severity="huge", by="chef")

    def test_recall_non_conformity_has_lots_severity_and_source(self):
        # M4: lots and severity are columns, not only metadata.
        vacuum_job = print_label(self.vacuum, origin_lots=[self.bream])
        nc = lot_register.start_recall(self.bream, reason="alerte", severity="major", by="chef")
        self.assertEqual(nc.source, "traceability")
        self.assertEqual(nc.severity, "major")
        self.assertEqual(set(nc.lots.values_list("id", flat=True)), {self.bream.id, vacuum_job.production_lot_id})
        # Found from the derived lot too, through the relation.
        self.assertEqual(len(lot_register.recall(vacuum_job.production_lot)["non_conformities"]), 1)

    def test_m4_copy_from_metadata(self):
        import importlib

        from django.apps import apps as django_apps

        from apps.traccia.models import NonConformity

        migration = importlib.import_module("apps.traccia.migrations.0005_nonconformity_lots_severity")
        old = NonConformity.objects.create(site=self.central, source="control", title="ancien rappel",
                                           metadata={"kind": "recall", "lot_ids": [str(self.bream.id), "x"], "severity": "critical",
                                                     "responsible": "Chef"})
        migration.copy_from_metadata(django_apps, None)
        old.refresh_from_db()
        self.assertEqual((old.source, old.severity, old.responsible), ("traceability", "critical", "Chef"))
        self.assertEqual(list(old.lots.all()), [self.bream])


class AuditR5R14Tests(RegisterTestCase):
    """Audit 02/01/2027: recall descent beyond 200 lots (R5) and lot numbers beyond 99 in a day (R14)."""

    def test_recall_follows_a_chain_longer_than_200_lots(self):
        parent = self.bream
        chain = []
        for n in range(205):
            child = Lot.objects.create(site=self.jardin, internal_lot_code=f"CHAIN-{n:03d}", status=LotStatus.ACTIVE,
                                       received_date=self.today)
            child.origin_lots.set([parent])
            chain.append(child)
            parent = child
        result = lot_register.recall(self.bream)
        self.assertEqual(len(result["derived"]), 205)
        self.assertTrue(result["derived_complete"])
        nc = lot_register.start_recall(self.bream, reason="Test", severity="major", by="Chef")
        self.assertEqual(nc.lots.count(), 206)
        self.assertEqual(Lot.objects.filter(internal_lot_code__startswith="CHAIN-", status=LotStatus.BLOCKED).count(), 205)

    def test_recall_says_which_lots_were_not_blocked(self):
        now = timezone.now()
        job = print_label(self.vacuum, origin_lots=[self.bream], produced_at=now - timedelta(hours=1))
        Lot.objects.filter(pk=job.production_lot.pk).update(status=LotStatus.CONSUMED)
        nc = lot_register.start_recall(self.bream, reason="Test", severity="major", by="Chef")
        self.assertIn("Lots bloqués : COMPTA-1", nc.immediate_action)
        self.assertIn("non bloqués", nc.immediate_action)
        self.assertIn(job.production_lot.internal_lot_code, nc.immediate_action.split("non bloqués")[1])

    def test_more_than_99_production_lots_in_a_day(self):
        from apps.traccia.labels import _new_production_lot

        prefix = f"{self.jardin.code[:4]}-{self.today.strftime('%y%m%d')}-"
        sample = _new_production_lot(self.vacuum, "Dorade", self.today, self.today, [])
        prefix = sample.internal_lot_code.rsplit("-", 1)[0] + "-"
        for n in range(2, 101):
            Lot.objects.create(site=self.jardin, internal_lot_code=f"{prefix}{n:02d}", status=LotStatus.ACTIVE, received_date=self.today)
        lot = _new_production_lot(self.vacuum, "Dorade", self.today, self.today, [])
        self.assertEqual(lot.internal_lot_code, f"{prefix}101")


class LotsInUseTests(RegisterTestCase):
    def test_open_closed_and_labelled(self):
        closed = Lot.objects.create(site=self.central, internal_lot_code="COMPTA-2", status=LotStatus.ACTIVE,
                                    received_date=self.today - timedelta(days=5))
        close_lot(closed, outcome="consumed", by="chef")
        print_label(self.opening, origin_lots=[self.bream])
        rows = {row["internal_lot_code"]: row["evidence"] for row in lot_register.lots_in_use(self.central, self.today)}
        self.assertEqual(rows["COMPTA-1"], "label")
        self.assertIn("COMPTA-2", rows)  # finished today: may have been used today
        rows = {row["internal_lot_code"] for row in lot_register.lots_in_use(self.central, self.today + timedelta(days=1))}
        self.assertNotIn("COMPTA-2", rows)
        rows = {row["internal_lot_code"] for row in lot_register.lots_in_use(self.central, self.today - timedelta(days=3))}
        self.assertNotIn("COMPTA-1", rows)  # not received yet


class ShellfishTests(RegisterTestCase):
    def test_keywords_setting_is_checked_and_normalised(self):
        from apps.core import org_settings

        values = org_settings.update(self.central.organization, {"traceability_live_shellfish_keywords": [" Huître ", "moule"]})
        self.assertEqual(values["traceability_live_shellfish_keywords"], ["huître", "moule"])
        for wrong in (["ok", 3], [""], ["x" * 61]):
            with self.assertRaises(ValueError):
                org_settings.update(self.central.organization, {"traceability_live_shellfish_keywords": wrong})

    def test_live_shellfish_label_kept_sixty_days_after_the_end(self):
        oysters = Lot.objects.create(site=self.central, internal_lot_code="COMPTA-3", status=LotStatus.ACTIVE,
                                     ai_payload={"product_guess": "Huîtres creuses n°3"})
        close_lot(oysters, outcome="consumed", by="chef")
        oysters.refresh_from_db()
        [row] = [row for row in lot_register.register(self.central, state="keep_label")]
        self.assertEqual(row["keep_label_until"], (self.today + timedelta(days=60)).isoformat())


class RegisterApiTests(RegisterTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        chef = get_user_model().objects.create_user(username="chef-register", password="x")
        grant(chef, self.central, MembershipRole.MANAGER)
        login(self.client, chef)

    def test_register_recall_and_in_use(self):
        resp = self.client.get(f"/api/v1/haccp/lot-register/?site={self.central.id}&q=L77")
        self.assertEqual([row["internal_lot_code"] for row in resp.json()["results"]], ["COMPTA-1"])
        resp = self.client.get(f"/api/v1/haccp/lot-register/?site={self.central.id}&export=csv")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        resp = self.client.get(f"/api/v1/haccp/lots/{self.bream.id}/recall/?site={self.central.id}")
        self.assertEqual(resp.status_code, 200, resp.content)
        resp = self.client.post(f"/api/v1/haccp/lots/{self.bream.id}/recall/", {"site": str(self.central.id), "reason": "RappelConso", "severity": "major"}, format="json")
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(NonConformity.objects.get().metadata["kind"], "recall")
        resp = self.client.get(f"/api/v1/haccp/lots-in-use/?site={self.central.id}&day={self.today.isoformat()}")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(f"/api/v1/haccp/lots/{self.bream.id}/shellfish/", {"site": str(self.central.id), "live": True}, format="json")
        self.assertIsNotNone(self.client.get(f"/api/v1/haccp/lot-register/?site={self.central.id}&state=keep_label").json()["results"][0]["keep_label_until"])
