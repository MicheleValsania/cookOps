"""Shared kitchen phone: pairing, the people who can sign on it, and PIN identification.

- The phone holds a device token ("kd_…"): it reads, and lists the people who have a PIN.
- A person taps their name and types their PIN: CookOps returns a short personal session, limited to
  the kitchen role, that Traccia uses for the change (so "Validé par" carries the real name).
- Wrong PINs are counted per phone and per person: after MAX_PIN_ERRORS the person waits LOCK_SECONDS.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.utils import timezone

from apps.core.models import KitchenDevice, OrganizationMembership
from apps.core.services.team import hash_token

DEVICE_TOKEN_PREFIX = "kd_"
PERSON_SESSION_SECONDS = 15 * 60
MAX_PIN_ERRORS = 5
MAX_DEVICE_PIN_ERRORS = 20
LOCK_SECONDS = 15 * 60
TOUCH_EVERY = timedelta(minutes=10)


def pair_device(*, organization, site, label: str, created_by=None):
    token = f"{DEVICE_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    device = KitchenDevice.objects.create(
        organization=organization, site=site, label=label, token_hash=hash_token(token), created_by=created_by
    )
    return device, token


def device_for_token(token: str):
    if not str(token or "").startswith(DEVICE_TOKEN_PREFIX):
        return None
    device = (
        KitchenDevice.objects.select_related("organization", "site")
        .filter(token_hash=hash_token(token), revoked_at__isnull=True, organization__is_active=True)
        .first()
    )
    if device and (device.last_used_at is None or timezone.now() - device.last_used_at > TOUCH_EVERY):
        KitchenDevice.objects.filter(pk=device.pk).update(last_used_at=timezone.now())
    return device


def device_is_active(device_id) -> bool:
    return KitchenDevice.objects.filter(pk=device_id, revoked_at__isnull=True).exists()


def kitchen_role(membership_role: str) -> str:
    """A PIN is a weak secret: on the kitchen phone everybody acts with the kitchen role, never more."""
    return OrganizationMembership.Role.VIEWER if membership_role == OrganizationMembership.Role.VIEWER else OrganizationMembership.Role.OPERATOR


def people_with_pin(organization):
    return (
        OrganizationMembership.objects.select_related("user")
        .filter(organization=organization, is_active=True, user__is_active=True)
        .exclude(pin_hash="")
        .order_by("user__first_name", "user__last_name")
    )


class PinRefused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def identify(device, member_id, pin: str):
    """Return the membership whose PIN matches, or raise PinRefused(code)."""
    member_key = f"kitchen-pin:{device.id}:{member_id}"
    device_key = f"kitchen-pin:{device.id}"
    if int(cache.get(member_key, 0) or 0) >= MAX_PIN_ERRORS or int(cache.get(device_key, 0) or 0) >= MAX_DEVICE_PIN_ERRORS:
        raise PinRefused("pin_locked")
    membership = people_with_pin(device.organization).filter(pk=member_id).first() if member_id else None
    if not membership or not check_password(str(pin or ""), membership.pin_hash):
        for key in (member_key, device_key):
            cache.set(key, int(cache.get(key, 0) or 0) + 1, timeout=LOCK_SECONDS)
        raise PinRefused("pin_invalid")
    cache.delete(member_key)
    return membership
