from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.inventory.models import InventoryMovement


class InventoryStockSummaryApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Inventory Site", code="INV-SITE")
        self.supplier = Supplier.objects.create(name="GINEYS S.A.S")
        self.product = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="CREME TENUE FOISONNEMENT 35% DEBIC (Poche=5L)",
            supplier_sku="0261249",
            uom="l",
            category="bof",
        )

    def test_stock_summary_groups_movements_by_supplier_product_even_when_code_is_missing(self):
        InventoryMovement.objects.create(
            site=self.site,
            supplier_product=self.product,
            supplier_code="0261249",
            raw_product_name=self.product.name,
            movement_type="IN",
            qty_value="10.000",
            qty_unit="l",
            happened_at=timezone.now(),
        )
        InventoryMovement.objects.create(
            site=self.site,
            supplier_product=self.product,
            supplier_code=None,
            raw_product_name=self.product.name,
            movement_type="IN",
            qty_value="5.000",
            qty_unit="l",
            happened_at=timezone.now(),
        )

        response = self.client.get(f"/api/v1/inventory/stock-summary/?site={self.site.id}")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        row = payload["results"][0]
        self.assertEqual(row["supplier_code"], "0261249")
        self.assertEqual(row["product_key"], "0261249")
        self.assertEqual(row["product_name"], self.product.name)
        self.assertEqual(row["current_stock"], "15.000")


class StockSummaryLastPriceTests(APITestCase):
    """The Stock page values the stock at the last purchase price, like inventories."""

    def setUp(self):
        from datetime import date

        from apps.purchasing.models import Invoice, InvoiceLine

        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Price Site", code="PRICE-SITE")
        self.supplier = Supplier.objects.create(name="Fournisseur Test")
        self.product = SupplierProduct.objects.create(supplier=self.supplier, name="BEURRE TEST", uom="kg", category="bof")
        old = Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number="F-OLD", invoice_date=date(2026, 3, 1))
        new = Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number="F-NEW", invoice_date=date(2026, 4, 1))
        # Unit price left stale on purpose: the price comes from line total / quantity.
        lines = [
            InvoiceLine.objects.create(invoice=old, supplier_product=self.product, qty_value="10", qty_unit="kg", unit_price="1", line_total="60"),
            InvoiceLine.objects.create(invoice=new, supplier_product=self.product, qty_value="2", qty_unit="kg", unit_price="1", line_total="18"),
        ]
        for line, when in zip(lines, ["2026-03-01T08:00:00Z", "2026-04-01T08:00:00Z"]):
            InventoryMovement.objects.create(
                site=self.site, supplier_product=self.product, movement_type="IN", qty_value=line.qty_value, qty_unit="kg",
                happened_at=when, ref_type="invoice_line_fallback", ref_id=str(line.id),
            )
        InventoryMovement.objects.create(
            site=self.site, supplier_product=self.product, movement_type="OUT", qty_value="7", qty_unit="kg",
            happened_at="2026-04-02T08:00:00Z", ref_type="inventory_adjustment",
        )

    def _row(self, name):
        response = self.client.get(f"/api/v1/inventory/stock-summary/?site={self.site.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return next(row for row in response.json()["results"] if row["product_name"] == name)

    def test_linked_product_uses_last_purchase_price(self):
        row = self._row("BEURRE TEST")
        self.assertEqual(row["current_stock"], "5.000")
        # Last price 18 / 2 = 9.00 (the weighted average would have been 6.50).
        self.assertEqual(row["last_unit_price"], "9.0000")
        self.assertEqual(row["price_date"], "2026-04-01")
        self.assertEqual(row["price_document"], "F-NEW")
        self.assertEqual(row["stock_value"], "45.00")
        self.assertNotIn("weighted_avg_cost", row)

    def test_unlinked_product_uses_its_last_priced_entry(self):
        from datetime import date

        from apps.purchasing.models import Invoice, InvoiceLine

        invoice = Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number="F-RAW", invoice_date=date(2026, 5, 1))
        priced = InvoiceLine.objects.create(invoice=invoice, raw_product_name="SEL GRIS", qty_value="4", qty_unit="kg", line_total="10")
        unpriced = InvoiceLine.objects.create(invoice=invoice, raw_product_name="SEL GRIS", qty_value="1", qty_unit="kg")
        for line, when in [(priced, "2026-05-01T08:00:00Z"), (unpriced, "2026-05-02T08:00:00Z")]:
            InventoryMovement.objects.create(
                site=self.site, raw_product_name="SEL GRIS", movement_type="IN", qty_value=line.qty_value, qty_unit="kg",
                happened_at=when, ref_type="invoice_line_fallback", ref_id=str(line.id),
            )
        row = self._row("SEL GRIS")
        self.assertEqual((row["last_unit_price"], row["price_document"], row["stock_value"]), ("2.5000", "F-RAW", "12.50"))

    def test_product_without_any_price_has_no_value(self):
        InventoryMovement.objects.create(
            site=self.site, raw_product_name="SANS PRIX", movement_type="IN", qty_value="3", qty_unit="pc",
            happened_at="2026-05-01T08:00:00Z",
        )
        row = self._row("SANS PRIX")
        self.assertEqual((row["last_unit_price"], row["stock_value"]), (None, None))
