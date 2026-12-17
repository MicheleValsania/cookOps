"""Who may do what in the kitchen app, from the CookOps session.

The ported Traccia code reasons with kitchen roles (ADMIN, MANAGER, CHEF, OPERATOR, AUDITOR). They are now
derived from the CookOps role of the request (apps.core.api.authentication.CookOpsPrincipal): one identity,
one list of sites, checked on every request. `actor()` is the Django user to store in created_by,
completed_by…; it is None for the shared historic access, the integration key and a kitchen phone alone.
"""

from __future__ import annotations

from .models import MembershipRole

ROLE_FROM_COOKOPS = {
    "owner": MembershipRole.ADMIN,
    "admin": MembershipRole.ADMIN,
    "manager": MembershipRole.MANAGER,
    "operator": MembershipRole.OPERATOR,
    "viewer": MembershipRole.AUDITOR,
}


def is_authenticated(request) -> bool:
    return bool(getattr(request, "auth", None)) and getattr(getattr(request, "user", None), "organization", None) is not None


def organization_id(request):
    organization = getattr(getattr(request, "user", None), "organization", None)
    return organization.id if organization is not None else None


def actor(request):
    """The person behind the request, as a Django user (or None)."""
    return getattr(getattr(request, "user", None), "user", None)


def is_integration(request) -> bool:
    """CookOps itself (in-process calls from its HACCP screens) or its technical key: trusted, like the former
    Traccia internal key. The person's role was checked by the CookOps view that made the call."""
    return getattr(getattr(request, "user", None), "kind", "") in {"legacy_api_key", "internal"}


def kitchen_role(principal, site=None) -> str | None:
    organization = getattr(principal, "organization", None)
    if organization is None:
        return None
    if site is not None and site.organization_id != organization.id:
        return None
    return ROLE_FROM_COOKOPS.get(str(getattr(principal, "role", "") or ""), None)


def actor_label(request) -> str:
    user = actor(request)
    if user is None:
        return ""
    return (user.get_full_name() or user.email or user.username or "").strip()
