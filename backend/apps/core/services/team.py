"""People of an organization: invitations, kitchen-only members, PINs and password reset links.

Two kinds of people:
- web members (owner, admin, manager, viewer) sign in with their e-mail and password; they join through
  a single-use invitation link;
- operators work only on the shared kitchen phone (Traccia): a name and a PIN, no e-mail, no password.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import default_token_generator
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.core.models import OrganizationMembership, StaffInvitation
from apps.core.services import outbound_email

Role = OrganizationMembership.Role
WEB_ROLES = {Role.OWNER, Role.ADMIN, Role.MANAGER, Role.VIEWER}
TEAM_MANAGER_ROLES = {Role.OWNER, Role.ADMIN}
MIN_PASSWORD_LENGTH = 12
OPERATOR_USERNAME_PREFIX = "kitchen-"


def can_manage_team(principal) -> bool:
    """Owners and admins manage people. The technical API key (integrations) never does."""
    return getattr(principal, "kind", "") != "legacy_api_key" and getattr(principal, "role", "") in TEAM_MANAGER_ROLES


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def clean_name(value) -> str:
    return " ".join(str(value or "").split())[:150]


def create_invitation(*, organization, email: str, first_name: str, last_name: str, role: str, invited_by=None):
    """New invitation; earlier pending invitations for the same e-mail are revoked. Returns (invitation, token)."""
    now = timezone.now()
    StaffInvitation.objects.filter(
        organization=organization, email__iexact=email, accepted_at__isnull=True, revoked_at__isnull=True
    ).update(revoked_at=now)
    token = secrets.token_urlsafe(32)
    invitation = StaffInvitation.objects.create(
        organization=organization,
        email=email,
        display_name=f"{first_name} {last_name}".strip(),
        first_name=first_name,
        last_name=last_name,
        role=role,
        token_hash=hash_token(token),
        expires_at=now + timedelta(seconds=settings.COOKOPS_INVITATION_TTL_SECONDS),
        invited_by=invited_by,
    )
    return invitation, token


def pending_invitations(organization):
    return StaffInvitation.objects.filter(
        organization=organization,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    )


def find_pending_invitation(token: str):
    token = str(token or "").strip()
    if not token:
        return None
    return (
        StaffInvitation.objects.select_related("organization")
        .filter(
            token_hash=hash_token(token),
            organization__is_active=True,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )


def _is_weak_pin(pin: str) -> bool:
    digits = [int(char) for char in pin]
    steps = {digits[index + 1] - digits[index] for index in range(len(digits) - 1)}
    return len(set(digits)) == 1 or steps in ({1}, {-1})


def generate_pin(length: int = 4) -> str:
    """Random PIN, never 0000-style repeats or 1234 / 4321 runs. Chosen by CookOps, shown once."""
    while True:
        pin = "".join(secrets.choice("0123456789") for _ in range(length))
        if not _is_weak_pin(pin):
            return pin


def set_new_pin(membership) -> str:
    pin = generate_pin()
    membership.pin_hash = make_password(pin)
    membership.pin_updated_at = timezone.now()
    membership.save(update_fields=["pin_hash", "pin_updated_at", "updated_at"])
    return pin


def create_operator(*, organization, first_name: str, last_name: str):
    """Kitchen-only member: no e-mail and no usable password, so no way to sign in on a computer."""
    user = get_user_model()(
        username=f"{OPERATOR_USERNAME_PREFIX}{uuid.uuid4().hex}",
        first_name=first_name,
        last_name=last_name,
    )
    user.set_unusable_password()
    user.save()
    membership = OrganizationMembership.objects.create(organization=organization, user=user, role=Role.OPERATOR)
    return membership, set_new_pin(membership)


def person_name(user) -> str:
    return (user.get_full_name() or user.email or user.username).strip()


def app_link(query: str) -> str:
    return f"{settings.COOKOPS_APP_URL}/?{query}"


def invitation_link(token: str) -> str:
    return app_link(f"invite={token}")


def password_reset_token(user) -> str:
    return f"{urlsafe_base64_encode(force_bytes(user.pk))}.{default_token_generator.make_token(user)}"


def password_reset_link(user) -> str:
    return app_link(f"reset={password_reset_token(user)}")


def user_for_reset_token(token: str):
    uid, _, value = str(token or "").partition(".")
    if not uid or not value:
        return None
    try:
        user = get_user_model().objects.get(pk=force_str(urlsafe_base64_decode(uid)), is_active=True)
    except (get_user_model().DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    return user if default_token_generator.check_token(user, value) else None


EMAILS = {
    "invite": {
        "it": (
            "Invito a CookOps – {organization}",
            "Buongiorno {name},\n\n{inviter} ti invita a usare CookOps per {organization}.\n"
            "Apri questo link per scegliere la tua password (valido {days} giorni, una sola volta):\n\n{link}\n\n"
            "Se non aspettavi questo messaggio, puoi ignorarlo.",
        ),
        "fr": (
            "Invitation à CookOps – {organization}",
            "Bonjour {name},\n\n{inviter} vous invite à utiliser CookOps pour {organization}.\n"
            "Ouvrez ce lien pour choisir votre mot de passe (valable {days} jours, une seule fois) :\n\n{link}\n\n"
            "Si vous n'attendiez pas ce message, vous pouvez l'ignorer.",
        ),
        "en": (
            "Invitation to CookOps – {organization}",
            "Hello {name},\n\n{inviter} invites you to use CookOps for {organization}.\n"
            "Open this link to choose your password (valid for {days} days, once only):\n\n{link}\n\n"
            "If you were not expecting this message, you can ignore it.",
        ),
    },
    "reset": {
        "it": (
            "CookOps – nuova password",
            "Buongiorno {name},\n\nPer scegliere una nuova password apri questo link (valido {hours} ore, una sola volta):\n\n"
            "{link}\n\nSe non l'hai chiesto tu, ignora questo messaggio: la password attuale non cambia.",
        ),
        "fr": (
            "CookOps – nouveau mot de passe",
            "Bonjour {name},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien (valable {hours} heures, une seule fois) :\n\n"
            "{link}\n\nSi vous n'avez rien demandé, ignorez ce message : votre mot de passe ne change pas.",
        ),
        "en": (
            "CookOps – new password",
            "Hello {name},\n\nTo choose a new password, open this link (valid for {hours} hours, once only):\n\n"
            "{link}\n\nIf you did not ask for this, ignore this message: your password stays the same.",
        ),
    },
}


def send_template(kind: str, *, lang: str, to: str, **values) -> bool:
    subject, text = EMAILS[kind].get(lang) or EMAILS[kind]["fr"]
    values.setdefault("days", settings.COOKOPS_INVITATION_TTL_SECONDS // 86400)
    values.setdefault("hours", settings.PASSWORD_RESET_TIMEOUT // 3600)
    return outbound_email.send_text_email(to=to, subject=subject.format(**values), text=text.format(**values))
