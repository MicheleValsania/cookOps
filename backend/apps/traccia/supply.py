"""Multisite: which sites supply a point of sale (organization setting `traceability_supply`).

All lots enter at the reception site; a point of sale records no transfer. The labels printed at the point say
where and when a lot was used. A point sees the lots of the sites that supply it and can name them as origin
of a label. A single restaurant has one site and no entry here.

Stored as {point_site_id: [supplying_site_id, ...]} in `Organization.settings` (no migration). A relation
between sites is proposed in docs/tracciabilita_migrazione.md.
"""

from __future__ import annotations

from apps.core import org_settings
from apps.core.models import Site

SETTING = "traceability_supply"


def _supply_map(organization) -> dict[str, list[str]]:
    return org_settings.read(organization)[SETTING]


def supplying_site_ids(site: Site) -> list:
    """Active sites of the same organization that supply ``site`` (never itself)."""
    ids = [value for value in _supply_map(site.organization).get(str(site.id), []) if value != str(site.id)]
    if not ids:
        return []
    return list(Site.objects.filter(organization_id=site.organization_id, is_active=True, id__in=ids).values_list("id", flat=True))


def lot_site_ids(site: Site) -> list:
    """Sites whose lots ``site`` may use: its own and those that supply it."""
    return [site.id, *supplying_site_ids(site)]


def supplied_site_ids(site: Site) -> list:
    """Active sites of the same organization that ``site`` supplies."""
    key = str(site.id)
    ids = [point for point, sources in _supply_map(site.organization).items() if key in sources and point != key]
    if not ids:
        return []
    return list(Site.objects.filter(organization_id=site.organization_id, is_active=True, id__in=ids).values_list("id", flat=True))


def validate(organization, value) -> dict[str, list[str]]:
    """Checks a new map; raises ValueError with a readable message. Empty lists are dropped."""
    if not all(isinstance(key, str) and isinstance(sources, list) for key, sources in value.items()):
        raise ValueError(f"{SETTING}: {{sito: [siti che lo riforniscono]}} atteso.")
    cleaned = {key: sorted({str(source) for source in sources}) for key, sources in value.items() if sources}
    mentioned = set(cleaned) | {source for sources in cleaned.values() for source in sources}
    known = {str(pk) for pk in Site.objects.filter(organization=organization, id__in=_uuids(mentioned)).values_list("id", flat=True)}
    unknown = sorted(mentioned - known)
    if unknown:
        raise ValueError(f"{SETTING}: siti sconosciuti: {', '.join(unknown)}.")
    looping = sorted(key for key, sources in cleaned.items() if key in sources)
    if looping:
        raise ValueError(f"{SETTING}: un sito non può rifornire sé stesso.")
    return cleaned


def _uuids(values):
    import uuid

    parsed = []
    for value in values:
        try:
            parsed.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return parsed
