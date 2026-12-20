"""Labels as ZPL for the network printer, sized from the site's roll; the roll format and address per site."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, Site
from apps.traccia.label_zpl import label_zpl, site_printer_settings
from apps.traccia.labels import print_label
from apps.traccia.models import LabelProfile, Lot, LotStatus
from apps.traccia.tests.helpers import default_organization

PARIS = ZoneInfo("Europe/Paris")


class LabelZplTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(organization=default_organization(), code="JDP", name="Jardin")
        self.made = timezone.now().astimezone(PARIS).replace(hour=9, minute=15, second=0, microsecond=0)  # French time
        if self.made > timezone.now():
            self.made -= timedelta(days=1)

    def _job(self, **profile):
        values = {"name": "Linguine précuites", "template_type": "PREPARATION", "shelf_life_value": 2, "shelf_life_unit": "days"}
        values.update(profile)
        return LabelProfile.objects.create(site=self.site, **values)

    def test_content_size_and_copies(self):
        job = print_label(self._job(storage_instructions="0/+3 °C"), copies=3, produced_at=self.made)
        zpl = label_zpl(job, site_printer_settings(self.site))
        made = self.made.strftime("%d/%m/%Y %H:%M")  # printed in French time although the server runs in UTC
        use_by = (self.made.date() + timedelta(days=2)).strftime("%d/%m/%Y")
        self.assertTrue(zpl.startswith("^XA\n^CI28\n^PW448\n^LL320\n"))  # 60 mm roll: the head prints 56 mm
        for text in ("Linguine précuites", f"Fabriqué le {made}", f"DLC {use_by}", "0/+3 °C", "^PQ3,0,1,Y"):
            self.assertIn(text, zpl)
        self.assertTrue(zpl.rstrip().endswith("^XZ"))

    def test_freeze_lot_and_origin(self):
        origin = Lot.objects.create(site=self.site, internal_lot_code="JDP-REC-1", status=LotStatus.ACTIVE)
        profile = self._job(name="Dorade", template_type="FREEZE", shelf_life_value=3, shelf_life_unit="months", creates_production_lot=True)
        job = print_label(profile, produced_at=self.made, origin_lots=[origin])
        zpl = label_zpl(job)
        self.assertIn("Congelé le", zpl)
        self.assertIn("À consommer avant", zpl)
        self.assertIn(f"Lot {job.production_lot.internal_lot_code}", zpl)
        self.assertIn("Origine : JDP-REC-1", zpl)

    def test_takeaway_shows_allergens_not_lot(self):
        job = print_label(self._job(name="Tajine", template_type="TAKEAWAY", allergen_text="céleri, moutarde"), produced_at=self.made)
        zpl = label_zpl(job)
        self.assertIn("Allergènes : CÉLERI, MOUTARDE", zpl)
        self.assertNotIn("Fabriqué", zpl)
        empty = label_zpl(print_label(self._job(name="Salade", template_type="TAKEAWAY"), produced_at=self.made))
        self.assertIn("Allergènes : aucun déclaré", empty)

    def test_control_characters_are_escaped(self):
        job = print_label(self._job(), produced_at=self.made, label_name="Sauce ^XZ ~test_1")
        zpl = label_zpl(job)
        self.assertIn("Sauce _5EXZ _7Etest_5F1", zpl)
        self.assertEqual(zpl.count("^XZ"), 1)

    def test_roll_format_from_settings_and_small_roll(self):
        printer = site_printer_settings(self.site)
        printer.label_width_mm, printer.label_height_mm = 56, 40
        job = print_label(self._job(storage_instructions="0/+3 °C"), produced_at=self.made)
        self.assertIn("^PW448\n^LL320", label_zpl(job, printer))
        printer.label_width_mm, printer.label_height_mm = 50, 15
        small = label_zpl(job, printer)
        self.assertIn("^PW400\n^LL120", small)
        # A small roll keeps the name and the use-by date first; the storage line goes.
        self.assertIn("Linguine", small)
        self.assertIn("DLC", small)
        self.assertNotIn("0/+3 °C", small)


class KitchenPrintReturnsZplTests(TestCase):
    def test_phone_print_gets_zpl_and_printer_address(self):
        from django.contrib.auth import get_user_model

        from apps.traccia.models import MembershipRole
        from apps.traccia.tests.helpers import grant, login

        client = APIClient()
        organization = default_organization()
        client.credentials(HTTP_X_API_KEY="dev-api-key", HTTP_X_ORGANIZATION_ID=str(organization.id))
        site = Site.objects.create(organization=organization, code="CUI", name="Cuisine")
        user = get_user_model().objects.create_user(username="cook", password="test123")
        grant(user, site, MembershipRole.OPERATOR)
        login(client, user)
        printer = site_printer_settings(site)
        printer.printer_host = "192.168.1.50"
        printer.save()
        profile = LabelProfile.objects.create(site=site, name="Linguine", template_type="PREPARATION", shelf_life_value=2, shelf_life_unit="days")
        resp = client.post("/api/traccia/labels/print", {"site_code": "CUI", "profile_id": str(profile.id), "copies": 2}, format="json")
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertIn("Linguine", body["zpl"])
        self.assertIn("^PQ2,0,1,Y", body["zpl"])
        self.assertEqual(body["printer"], {"host": "192.168.1.50", "port": 9100})


class LabelPrinterSettingsApiTests(TestCase):
    URL = "/api/v1/haccp/label-printer/"

    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, code="JDP", name="Jardin")
        other = Organization.objects.create(name="Autre", slug="autre")
        self.other_site = Site.objects.create(organization=other, code="OTH", name="Autre site")
        self.client = APIClient()

    def _as(self, role):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_access_token(organization_id=str(self.org.id), role=role)}")

    def test_defaults_then_update(self):
        self._as("manager")
        resp = self.client.get(self.URL, {"site": str(self.site.id)})
        self.assertEqual(resp.json()["label_width_mm"], 60)
        body = {"site": str(self.site.id), "label_width_mm": 56, "label_height_mm": 40, "printer_host": "192.168.1.50"}
        resp = self.client.put(self.URL, body, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(
            (resp.json()["label_width_mm"], resp.json()["printer_host"], resp.json()["printer_port"]), (56, "192.168.1.50", 9100)
        )

    def test_refusals(self):
        self._as("manager")
        for bad in ({"label_width_mm": 80}, {"label_height_mm": 5}, {"printer_host": "192.168.1.50; rm"}):
            body = {"site": str(self.site.id), "label_width_mm": 56, "label_height_mm": 40, **bad}
            self.assertEqual(self.client.put(self.URL, body, format="json").status_code, 400)
        other = {"site": str(self.other_site.id), "label_width_mm": 56, "label_height_mm": 40}
        self.assertEqual(self.client.put(self.URL, other, format="json").status_code, 404)
        self.assertEqual(self.client.get(self.URL, {"site": str(self.other_site.id)}).status_code, 404)
        self._as("viewer")
        mine = {"site": str(self.site.id), "label_width_mm": 56, "label_height_mm": 40}
        self.assertEqual(self.client.put(self.URL, mine, format="json").status_code, 403)
