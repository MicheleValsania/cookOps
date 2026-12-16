import time
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import KitchenDevice, Organization, OrganizationMembership, Site
from apps.core.services import team

Role = OrganizationMembership.Role


class KitchenPhoneTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Jardin des Pins", code="JDP")
        self.manager = self._member("chef@example.com", Role.MANAGER, "Michele", "Valsania")
        self.manager_pin = team.set_new_pin(self.manager)
        self.cook, self.cook_pin = team.create_operator(organization=self.org, first_name="Marco", last_name="Rossi")

    def _member(self, email, role, first, last):
        user = get_user_model().objects.create_user(
            username=email, email=email, password="a-secure-password-123", first_name=first, last_name=last
        )
        return OrganizationMembership.objects.create(organization=self.org, user=user, role=role)

    def _bearer(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _personal(self, membership):
        return issue_access_token(
            organization_id=self.org.id, user_id=membership.user_id, role=membership.role, kind="personal"
        )

    def _pair(self):
        self._bearer(self._personal(self.manager))
        response = self.client.post("/api/v1/kitchen/devices/", {"site_code": "JDP"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.json()["token"]

    def _identify(self, member, pin):
        return self.client.post("/api/v1/kitchen/identify", {"member_id": str(member.id), "pin": pin}, format="json")

    def test_manager_pairs_a_phone_that_only_reads(self):
        device_token = self._pair()
        self.assertTrue(device_token.startswith("kd_"))
        self.assertNotEqual(KitchenDevice.objects.get().token_hash, device_token)
        self._bearer(device_token)
        me = self.client.get("/api/v1/auth/status").json()
        self.assertEqual((me["kind"], me["role"], me["user"]), ("kitchen_device", "viewer", None))
        self.assertEqual(me["device"]["label"], "Jardin des Pins")
        self.assertEqual(self.client.get("/api/v1/sites/").status_code, status.HTTP_200_OK)
        refused = self.client.post("/api/v1/inventory/sectors/", {"site": str(self.site.id), "name": "X"}, format="json")
        self.assertEqual(refused.json()["code"], "role_forbidden")

    def test_only_people_with_their_own_account_and_a_working_role_pair(self):
        viewer = self._member("compta@example.com", Role.VIEWER, "Anne", "Compta")
        self._bearer(self._personal(viewer))
        self.assertEqual(self.client.post("/api/v1/kitchen/devices/", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        device_token = self._pair()
        self._bearer(device_token)
        self.assertEqual(self.client.post("/api/v1/kitchen/devices/", {}, format="json").status_code, status.HTTP_403_FORBIDDEN)

    def test_people_list_only_on_the_phone(self):
        self._bearer(self._personal(self.manager))
        self.assertEqual(self.client.get("/api/v1/kitchen/people").status_code, status.HTTP_403_FORBIDDEN)
        self._bearer(self._pair())
        names = [(p["first_name"], p["last_name"]) for p in self.client.get("/api/v1/kitchen/people").json()["people"]]
        self.assertEqual(names, [("Marco", "Rossi"), ("Michele", "Valsania")])

    def test_pin_opens_a_short_kitchen_session_with_the_kitchen_role(self):
        device_token = self._pair()
        self._bearer(device_token)
        response = self._identify(self.manager, self.manager_pin)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        person_token = response.json()["token"]
        self._bearer(person_token)
        me = self.client.get("/api/v1/auth/status").json()
        # A manager signing with a PIN acts as kitchen team, never as manager.
        self.assertEqual((me["kind"], me["role"], me["user"]["name"]), ("kitchen", "operator", "Michele Valsania"))
        self.assertEqual(
            self.client.post("/api/v1/inventory/sectors/", {"site": str(self.site.id), "name": "X"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        with patch("apps.core.api.authentication.time.time", return_value=time.time() + 16 * 60):
            self.assertEqual(self.client.get("/api/v1/auth/status").status_code, status.HTTP_401_UNAUTHORIZED)

    def test_wrong_pins_lock_the_person_for_a_while(self):
        self._bearer(self._pair())
        wrong = "0000" if self.cook_pin != "0000" else "1111"
        for _ in range(5):
            self.assertEqual(self._identify(self.cook, wrong).json()["code"], "pin_invalid")
        self.assertEqual(self._identify(self.cook, self.cook_pin).json()["code"], "pin_locked")
        # Another person on the same phone is not blocked.
        self.assertEqual(self._identify(self.manager, self.manager_pin).status_code, status.HTTP_200_OK)

    def test_removed_phone_and_deactivated_person_stop_at_once(self):
        device_token = self._pair()
        self._bearer(device_token)
        person_token = self._identify(self.cook, self.cook_pin).json()["token"]
        self.cook.is_active = False
        self.cook.save()
        self._bearer(person_token)
        self.assertEqual(self.client.get("/api/v1/auth/status").status_code, status.HTTP_401_UNAUTHORIZED)

        self._bearer(self._personal(self.manager))
        device_id = self.client.get("/api/v1/kitchen/devices/").json()["results"][0]["id"]
        self.assertEqual(self.client.delete(f"/api/v1/kitchen/devices/{device_id}/").status_code, status.HTTP_204_NO_CONTENT)
        self._bearer(device_token)
        self.assertEqual(self.client.get("/api/v1/auth/status").status_code, status.HTTP_401_UNAUTHORIZED)

    def test_phone_of_another_organization_sees_nobody_here(self):
        other = Organization.objects.create(name="Other", slug="other")
        user = get_user_model().objects.create_user(username="o@example.com", email="o@example.com", password="x" * 12)
        owner = OrganizationMembership.objects.create(organization=other, user=user, role=Role.OWNER)
        self._bearer(issue_access_token(organization_id=other.id, user_id=owner.user_id, role="owner", kind="personal"))
        token = self.client.post("/api/v1/kitchen/devices/", {}, format="json").json()["token"]
        self._bearer(token)
        self.assertEqual(self.client.get("/api/v1/kitchen/people").json()["people"], [])
        self.assertEqual(self._identify(self.cook, self.cook_pin).json()["code"], "pin_invalid")
