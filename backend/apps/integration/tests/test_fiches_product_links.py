from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Organization, Site
from apps.integration.services import fiches_api
from apps.integration.services.fiches_product_links import name_similarity, suggest_pack_from_name, supplier_similarity
from apps.purchasing.models import Invoice, InvoiceLine

FICHES_SETTINGS = {
    "FICHES_API_BASE_URL": "https://fiches.test/api",
    "FICHES_API_SERVICE_TOKEN": "service-secret",
}

CATALOG = {
    "ok": True,
    "suppliers": [
        {
            "id": "f-metro",
            "name": "Metro",
            "products": [
                {"id": "f-butter", "name": "Beurre doux 82% plaque 1kg", "supplier_code": None, "unit_price": 10, "unit": "kg"},
                {"id": "f-cream", "name": "Creme liquide 35% 1L", "supplier_code": None, "unit_price": 4, "unit": "l"},
            ],
        },
        {"id": "f-other", "name": "Primeurs du Sud", "products": [{"id": "f-tomato", "name": "Tomate grappe", "supplier_code": None}]},
    ],
}


class NameSimilarityTests(SimpleTestCase):
    def test_commercial_label_scores_close_to_the_fiches_name(self):
        good = name_similarity("BEURRE DOUX 82% PLAQUE 1KG PRESIDENT", "Beurre doux 82% plaque 1kg")
        bad = name_similarity("BEURRE DOUX 82% PLAQUE 1KG PRESIDENT", "Creme liquide 35% 1L")
        self.assertGreater(good, 0.7)
        self.assertLess(bad, 0.3)

    def test_pack_suggestion_from_commercial_label(self):
        self.assertEqual(suggest_pack_from_name("CREME LIQ 35% UHT 6X1L ELLE&VIRE"), {"qty": "6", "unit": "l"})
        self.assertEqual(suggest_pack_from_name("FARINE BLE T55 SAC 25KG"), {"qty": "25", "unit": "kg"})
        self.assertEqual(suggest_pack_from_name("SAUCE 455 ML"), {"qty": "455", "unit": "ml"})
        self.assertEqual(suggest_pack_from_name("POT 2,5KG"), {"qty": "2.5", "unit": "kg"})
        self.assertIsNone(suggest_pack_from_name("TOMATE GRAPPE"))

    def test_supplier_names(self):
        self.assertEqual(supplier_similarity("METRO", "Metro"), 1.0)
        self.assertGreaterEqual(supplier_similarity("METRO CASH & CARRY FRANCE", "Metro"), 0.9)
        self.assertLess(supplier_similarity("Metro", "Primeurs du Sud"), 0.6)


