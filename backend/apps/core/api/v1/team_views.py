"""Team page (owners and admins) and the public steps of a personal account: invitation, password reset."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.client_ip import attempt_cache_key
from apps.core.api.tokens import issue_access_token
from apps.core.models import OrganizationMembership, StaffInvitation
from apps.core.services import outbound_email, team

Role = OrganizationMembership.Role
MAX_ATTEMPTS = 5
ATTEMPT_WINDOW_SECONDS = 15 * 60
WEB_ROLE_VALUES = {str(role) for role in team.WEB_ROLES}


def _error(code: str, http_status: int) -> Response:
    return Response({"code": code}, status=http_status)


def _lang(request) -> str:
    lang = str((request.data or {}).get("lang") or "fr").lower()
    return lang if lang in {"it", "fr", "en"} else "fr"


def _too_many(request, scope: str) -> tuple[str, bool]:
    key = attempt_cache_key(scope, request)
    return key, int(cache.get(key, 0) or 0) >= MAX_ATTEMPTS


def _count_failure(key: str) -> None:
    cache.set(key, int(cache.get(key, 0) or 0) + 1, timeout=ATTEMPT_WINDOW_SECONDS)


def _actor_user(request):
    return getattr(request.user, "user", None)


def _serialize_member(membership, actor_user) -> dict:
    user = membership.user
    return {
        "id": str(membership.id),
        "name": team.person_name(user) if (user.get_full_name() or user.email) else "",
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email or None,
        "role": membership.role,
        "is_active": membership.is_active,
        "kitchen_only": not user.email,
        "has_pin": bool(membership.pin_hash),
        "pin_updated_at": membership.pin_updated_at,
        "last_login": user.last_login,
        "created_at": membership.created_at,
        "is_you": bool(actor_user and actor_user.pk == user.pk),
    }


def _serialize_invitation(invitation) -> dict:
    return {
        "id": str(invitation.id),
        "email": invitation.email,
        "name": invitation.display_name,
        "first_name": invitation.first_name,
        "last_name": invitation.last_name,
        "role": invitation.role,
        "expires_at": invitation.expires_at,
        "invited_by": team.person_name(invitation.invited_by) if invitation.invited_by else None,
        "created_at": invitation.created_at,
    }


class TeamPermissionMixin:
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not team.can_manage_team(request.user):
            raise PermissionDenied("Only owners and admins manage the team.")

    def can_touch(self, request, membership) -> bool:
        """Admins manage everyone but owners; only an owner touches another owner."""
        return membership.role != Role.OWNER or request.user.role == Role.OWNER


class TeamView(TeamPermissionMixin, APIView):
    def get(self, request):
        organization = request.user.organization
        actor = _actor_user(request)
        members = (
            OrganizationMembership.objects.select_related("user")
            .filter(organization=organization)
            .order_by("-is_active", "user__first_name", "user__last_name", "user__email")
        )
        invitations = team.pending_invitations(organization).select_related("invited_by")
        return Response(
            {
                "members": [_serialize_member(item, actor) for item in members],
                "invitations": [_serialize_invitation(item) for item in invitations],
                "email_enabled": outbound_email.is_enabled(),
                "your_role": request.user.role,
                "shared_session": actor is None,
            }
        )


class TeamInvitationListView(TeamPermissionMixin, APIView):
    def post(self, request):
        payload = request.data or {}
        email = str(payload.get("email") or "").strip().lower()
        first_name = team.clean_name(payload.get("first_name") or payload.get("name"))
        last_name = team.clean_name(payload.get("last_name"))
        role = str(payload.get("role") or "")
        try:
            validate_email(email)
        except DjangoValidationError:
            return _error("invalid_email", status.HTTP_400_BAD_REQUEST)
        if role not in WEB_ROLE_VALUES:
            return _error("invalid_role", status.HTTP_400_BAD_REQUEST)
        if role == Role.OWNER and request.user.role != Role.OWNER:
            return _error("owner_only", status.HTTP_403_FORBIDDEN)
        organization = request.user.organization
        if OrganizationMembership.objects.filter(
            organization=organization, user__email__iexact=email, is_active=True
        ).exists():
            return _error("already_member", status.HTTP_409_CONFLICT)
        actor = _actor_user(request)
        invitation, token = team.create_invitation(
            organization=organization,
            email=email,
            first_name=first_name,
            last_name=last_name,
            role=role,
            invited_by=actor,
        )
        link = team.invitation_link(token)
        email_sent = team.send_template(
            "invite",
            lang=_lang(request),
            to=email,
            name=invitation.display_name or email,
            inviter=team.person_name(actor) if actor else organization.name,
            organization=organization.name,
            link=link,
        )
        return Response(
            {"invitation": _serialize_invitation(invitation), "link": link, "email_sent": email_sent},
            status=status.HTTP_201_CREATED,
        )



class TeamInvitationDetailView(TeamPermissionMixin, APIView):
    def delete(self, request, invitation_id):
        invitation = get_object_or_404(
            StaffInvitation, pk=invitation_id, organization=request.user.organization, accepted_at__isnull=True
        )
        if invitation.revoked_at is None:
            invitation.revoked_at = timezone.now()
            invitation.save(update_fields=["revoked_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamOperatorView(TeamPermissionMixin, APIView):
    def post(self, request):
        payload = request.data or {}
        first_name = team.clean_name(payload.get("first_name") or payload.get("name"))
        last_name = team.clean_name(payload.get("last_name"))
        if len(first_name) < 2:
            return _error("invalid_name", status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            membership, pin = team.create_operator(
                organization=request.user.organization, first_name=first_name, last_name=last_name
            )
        return Response(
            {"member": _serialize_member(membership, _actor_user(request)), "pin": pin},
            status=status.HTTP_201_CREATED,
        )


class TeamMemberBaseView(TeamPermissionMixin, APIView):
    def _membership(self, request, member_id):
        return get_object_or_404(
            OrganizationMembership.objects.select_related("user"),
            pk=member_id,
            organization=request.user.organization,
        )


class TeamMemberDetailView(TeamMemberBaseView):
    def patch(self, request, member_id):
        membership = self._membership(request, member_id)
        actor = _actor_user(request)
        payload = request.data or {}
        is_self = bool(actor and actor.pk == membership.user_id)
        if is_self and ("role" in payload or "is_active" in payload):
            # Nobody locks themselves out: another owner or admin changes your role.
            return _error("cannot_change_self", status.HTTP_400_BAD_REQUEST)
        if not is_self and not self.can_touch(request, membership):
            return _error("owner_only", status.HTTP_403_FORBIDDEN)
        if "first_name" in payload or "last_name" in payload:
            user = membership.user
            first_name = team.clean_name(payload.get("first_name", user.first_name))
            last_name = team.clean_name(payload.get("last_name", user.last_name))
            if len(first_name) < 1:
                return _error("invalid_name", status.HTTP_400_BAD_REQUEST)
            user.first_name, user.last_name = first_name, last_name
            user.save(update_fields=["first_name", "last_name"])
            if "role" not in payload and "is_active" not in payload:
                return Response({"member": _serialize_member(membership, actor)})
        fields = []
        if "role" in payload:
            role = str(payload.get("role") or "")
            if role not in {str(item) for item in Role}:
                return _error("invalid_role", status.HTTP_400_BAD_REQUEST)
            if role == Role.OWNER and request.user.role != Role.OWNER:
                return _error("owner_only", status.HTTP_403_FORBIDDEN)
            if role != Role.OPERATOR and not membership.user.email:
                # A kitchen-only member has no e-mail: a web role would be a role nobody can sign in with.
                return _error("needs_email", status.HTTP_400_BAD_REQUEST)
            membership.role = role
            fields.append("role")
        if "is_active" in payload:
            membership.is_active = bool(payload.get("is_active"))
            fields.append("is_active")
        if not fields:
            return _error("nothing_to_change", status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            membership.save(update_fields=[*fields, "updated_at"])
            still_owned = OrganizationMembership.objects.filter(
                organization=request.user.organization, role=Role.OWNER, is_active=True, user__is_active=True
            ).exists()
            if not still_owned:
                transaction.set_rollback(True)
                return _error("last_owner", status.HTTP_400_BAD_REQUEST)
        return Response({"member": _serialize_member(membership, actor)})


class TeamMemberPinView(TeamMemberBaseView):
    def post(self, request, member_id):
        membership = self._membership(request, member_id)
        if not self.can_touch(request, membership):
            return _error("owner_only", status.HTTP_403_FORBIDDEN)
        if not membership.is_active:
            return _error("inactive_member", status.HTTP_400_BAD_REQUEST)
        return Response({"pin": team.set_new_pin(membership)})


class TeamMemberResetLinkView(TeamMemberBaseView):
    def post(self, request, member_id):
        membership = self._membership(request, member_id)
        if not self.can_touch(request, membership):
            return _error("owner_only", status.HTTP_403_FORBIDDEN)
        user = membership.user
        if not user.email:
            return _error("needs_email", status.HTTP_400_BAD_REQUEST)
        if not membership.is_active or not user.is_active:
            return _error("inactive_member", status.HTTP_400_BAD_REQUEST)
        link = team.password_reset_link(user)
        email_sent = team.send_template("reset", lang=_lang(request), to=user.email, name=team.person_name(user), link=link)
        return Response({"link": link, "email_sent": email_sent})


class InvitationPublicView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, token):
        key, blocked = _too_many(request, "cookops-invite")
        if blocked:
            return _error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
        invitation = team.find_pending_invitation(token)
        if not invitation:
            _count_failure(key)
            return _error("invalid_invitation", status.HTTP_404_NOT_FOUND)
        return Response(
            {
                "organization": invitation.organization.name,
                "email": invitation.email,
                "name": invitation.display_name,
                "first_name": invitation.first_name,
                "last_name": invitation.last_name,
                "role": invitation.role,
                "account_exists": get_user_model().objects.filter(email__iexact=invitation.email).exists(),
            }
        )


class InvitationAcceptView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        key, blocked = _too_many(request, "cookops-invite")
        if blocked:
            return _error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
        payload = request.data or {}
        password = str(payload.get("password") or "")
        first_name = team.clean_name(payload.get("first_name"))
        last_name = team.clean_name(payload.get("last_name"))
        if not first_name and payload.get("name"):
            # Older form: one field, kept as typed.
            first_name, _, last_name = team.clean_name(payload.get("name")).partition(" ")
        User = get_user_model()
        with transaction.atomic():
            invitation = team.find_pending_invitation(payload.get("token"))
            if invitation:
                invitation = StaffInvitation.objects.select_for_update().get(pk=invitation.pk)
            if not invitation or invitation.accepted_at or invitation.revoked_at:
                _count_failure(key)
                return _error("invalid_invitation", status.HTTP_404_NOT_FOUND)
            user = User.objects.filter(email__iexact=invitation.email).first()
            if user:
                # Existing account (e.g. member of another organization): its own password proves it is theirs.
                if not user.is_active or not user.check_password(password):
                    _count_failure(key)
                    return _error("invalid_credentials", status.HTTP_401_UNAUTHORIZED)
            else:
                if len(password) < team.MIN_PASSWORD_LENGTH or not first_name or not last_name:
                    return _error("invalid_registration", status.HTTP_400_BAD_REQUEST)
                user = User.objects.create_user(
                    username=invitation.email,
                    email=invitation.email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                )
            membership, _created = OrganizationMembership.objects.get_or_create(
                organization=invitation.organization, user=user, defaults={"role": invitation.role}
            )
            membership.role = invitation.role
            membership.is_active = True
            membership.save(update_fields=["role", "is_active", "updated_at"])
            invitation.accepted_at = timezone.now()
            invitation.accepted_by = user
            invitation.save(update_fields=["accepted_at", "accepted_by"])
        cache.delete(key)
        organization = invitation.organization
        token = issue_access_token(
            organization_id=organization.id, user_id=user.id, role=membership.role, kind="personal"
        )
        return Response(
            {
                "token": token,
                "expires_in": settings.COOKOPS_SESSION_TTL_SECONDS,
                "organization": {"id": str(organization.id), "name": organization.name, "slug": organization.slug},
                "user": {"id": user.id, "email": user.email, "name": user.get_full_name(), "role": membership.role},
            },
            status=status.HTTP_201_CREATED,
        )


class PasswordForgotView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        key, blocked = _too_many(request, "cookops-forgot")
        if blocked:
            return _error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
        # Every request counts: the answer is the same whether the account exists or not.
        _count_failure(key)
        email = str((request.data or {}).get("email") or "").strip().lower()
        enabled = outbound_email.is_enabled()
        if enabled and email:
            user = get_user_model().objects.filter(email__iexact=email, is_active=True).first()
            if user and OrganizationMembership.objects.filter(user=user, is_active=True).exists():
                team.send_template(
                    "reset", lang=_lang(request), to=user.email, name=team.person_name(user),
                    link=team.password_reset_link(user),
                )
        return Response({"email_enabled": enabled})


class PasswordResetView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        key, blocked = _too_many(request, "cookops-reset")
        if blocked:
            return _error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
        payload = request.data or {}
        user = team.user_for_reset_token(payload.get("token"))
        if not user:
            _count_failure(key)
            return _error("invalid_reset_link", status.HTTP_400_BAD_REQUEST)
        password = str(payload.get("password") or "")
        if len(password) < team.MIN_PASSWORD_LENGTH:
            return _error("invalid_password", status.HTTP_400_BAD_REQUEST)
        user.set_password(password)
        user.save(update_fields=["password"])
        cache.delete(key)
        return Response({"email": user.email})
