"""Multisite: which sites supply a point of sale (organization setting `traceability_supply`).

All lots enter at the reception site; a point of sale records no transfer. The labels printed at the point say
where and when a lot was used. A point sees the lots of the sites that supply it and can name them as origin
of a label. A single restaurant has one site and no entry here.

Stored in the relation `Site.supplied_by` (migration core/0011, M1). The organization setting
`traceability_supply` stays the way to read and write it ({point_site_id: [supplying_site_id, ...]}): reading
builds the map from the relation, writing replaces the relation (and keeps a copy in the setting).
"""

from __future__ import annotations

from apps.core.models import Site

SETTING = "traceability_supply"


def supply_map(organization) -> dict[str, list[str]]:
    """{point_site_id: [supplying_site_id, ...]} of an organization, from the relation."""
    rows = Site.supplied_by.through.objects.filter(from_site__organization=organization, to_site__organization=organization)
    result: dict[str, list[str]] = {}
    for point_id, source_id in rows.values_list("from_site_id", "to_site_id"):
        result.setdefault(str(point_id), []).append(str(source_id))
    return {point: sorted(sources) for point, sources in result.items()}


def save_supply_map(organization, cleaned: dict[str, list[str]]) -> None:
    """Replaces the relation of an organization's sites with a map already checked by ``validate``."""
    from django.db import transaction

    through = Site.supplied_by.through
    with transaction.atomic():
        through.objects.filter(from_site__organization=organization).delete()
        through.objects.bulk_create(
            [through(from_site_id=point, to_site_id=source) for point, sources in cleaned.items() for source in sources]
        )


def supplying_site_ids(site: Site) -> list:
    """Active sites of the same organization that supply ``site`` (never itself)."""
    return list(
        site.supplied_by.filter(organization_id=site.organization_id, is_active=True).exclude(id=site.id).values_list("id", flat=True)
    )


def lot_site_ids(site: Site) -> list:
    """Sites whose lots ``site`` may use: its own and those that supply it."""
    return [site.id, *supplying_site_ids(site)]


def supplied_site_ids(site: Site) -> list:
    """Active sites of the same organization that ``site`` supplies."""
    return list(site.supplies.filter(organization_id=site.organization_id, is_active=True).exclude(id=site.id).values_list("id", flat=True))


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