@override_settings(**FICHES_SETTINGS)
class FichesProductLinksApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-LINKS")
        self.supplier = Supplier.objects.create(name="METRO CASH & CARRY FRANCE")
        self.butter = SupplierProduct.objects.create(
            supplier=self.supplier, name="BEURRE DOUX 82% PLAQUE 1KG PRESIDENT", supplier_sku="0261249", uom="pc"
        )
        self.unused = SupplierProduct.objects.create(supplier=self.supplier, name="SANS FACTURE", uom="kg")
        self.invoice = Invoice.objects.create(
            site=self.site, supplier=self.supplier, invoice_number="FAC-1", invoice_date=date(2026, 12, 2)
        )
        InvoiceLine.objects.create(
            invoice=self.invoice,
            supplier_product=self.butter,
            raw_product_name=self.butter.name,
            qty_value=Decimal("4.000"),
            qty_unit="pc",
            line_total=Decimal("46.00"),
        )
        self.posts = []

    def _fake_post(self, url, payload, timeout=30):
        self.posts.append((url, payload))
        if url.endswith("/integration/supplier-product-codes"):
            return {"results": [{"fiches_product_id": payload["updates"][0]["fiches_product_id"], "status": "updated"}]}
        return {"results": [{"ref": update["ref"], "status": "updated"} for update in payload["updates"]]}

    def _patched(self):
        return (
            patch.object(fiches_api, "get_json", return_value=CATALOG),
            patch.object(fiches_api, "post_json", side_effect=self._fake_post),
        )

    def test_overview_lists_invoice_products_with_supplier_and_product_suggestions(self):
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            response = self.client.get("/api/v1/integration/fiches/product-links/")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["counts"], {"pending": 1, "linked": 0, "ignored": 0})
        self.assertEqual([item["name"] for item in data["items"]], [self.butter.name])
        supplier = data["suppliers"][0]
        self.assertEqual((supplier["fiches_supplier_id"], supplier["match"]), ("f-metro", "suggested"))
        self.assertEqual([row["id"] for row in supplier["fiches_products"]], ["f-butter", "f-cream"])
        item = data["items"][0]
        self.assertEqual(item["suggestion"]["fiches_product_id"], "f-butter")
        self.assertEqual(item["candidates_scope"], "supplier")
        self.assertEqual(item["last_unit_price"], "11.5000")
        self.assertEqual(item["last_unit"], "pc")

    def test_link_writes_code_saves_pack_and_pushes_latest_invoice_price(self):
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            response = self.client.post(
                "/api/v1/integration/fiches/product-links/",
                {
                    "supplier_product_id": str(self.butter.id),
                    "action": "link",
                    "fiches_product_id": "f-butter",
                    "pack_qty": "1",
                    "pack_unit": "kg",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["code"]["status"], "updated")
        self.assertEqual(response.json()["price_sync"]["status"], "completed")
        code_url, code_payload = self.posts[0]
        self.assertTrue(code_url.endswith("/integration/supplier-product-codes"))
        self.assertEqual(code_payload["updates"][0], {"fiches_product_id": "f-butter", "supplier_code": "0261249"})
        price_payload = self.posts[1][1]["updates"][0]
        self.assertEqual(price_payload["fiches_product_id"], "f-butter")
        self.assertEqual((price_payload["pack_qty"], price_payload["pack_unit"]), ("1.000", "kg"))

        self.butter.refresh_from_db()
        self.supplier.refresh_from_db()
        self.assertEqual(self.butter.metadata["fiches_link"]["status"], "linked")
        self.assertEqual(self.butter.pack_qty, Decimal("1.000"))
        self.assertEqual(self.supplier.metadata["fiches_supplier_id"], "f-metro")

        with get_patch, post_patch:
            linked = self.client.get("/api/v1/integration/fiches/product-links/?status=linked").json()
        self.assertEqual(linked["items"][0]["link"]["fiches_product_name"], "Beurre doux 82% plaque 1kg")
        self.assertEqual(linked["suppliers"][0]["match"], "linked")

    def test_ignore_and_reset(self):
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            ignored = self.client.post(
                "/api/v1/integration/fiches/product-links/",
                {"supplier_product_id": str(self.butter.id), "action": "ignore"},
                format="json",
            )
            self.assertEqual(ignored.json()["link"]["status"], "ignored")
            self.assertEqual(self.client.get("/api/v1/integration/fiches/product-links/").json()["items"], [])
            reset = self.client.post(
                "/api/v1/integration/fiches/product-links/",
                {"supplier_product_id": str(self.butter.id), "action": "reset"},
                format="json",
            )
        self.assertEqual(reset.json()["link"]["status"], "pending")
        self.assertEqual(self.posts, [])

    def test_link_rejects_unknown_fiches_product(self):
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            response = self.client.post(
                "/api/v1/integration/fiches/product-links/",
                {"supplier_product_id": str(self.butter.id), "action": "link", "fiches_product_id": "nope"},
                format="json",
            )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.posts, [])

    def test_supplier_link(self):
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            response = self.client.post(
                "/api/v1/integration/fiches/supplier-links/",
                {"supplier_id": str(self.supplier.id), "fiches_supplier_id": "f-other"},
                format="json",
            )
            overview = self.client.get("/api/v1/integration/fiches/product-links/").json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(overview["suppliers"][0]["match"], "linked")
        # Candidates now come from the linked supplier only.
        self.assertEqual(overview["items"][0]["candidates"][0]["fiches_product_id"], "f-tomato")

    def test_other_organization_products_are_not_reachable(self):
        other = Organization.objects.create(name="Other", slug="other-links")
        other_supplier = Supplier.objects.create(name="Other supplier", organization=other)
        other_product = SupplierProduct.objects.create(supplier=other_supplier, name="X", uom="kg")
        get_patch, post_patch = self._patched()
        with get_patch, post_patch:
            response = self.client.post(
                "/api/v1/integration/fiches/product-links/",
                {"supplier_product_id": str(other_product.id), "action": "ignore"},
                format="json",
            )
        self.assertEqual(response.status_code, 404)

    @override_settings(FICHES_API_BASE_URL="")
    def test_unavailable_without_configuration(self):
        response = self.client.get("/api/v1/integration/fiches/product-links/")
        self.assertEqual(response.status_code, 503)
