"""Working preferences of an organization, stored in `Organization.settings`.

Only the keys listed here can be read or written; anything else in a request is rejected.
"""

from __future__ import annotations

from apps.core.models import Organization

# key -> (type, default)
SETTINGS = {
    # Comande: propose the need minus the recorded stock (for kitchens that record every entry and exit).
    # Off by default: service consumption is usually not recorded, so the stock is too high between inventories.
    "orders_subtract_stock": (bool, False),
    # Traceability: purchase categories whose lines need a label photo at reception (PMS of the establishment).
    # A product can also be marked one by one (supplier product «traceability» flag).
    "traceability_sensitive_categories": (list, ["viande", "poissons", "bof"]),
    # Traceability, multisite: {point_site_id: [ids of the sites that supply it]} (see apps/traccia/supply.py).
    "traceability_supply": (dict, {}),
    # Traceability, freezing in the blast chiller: limits of the food safety plan (see apps/traccia/freeze.py).
    "traceability_freeze_limits": (dict, {"core_temp_max_c": -18, "max_cycle_minutes": None}),
    # Traceability: words that mark live bivalve molluscs (original label kept 60 days, 853/2004). A lot can also
    # be marked one by one in the register.
    "traceability_live_shellfish_keywords": (list, ["huître", "huitre", "palourde", "praire", "coque", "moule vivante", "bivalve"]),
}


def read(organization: Organization) -> dict:
    stored = organization.settings or {}
    return {key: stored.get(key, default) if isinstance(stored.get(key), kind) else default for key, (kind, default) in SETTINGS.items()}


def update(organization: Organization, changes) -> dict:
    """Validate and save `changes`; raises ValueError with a readable message."""
    if not isinstance(changes, dict) or not changes:
        raise ValueError("Nessuna impostazione da modificare.")
    unknown = sorted(set(changes) - set(SETTINGS))
    if unknown:
        raise ValueError(f"Impostazioni sconosciute: {', '.join(unknown)}.")
    for key, value in changes.items():
        kind = SETTINGS[key][0]
        if not isinstance(value, kind):
            raise ValueError(f"{key}: valore {kind.__name__} atteso.")
        if key == "traceability_sensitive_categories":
            from apps.catalog.categories import PURCHASING_PRODUCT_CATEGORIES

            unknown_categories = [item for item in value if item not in PURCHASING_PRODUCT_CATEGORIES]
            if unknown_categories:
                raise ValueError(f"Categorie sconosciute: {', '.join(map(str, unknown_categories))}.")
        if key == "traceability_supply":
            from apps.traccia.supply import validate

            changes = {**changes, key: validate(organization, value)}
        if key == "traceability_freeze_limits":
            from apps.traccia.freeze import validate_limits

            validate_limits(value)
    organization.settings = {**(organization.settings or {}), **changes}
    organization.save(update_fields=["settings", "updated_at"])
    return read(organization)
