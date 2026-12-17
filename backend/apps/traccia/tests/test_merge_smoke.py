from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site


class MergedKitchenAppSmokeTests(APITestCase):
    """The kitchen endpoints answer under /api/traccia/ with the CookOps session (identity, roles, sites)."""

    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Jardin des Pins", code="JDP")
        self.other_site = Site.objects.create(
            organization=Organization.objects.create(name="Other", slug="other"), name="X", code="JDP2"
        )

    def _as(self, role, first="Marco", last="Rossi"):
        email = f"{role}@example.com"
        user = get_user_model().objects.create_user(username=email, email=email, password="x" * 12, first_name=first, last_name=last)
        OrganizationMembership.objects.create(organization=self.org, user=user, role=role)
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role=role, kind="personal")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return user

    def test_me_lists_the_organization_sites_with_the_kitchen_role(self):
        self._as("operator")
        body = self.client.get("/api/traccia/auth/me").json()
        self.assertIn({"site_code": "JDP", "site_name": "Jardin des Pins", "role": "OPERATOR"}, body["memberships"])
        self.assertNotIn("JDP2", {row["site_code"] for row in body["memberships"]})

    def test_requires_a_session(self):
        self.assertEqual(self.client.get("/api/traccia/auth/me").status_code, 401)

    def test_oil_check_records_the_person_and_opens_a_non_conformity(self):
        self._as("manager", "Michele", "Valsania")
        point = self.client.post("/api/traccia/v1/haccp/control-points/", {"site": "JDP", "kind": "oil", "name": "Friteuse 1"}, format="json")
        self.assertEqual(point.status_code, 201, point.content)
        self._as("operator")
        record = self.client.post(
            "/api/traccia/v1/haccp/controls/",
            {"site": "JDP", "control_point": point.json()["id"], "result": {"level": "red", "action": "none"}},
            format="json",
        )
        self.assertEqual(record.status_code, 201, record.content)
        self.assertEqual((record.json()["outcome"], record.json()["completed_by_name"]), ("nonconform", "Marco Rossi"))
        ncs = self.client.get("/api/traccia/v1/haccp/non-conformities/?site=JDP").json()["results"]
        self.assertEqual(len(ncs), 1)

    def test_viewer_reads_but_does_not_write(self):
        self._as("viewer")
        self.assertEqual(self.client.get("/api/traccia/v1/haccp/schedules/?site=JDP").status_code, 200)
        refused = self.client.post("/api/traccia/v1/haccp/non-conformities/", {"site": "JDP", "title": "X"}, format="json")
        self.assertEqual(refused.status_code, 403)

    def test_site_of_another_organization_is_invisible(self):
        self._as("manager")
        response = self.client.get("/api/traccia/v1/haccp/schedules/?site=JDP2")
        self.assertIn(response.status_code, (400, 403, 404))
