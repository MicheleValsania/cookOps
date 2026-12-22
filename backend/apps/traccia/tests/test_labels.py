"""Kitchen labels: use-by rule with time, production lot for sensitive products, record of every print."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Organization, Site
from apps.traccia.labels import LabelError, add_months, compute_use_by, print_label
from apps.traccia.models import LabelPrintJob, LabelProfile, Lot, LotStatus
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.tests.helpers import default_organization

PARIS = ZoneInfo("Europe/Paris")


class SiteShortCodeTests(TestCase):
    def test_short_mark_fits_a_label(self):
        from apps.traccia.labels import site_short_code

        self.assertEqual(site_short_code("LE_JARDIN_DES_PINS"), "LJDP")
        self.assertEqual(site_short_code("MAIN"), "MAIN")
        self.assertEqual(site_short_code("compta-centrale"), "CC")


class UseByRuleTests(TestCase):
    def test_hours_give_date_and_time(self):
        made = datetime(2026, 7, 14, 22, 30, tzinfo=PARIS)
        self.assertEqual(compute_use_by(made, 4, "hours"), (date(2026, 7, 15), datetime(2026, 7, 15, 2, 30, tzinfo=PARIS)))

    def test_days_give_a_date_only(self):
        made = datetime(2026, 7, 14, 9, 0, tzinfo=PARIS)
        self.assertEqual(compute_use_by(made, 3, "days"), (date(2026, 7, 17), None))

    def test_kitchen_dates_are_french_dates(self):
        # 00:30 in Ramatuelle is 22:30 UTC the day before (summer time): the label says the French day.
        made = datetime(2026, 7, 15, 0, 30, tzinfo=PARIS)
        self.assertEqual(compute_use_by(made.astimezone(ZoneInfo("UTC")), 2, "days"), (date(2026, 7, 17), None))

    def test_hours_across_the_time_change(self):
        # 29/03/2026: clocks go from 02:00 to 03:00. 4 real hours after 00:30 is 05:30 French time.
        made = datetime(2026, 3, 29, 0, 30, tzinfo=PARIS)
        day, until = compute_use_by(made, 4, "hours")
        self.assertEqual((day, until.hour, until.minute), (date(2026, 3, 29), 5, 30))

    def test_months_are_calendar_months(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2026, 11, 15), 3), date(2027, 2, 15))
        made = datetime(2026, 7, 14, 9, 0, tzinfo=PARIS)
        self.assertEqual(compute_use_by(made, 3, "months"), (date(2026, 10, 14), None))


class PrintLabelServiceTests(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="JDP", name="Jardin")
        self.linguine = LabelProfile.objects.create(
            site=self.site, name="Linguine précuites", template_type="PREPARATION", shelf_life_value=2, shelf_life_unit="days"
        )
        self.dorade = LabelProfile.objects.create(
            site=self.site, name="Filets de dorade sous vide", template_type="VACUUM",
            shelf_life_value=6, shelf_life_unit="days", creates_production_lot=True,
        )
        self.supplier_lot = Lot.objects.create(site=self.site, internal_lot_code="JDP-REC-0001", supplier_lot_code="L2607", status=LotStatus.ACTIVE)

    def test_preparation_records_time_and_use_by_without_lot(self):
        made = timezone.now() - timedelta(hours=1)
        job = print_label(self.linguine, copies=3, produced_at=made)
        self.assertEqual(job.produced_at, made)
        self.assertEqual(job.dlc_date, timezone.localtime(made, PARIS).date() + timedelta(days=2))  # a kitchen (French) date
        self.assertIsNone(job.dlc_at)
        self.assertIsNone(job.production_lot)
        self.assertEqual((job.label_name, job.template_type, job.copies), ("Linguine précuites", "PREPARATION", 3))

    def test_sensitive_product_gets_a_production_lot_linked_to_its_origin(self):
        first = print_label(self.dorade, origin_lots=[self.supplier_lot])
        second = print_label(self.dorade, label_name="Dorade (2e arrivage)")
        today = kitchen_today().strftime("%y%m%d")  # the lot number uses the French day, not UTC
        self.assertEqual(first.production_lot.internal_lot_code, f"JDP-{today}-01")
        self.assertEqual(second.production_lot.internal_lot_code, f"JDP-{today}-02")
        self.assertEqual(list(first.production_lot.origin_lots.all()), [self.supplier_lot])
        self.assertEqual(list(first.origin_lots.all()), [self.supplier_lot])
        self.assertEqual(first.production_lot.dlc_date, first.dlc_date)
        self.assertEqual(second.label_name, "Dorade (2e arrivage)")
        self.assertTrue(first.production_lot.alerts.exists())  # expiry alerts like any kitchen lot

    def test_planned_session_takes_no_lot_number(self):
        job = print_label(self.dorade, allocate_production_lot=False)
        self.assertIsNone(job.production_lot)

    def test_future_or_old_preparation_time_is_refused(self):
        with self.assertRaises(LabelError):
            print_label(self.linguine, produced_at=timezone.now() + timedelta(hours=2))
        with self.assertRaises(LabelError):
            print_label(self.linguine, produced_at=timezone.now() - timedelta(days=8))

    def test_origin_lot_of_another_site_is_refused(self):
        other = Site.objects.create(organization=self.organization, code="OTH", name="Other")
        foreign = Lot.objects.create(site=other, internal_lot_code="OTH-1")
        with self.assertRaises(LabelError):
            print_label(self.dorade, origin_lots=[foreign])
        self.assertFalse(LabelPrintJob.objects.exists())

    def test_expired_origin_lot_is_refused(self):
        expired = Lot.objects.create(
            site=self.site, internal_lot_code="JDP-REC-0002", status=LotStatus.ACTIVE, dlc_date=kitchen_today() - timedelta(days=1)
        )
        with self.assertRaises(LabelError) as caught:
            print_label(self.dorade, origin_lots=[self.supplier_lot, expired])
        self.assertEqual(caught.exception.code, "origin_lot_expired")
        self.assertIn("JDP-REC-0002", str(caught.exception))
        self.assertFalse(LabelPrintJob.objects.exists())

    def test_origin_lot_is_usable_until_the_end_of_its_use_by_day(self):
        last_day = Lot.objects.create(site=self.site, internal_lot_code="JDP-REC-0003", status=LotStatus.ACTIVE, dlc_date=kitchen_today())
        job = print_label(self.dorade, origin_lots=[last_day])
        self.assertEqual(list(job.origin_lots.all()), [last_day])

    def test_backdated_label_checks_the_use_by_date_on_the_preparation_day(self):
        yesterday = Lot.objects.create(
            site=self.site, internal_lot_code="JDP-REC-0004", status=LotStatus.ACTIVE, dlc_date=kitchen_today() - timedelta(days=1)
        )
        made = timezone.now() - timedelta(days=1)
        job = print_label(self.dorade, origin_lots=[yesterday], produced_at=made)
        self.assertEqual(list(job.origin_lots.all()), [yesterday])


class LabelApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = default_organization()
        self.client.credentials(HTTP_X_API_KEY="dev-api-key", HTTP_X_ORGANIZATION_ID=str(self.organization.id))
        self.site = Site.objects.create(organization=self.organization, code="MAIN", name="Main")
        self.origin = Lot.objects.create(site=self.site, internal_lot_code="MAIN-REC-7", status=LotStatus.ACTIVE)

    def test_cookops_profile_with_sources_and_session_with_origin(self):
        supplier = Supplier.objects.create(organization=self.organization, name="Pêcherie")
        product = SupplierProduct.objects.create(supplier=supplier, name="Dorade royale", uom="kg")
        resp = self.client.post(
            "/api/traccia/v1/haccp/label-profiles/",
            {"site": str(self.site.id), "name": "Dorade sous vide", "template_type": "VACUUM", "shelf_life_value": 6,
             "shelf_life_unit": "days", "creates_production_lot": True, "supplier_product": str(product.id)},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertEqual((body["creates_production_lot"], body["supplier_product"]), (True, str(product.id)))

        resp = self.client.post(
            "/api/traccia/v1/haccp/label-sessions/",
            {"site": str(self.site.id), "profile_id": body["id"], "quantity": 2, "status": "done", "origin_lot_codes": ["MAIN-REC-7"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        session = resp.json()
        self.assertTrue(session["production_lot_code"].startswith("MAIN-"))
        self.assertEqual(session["origin_lot_codes"], ["MAIN-REC-7"])
        self.assertEqual(session["template_type"], "VACUUM")
        self.assertIsNotNone(session["produced_at"])

    def test_purchased_product_of_another_organization_is_refused(self):
        other_org = Organization.objects.create(name="Other org")
        foreign = SupplierProduct.objects.create(supplier=Supplier.objects.create(organization=other_org, name="X"), name="Y", uom="kg")
        resp = self.client.post(
            "/api/traccia/v1/haccp/label-profiles/",
            {"site": str(self.site.id), "name": "Test", "supplier_product": str(foreign.id)},
            format="json",
        )
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "unknown_supplier_product"))

    def test_unknown_origin_lot_is_refused(self):
        profile = LabelProfile.objects.create(site=self.site, name="Tajine d'agneau")
        resp = self.client.post(
            "/api/traccia/v1/haccp/label-sessions/",
            {"site": str(self.site.id), "profile_id": str(profile.id), "quantity": 1, "status": "done", "origin_lot_codes": ["NOPE"]},
            format="json",
        )
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "unknown_origin_lot"))


class KitchenAppLabelPrintTests(TestCase):
    """The phone prints with a preparation time, a typed name and origin lots; the print is recorded."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        from apps.traccia.models import MembershipRole
        from apps.traccia.tests.helpers import grant, login

        self.client = APIClient()
        self.organization = default_organization()
        self.client.credentials(HTTP_X_API_KEY="dev-api-key", HTTP_X_ORGANIZATION_ID=str(self.organization.id))
        self.site = Site.objects.create(organization=self.organization, code="CUI", name="Cuisine")
        user = get_user_model().objects.create_user(username="cook", password="test123")
        grant(user, self.site, MembershipRole.OPERATOR)
        login(self.client, user)
        self.profile = LabelProfile.objects.create(
            site=self.site, name="Congélation", template_type="FREEZE", shelf_life_value=3, shelf_life_unit="months", creates_production_lot=True
        )
        self.origin = Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-1", status=LotStatus.ACTIVE)

    def test_print_with_time_name_and_origin(self):
        made = (timezone.now() - timedelta(minutes=30)).replace(microsecond=0)
        resp = self.client.post(
            "/api/traccia/labels/print",
            {"site_code": "CUI", "profile_id": str(self.profile.id), "copies": 2, "produced_at": made.isoformat(),
             "label_name": "Épaule d'agneau", "origin_lot_ids": [str(self.origin.id)]},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        job = resp.json()["print_job"]
        self.assertEqual((job["label_name"], job["template_type"], job["copies"]), ("Épaule d'agneau", "FREEZE", 2))
        self.assertEqual(job["origin_lot_codes"], ["CUI-REC-1"])
        self.assertTrue(job["production_lot_code"].startswith("CUI-"))
        self.assertEqual(job["dlc_date"], add_months(timezone.localtime(made, PARIS).date(), 3).isoformat())

    def test_future_time_is_refused(self):
        resp = self.client.post(
            "/api/traccia/labels/print",
            {"site_code": "CUI", "profile_id": str(self.profile.id), "produced_at": (timezone.now() + timedelta(hours=3)).isoformat()},
            format="json",
        )
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "produced_at_in_future"))

    def test_expired_origin_lot_is_refused(self):
        self.origin.dlc_date = kitchen_today() - timedelta(days=2)
        self.origin.save(update_fields=["dlc_date"])
        resp = self.client.post(
            "/api/traccia/labels/print",
            {"site_code": "CUI", "profile_id": str(self.profile.id), "origin_lot_ids": [str(self.origin.id)]},
            format="json",
        )
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "origin_lot_expired"))

    def test_lot_search_offers_usable_lots_first_expired_first_out(self):
        today = kitchen_today()
        Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-OLD", status=LotStatus.ACTIVE, dlc_date=today - timedelta(days=1))
        Lot.objects.create(
            site=self.site, internal_lot_code="CUI-REC-LATE", status=LotStatus.ACTIVE,
            dlc_date=today + timedelta(days=5), received_date=today - timedelta(days=3),
        )
        Lot.objects.create(
            site=self.site, internal_lot_code="CUI-REC-SOON", status=LotStatus.ACTIVE,
            dlc_date=today + timedelta(days=1), received_date=today,
        )
        Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-TODAY", status=LotStatus.ACTIVE, dlc_date=today)
        Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-DONE", status=LotStatus.CONSUMED, dlc_date=today + timedelta(days=2))
        resp = self.client.get("/api/traccia/lots/active-search?site_code=CUI")
        self.assertEqual(resp.status_code, 200, resp.content)
        codes = [row["internal_lot_code"] for row in resp.json()]
        self.assertEqual(codes, ["CUI-REC-TODAY", "CUI-REC-SOON", "CUI-REC-LATE", "CUI-REC-1"])

    def test_lot_search_by_product_of_the_label_model(self):
        import uuid

        from apps.traccia.models import FicheProduct

        lamb = FicheProduct.objects.create(id=uuid.uuid4(), title="Épaule d'agneau")
        beef = FicheProduct.objects.create(id=uuid.uuid4(), title="Paleron")
        Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-LAMB", status=LotStatus.ACTIVE, fiche_product=lamb)
        Lot.objects.create(site=self.site, internal_lot_code="CUI-REC-BEEF", status=LotStatus.ACTIVE, fiche_product=beef)
        resp = self.client.get(f"/api/traccia/lots/active-search?site_code=CUI&fiche_product={lamb.id}")
        self.assertEqual([row["internal_lot_code"] for row in resp.json()], ["CUI-REC-LAMB"])


class PrintedModelDeleteTests(TestCase):
    def test_printed_model_is_kept_for_the_register(self):
        client = APIClient()
        organization = default_organization()
        client.credentials(HTTP_X_API_KEY="dev-api-key", HTTP_X_ORGANIZATION_ID=str(organization.id))
        site = Site.objects.create(organization=organization, code="DELP", name="Del")
        printed = LabelProfile.objects.create(site=site, name="Tajine")
        unused = LabelProfile.objects.create(site=site, name="Essai")
        print_label(printed)
        resp = client.delete(f"/api/traccia/v1/haccp/label-profiles/{printed.id}/?site={site.id}")
        self.assertEqual((resp.status_code, resp.json()["code"]), (409, "label_profile_in_use"))
        resp = client.delete(f"/api/traccia/v1/haccp/label-profiles/{unused.id}/?site={site.id}")
        self.assertIn(resp.status_code, (200, 204))
