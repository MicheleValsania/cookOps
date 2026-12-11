"""Fiches archived or deleted in Fiches stop being suggested in CookOps menus."""

from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings

from apps.integration import fiches_snapshots
from apps.integration.fiches_titles import fetch_recipe_titles
from apps.integration.models import RecipeSnapshot

BASE = "https://fiches.example.test/api"
TARTE = "11111111-1111-4111-8111-111111111111"
SOUPE = "22222222-2222-4222-8222-222222222222"


def _fiche(fiche_id, title):
    return {
        "id": fiche_id,
        "title": title,
        "portions": 4,
        "ingredients": [{"name": "Beurre", "qty": "100 g"}],
        "updatedAt": "2026-12-10T10:00:00Z",
    }


class FakeFichesApi:
    """Stands in for GET /fiches (active fiches only) and GET /fiches/:id."""

    def __init__(self, fiches, failing=()):
        self.fiches = {fiche["id"]: fiche for fiche in fiches}
        self.failing = set(failing)

    def __call__(self, url):
        if url == f"{BASE}/fiches":
            return [{"id": fiche_id, "title": fiche["title"]} for fiche_id, fiche in self.fiches.items()]
        fiche_id = url.rsplit("/", 1)[-1]
        if fiche_id in self.failing:
            raise OSError("timeout")
        return self.fiches[fiche_id]


@override_settings(FICHES_API_BASE_URL=BASE)
class SourceActiveTests(TestCase):
    org = settings.DEFAULT_ORGANIZATION_ID

    def _sync(self, api, query=""):
        with patch.object(fiches_snapshots, "_http_get_json", api):
            return fiches_snapshots.import_recipe_snapshots(self.org, query=query, limit=5000)

    def _titles(self):
        return sorted(item["title"] for item in fetch_recipe_titles(self.org, limit=100))

    def test_archived_fiche_is_no_longer_suggested_then_comes_back_when_restored(self):
        both = FakeFichesApi([_fiche(TARTE, "Tarte fine"), _fiche(SOUPE, "Soupe")])
        result = self._sync(both)
        self.assertTrue(result["ok"])
        self.assertEqual(self._titles(), ["Soupe", "Tarte fine"])

        # Soupe archived in Fiches: GET /fiches no longer lists it.
        result = self._sync(FakeFichesApi([_fiche(TARTE, "Tarte fine")]))
        self.assertEqual(result["deactivated"], 1)
        self.assertEqual(self._titles(), ["Tarte fine"])
        # The snapshot stays, for history and menus that use it.
        self.assertTrue(RecipeSnapshot.objects.filter(fiche_product_id=SOUPE, source_active=False).exists())

        result = self._sync(both)
        self.assertEqual(result["reactivated"], 1)
        self.assertEqual(self._titles(), ["Soupe", "Tarte fine"])

    def test_partial_reads_never_deactivate(self):
        self._sync(FakeFichesApi([_fiche(TARTE, "Tarte fine"), _fiche(SOUPE, "Soupe")]))

        # A search reads only some fiches.
        result = self._sync(FakeFichesApi([_fiche(TARTE, "Tarte fine")]), query="tarte")
        self.assertNotIn("deactivated", result)
        # A fiche that could not be read is not taken for archived.
        result = self._sync(FakeFichesApi([_fiche(TARTE, "Tarte fine"), _fiche(SOUPE, "Soupe")], failing={SOUPE}))
        self.assertNotIn("deactivated", result)
        self.assertEqual(self._titles(), ["Soupe", "Tarte fine"])

    def test_unchanged_fiche_keeps_one_snapshot(self):
        api = FakeFichesApi([_fiche(TARTE, "Tarte fine")])
        self._sync(api)
        self._sync(api)
        self.assertEqual(RecipeSnapshot.objects.filter(fiche_product_id=TARTE).count(), 1)
