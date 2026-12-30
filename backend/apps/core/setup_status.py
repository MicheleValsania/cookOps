"""«Mise en route»: the first things an organization sets up before using CookOps and Traccia every day.

Each step is computed from the data (nothing to tick by hand), for the organization or for the selected site.
An owner or admin can mark a step «not concerned» (setting `setup_skipped_steps`): not every kitchen prints
labels or pairs a kitchen phone. The dashboard shows the list while a step is neither done nor skipped.
"""

from __future__ import annotations

from apps.core.models import KitchenDevice, Organization, OrganizationMembership, Site

# (key, scope): order = the order of the guided path.
STEPS: list[tuple[str, str]] = [
    ("team", "organization"),
    ("kitchen_phone", "site"),
    ("cold_points", "site"),
    ("cleaning_plan", "site"),
    ("label_profiles", "site"),
    ("printer", "site"),
    ("traceability_settings", "organization"),
    ("invoice_source", "organization"),
    ("product_categories", "organization"),
]
STEP_KEYS = [key for key, _ in STEPS]


def _team(organization: Organization, site: Site) -> tuple[bool, dict]:
    members = OrganizationMembership.objects.filter(organization=organization, is_active=True).count()
    return members >= 2, {"members": members}


def _kitchen_phone(organization: Organization, site: Site) -> tuple[bool, dict]:
    phones = KitchenDevice.objects.filter(organization=organization, revoked_at__isnull=True)
    count = phones.filter(site=site).count() + phones.filter(site__isnull=True).count()
    return count > 0, {"phones": count}


def _cold_points(organization: Organization, site: Site) -> tuple[bool, dict]:
    from apps.traccia.models import ColdPoint

    points = ColdPoint.objects.filter(site=site, is_active=True)
    with_limit = points.exclude(max_temp_celsius__isnull=True).count()
    return with_limit > 0, {"points": points.count(), "with_limit": with_limit}


def _cleaning_plan(organization: Organization, site: Site) -> tuple[bool, dict]:
    from apps.integration.models import CleaningPlan

    plans = CleaningPlan.objects.filter(site=site, is_active=True).count()
    return plans > 0, {"plans": plans}


def _label_profiles(organization: Organization, site: Site) -> tuple[bool, dict]:
    from apps.traccia.models import LabelProfile

    profiles = LabelProfile.objects.filter(site=site, is_active=True).count()
    return profiles > 0, {"profiles": profiles}


def _printer(organization: Organization, site: Site) -> tuple[bool, dict]:
    from apps.traccia.models import LabelPrinterSettings

    printer = LabelPrinterSettings.objects.filter(site=site).exclude(printer_host="").first()
    return printer is not None, {"host_set": printer is not None}


def _traceability_settings(organization: Organization, site: Site) -> tuple[bool, dict]:
    # Saved once from «Paramètres de traçabilité» (even unchanged) means the defaults were looked at.
    raw = organization.settings if isinstance(organization.settings, dict) else {}
    saved = any(key.startswith("traceability_") for key in raw)
    return saved, {}


def _invoice_source(organization: Organization, site: Site) -> tuple[bool, dict]:
    from apps.integration.models import InvoiceConnector

    sources = InvoiceConnector.objects.filter(site__organization=organization, enabled=True).count()
    return sources > 0, {"sources": sources}


def _product_categories(organization: Organization, site: Site) -> tuple[bool, dict]:
    from django.db.models import Q

    from apps.catalog.models import SupplierProduct

    products = SupplierProduct.objects.filter(supplier__organization=organization, active=True)
    total = products.count()
    uncategorized = products.filter(Q(category__isnull=True) | Q(category="")).count()
    # No product yet: they arrive with the first recorded invoice; the step waits for them.
    return total > 0 and uncategorized == 0, {"products": total, "uncategorized": uncategorized}


CHECKS = {
    "team": _team,
    "kitchen_phone": _kitchen_phone,
    "cold_points": _cold_points,
    "cleaning_plan": _cleaning_plan,
    "label_profiles": _label_profiles,
    "printer": _printer,
    "traceability_settings": _traceability_settings,
    "invoice_source": _invoice_source,
    "product_categories": _product_categories,
}


def setup_status(organization: Organization, site: Site) -> dict:
    settings = organization.settings if isinstance(organization.settings, dict) else {}
    skipped = set(settings.get("setup_skipped_steps") or [])
    steps = []
    for key, scope in STEPS:
        done, detail = CHECKS[key](organization, site)
        steps.append({"key": key, "scope": scope, "done": done, "skipped": key in skipped and not done, "detail": detail})
    return {"site": str(site.id), "complete": all(step["done"] or step["skipped"] for step in steps), "steps": steps}
