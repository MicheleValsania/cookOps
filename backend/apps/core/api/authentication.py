from django.conf import settings
from dataclasses import dataclass
import time

from rest_framework import authentication, exceptions

from apps.core.models import Organization, OrganizationMembership
from apps.core.api.tokens import read_access_token, remembered_credential_is_current
from apps.core.services import kitchen


@dataclass(frozen=True)
class CookOpsPrincipal:
    organization: Organization
    user: object | None = None
    role: str = "owner"
    kind: str = "legacy_api_key"
    # Shared kitchen phone the request comes from (device token, or a person identified on it with a PIN).
    device: object | None = None

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def organization_id(self):
        return self.organization.id

    @property
    def id(self):
        return getattr(self.user, "id", None)


class ApiKeyAuthentication(authentication.BaseAuthentication):
    header_name = "HTTP_X_API_KEY"

    @staticmethod
    def _kitchen_person(organization, membership, payload):
        """Person identified with a PIN on a kitchen phone: short session, kitchen role, phone still paired."""
        try:
            until = float(payload.get("until") or 0)
        except (TypeError, ValueError):
            until = 0
        if until < time.time():
            raise exceptions.AuthenticationFailed("Kitchen session over: type your PIN again.")
        device_id = payload.get("device_id")
        if not device_id or not kitchen.device_is_active(device_id):
            raise exceptions.AuthenticationFailed("Kitchen phone removed.")
        principal = CookOpsPrincipal(
            organization=organization,
            user=membership.user,
            role=kitchen.kitchen_role(membership.role),
            kind="kitchen",
        )
        return principal, payload

    def authenticate_header(self, request):
        return "Bearer"

    def authenticate(self, request):
        authorization = request.META.get("HTTP_AUTHORIZATION", "")
        if authorization.startswith("Bearer "):
            raw_token = authorization[7:].strip()
            if raw_token.startswith(kitchen.DEVICE_TOKEN_PREFIX):
                device = kitchen.device_for_token(raw_token)
                if not device:
                    raise exceptions.AuthenticationFailed("Kitchen phone unknown or removed.")
                # The phone alone reads: changes need a person identified with their PIN.
                principal = CookOpsPrincipal(
                    organization=device.organization, role="viewer", kind="kitchen_device", device=device
                )
                return principal, {"kind": "kitchen_device", "device_id": str(device.id)}
            payload = read_access_token(raw_token)
            if not payload:
                raise exceptions.AuthenticationFailed("Invalid or expired session.")
            try:
                organization = Organization.objects.get(
                    id=payload.get("organization_id"),
                    is_active=True,
                )
            except (Organization.DoesNotExist, ValueError, TypeError) as exc:
                raise exceptions.AuthenticationFailed("Session organization is unavailable.") from exc
            user_id = payload.get("user_id")
            if user_id:
                try:
                    membership = OrganizationMembership.objects.select_related("user").get(
                        organization=organization,
                        user_id=user_id,
                        user__is_active=True,
                        is_active=True,
                    )
                except (OrganizationMembership.DoesNotExist, ValueError, TypeError) as exc:
                    raise exceptions.AuthenticationFailed("Session membership is unavailable.") from exc
                if not remembered_credential_is_current(payload, user=membership.user):
                    raise exceptions.AuthenticationFailed("Password changed: sign in again.")
                if payload.get("kind") == "kitchen":
                    return self._kitchen_person(organization, membership, payload)
                return (
                    CookOpsPrincipal(
                        organization=organization,
                        user=membership.user,
                        role=membership.role,
                        kind="personal",
                    ),
                    payload,
                )
            if not remembered_credential_is_current(payload):
                raise exceptions.AuthenticationFailed("Password changed: sign in again.")
            return (
                CookOpsPrincipal(
                    organization=organization,
                    role=str(payload.get("role") or "viewer"),
                    kind=str(payload.get("kind") or "session"),
                ),
                payload,
            )

        api_key = request.META.get(self.header_name)
        if not api_key:
            return None

        valid_keys = set(getattr(settings, "COOKOPS_API_KEYS", []))
        if api_key not in valid_keys:
            raise exceptions.AuthenticationFailed("Invalid API key.")

        try:
            organization = Organization.objects.get(
                id=settings.DEFAULT_ORGANIZATION_ID,
                is_active=True,
            )
        except Organization.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed("Default organization is not configured.") from exc

        return (CookOpsPrincipal(organization=organization), api_key)
