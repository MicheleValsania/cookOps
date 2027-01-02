"""Repair of M1 (audit 02/01/2027, R1): 0011 created Site.supplied_by but never ran its data copy.

An organization whose supply map was only in ``Organization.settings["traceability_supply"]`` got an empty relation:
points no longer saw the lots of the sites supplying them, and a recall could miss possible destinations.

The copy runs only where it can be missing: the setting holds links and the organization has **no** link in the
relation yet. An organization with links has saved its network from «Paramètres de traçabilité» since the release
(that save rewrites the relation and the setting together), so its current choice is kept as it is. Same rules as
0011: sites of the same organization, never a site supplying itself. Running it again changes nothing.
"""

from django.db import migrations


def repair(apps, schema_editor):
    Organization = apps.get_model("core", "Organization")
    Site = apps.get_model("core", "Site")
    Link = Site.supplied_by.through
    for organization in Organization.objects.all():
        supply = (organization.settings or {}).get("traceability_supply")
        if not isinstance(supply, dict) or not supply:
            continue
        if Link.objects.filter(from_site__organization=organization).exists():
            continue
        sites = {str(site.id): site for site in Site.objects.filter(organization=organization)}
        links = []
        for point_id, sources in supply.items():
            if str(point_id) not in sites or not isinstance(sources, list):
                continue
            for source in sources:
                if str(source) in sites and str(source) != str(point_id):
                    links.append(Link(from_site_id=sites[str(point_id)].id, to_site_id=sites[str(source)].id))
        Link.objects.bulk_create(links, ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0011_site_supplied_by"),
    ]

    operations = [
        migrations.RunPython(repair, migrations.RunPython.noop),
    ]
