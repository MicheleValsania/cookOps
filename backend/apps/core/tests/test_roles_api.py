from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site

Role = OrganizationMembership.Role


class RoleEnforcementTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Cuisine", code="CUISINE")
        self.members = {role: self._member(role) for role in Role}

    def _member(self, role):
        email = f"{role}@example.com"
        user = get_user_model().objects.create_user(username=email, email=email, password="a-secure-password-123")
        return OrganizationMembership.objects.create(organization=self.org, user=user, role=role)

    def _as(self, role):
        membership = self.members[role]
        token = issue_access_token(
            organization_id=self.org.id, user_id=membership.user_id, role=membership.role, kind="personal"
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _create_site(self, code):
        return self.client.post("/api/v1/sites/", {"name": code, "code": code}, format="json")

    def test_everyone_reads(self):
        for role in Role:
            self._as(role)
            self.assertEqual(self.client.get("/api/v1/sites/").status_code, status.HTTP_200_OK, role)

    def test_viewer_and_operator_cannot_write(self):
        for role in (Role.VIEWER, Role.OPERATOR):
            self._as(role)
            response = self.client.post(
                "/api/v1/inventory/sectors/", {"site": str(self.site.id), "name": "Réserve"}, format="json"
            )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, role)
            self.assertEqual(response.json()["code"], "role_forbidden")

    def test_manager_works_but_does_not_manage_sites_or_organization(self):
        self._as(Role.MANAGER)
        self.assertEqual(self._create_site("BAR").json()["code"], "role_forbidden")
        self.assertEqual(
            self.client.patch(f"/api/v1/sites/{self.site.id}/", {"name": "X"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.patch("/api/v1/organization/settings", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post("/api/v1/integration/connectors/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_owner_and_admin_manage_sites(self):
        for role, code in ((Role.OWNER, "BAR"), (Role.ADMIN, "SNACK")):
            self._as(role)
            self.assertEqual(self._create_site(code).status_code, status.HTTP_201_CREATED, role)

    def test_role_change_applies_at_once(self):
        self._as(Role.MANAGER)
        manager = self.members[Role.MANAGER]
        manager.role = Role.ADMIN
        manager.save()
        # Same token, new role read from the membership.
        self.assertEqual(self._create_site("PLAGE").status_code, status.HTTP_201_CREATED)

    def test_integration_key_and_shared_access_keep_full_rights(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.assertEqual(self._create_site("KEY").status_code, status.HTTP_201_CREATED)
        token = issue_access_token(organization_id=self.org.id, role="owner", kind="legacy")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self._create_site("LEGACY").status_code, status.HTTP_201_CREATED)
