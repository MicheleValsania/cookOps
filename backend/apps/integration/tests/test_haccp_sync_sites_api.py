import uuid
from unittest.mock import patch

from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, Site

REQUEST_JSON = "apps.integration.api.v1.haccp_views.TracciaClient.request_json"


@override_settings(TRACCIA_API_BASE_URL="https://traccia.test")
class HaccpSyncSitesApiTests(APITestCase):
    """Sector / cold point creation sends the site on each item, as Traccia expects."""

    def setUp(self):
        self.own_org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.other_org = Organization.objects.create(name="Other", slug="other-haccp")
        self.site = Site.objects.create(organization=self.own_org, name="Own", code="OWN-HACCP")
        self.other_site = Site.objects.create(organization=self.other_org, name="Other", code="OTHER-HACCP")
        token = issue_access_token(organization_id=self.own_org.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _sector(self, site):
        return {"external_id": str(uuid.uuid4()), "site": str(site.id), "name": "Pâtisserie", "is_active": True}

    def _cold_point(self, site):
        return {
            "external_id": str(uuid.uuid4()),
            "site": str(site.id),
            "sector": str(uuid.uuid4()),
            "name": "Frigo 1",
        }

    @patch(REQUEST_JSON, return_value=(status.HTTP_200_OK, {"created": 1}))
    def test_sector_sync_accepts_site_on_items(self, request_json_mock):
        body = {"sectors": [self._sector(self.site)]}
        response = self.client.post(reverse("haccp-traccia-sector-sync"), body, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        request_json_mock.assert_called_once()

    @patch(REQUEST_JSON, return_value=(status.HTTP_200_OK, {"created": 1}))
    def test_cold_point_sync_accepts_site_on_items(self, request_json_mock):
        body = {"cold_points": [self._cold_point(self.site)]}
        response = self.client.post(reverse("haccp-traccia-cold-point-sync"), body, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        request_json_mock.assert_called_once()

    @patch(REQUEST_JSON)
    def test_sync_refuses_item_site_of_another_organization(self, request_json_mock):
        body = {"sectors": [self._sector(self.site), self._sector(self.other_site)]}
        response = self.client.post(reverse("haccp-traccia-sector-sync"), body, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        body = {"site": str(self.site.id), "cold_points": [self._cold_point(self.other_site)]}
        response = self.client.post(reverse("haccp-traccia-cold-point-sync"), body, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        request_json_mock.assert_not_called()

    @patch(REQUEST_JSON)
    def test_sync_requires_items_with_site(self, request_json_mock):
        response = self.client.post(reverse("haccp-traccia-sector-sync"), {"sectors": []}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        item = self._sector(self.site)
        item.pop("site")
        response = self.client.post(
            reverse("haccp-traccia-sector-sync"), {"site": str(self.site.id), "sectors": [item]}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        request_json_mock.assert_not_called()
