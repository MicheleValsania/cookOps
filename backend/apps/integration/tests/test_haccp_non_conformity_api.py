import uuid
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site

PROXY = "apps.integration.api.v1.haccp_views.TracciaClient.request_json"


@override_settings(TRACCIA_API_BASE_URL="https://traccia.test")
class HaccpNonConformityApiTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Cuisine", code="CUI")
        self.chef = self._member("chef@example.com", "manager", "Michele", "Valsania")
        self.viewer = self._member("compta@example.com", "viewer", "Anne", "Compta")

    def _member(self, email, role, first, last):
        user = get_user_model().objects.create_user(username=email, email=email, password="x" * 12, first_name=first, last_name=last)
        OrganizationMembership.objects.create(organization=self.org, user=user, role=role)
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role=role, kind="personal")
        return token

    def _as(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    @patch(PROXY)
    def test_list_is_proxied_with_the_status_filter(self, proxy):
        proxy.return_value = (200, {"results": []})
        self._as(self.viewer)
        response = self.client.get(f"/api/v1/haccp/non-conformities/?site={self.site.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        method, path = proxy.call_args.args
        self.assertEqual((method, path), ("GET", "/api/v1/haccp/non-conformities/"))
        self.assertEqual(proxy.call_args.kwargs["params"], {"site": str(self.site.id), "status": "todo"})

    @patch(PROXY)
    def test_close_sends_the_person_name_and_keeps_only_known_fields(self, proxy):
        proxy.return_value = (200, {"status": "closed"})
        self._as(self.chef)
        nc_id = uuid.uuid4()
        response = self.client.patch(
            f"/api/v1/haccp/non-conformities/{nc_id}/?site={self.site.id}",
            {"action": "close", "corrective_action": "Joint remplacé", "actor_name": "Someone else", "site": "x"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = proxy.call_args.kwargs["data"]
        self.assertEqual(data, {"action": "close", "corrective_action": "Joint remplacé", "actor_name": "Michele Valsania"})

    @patch(PROXY)
    def test_read_only_role_cannot_close(self, proxy):
        self._as(self.viewer)
        response = self.client.patch(
            f"/api/v1/haccp/non-conformities/{uuid.uuid4()}/?site={self.site.id}", {"action": "close"}, format="json"
        )
        self.assertEqual(response.json()["code"], "role_forbidden")
        proxy.assert_not_called()

    @patch(PROXY)
    def test_site_of_another_organization_is_refused(self, proxy):
        other = Organization.objects.create(name="Other", slug="other")
        foreign = Site.objects.create(organization=other, name="X", code="X")
        self._as(self.chef)
        response = self.client.get(f"/api/v1/haccp/non-conformities/?site={foreign.id}")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        proxy.assert_not_called()
