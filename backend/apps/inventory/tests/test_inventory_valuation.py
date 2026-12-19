from datetime import date, datetime, timezone
from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.inventory.models import InventoryCountLine, InventorySector, InventorySession, StockPoint
from apps.inventory.valuation import last_purchase_prices
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, Invoice, InvoiceLine


class InventoryValuationTests(APITestCase):
    """Valuation at the last purchase price at the inventory date, in the unit the product is bought in."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Val Site", code="VAL")
        self.supplier = Supplier.objects.create(name="ATS Val")
        self.polpa = SupplierProduct.objects.create(supplier=self.supplier, name="5KG POLPA", uom="pc", category="epicerie")
        self.beurre = SupplierProduct.objects.create(supplier=self.supplier, name="BEURRE", uom="kg", category="bof")
        self.never = SupplierProduct.objects.create(supplier=self.supplier, name="JAMAIS ACHETE", uom="pc", category="epicerie")
        sector = InventorySector.objects.create(site=self.site, name="Cuisine")
        self.point = StockPoint.objects.create(site=self.site, sector=sector, name="Réserve")
        self._invoice("F-03", date(2026, 3, 10), [(self.polpa, "2", "pc", "17.70"), (self.beurre, "3", "kg", "23.25")])
        self._invoice("F-04", date(2026, 4, 5), [(self.polpa, "1", "pc", "9.20")])

    def _invoice(self, number, when, lines):
        invoice = Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number=number, invoice_date=when)
        for product, qty, unit, total in lines:
            InvoiceLine.objects.create(
                invoice=invoice, supplier_product=product, raw_product_name=product.name,
                qty_value=qty, qty_unit=unit, line_total=total,
            )

    def _session(self, closed_at, counts):
        session = InventorySession.objects.create(site=self.site, status="closed", closed_at=closed_at)
        for product, qty, unit in counts:
            InventoryCountLine.objects.create(
                session=session, stock_point=self.point, supplier_product=product, qty_value=qty, qty_unit=unit
            )
        return session

    def test_price_is_the_last_one_on_or_before_the_inventory_date(self):
        march = last_purchase_prices(self.site.id, date(2026, 4, 1))
        april = last_purchase_prices(self.site.id, date(2026, 4, 30))
        self.assertEqual(march[(str(self.polpa.id), "pc")]["unit_price"], Decimal("8.85"))
        self.assertEqual(april[(str(self.polpa.id), "pc")]["unit_price"], Decimal("9.20"))
        self.assertNotIn((str(self.polpa.id), "pc"), last_purchase_prices(self.site.id, date(2026, 3, 1)))

    def test_later_delivery_note_price_wins(self):
        receipt = GoodsReceipt.objects.create(
            site=self.site, supplier=self.supplier, delivery_note_number="BL-1",
            received_at=datetime(2026, 4, 20, 9, tzinfo=timezone.utc),
        )
        GoodsReceiptLine.objects.create(receipt=receipt, supplier_product=self.polpa, qty_value="1", qty_unit="pc", unit_price="9.50")
        price = last_purchase_prices(self.site.id, date(2026, 4, 30))[(str(self.polpa.id), "pc")]
        self.assertEqual((price["unit_price"], price["document"]), (Decimal("9.50"), "BL-1"))

    def test_session_valuation_totals_categories_and_missing_prices(self):
        session = self._session(
            datetime(2026, 4, 1, 18, tzinfo=timezone.utc),
            [(self.polpa, "1.500", "pc"), (self.beurre, "2.350", "kg"), (self.never, "1", "pc")],
        )
        response = self.client.get(f"/api/v1/inventory/sessions/{session.id}/valuation/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertEqual(body["valued_at"], "2026-04-01")
        rows = {row["product_name"]: row for row in body["products"]}
        self.assertEqual(rows["5KG POLPA"]["value"], "13.28")  # 1.5 x 8.85 (March price, not April's 9.20)
        self.assertEqual(rows["BEURRE"]["value"], "18.21")  # 2.35 x 7.75
        self.assertIsNone(rows["JAMAIS ACHETE"]["value"])
        self.assertEqual(body["missing_price_count"], 1)
        self.assertEqual(body["total_value"], "31.49")
        self.assertEqual(body["by_category"], [{"category": "bof", "value": "18.21"}, {"category": "epicerie", "value": "13.28"}])

    def test_other_organization_cannot_read_the_valuation(self):
        session = self._session(datetime(2026, 4, 1, tzinfo=timezone.utc), [(self.polpa, "1", "pc")])
        self.client.credentials()
        response = self.client.get(f"/api/v1/inventory/sessions/{session.id}/valuation/")
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))


class PeriodConsumptionTests(APITestCase):
    """Consumption = opening value + purchases (lines + other charges) - closing value, by category."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Cons Site", code="CONS")
        self.supplier = Supplier.objects.create(name="AEM Cons")
        self.mozza = SupplierProduct.objects.create(supplier=self.supplier, name="MOZZA", uom="kg", category="bof")
        self.trofie = SupplierProduct.objects.create(supplier=self.supplier, name="TROFIE", uom="kg", category="epicerie")
        sector = InventorySector.objects.create(site=self.site, name="Cuisine")
        self.point = StockPoint.objects.create(site=self.site, sector=sector, name="Frigo")
        # Before the opening inventory: gives the opening price, not counted in the period.
        self._invoice("A-1", date(2026, 3, 20), [(self.mozza, "4", "kg", "40.00")])
        # In the period: lines + 4.00 of other charges.
        self._invoice("A-2", date(2026, 4, 10), [(self.mozza, "6", "kg", "72.00"), (self.trofie, "3", "kg", "17.67")], charges=["2.00", "2.00"])
        # After the closing inventory: not counted.
        self._invoice("A-3", date(2026, 5, 3), [(self.trofie, "1", "kg", "6.00")])
        self.opening = self._session(datetime(2026, 3, 31, 20, tzinfo=timezone.utc), [(self.mozza, "2", "kg")])
        self.closing = self._session(datetime(2026, 4, 30, 20, tzinfo=timezone.utc), [(self.mozza, "1", "kg"), (self.trofie, "1", "kg")])

    def _invoice(self, number, when, lines, charges=()):
        invoice = Invoice.objects.create(
            site=self.site, supplier=self.supplier, invoice_number=number, invoice_date=when,
            metadata={"other_charges": [{"label": "frais", "amount": amount} for amount in charges]},
        )
        for product, qty, unit, total in lines:
            InvoiceLine.objects.create(invoice=invoice, supplier_product=product, qty_value=qty, qty_unit=unit, line_total=total)

    def _session(self, closed_at, counts):
        session = InventorySession.objects.create(site=self.site, status="closed", closed_at=closed_at)
        for product, qty, unit in counts:
            InventoryCountLine.objects.create(session=session, stock_point=self.point, supplier_product=product, qty_value=qty, qty_unit=unit)
        return session

    def test_consumption_between_the_two_inventories(self):
        body = self.client.get(f"/api/v1/inventory/sessions/{self.closing.id}/consumption/").json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["opening_session_id"], str(self.opening.id))
        self.assertEqual(body["opening_value"], "20.00")  # 2 kg x 10.00 (March price)
        self.assertEqual(body["purchases_lines"], "89.67")
        self.assertEqual(body["purchases_other_charges"], "4.00")
        self.assertEqual(body["closing_value"], "17.89")  # 1 x 12.00 + 1 x 5.89 (April prices)
        self.assertEqual(body["consumption"], "95.78")  # 20.00 + 93.67 - 17.89
        rows = {row["category"]: row for row in body["by_category"]}
        self.assertEqual(rows["bof"]["consumption"], "80.00")  # 20 + 72 - 12
        self.assertEqual(rows["epicerie"]["consumption"], "11.78")  # 0 + 17.67 - 5.89
        self.assertEqual(body["invoice_count"], 1)

    def test_delivery_note_invoiced_later_is_not_counted_twice(self):
        receipt = GoodsReceipt.objects.create(
            site=self.site, supplier=self.supplier, delivery_note_number="BL-9", received_at=datetime(2026, 4, 12, 8, tzinfo=timezone.utc)
        )
        linked = GoodsReceiptLine.objects.create(receipt=receipt, supplier_product=self.trofie, qty_value="2", qty_unit="kg", unit_price="5.89")
        GoodsReceiptLine.objects.create(receipt=receipt, supplier_product=self.trofie, qty_value="1", qty_unit="kg", unit_price="5.89")
        InvoiceLine.objects.filter(invoice__invoice_number="A-2", supplier_product=self.trofie).update(goods_receipt_line=linked)
        body = self.client.get(f"/api/v1/inventory/sessions/{self.closing.id}/consumption/").json()
        self.assertEqual(body["purchases_lines"], "95.56")  # 89.67 + only the unlinked delivery line (5.89)

    def test_first_inventory_has_no_consumption_yet(self):
        body = self.client.get(f"/api/v1/inventory/sessions/{self.opening.id}/consumption/").json()
        self.assertEqual((body["status"], body["opening_session_id"]), ("no_opening_inventory", None))

    def test_open_session_is_refused(self):
        self.closing.status = "in_progress"
        self.closing.save(update_fields=["status"])
        response = self.client.get(f"/api/v1/inventory/sessions/{self.closing.id}/consumption/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
