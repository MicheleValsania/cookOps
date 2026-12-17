from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site
from apps.traccia.models import HaccpSchedule


@override_settings(TRACCIA_IN_PROCESS=True, TRACCIA_API_BASE_URL="")
class CookOpsScreensCallTheKitchenAppInProcessTests(APITestCase):
    """CookOps HACCP endpoints keep their contract while the kitchen app runs in the same process."""

    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Jardin des Pins", code="JDP")
        email = "chef@example.com"
        user = get_user_model().objects.create_user(username=email, email=email, password="x" * 12, first_name="Michele", last_name="Valsania")
        OrganizationMembership.objects.create(organization=self.org, user=user, role="manager")
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role="manager", kind="personal")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_fryer_and_register_through_cookops(self):
        created = self.client.post(
            "/api/v1/haccp/control-points/", {"site": str(self.site.id), "kind": "oil", "name": "Friteuse 1"}, format="json"
        )
        self.assertEqual(created.status_code, 201, created.content)
        listed = self.client.get(f"/api/v1/haccp/control-points/?site={self.site.id}&kind=oil").json()["results"]
        self.assertEqual([row["name"] for row in listed], ["Friteuse 1"])

    def test_schedules_and_non_conformity_close_with_the_person_name(self):
        row = HaccpSchedule.objects.create(site=self.site, task_type="cleaning", title="Plan de travail", starts_at="2026-12-17T08:00:00Z")
        schedules = self.client.get(f"/api/v1/haccp/schedules/?site={self.site.id}&task_type=cleaning")
        self.assertEqual(schedules.status_code, 200, schedules.content)
        self.assertEqual([item["id"] for item in schedules.json()["results"]], [str(row.id)])
        nc = self.client.post(
            "/api/traccia/v1/haccp/non-conformities/", {"site": "JDP", "title": "Plancha", "source": "cleaning"}, format="json"
        ).json()
        closed = self.client.patch(
            f"/api/v1/haccp/non-conformities/{nc['id']}/?site={self.site.id}",
            {"action": "close", "corrective_action": "Dégraissant commandé"},
            format="json",
        )
        self.assertEqual(closed.status_code, 200, closed.content)
        self.assertEqual(closed.json()["closed_by_name"], "Michele Valsania")

    def test_kitchen_errors_keep_their_status(self):
        response = self.client.patch(
            f"/api/v1/haccp/non-conformities/00000000-0000-0000-0000-000000000000/?site={self.site.id}", {"action": "close"}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class KitchenInventoryCallsCookOpsInProcessTests(APITestCase):
    """The phone's inventory screens reach the CookOps inventory inside the process, for an operator too."""

    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Jardin des Pins", code="JDP")
        email = "cook@example.com"
        user = get_user_model().objects.create_user(username=email, email=email, password="x" * 12)
        OrganizationMembership.objects.create(organization=self.org, user=user, role="operator")
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role="operator", kind="personal")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_operator_reads_inventory_sectors_and_sessions(self):
        sectors = self.client.get("/api/traccia/inventory/sectors", {"site_code": "JDP"})
        self.assertEqual(sectors.status_code, 200, sectors.content)
        sessions = self.client.get("/api/traccia/inventory/sessions", {"site_code": "JDP"})
        self.assertEqual(sessions.status_code, 200, sessions.content)
