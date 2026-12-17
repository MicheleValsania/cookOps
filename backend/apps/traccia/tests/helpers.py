"""Test helpers for the ported kitchen tests: CookOps identity instead of Traccia's own memberships."""

from django.conf import settings

from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership
from apps.traccia.models import MembershipRole

COOKOPS_ROLE = {
    MembershipRole.ADMIN: "admin",
    MembershipRole.MANAGER: "manager",
    MembershipRole.CHEF: "manager",
    MembershipRole.OPERATOR: "operator",
    MembershipRole.AUDITOR: "viewer",
}


def default_organization():
    """The organization the CookOps integration key (X-API-Key) is bound to."""
    return Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)


def grant(user, site, role):
    """Former Traccia site membership -> CookOps membership of the site's organization."""
    membership, _ = OrganizationMembership.objects.update_or_create(
        organization=site.organization, user=user, defaults={"role": COOKOPS_ROLE[role], "is_active": True}
    )
    return membership


def login(client, user):
    """Sign the test client in as this user (CookOps personal session of their first organization)."""
    client.credentials()
    if user is None:
        return
    membership = OrganizationMembership.objects.filter(user=user, is_active=True).first()
    if membership is None:
        # A user without membership: a session on a fresh organization that sees nothing.
        organization = Organization.objects.create(name=f"Empty {user.pk}", slug=f"empty-{user.pk}")
        membership = OrganizationMembership.objects.create(organization=organization, user=user, role="viewer")
    token = issue_access_token(
        organization_id=membership.organization_id, user_id=user.id, role=membership.role, kind="personal"
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
