from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, StaffInvitation
from apps.core.services import team

Role = OrganizationMembership.Role
PASSWORD = "a-secure-password-123"


class TeamTestBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.other_org = Organization.objects.create(name="Other", slug="other")
        self.owner = self._member("owner@example.com", Role.OWNER)
        self.admin = self._member("admin@example.com", Role.ADMIN)
        self.manager = self._member("manager@example.com", Role.MANAGER)

    def _member(self, email, role, organization=None):
        user = get_user_model().objects.create_user(
            username=email, email=email, password=PASSWORD, first_name=email.split("@")[0].title()
        )
        return OrganizationMembership.objects.create(organization=organization or self.org, user=user, role=role)

    def _as(self, membership=None, *, legacy=False):
        if legacy:
            token = issue_access_token(organization_id=self.org.id, role="owner", kind="legacy")
        else:
            token = issue_access_token(
                organization_id=membership.organization_id, user_id=membership.user_id, role=membership.role, kind="personal"
            )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _invite(self, email="new@example.com", role="manager", name="Nuovo Cuoco"):
        return self.client.post("/api/v1/team/invitations/", {"email": email, "role": role, "name": name}, format="json")


class TeamApiTests(TeamTestBase):
    # --- who can manage the team -------------------------------------------------------------------------

    def test_only_owner_and_admin_see_the_team(self):
        self._as(self.manager)
        self.assertEqual(self.client.get("/api/v1/team/").status_code, status.HTTP_403_FORBIDDEN)
        self._as(self.admin)
        response = self.client.get("/api/v1/team/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        emails = {row["email"] for row in response.json()["members"]}
        self.assertEqual(emails, {"owner@example.com", "admin@example.com", "manager@example.com"})

    def test_integration_api_key_cannot_manage_the_team(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.assertEqual(self.client.get("/api/v1/team/").status_code, status.HTTP_403_FORBIDDEN)

    def test_shared_historic_session_can_invite_the_first_personal_owner(self):
        self._as(legacy=True)
        response = self._invite("chef@example.com", "owner", "Chef")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(self.client.get("/api/v1/team/").json()["shared_session"])

    def test_team_never_lists_another_organization(self):
        self._member("stranger@example.com", Role.OWNER, organization=self.other_org)
        self._as(self.owner)
        emails = {row["email"] for row in self.client.get("/api/v1/team/").json()["members"]}
        self.assertNotIn("stranger@example.com", emails)

    # --- invitations ---------------------------------------------------------------------------------------

    def test_invitation_link_is_single_use_and_opens_a_personal_session(self):
        self._as(self.owner)
        created = self._invite()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertFalse(created.json()["email_sent"])
        token = created.json()["link"].split("invite=", 1)[1]
        stored = StaffInvitation.objects.get()
        self.assertNotEqual(stored.token_hash, token)  # only the hash is stored

        self.client.credentials()
        info = self.client.get(f"/api/v1/auth/invitations/{token}")
        self.assertEqual(info.status_code, status.HTTP_200_OK)
        self.assertEqual(info.json()["email"], "new@example.com")
        self.assertFalse(info.json()["account_exists"])

        accepted = self.client.post(
            "/api/v1/auth/invitations/accept", {"token": token, "password": PASSWORD, "name": "Nuovo Cuoco"}, format="json"
        )
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED)
        membership = OrganizationMembership.objects.get(user__email="new@example.com")
        self.assertEqual(membership.role, Role.MANAGER)
        self.assertEqual(membership.user.get_full_name(), "Nuovo Cuoco")

        again = self.client.post("/api/v1/auth/invitations/accept", {"token": token, "password": PASSWORD}, format="json")
        self.assertEqual(again.status_code, status.HTTP_404_NOT_FOUND)

        login = self.client.post("/api/v1/auth/login", {"email": "new@example.com", "password": PASSWORD}, format="json")
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertEqual(login.json()["user"]["role"], "manager")

    def test_existing_account_joins_with_its_own_password(self):
        stranger = self._member("stranger@example.com", Role.OWNER, organization=self.other_org)
        self._as(self.owner)
        token = self._invite("stranger@example.com", "viewer").json()["link"].split("invite=", 1)[1]
        self.client.credentials()
        wrong = self.client.post("/api/v1/auth/invitations/accept", {"token": token, "password": "nope"}, format="json")
        self.assertEqual(wrong.status_code, status.HTTP_401_UNAUTHORIZED)
        ok = self.client.post("/api/v1/auth/invitations/accept", {"token": token, "password": PASSWORD}, format="json")
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            OrganizationMembership.objects.filter(organization=self.org, user=stranger.user, role=Role.VIEWER).exists()
        )

    def test_new_invitation_replaces_the_previous_one_and_revoke_works(self):
        self._as(self.owner)
        first = self._invite().json()
        second = self._invite().json()
        self.assertEqual(len(self.client.get("/api/v1/team/").json()["invitations"]), 1)
        self.client.credentials()
        old_token = first["link"].split("invite=", 1)[1]
        self.assertEqual(self.client.get(f"/api/v1/auth/invitations/{old_token}").status_code, status.HTTP_404_NOT_FOUND)

        self._as(self.owner)
        revoked = self.client.delete(f"/api/v1/team/invitations/{second['invitation']['id']}/")
        self.assertEqual(revoked.status_code, status.HTTP_204_NO_CONTENT)
        self.client.credentials()
        new_token = second["link"].split("invite=", 1)[1]
        self.assertEqual(self.client.get(f"/api/v1/auth/invitations/{new_token}").status_code, status.HTTP_404_NOT_FOUND)

    def test_invitation_rules(self):
        self._as(self.admin)
        self.assertEqual(self._invite(role="owner").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self._invite(role="operator").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._invite(email="not-an-email").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._invite(email="manager@example.com").status_code, status.HTTP_409_CONFLICT)

    @override_settings(COOKOPS_EMAIL_FROM="CookOps <no-reply@example.com>", COOKOPS_RESEND_API_KEY="re_test")
    def test_invitation_is_emailed_when_sending_is_configured(self):
        self._as(self.owner)
        with patch("apps.core.services.outbound_email.send_text_email", return_value=True) as sent:
            response = self.client.post(
                "/api/v1/team/invitations/",
                {"email": "new@example.com", "role": "viewer", "name": "Compta", "lang": "it"},
                format="json",
            )
        self.assertTrue(response.json()["email_sent"])
        kwargs = sent.call_args.kwargs
        self.assertEqual(kwargs["to"], "new@example.com")
        self.assertIn(response.json()["link"], kwargs["text"])
        self.assertIn("Invito", kwargs["subject"])

    # --- kitchen-only members and PIN --------------------------------------------------------------------

    def test_operator_has_a_pin_but_no_way_to_sign_in_on_a_computer(self):
        self._as(self.manager)
        self.assertEqual(
            self.client.post("/api/v1/team/operators/", {"name": "Marco"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self._as(self.admin)
        response = self.client.post("/api/v1/team/operators/", {"name": "  Marco   Rossi "}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        pin = response.json()["pin"]
        self.assertRegex(pin, r"^\d{4}$")
        member = OrganizationMembership.objects.get(pk=response.json()["member"]["id"])
        self.assertEqual(member.role, Role.OPERATOR)
        self.assertEqual(member.user.get_full_name(), "Marco Rossi")
        self.assertFalse(member.user.has_usable_password())
        self.assertTrue(check_password(pin, member.pin_hash))
        self.assertNotEqual(member.pin_hash, pin)
        self.assertTrue(response.json()["member"]["kitchen_only"])

        new_pin = self.client.post(f"/api/v1/team/members/{member.id}/pin").json()["pin"]
        member.refresh_from_db()
        self.assertTrue(check_password(new_pin, member.pin_hash))

        promoted = self.client.patch(f"/api/v1/team/members/{member.id}/", {"role": "manager"}, format="json")
        self.assertEqual(promoted.json()["code"], "needs_email")

    def test_generated_pins_are_never_trivial(self):
        for pin in ("0000", "1111", "1234", "4321", "6789"):
            self.assertTrue(team._is_weak_pin(pin))
        self.assertFalse(team._is_weak_pin("1357"))
        for _ in range(200):
            self.assertFalse(team._is_weak_pin(team.generate_pin()))

    # --- roles and deactivation --------------------------------------------------------------------------

    def test_admin_cannot_touch_owners_and_nobody_changes_themselves(self):
        self._as(self.admin)
        to_owner = self.client.patch(f"/api/v1/team/members/{self.owner.id}/", {"is_active": False}, format="json")
        self.assertEqual(to_owner.status_code, status.HTTP_403_FORBIDDEN)
        promote = self.client.patch(f"/api/v1/team/members/{self.manager.id}/", {"role": "owner"}, format="json")
        self.assertEqual(promote.status_code, status.HTTP_403_FORBIDDEN)
        self_change = self.client.patch(f"/api/v1/team/members/{self.admin.id}/", {"role": "viewer"}, format="json")
        self.assertEqual(self_change.json()["code"], "cannot_change_self")

    def test_the_last_owner_stays(self):
        self._as(legacy=True)
        response = self.client.patch(f"/api/v1/team/members/{self.owner.id}/", {"role": "admin"}, format="json")
        self.assertEqual(response.json()["code"], "last_owner")
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.role, Role.OWNER)

    def test_deactivated_member_loses_access_immediately_and_keeps_history(self):
        self._as(self.manager)
        self.assertEqual(self.client.get("/api/v1/sites/").status_code, status.HTTP_200_OK)
        manager_token = self.client._credentials["HTTP_AUTHORIZATION"]
        self._as(self.owner)
        response = self.client.patch(f"/api/v1/team/members/{self.manager.id}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=manager_token)
        self.assertEqual(self.client.get("/api/v1/sites/").status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(get_user_model().objects.filter(pk=self.manager.user_id).exists())

    # --- password reset ----------------------------------------------------------------------------------

    def test_reset_link_from_the_team_page_sets_a_new_password_once(self):
        self._as(self.owner)
        link = self.client.post(f"/api/v1/team/members/{self.manager.id}/reset-link").json()["link"]
        token = link.split("reset=", 1)[1]
        self.client.credentials()
        short = self.client.post("/api/v1/auth/password/reset", {"token": token, "password": "short"}, format="json")
        self.assertEqual(short.json()["code"], "invalid_password")
        done = self.client.post("/api/v1/auth/password/reset", {"token": token, "password": "brand-new-password-1"}, format="json")
        self.assertEqual(done.status_code, status.HTTP_200_OK)
        reused = self.client.post("/api/v1/auth/password/reset", {"token": token, "password": "another-password-12"}, format="json")
        self.assertEqual(reused.json()["code"], "invalid_reset_link")
        login = self.client.post(
            "/api/v1/auth/login", {"email": "manager@example.com", "password": "brand-new-password-1"}, format="json"
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)

    def test_forgot_password_answers_the_same_for_unknown_accounts(self):
        with patch("apps.core.services.outbound_email.send_text_email") as sent:
            known = self.client.post("/api/v1/auth/password/forgot", {"email": "manager@example.com"}, format="json")
            unknown = self.client.post("/api/v1/auth/password/forgot", {"email": "nobody@example.com"}, format="json")
        self.assertEqual(known.json(), unknown.json())
        sent.assert_not_called()  # sending is not configured in tests

    @override_settings(COOKOPS_EMAIL_FROM="CookOps <no-reply@example.com>", COOKOPS_RESEND_API_KEY="re_test")
    def test_forgot_password_emails_only_existing_members(self):
        with patch("apps.core.services.outbound_email.send_text_email", return_value=True) as sent:
            self.client.post("/api/v1/auth/password/forgot", {"email": "nobody@example.com"}, format="json")
            sent.assert_not_called()
            self.client.post("/api/v1/auth/password/forgot", {"email": "Manager@Example.com", "lang": "fr"}, format="json")
        self.assertEqual(sent.call_args.kwargs["to"], "manager@example.com")
        self.assertIn("reset=", sent.call_args.kwargs["text"])


class TeamNameTests(TeamTestBase):
    def test_first_and_last_name_are_kept_apart(self):
        self._as(self.owner)
        created = self.client.post(
            "/api/v1/team/invitations/",
            {"email": "jp@example.com", "role": "manager", "first_name": "Jean Pierre", "last_name": "Dupont"},
            format="json",
        )
        token = created.json()["link"].split("invite=", 1)[1]
        self.client.credentials()
        info = self.client.get(f"/api/v1/auth/invitations/{token}").json()
        self.assertEqual((info["first_name"], info["last_name"]), ("Jean Pierre", "Dupont"))
        missing = self.client.post(
            "/api/v1/auth/invitations/accept", {"token": token, "password": PASSWORD, "first_name": "Jean Pierre"}, format="json"
        )
        self.assertEqual(missing.json()["code"], "invalid_registration")
        self.client.post(
            "/api/v1/auth/invitations/accept",
            {"token": token, "password": PASSWORD, "first_name": "Jean Pierre", "last_name": "Dupont"},
            format="json",
        )
        user = get_user_model().objects.get(email="jp@example.com")
        self.assertEqual((user.first_name, user.last_name), ("Jean Pierre", "Dupont"))

    def test_people_fix_their_own_name_but_not_their_role(self):
        self._as(self.manager)
        response = self.client.patch(
            f"/api/v1/team/members/{self.manager.id}/", {"first_name": "Michele", "last_name": "Valsania"}, format="json"
        )
        # The team page is for owners and admins: a manager cannot open it.
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self._as(self.owner)
        renamed = self.client.patch(
            f"/api/v1/team/members/{self.owner.id}/", {"first_name": "Michele", "last_name": "Valsania"}, format="json"
        )
        self.assertEqual(renamed.status_code, status.HTTP_200_OK)
        self.assertEqual(renamed.json()["member"]["name"], "Michele Valsania")
        role = self.client.patch(f"/api/v1/team/members/{self.owner.id}/", {"role": "admin"}, format="json")
        self.assertEqual(role.json()["code"], "cannot_change_self")

    def test_operator_with_first_and_last_name(self):
        self._as(self.admin)
        response = self.client.post("/api/v1/team/operators/", {"first_name": "Marco", "last_name": "Rossi"}, format="json")
        member = response.json()["member"]
        self.assertEqual((member["first_name"], member["last_name"], member["name"]), ("Marco", "Rossi", "Marco Rossi"))
