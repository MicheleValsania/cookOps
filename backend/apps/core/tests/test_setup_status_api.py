"""«Mise en route»: steps computed from the data, «not concerned» steps, per organization and site."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core.models import KitchenDevice, Organization, OrganizationMembership, Site
from apps.traccia.models import ColdPoint, ColdSector, LabelPrinterSettings, LabelProfile

URL = "/api/v1/organization/setup-status"


class SetupStatusApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.organization, name="Cuisine", code="CUISINE")
        token = issue_access_token(organization_id=self.organization.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def status(self):
        response = self.client.get(URL, {"site": str(self.site.id)})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def done(self):
        return {step["key"] for step in self.status()["steps"] if step["done"]}

    def test_new_organization_has_everything_to_do(self):
        body = self.status()
        self.assertFalse(body["complete"])
        self.assertEqual(self.done(), set())

    def test_steps_follow_the_data(self):
        for n in range(2):
            user = get_user_model().objects.create_user(username=f"p{n}@x.fr", email=f"p{n}@x.fr", password="a-secure-password-123")
            OrganizationMembership.objects.create(organization=self.organization, user=user, role="manager")
        KitchenDevice.objects.create(organization=self.organization, site=self.site, label="Cuisine", token_hash="h" * 64)
        sector = ColdSector.objects.create(site=self.site, name="Chambres")
        ColdPoint.objects.create(site=self.site, sector=sector, name="CF1")
        self.assertNotIn("cold_points", self.done())  # a cold point without a limit is not enough
        ColdPoint.objects.create(site=self.site, sector=sector, name="CF2", max_temp_celsius=3)
        LabelProfile.objects.create(site=self.site, name="Préparation")
        LabelPrinterSettings.objects.create(site=self.site, printer_host="192.168.1.50")
        supplier = Supplier.objects.create(organization=self.organization, name="Metro")
        product = SupplierProduct.objects.create(supplier=supplier, name="Dorade", uom="kg")
        self.assertNotIn("product_categories", self.done())
        product.category = "poissons"
        product.save()
        self.client.patch("/api/v1/organization/settings", {"traceability_freeze_limits": {"core_temp_max_c": -18, "max_cycle_minutes": 180}}, format="json")
        self.assertEqual(
            self.done(),
            {"team", "kitchen_phone", "cold_points", "label_profiles", "printer", "product_categories", "traceability_settings"},
        )

    def test_not_concerned_steps_complete_the_list(self):
        response = self.client.patch("/api/v1/organization/settings", {"setup_skipped_steps": ["printer", "nope"]}, format="json")
        self.assertEqual(response.status_code, 400)
        everything = ["team", "kitchen_phone", "cold_points", "cleaning_plan", "label_profiles", "printer",
                      "traceability_settings", "invoice_source", "product_categories"]
        self.client.patch("/api/v1/organization/settings", {"setup_skipped_steps": everything}, format="json")
        body = self.status()
        self.assertTrue(body["complete"])
        self.assertTrue(all(step["skipped"] for step in body["steps"]))

    def test_site_of_another_organization_is_refused(self):
        other = Organization.objects.create(name="Autre", slug="autre")
        foreign = Site.objects.create(organization=other, name="Ailleurs", code="AILLEURS")
        self.assertEqual(self.client.get(URL, {"site": str(foreign.id)}).status_code, 400)
        self.assertEqual(self.client.get(URL).status_code, 400)
