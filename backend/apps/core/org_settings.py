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
    organization.settings = {**(organization.settings or {}), **changes}
    organization.save(update_fields=["settings", "updated_at"])
    return read(organization)
