"""Guard for direct reads of the Fiches database.

Fiches is multi-tenant: every row in ``fiches``, ``suppliers`` and
``supplier_products`` carries a ``tenant_id``. Direct SQL reads from CookOps
are therefore allowed only when an explicit Fiches tenant is configured, and
only for the CookOps organization bound to that tenant.
"""

from django.conf import settings
from django.db import connections


FICHES_DB_NOT_CONFIGURED = "FICHES DB non configurato."
FICHES_DB_TENANT_NOT_CONFIGURED = (
    "FICHES_DB_TENANT_ID non configurato: lettura diretta del DB Fiches disabilitata."
)


def fiches_db_configured() -> bool:
    return "fiches" in connections.databases


def fiches_db_tenant_id(organization_id=None) -> str | None:
    """Return the Fiches tenant id usable for direct DB reads, or None if not allowed."""
    if not fiches_db_configured():
        return None
    tenant_id = str(getattr(settings, "FICHES_DB_TENANT_ID", "") or "").strip()
    if not tenant_id:
        return None
    if organization_id is not None and str(organization_id) != str(settings.DEFAULT_ORGANIZATION_ID):
        return None
    return tenant_id


def fiches_db_unavailable_detail() -> str:
    if not fiches_db_configured():
        return FICHES_DB_NOT_CONFIGURED
    return FICHES_DB_TENANT_NOT_CONFIGURED
