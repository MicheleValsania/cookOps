"""Working preferences of an organization, stored in `Organization.settings`.

Only the keys listed here can be read or written; anything else in a request is rejected.
"""

from __future__ import annotations

from apps.core.models import Organization

# key -> (type, default)
SETTINGS = {
    # «Mise en route» steps an owner or admin marked «not concerned» (apps/core/setup_status.py).
    "setup_skipped_steps": (list, []),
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
    # Traceability: how long lot records are kept (months after the date on the lot, or after reception without
    # a date). Values of the establishment's food safety plan; nothing is ever deleted automatically.
    "traceability_retention": (dict, {"months_after_date": 6, "months_without_date": 60}),
    # Traceability: words that mark live bivalve molluscs (original label kept 60 days, 853/2004). A lot can also
    # be marked one by one in the register.
    "traceability_live_shellfish_keywords": (list, ["huître", "huitre", "palourde", "praire", "coque", "moule vivante", "bivalve"]),
}


def read(organization: Organization) -> dict:
    stored = organization.settings or {}
    values = {key: stored.get(key, default) if isinstance(stored.get(key), kind) else default for key, (kind, default) in SETTINGS.items()}
    # Multisite supply lives in the relation Site.supplied_by (M1); the setting is how it is read and written.
    from apps.traccia.supply import supply_map

    values["traceability_supply"] = supply_map(organization)
    return values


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
        if key == "setup_skipped_steps":
            from apps.core.setup_status import STEP_KEYS

            if not all(item in STEP_KEYS for item in value):
                raise ValueError(f"setup_skipped_steps: passi ammessi {', '.join(STEP_KEYS)}.")
            changes = {**changes, key: sorted(set(value), key=STEP_KEYS.index)}
        if key == "traceability_sensitive_categories":
            from apps.catalog.categories import PURCHASING_PRODUCT_CATEGORIES

            unknown_categories = [item for item in value if item not in PURCHASING_PRODUCT_CATEGORIES]
            if unknown_categories:
                raise ValueError(f"Categorie sconosciute: {', '.join(map(str, unknown_categories))}.")
        if key == "traceability_supply":
            from apps.traccia.supply import validate

            changes = {**changes, key: validate(organization, value)}
        if key == "traceability_retention":
            if set(value) - {"months_after_date", "months_without_date"} or not all(
                isinstance(item, int) and not isinstance(item, bool) and 0 < item <= 240 for item in value.values()
            ):
                raise ValueError("traceability_retention: {months_after_date, months_without_date} in mesi (1-240).")
        if key == "traceability_live_shellfish_keywords":
            if len(value) > 50 or not all(isinstance(item, str) and 0 < len(item.strip()) <= 60 for item in value):
                raise ValueError("traceability_live_shellfish_keywords: fino a 50 parole (1-60 caratteri).")
            changes = {**changes, key: [item.strip().lower() for item in value]}
        if key == "traceability_freeze_limits":
            from apps.traccia.freeze import validate_limits

            validate_limits(value)
    from django.db import transaction

    with transaction.atomic():
        if "traceability_supply" in changes:
            from apps.traccia.supply import save_supply_map

            save_supply_map(organization, changes["traceability_supply"])  # the setting keeps a copy
        organization.settings = {**(organization.settings or {}), **changes}
        organization.save(update_fields=["settings", "updated_at"])
    return read(organization)
