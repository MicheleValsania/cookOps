import uuid

from django.conf import settings
from django.db import models


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)
    # Working preferences of the organization (see apps/core/org_settings.py for the allowed keys).
    settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_organization"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class OrganizationMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "owner"
        ADMIN = "admin", "admin"
        MANAGER = "manager", "manager"
        OPERATOR = "operator", "operator"
        VIEWER = "viewer", "viewer"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cookops_memberships")
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.OPERATOR)
    is_active = models.BooleanField(default=True)
    # Kitchen PIN (hashed): tells who is working on the shared kitchen phone. It identifies, it does not
    # protect against a colleague who knows it, and it never opens CookOps on a computer.
    pin_hash = models.CharField(max_length=128, blank=True, default="")
    pin_updated_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_organization_membership"
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="uq_core_organization_membership_user",
            )
        ]

    def __str__(self) -> str:
        return f"{self.organization} - {self.user} ({self.role})"


class StaffInvitation(models.Model):
    """Single-use invitation to join an organization with a personal account (email + password).

    Only the SHA-256 of the token is stored: the link is shown once to the person who invites.
    Records are kept after use or revocation, so the team page can tell who invited whom.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="staff_invitations")
    email = models.EmailField()
    display_name = models.CharField(max_length=150, blank=True, default="")
    # First and last name typed by the person who invites: they prefill the acceptance form.
    first_name = models.CharField(max_length=150, blank=True, default="")
    last_name = models.CharField(max_length=150, blank=True, default="")
    role = models.CharField(max_length=16, choices=OrganizationMembership.Role.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    accepted_at = models.DateTimeField(blank=True, null=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    revoked_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "core_staff_invitation"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.organization} - {self.email} ({self.role})"


class Site(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="sites",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    # Traceability, multisite: the sites whose lots this site uses (a point of sale supplied by the reception site
    # or by another kitchen). Same organization, never itself: checked by apps/traccia/supply.py.
    supplied_by = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="supplies")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_site"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uq_core_site_organization_code")
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class ServiceMenuEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="service_menu_entries")
    service_date = models.DateField()
    space_key = models.CharField(max_length=64)
    section = models.CharField(max_length=128, blank=True, null=True)
    title = models.CharField(max_length=255)
    fiche_product_id = models.UUIDField(blank=True, null=True)
    expected_qty = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_service_menu_entry"
        ordering = ["service_date", "space_key", "sort_order", "title"]
        indexes = [
            models.Index(fields=["site", "service_date"], name="idx_core_srv_site_date"),
            models.Index(fields=["fiche_product_id"], name="idx_core_srv_fiche"),
        ]

    def __str__(self) -> str:
        return f"{self.service_date} {self.space_key} - {self.title}"


class KitchenDevice(models.Model):
    """Shared kitchen phone paired with an organization (and usually a site).

    The phone keeps a long random token (only its SHA-256 is stored here). With it the phone can read and
    list the people who have a kitchen PIN; every change needs a person to identify with their PIN first.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="kitchen_devices")
    site = models.ForeignKey(Site, on_delete=models.SET_NULL, null=True, blank=True, related_name="kitchen_devices")
    label = models.CharField(max_length=100)
    token_hash = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(blank=True, null=True)
    revoked_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = "core_kitchen_device"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.organization} - {self.label}"
