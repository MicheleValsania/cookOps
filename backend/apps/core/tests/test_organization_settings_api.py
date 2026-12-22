"""Organization working preferences: only known keys, right types, per organization."""

from django.conf import settings
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization

URL = "/api/v1/organization/settings"


class OrganizationSettingsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.authenticate(self.organization)

    def authenticate(self, organization):
        token = issue_access_token(organization_id=organization.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_default_and_update(self):
        traced = ["viande", "poissons", "bof"]
        self.assertEqual(self.client.get(URL).json(), {"orders_subtract_stock": False, "traceability_sensitive_categories": traced, "traceability_supply": {}, "traceability_freeze_limits": {"core_temp_max_c": -18, "max_cycle_minutes": None}})
        response = self.client.patch(URL, {"orders_subtract_stock": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"orders_subtract_stock": True, "traceability_sensitive_categories": traced, "traceability_supply": {}, "traceability_freeze_limits": {"core_temp_max_c": -18, "max_cycle_minutes": None}})
        self.organization.refresh_from_db()
        self.assertEqual(self.organization.settings, {"orders_subtract_stock": True})

    def test_unknown_key_and_wrong_type_are_rejected(self):
        self.assertEqual(self.client.patch(URL, {"is_admin": True}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(URL, {"orders_subtract_stock": "yes"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(URL, {"traceability_sensitive_categories": ["viande", "pizza"]}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(URL, {}, format="json").status_code, 400)
        self.organization.refresh_from_db()
        self.assertEqual(self.organization.settings, {})

    def test_settings_are_per_organization(self):
        self.client.patch(URL, {"orders_subtract_stock": True}, format="json")
        other = Organization.objects.create(name="Other", slug="other")
        self.authenticate(other)
        self.assertFalse(self.client.get(URL).json()["orders_subtract_stock"])
