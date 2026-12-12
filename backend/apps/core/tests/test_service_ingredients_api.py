"""Comande lists: CookOps sends the menu plan to Fiches (/orders/build-list) and shapes the answer."""

import uuid
from decimal import Decimal
from unittest.mock import patch
from urllib.error import URLError

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.models import Site
from apps.integration.models import RecipeSnapshot

POST = "apps.integration.services.fiches_api.post_json"
FICHES = {"FICHES_API_BASE_URL": "https://fiches.test/api", "FICHES_API_SERVICE_TOKEN": "service-token"}
DATE = "2026-07-10"


def fiches_answer(lines=None, unresolved=None):
    return {"ok": True, "lines": lines or [], "preparations": [], "unresolved": unresolved or []}


def product_line(name, supplier, qty, unit, shares, code=None):
    return {
        "product_id": str(uuid.uuid4()),
        "product_name": name,
        "supplier_name": supplier,
        "supplier_code": code,
        "unit": unit,
        "qty_net": qty,
        "qty_gross": qty,
        "not_costed": False,
        "fiches": shares,
    }


@override_settings(**FICHES)
class ServiceIngredientsApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site, _ = Site.objects.get_or_create(
            code="LE_JARDIN_DES_PINS", defaults={"name": "Le Jardin des Pins", "is_active": True}
        )
        self.pizza = uuid.uuid4()
        self.tiramisu = uuid.uuid4()
        RecipeSnapshot.objects.create(
            fiche_product_id=self.pizza, title="Pizza Margherita", snapshot_hash="h1", portions="1", payload={"category": "Pizza"}
        )
        RecipeSnapshot.objects.create(
            fiche_product_id=self.tiramisu, title="Tiramisu", snapshot_hash="h2", portions="10", payload={"category": "Dessert"}
        )

    def _menu(self, entries):
        response = self.client.post(
            "/api/v1/servizio/menu-entries/sync",
            {"site_id": str(self.site.id), "service_date": DATE, "entries": entries},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

    def _get(self, view="supplier"):
        return self.client.get(f"/api/v1/servizio/ingredients?site={self.site.id}&date={DATE}&view={view}")

    def _standard_menu(self):
        self._menu(
            [
                {"space_key": "carta", "section": "Pizze", "title": "Pizza Margherita", "fiche_product_id": str(self.pizza), "expected_qty": "30"},
                {"space_key": "snack", "section": "Pizze", "title": "Pizza Margherita", "fiche_product_id": str(self.pizza), "expected_qty": "10"},
                {"space_key": "carta", "section": "Dolci", "title": "Tiramisu", "fiche_product_id": str(self.tiramisu), "expected_qty": "20"},
            ]
        )

    def _standard_answer(self):
        return fiches_answer(
            lines=[
                product_line("Mozza rapé 2,5kg", "ats", 6.4, "kg", [{"id": str(self.pizza), "title": "Pizza", "qty_net": 6.4, "qty_gross": 6.4}]),
                product_line(
                    "sucre poudre",
                    "gineys",
                    0.5,
                    "kg",
                    [
                        {"id": str(self.pizza), "title": "Pizza", "qty_net": 0.1, "qty_gross": 0.1},
                        {"id": str(self.tiramisu), "title": "Tiramisu", "qty_net": 0.4, "qty_gross": 0.4},
                    ],
                    code="SUC1",
                ),
            ],
            unresolved=[
                {
                    "fiche_id": str(self.pizza),
                    "fiche_title": "Pizza Margherita",
                    "root_fiche_id": str(self.pizza),
                    "root_fiche_title": "Pizza Margherita",
                    "ingredient": "basilic frais",
                    "qty": "4 feuilles",
                    "reason": "not_linked",
                    "qty_needed": 160,
                    "qty_needed_gross": 160,
                    "unit_needed": "feuilles",
                }
            ],
        )

    def test_plan_sent_to_fiches_with_portions_summed_per_fiche(self):
        self._standard_menu()
        with patch(POST, return_value=self._standard_answer()) as post:
            response = self._get()

        self.assertEqual(response.status_code, 200, response.content)
        url, payload = post.call_args.args
        self.assertEqual(url, "https://fiches.test/api/orders/build-list")
        plan = {line["fiche_id"]: line["portions"] for line in payload["lines"]}
        self.assertEqual(plan, {str(self.pizza): 40.0, str(self.tiramisu): 20.0})

    def test_supplier_list_comes_from_fiches_with_codes_and_items_to_check(self):
        self._standard_menu()
        with patch(POST, return_value=self._standard_answer()):
            body = self._get().json()

        self.assertEqual((body["view"], body["source"]), ("supplier", "fiches"))
        rows = {(row["supplier"], row["ingredient"]): row for row in body["rows"]}
        self.assertEqual(Decimal(rows[("ats", "Mozza rapé 2,5kg")]["qty_total"]), Decimal("6.4"))
        self.assertEqual(rows[("gineys", "sucre poudre")]["supplier_code"], "SUC1")
        self.assertEqual(Decimal(rows[("gineys", "sucre poudre")]["qty_total"]), Decimal("0.5"))
        # The Fiches product id goes with each supplier row, for the order proposal (stock and packs).
        self.assertTrue(rows[("ats", "Mozza rapé 2,5kg")]["product_id"])
        self.assertIsNone(rows[("Da verificare", "basilic frais")]["product_id"])
        to_check = rows[("Da verificare", "basilic frais")]
        self.assertEqual((Decimal(to_check["qty_total"]), to_check["unit"], to_check["to_check"]), (Decimal("160"), "feuilles", True))
        # Items to check come last, after the real suppliers.
        self.assertEqual(body["rows"][-1]["supplier"], "Da verificare")
        self.assertTrue(any("basilic frais" in warning and "non collegato" in warning for warning in body["warnings"]))

    def test_recipe_rows_split_each_product_by_dish_and_portions(self):
        self._standard_menu()
        with patch(POST, return_value=self._standard_answer()):
            body = self._get("recipe").json()

        rows = {(row["space"], row["title"]): row for row in body["rows"]}
        carta_pizza = {ing["ingredient"]: ing for ing in rows[("carta", "Pizza Margherita")]["ingredients"]}
        snack_pizza = {ing["ingredient"]: ing for ing in rows[("snack", "Pizza Margherita")]["ingredients"]}
        # 30 of the 40 pizzas are in "carta", 10 in "snack".
        self.assertEqual(Decimal(carta_pizza["Mozza rapé 2,5kg"]["qty_total"]), Decimal("4.8"))
        self.assertEqual(Decimal(snack_pizza["Mozza rapé 2,5kg"]["qty_total"]), Decimal("1.6"))
        self.assertEqual(Decimal(carta_pizza["basilic frais"]["qty_total"]), Decimal("120"))
        self.assertTrue(carta_pizza["basilic frais"]["to_check"])
        tiramisu = {ing["ingredient"]: ing for ing in rows[("carta", "Tiramisu")]["ingredients"]}
        self.assertEqual(Decimal(tiramisu["sucre poudre"]["qty_total"]), Decimal("0.4"))
        self.assertEqual(rows[("carta", "Tiramisu")]["recipe_category"], "Desserts")
        # The sum of the dishes is the supplier total.
        total = sum(
            Decimal(ing["qty_total"])
            for row in body["rows"]
            for ing in row["ingredients"]
            if ing["ingredient"] == "Mozza rapé 2,5kg"
        )
        self.assertEqual(total, Decimal("6.4"))

    def test_last_answer_is_used_when_fiches_is_down(self):
        self._standard_menu()
        with patch(POST, return_value=self._standard_answer()):
            self._get()
        with patch(POST, side_effect=URLError("connection refused")):
            body = self._get().json()

        self.assertEqual(body["source"], "cache")
        self.assertTrue(body["warnings"][0].startswith("Fiches non risponde"))
        self.assertEqual(len(body["rows"]), 3)

    def test_fiches_down_without_previous_answer_is_an_explicit_error(self):
        self._standard_menu()
        with patch(POST, side_effect=URLError("connection refused")):
            response = self._get()
        self.assertEqual(response.status_code, 503)
        self.assertIn("Fiches non risponde", response.json()["detail"])

    @override_settings(FICHES_API_BASE_URL="")
    def test_fiches_not_configured(self):
        self._standard_menu()
        with patch(POST) as post:
            response = self._get()
        self.assertEqual(response.status_code, 503)
        self.assertIn("FICHES_API_BASE_URL", response.json()["detail"])
        post.assert_not_called()

    def test_answer_of_an_older_fiches_keeps_totals_and_warns(self):
        self._standard_menu()
        old = fiches_answer(lines=[product_line("Mozza rapé 2,5kg", "ats", 6.4, "kg", [{"id": str(self.pizza), "title": "Pizza"}])])
        with patch(POST, return_value=old):
            body = self._get("recipe").json()
        total = sum(Decimal(ing["qty_total"]) for row in body["rows"] for ing in row["ingredients"])
        self.assertEqual(total, Decimal("6.4"))
        self.assertTrue(any("Fiches da aggiornare" in warning for warning in body["warnings"]))

    def test_title_fallback_when_the_entry_id_no_longer_exists(self):
        self._menu([{"space_key": "menu", "title": "Tiramisu", "fiche_product_id": str(uuid.uuid4()), "expected_qty": "5"}])
        with patch(POST, return_value=fiches_answer()) as post:
            self._get()
        self.assertEqual(post.call_args.args[1]["lines"], [{"fiche_id": str(self.tiramisu), "portions": 5.0}])

    def test_entries_outside_their_validity_window_and_without_portions_are_not_sent(self):
        self._menu(
            [
                {
                    "space_key": "carta",
                    "title": "Pizza Margherita",
                    "fiche_product_id": str(self.pizza),
                    "expected_qty": "3",
                    "metadata": {"valid_from": "2026-08-01", "valid_to": "2026-09-01"},
                },
                {"space_key": "carta", "title": "Tiramisu", "fiche_product_id": str(self.tiramisu), "expected_qty": "0"},
            ]
        )
        with patch(POST) as post:
            body = self._get().json()
        post.assert_not_called()
        self.assertEqual(body["rows"], [])
        self.assertTrue(any("porzioni previste" in warning for warning in body["warnings"]))

    def test_more_than_100_fiches_are_sent_in_several_calls(self):
        from apps.core.services import service_order_list

        with patch.object(service_order_list, "MAX_LINES_PER_CALL", 1):
            self._standard_menu()
            with patch(POST, return_value=fiches_answer()) as post:
                self._get()
        self.assertEqual(post.call_count, 2)
