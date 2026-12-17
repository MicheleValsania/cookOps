import uuid
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site

PROXY = "apps.integration.api.v1.haccp_views.TracciaClient.request_json"


@override_settings(TRACCIA_API_BASE_URL="https://traccia.test")
class HaccpControlApiTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Cuisine", code="CUI")

    def _as(self, role):
        email = f"{role}@example.com"
        user = get_user_model().objects.create_user(username=email, email=email, password="x" * 12)
        OrganizationMembership.objects.create(organization=self.org, user=user, role=role)
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role=role, kind="personal")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    @patch(PROXY, return_value=(201, {"id": "f1"}))
    def test_manager_adds_a_fryer_with_only_known_fields(self, proxy):
        self._as("manager")
        response = self.client.post(
            "/api/v1/haccp/control-points/", {"site": str(self.site.id), "kind": "oil", "name": "Friteuse 1", "x": 1}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(proxy.call_args.kwargs["data"], {"site": str(self.site.id), "kind": "oil", "name": "Friteuse 1"})

    @patch(PROXY)
    def test_viewer_reads_but_cannot_change_fryers(self, proxy):
        proxy.return_value = (200, {"results": []})
        self._as("viewer")
        self.assertEqual(self.client.get(f"/api/v1/haccp/controls/?site={self.site.id}&kind=oil").status_code, 200)
        refused = self.client.patch(f"/api/v1/haccp/control-points/{uuid.uuid4()}/?site={self.site.id}", {"name": "X"}, format="json")
        self.assertEqual(refused.json()["code"], "role_forbidden")
        self.assertEqual(proxy.call_count, 1)

    @patch(PROXY)
    def test_site_of_another_organization_is_refused(self, proxy):
        other = Organization.objects.create(name="Other", slug="other")
        foreign = Site.objects.create(organization=other, name="X", code="X")
        self._as("manager")
        self.assertEqual(self.client.get(f"/api/v1/haccp/control-points/?site={foreign.id}").status_code, 404)
        proxy.assert_not_called()
