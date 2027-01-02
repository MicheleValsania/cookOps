"""Multisite: points of sale use the lots of the reception site; where and when, from the labels."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import org_settings
from apps.core.models import Organization, Site
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.labels import LabelError, print_label
from apps.traccia.lot_usage import lot_usage
from apps.traccia.models import LabelProfile, Lot, LotStatus, MembershipRole
from apps.traccia.tests.helpers import default_organization, grant, login


class SupplyTestCase(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.central = Site.objects.create(organization=self.organization, code="COMPTA", name="Compta centrale")
        self.jardin = Site.objects.create(organization=self.organization, code="JDP", name="Jardin des Pins")
        self.snack = Site.objects.create(organization=self.organization, code="SNACK", name="Snack")
        self.alone = Site.objects.create(organization=self.organization, code="ALONE", name="Not supplied")
        org_settings.update(
            self.organization,
            {"traceability_supply": {
                str(self.jardin.id): [str(self.central.id)],
                str(self.snack.id): [str(self.central.id), str(self.jardin.id)],
            }},
        )
        self.organization.refresh_from_db()
        today = kitchen_today()
        self.sea_bream = Lot.objects.create(
            site=self.central, internal_lot_code="COMPTA-REC-1", status=LotStatus.ACTIVE, dlc_date=today + timedelta(days=4)
        )
        self.jardin_profile = LabelProfile.objects.create(
            site=self.jardin, name="Dorade sous vide", template_type="VACUUM", shelf_life_value=6, shelf_life_unit="days",
            creates_production_lot=True,
        )
        self.snack_profile = LabelProfile.objects.create(
            site=self.snack, name="Dorade ouverte", template_type="OPENING", shelf_life_value=2, shelf_life_unit="days",
        )


class SupplySettingTests(SupplyTestCase):
    def test_unknown_or_foreign_site_is_refused(self):
        other_org = Organization.objects.create(name="Other", slug="other-supply")
        foreign = Site.objects.create(organization=other_org, code="FOREIGN", name="Foreign")
        with self.assertRaisesMessage(ValueError, "siti sconosciuti"):
            org_settings.update(self.organization, {"traceability_supply": {str(self.snack.id): [str(foreign.id)]}})
        with self.assertRaisesMessage(ValueError, "sé stesso"):
            org_settings.update(self.organization, {"traceability_supply": {str(self.snack.id): [str(self.snack.id)]}})

    def test_empty_lists_are_dropped(self):
        saved = org_settings.update(self.organization, {"traceability_supply": {str(self.snack.id): [], str(self.jardin.id): [str(self.central.id)]}})
        self.assertEqual(saved["traceability_supply"], {str(self.jardin.id): [str(self.central.id)]})


class SupplyPrintTests(SupplyTestCase):
    def test_point_prints_with_a_lot_of_the_reception_site(self):
        job = print_label(self.jardin_profile, origin_lots=[self.sea_bream])
        self.assertEqual(list(job.origin_lots.all()), [self.sea_bream])
        self.assertEqual(job.production_lot.site, self.jardin)  # the production lot is born where the label is printed

    def test_site_not_supplied_cannot_use_the_lot(self):
        profile = LabelProfile.objects.create(site=self.alone, name="X", template_type="PREPARATION", shelf_life_value=1, shelf_life_unit="days")
        with self.assertRaises(LabelError) as caught:
            print_label(profile, origin_lots=[self.sea_bream])
        self.assertEqual(caught.exception.code, "origin_lot_other_site")

    def test_destination_must_be_a_supplied_site(self):
        job = print_label(self.jardin_profile, origin_lots=[self.sea_bream], destination_site=self.snack)
        self.assertEqual(job.payload["destination_site"]["code"], "SNACK")
        with self.assertRaises(LabelError) as caught:
            print_label(self.jardin_profile, origin_lots=[self.sea_bream], destination_site=self.alone)
        self.assertEqual(caught.exception.code, "destination_not_supplied")

    def test_last_pieces_must_be_an_origin(self):
        with self.assertRaises(LabelError) as caught:
            print_label(self.snack_profile, origin_lots=[], last_pieces=[self.sea_bream.id])
        self.assertEqual(caught.exception.code, "last_pieces_not_origin")


class SupplyUsageTests(SupplyTestCase):
    def test_lot_used_in_two_points_and_finished_in_one(self):
        now = timezone.now()
        print_label(self.jardin_profile, origin_lots=[self.sea_bream], produced_at=now - timedelta(hours=5))
        print_label(self.snack_profile, origin_lots=[self.sea_bream], produced_at=now - timedelta(hours=3))
        print_label(self.snack_profile, origin_lots=[self.sea_bream], produced_at=now - timedelta(hours=1), last_pieces=[self.sea_bream.id])
        usage = lot_usage(self.sea_bream)
        points = {row["site"]["code"]: row for row in usage["points"]}
        self.assertEqual(set(points), {"JDP", "SNACK"})
        self.assertEqual(points["SNACK"]["labels"], 2)
        self.assertIsNotNone(points["SNACK"]["last_pieces_at"])
        self.assertIsNone(points["JDP"]["last_pieces_at"])
        # Still open at Jardin: may be used until its date. Finished at the snack on the day of the last pieces.
        self.assertEqual(points["JDP"]["deduced_until"], self.sea_bream.dlc_date.isoformat())
        self.assertEqual(points["SNACK"]["deduced_until"], points["SNACK"]["last_pieces_at"][:10])
        self.assertEqual(len(points["JDP"]["production_lots"]), 1)
        self.assertFalse(usage["finished"])  # «last pieces» closes it for one point only

    def test_lot_without_label_reaches_every_supplied_point(self):
        usage = lot_usage(self.sea_bream)
        self.assertEqual(usage["points"], [])
        self.assertEqual({row["code"] for row in usage["possible_points"]}, {"JDP", "SNACK"})

    def test_single_restaurant_serves_itself(self):
        lot = Lot.objects.create(site=self.alone, internal_lot_code="ALONE-1", status=LotStatus.ACTIVE)
        self.assertEqual([row["code"] for row in lot_usage(lot)["possible_points"]], ["ALONE"])


class SupplyApiTests(SupplyTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        user = get_user_model().objects.create_user(username="cook-multi", password="test123")
        grant(user, self.snack, MembershipRole.OPERATOR)
        login(self.client, user)

    def test_point_sees_lots_of_the_sites_supplying_it(self):
        Lot.objects.create(site=self.jardin, internal_lot_code="JDP-PREP-1", status=LotStatus.ACTIVE)
        Lot.objects.create(site=self.alone, internal_lot_code="ALONE-2", status=LotStatus.ACTIVE)
        resp = self.client.get("/api/traccia/lots/active-search?site_code=SNACK")
        self.assertEqual(resp.status_code, 200, resp.content)
        rows = {row["internal_lot_code"]: row for row in resp.json()}
        self.assertEqual(set(rows), {"COMPTA-REC-1", "JDP-PREP-1"})
        self.assertEqual(rows["COMPTA-REC-1"]["site_code"], "COMPTA")
        self.assertEqual(rows["COMPTA-REC-1"]["site_name"], "Compta centrale")

    def test_phone_prints_with_a_central_lot_and_last_pieces(self):
        resp = self.client.post(
            "/api/traccia/labels/print",
            {"site_code": "SNACK", "profile_id": str(self.snack_profile.id), "origin_lot_ids": [str(self.sea_bream.id)],
             "last_pieces_lot_ids": [str(self.sea_bream.id)]},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()["print_job"]["origin_lot_codes"], ["COMPTA-REC-1"])
        self.assertEqual(resp.json()["print_job"]["payload"]["last_pieces_lot_ids"], [str(self.sea_bream.id)])

    def test_phone_destination_by_code(self):
        user = get_user_model().objects.create_user(username="cook-jardin", password="test123")
        grant(user, self.jardin, MembershipRole.OPERATOR)
        login(self.client, user)
        resp = self.client.post(
            "/api/traccia/labels/print",
            {"site_code": "JDP", "profile_id": str(self.jardin_profile.id), "origin_lot_ids": [str(self.sea_bream.id)],
             "destination_site_code": "SNACK"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()["print_job"]["payload"]["destination_site"]["name"], "Snack")

    def test_usage_endpoint(self):
        print_label(self.snack_profile, origin_lots=[self.sea_bream])
        resp = self.client.get(f"/api/v1/haccp/lots/{self.sea_bream.id}/usage/?site={self.central.id}")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual([row["site"]["code"] for row in resp.json()["points"]], ["SNACK"])
        self.assertEqual([row["code"] for row in resp.json()["possible_points"]], ["JDP"])
        # A site that is not supplied by the lot's site does not see it.
        resp = self.client.get(f"/api/v1/haccp/lots/{self.sea_bream.id}/usage/?site={self.alone.id}")
        self.assertEqual(resp.status_code, 404)


class SupplyRelationMigrationTests(TestCase):
    """M1: the map of the setting becomes the relation Site.supplied_by (migration core/0011)."""

    def test_copy_keeps_same_organization_and_never_itself(self):
        import importlib

        from django.apps import apps as django_apps

        from apps.core.models import Organization, Site
        from apps.traccia.supply import supplied_site_ids, supplying_site_ids

        migration = importlib.import_module("apps.core.migrations.0011_site_supplied_by")
        org = Organization.objects.create(name="Réseau", slug="reseau-m1")
        other_org = Organization.objects.create(name="Autre", slug="autre-m1")
        centre = Site.objects.create(organization=org, name="Centrale", code="CEN")
        point = Site.objects.create(organization=org, name="Snack", code="SNK")
        foreign = Site.objects.create(organization=other_org, name="Ailleurs", code="AIL")
        org.settings = {"traceability_supply": {str(point.id): [str(centre.id), str(point.id), str(foreign.id), "x"]}}
        org.save()
        migration.copy_from_settings(django_apps, None)
        self.assertEqual(supplying_site_ids(point), [centre.id])
        self.assertEqual(supplied_site_ids(centre), [point.id])
        self.assertEqual(supplying_site_ids(centre), [])


class SupplyRelationRealMigrationTests(TransactionTestCase):
    """R1 (audit 02/01/2027): the real upgrade from the old schema, not the copy function called by hand."""

    def setUp(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        self.executor = MigrationExecutor(connection)
        self.latest = self.executor.loader.graph.leaf_nodes()
        self.executor.migrate([("core", "0010_kitchen_device")])  # schema before M1
        self.executor.loader.build_graph()

    def tearDown(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def _old_models(self):
        apps = self.executor.loader.project_state([("core", "0010_kitchen_device")]).apps
        return apps.get_model("core", "Organization"), apps.get_model("core", "Site")

    def test_upgrade_copies_the_network_then_keeps_later_choices(self):
        Organization, Site = self._old_models()
        org = Organization.objects.create(name="Réseau", slug="reseau-r1")
        other = Organization.objects.create(name="Autre", slug="autre-r1")
        centre = Site.objects.create(organization=org, name="Centrale", code="CEN")
        point = Site.objects.create(organization=org, name="Snack", code="SNK")
        foreign = Site.objects.create(organization=other, name="Ailleurs", code="AIL")
        org.settings = {"traceability_supply": {str(point.id): [str(centre.id), str(point.id), str(foreign.id), "x"]}}
        org.save()

        self.executor.migrate(self.latest)

        from apps.core.models import Site as LiveSite
        from apps.traccia.supply import supplying_site_ids

        self.assertEqual(supplying_site_ids(LiveSite.objects.get(pk=point.id)), [centre.id])
        # A later choice (network emptied from the panel) is not undone by running the repair again.
        live_point = LiveSite.objects.get(pk=point.id)
        live_point.supplied_by.clear()
        LiveSite.objects.get(pk=centre.id).supplied_by.add(live_point)
        import importlib

        from django.apps import apps as django_apps

        importlib.import_module("apps.core.migrations.0012_repair_site_supplied_by_copy").repair(django_apps, None)
        self.assertEqual(supplying_site_ids(LiveSite.objects.get(pk=point.id)), [])
