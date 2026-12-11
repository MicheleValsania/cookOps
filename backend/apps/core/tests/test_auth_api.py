from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.models import OrganizationMembership


class AuthApiTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_login_issues_a_bearer_session_for_legacy_password(self):
        response = self.client.post(
            "/api/v1/auth/login",
            {"password": "dev-api-key"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.json()["token"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['token']}")
        status_response = self.client.get("/api/v1/auth/status")
        self.assertEqual(status_response.status_code, status.HTTP_200_OK)
        self.assertEqual(status_response.json()["organization"]["slug"], "chefside-france")

    @override_settings(COOKOPS_LEGACY_PASSWORDS=["cuisine-2026"])
    def test_dedicated_legacy_password_replaces_api_keys_for_people(self):
        api_key_as_password = self.client.post("/api/v1/auth/login", {"password": "dev-api-key"}, format="json")
        self.assertEqual(api_key_as_password.status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.client.post("/api/v1/auth/login", {"password": "cuisine-2026"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # The technical key keeps working for integrations (X-API-Key header).
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.assertEqual(self.client.get("/api/v1/sites/").status_code, status.HTTP_200_OK)

    def test_empty_password_is_rejected(self):
        response = self.client.post("/api/v1/auth/login", {"password": ""}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_rejects_invalid_password(self):
        response = self.client.post(
            "/api/v1/auth/login",
            {"password": "wrong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_bearer_token_is_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-token")

        response = self.client.get("/api/v1/sites/")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_is_rate_limited_after_repeated_failures(self):
        for _ in range(5):
            response = self.client.post(
                "/api/v1/auth/login",
                {"password": "wrong-password"},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        blocked = self.client.post(
            "/api/v1/auth/login",
            {"password": "dev-api-key"},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_login_rate_limit_ignores_client_supplied_forwarded_for(self):
        # Changing X-Forwarded-For at every attempt must not reset the counter.
        for attempt in range(5):
            self.client.post(
                "/api/v1/auth/login",
                {"password": "wrong-password"},
                format="json",
                HTTP_X_FORWARDED_FOR=f"203.0.113.{attempt}",
                HTTP_X_REAL_IP="198.51.100.7",
            )

        blocked = self.client.post(
            "/api/v1/auth/login",
            {"password": "dev-api-key"},
            format="json",
            HTTP_X_FORWARDED_FOR="203.0.113.99",
            HTTP_X_REAL_IP="198.51.100.7",
        )
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_login_rate_limit_is_per_client_address(self):
        for _ in range(5):
            self.client.post(
                "/api/v1/auth/login",
                {"password": "wrong-password"},
                format="json",
                HTTP_X_REAL_IP="198.51.100.7",
            )

        other_client = self.client.post(
            "/api/v1/auth/login",
            {"password": "dev-api-key"},
            format="json",
            HTTP_X_REAL_IP="198.51.100.8",
        )
        self.assertEqual(other_client.status_code, status.HTTP_200_OK)

    def test_auth_options_are_public_and_fail_closed_for_registration(self):
        response = self.client.get("/api/v1/auth/options")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.json()["registration_enabled"])
        self.assertTrue(response.json()["legacy_login_enabled"])

    @override_settings(
        COOKOPS_REGISTRATION_ENABLED=True,
        COOKOPS_REGISTRATION_INVITE_CODE="invite-test-code",
    )
    def test_registration_creates_an_isolated_organization_and_personal_session(self):
        response = self.client.post(
            "/api/v1/auth/register",
            {
                "email": "owner@example.com",
                "password": "a-secure-password-123",
                "display_name": "Test Owner",
                "organization_name": "Test Restaurant",
                "invite_code": "invite-test-code",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        payload = response.json()
        self.assertEqual(payload["organization"]["name"], "Test Restaurant")
        self.assertEqual(payload["user"]["email"], "owner@example.com")
        membership = OrganizationMembership.objects.get(user__email="owner@example.com")
        self.assertEqual(str(membership.organization_id), payload["organization"]["id"])

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {payload['token']}")
        sites = self.client.get("/api/v1/sites/")
        self.assertEqual(sites.status_code, status.HTTP_200_OK)
        self.assertEqual(sites.json(), [])

    @override_settings(
        COOKOPS_REGISTRATION_ENABLED=True,
        COOKOPS_REGISTRATION_INVITE_CODE="invite-test-code",
    )
    def test_registration_rejects_invalid_invite_and_duplicate_account(self):
        registration = {
            "email": "owner@example.com",
            "password": "a-secure-password-123",
            "display_name": "Test Owner",
            "organization_name": "Test Restaurant",
            "invite_code": "wrong-code",
        }
        invalid = self.client.post("/api/v1/auth/register", registration, format="json")
        self.assertEqual(invalid.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(invalid.json()["code"], "invalid_invite")

        registration["invite_code"] = "invite-test-code"
        created = self.client.post("/api/v1/auth/register", registration, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        duplicate = self.client.post("/api/v1/auth/register", registration, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)

    def test_personal_login_uses_membership_and_revocation_invalidates_token(self):
        user = get_user_model().objects.create_user(
            username="member@example.com",
            email="member@example.com",
            password="a-secure-password-123",
        )
        membership = OrganizationMembership.objects.create(
            organization_id="00000000-0000-4000-8000-000000000001",
            user=user,
            role=OrganizationMembership.Role.MANAGER,
        )

        response = self.client.post(
            "/api/v1/auth/login",
            {"email": "member@example.com", "password": "a-secure-password-123"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["user"]["role"], "manager")

        token = response.json()["token"]
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        revoked = self.client.get("/api/v1/auth/status")
        self.assertEqual(revoked.status_code, status.HTTP_401_UNAUTHORIZED)


class RememberedDeviceSessionTests(APITestCase):
    """"Stay signed in on this device": long sessions that die when the password changes."""

    NINE_HOURS = 9 * 3600

    def setUp(self):
        cache.clear()
        self.now = 1_800_000_000.0

    def _clock(self):
        return patch("django.core.signing.time.time", side_effect=lambda: self.now)

    def _login(self, **body):
        with self._clock():
            return self.client.post("/api/v1/auth/login", body, format="json")

    def _status(self, token: str):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        with self._clock():
            return self.client.get("/api/v1/auth/status")

    @override_settings(COOKOPS_LEGACY_PASSWORDS=["cuisine-2026"])
    def test_remembered_session_outlives_the_normal_session(self):
        normal = self._login(password="cuisine-2026").json()
        remembered = self._login(password="cuisine-2026", remember=True).json()
        self.assertEqual(normal["expires_in"], 8 * 3600)
        self.assertEqual(remembered["expires_in"], 30 * 24 * 3600)
        self.assertTrue(remembered["remember"])

        self.now += self.NINE_HOURS
        self.assertEqual(self._status(normal["token"]).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self._status(remembered["token"]).status_code, status.HTTP_200_OK)

        self.now += 31 * 24 * 3600
        self.assertEqual(self._status(remembered["token"]).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_remembered_shared_session_is_revoked_when_the_shared_password_changes(self):
        with override_settings(COOKOPS_LEGACY_PASSWORDS=["cuisine-2026"]):
            token = self._login(password="cuisine-2026", remember=True).json()["token"]
            self.assertEqual(self._status(token).status_code, status.HTTP_200_OK)
        with override_settings(COOKOPS_LEGACY_PASSWORDS=["cuisine-2027"]):
            self.assertEqual(self._status(token).status_code, status.HTTP_401_UNAUTHORIZED)
        # Keeping the old value next to a new one keeps existing devices signed in.
        with override_settings(COOKOPS_LEGACY_PASSWORDS=["cuisine-2027", "cuisine-2026"]):
            self.assertEqual(self._status(token).status_code, status.HTTP_200_OK)

    def test_remembered_personal_session_is_revoked_when_the_user_password_changes(self):
        user = get_user_model().objects.create_user(
            username="chef@example.com", email="chef@example.com", password="first-password-123"
        )
        OrganizationMembership.objects.create(
            organization_id=settings.DEFAULT_ORGANIZATION_ID, user=user, role=OrganizationMembership.Role.MANAGER
        )
        token = self._login(email="chef@example.com", password="first-password-123", remember=True).json()["token"]
        self.assertEqual(self._status(token).status_code, status.HTTP_200_OK)

        user.set_password("second-password-456")
        user.save()
        self.assertEqual(self._status(token).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_tampered_token_is_rejected(self):
        token = self._login(password="dev-api-key", remember=True).json()["token"]
        tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
        self.assertEqual(self._status(tampered).status_code, status.HTTP_401_UNAUTHORIZED)
