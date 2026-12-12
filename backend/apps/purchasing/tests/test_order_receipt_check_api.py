"""Ordered vs delivered, line by line (read-only)."""

import datetime as dt
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, Site
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine

DAY = dt.date(2026, 12, 14)


class OrderReceiptCheckApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        token = issue_access_token(organization_id=self.organization.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.site = Site.objects.create(organization=self.organization, name="Cuisine", code="CUISINE")
        self.store = Site.objects.create(organization=self.organization, name="Compta centrale", code="COMPTA")
        self.ats = Supplier.objects.create(organization=self.organization, name="ATS")
        self.metro = Supplier.objects.create(organization=self.organization, name="Metro")
        self.mozza = SupplierProduct.objects.create(supplier=self.ats, name="Mozza 2,5kg", uom="kg", supplier_sku="MZ25")
        self.order = PurchaseOrder.objects.create(
            site=self.site, supplier=self.ats, supplier_name="ATS", delivery_date=DAY, status="sent"
        )
        self.line(0, "Mozza rapé 2,5kg", "MZ25", product=self.mozza, packs="3", pack="2.5", value="7.5", unit="kg")
        self.line(1, "Pulpe de tomate", "TOM41", value="8", unit="kg")
        self.line(2, "Huile d'olive", "", value="5", unit="l")
        self.line(3, "Basilic", "", value="0.25", unit="kg")

    def line(self, position, name, code, product=None, packs=None, pack=None, value=None, unit="kg"):
        PurchaseOrderLine.objects.create(
            order=self.order, position=position, product_name=name, supplier_code=code, supplier_product=product,
            qty_packs=packs, pack_qty=pack, pack_unit="kg" if pack else "", qty_value=value, unit=unit,
        )

    def receipt(self, number, day, supplier=None, site=None, lines=()):
        receipt = GoodsReceipt.objects.create(
            site=site or self.store, supplier=supplier or self.ats, delivery_note_number=number,
            received_at=timezone.make_aware(dt.datetime.combine(day, dt.time(7, 30))),
        )
        for name, code, qty, unit, product in lines:
            GoodsReceiptLine.objects.create(
                receipt=receipt, raw_product_name=name, supplier_code=code, qty_value=qty, qty_unit=unit,
                supplier_product=product,
            )
        return receipt

    def check(self, receipts=None):
        url = f"/api/v1/purchase-orders/{self.order.id}/receipt-check/"
        if receipts is not None:
            url += "?receipts=" + ",".join(str(r.id) for r in receipts)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_ordered_vs_delivered_line_by_line(self):
        self.receipt(
            "BL-1", DAY,
            lines=[
                ("MOZZA RAPEE", "", "2", "pc", self.mozza),  # packs counted: 2 of 3
                ("Pulpe tomate 4,1kg", "TOM41", "8200", "g", None),  # 8.2 kg for 8 kg: within 5 %
                ("huile d'olive", "", "2", "pc", None),  # name match, unit not convertible
                ("Persil", "PER1", "0.5", "kg", None),  # not ordered
            ],
        )
        body = self.check()
        by_name = {line["product_name"]: line for line in body["lines"]}
        mozza = by_name["Mozza rapé 2,5kg"]
        self.assertEqual((mozza["in_packs"], mozza["ordered"], mozza["delivered"], mozza["status"]), (True, "3.000", "2.000", "short"))
        self.assertEqual(mozza["difference"], "-1.000")
        self.assertEqual(by_name["Pulpe de tomate"]["status"], "ok")
        self.assertEqual(by_name["Pulpe de tomate"]["delivered"], "8.200")
        self.assertEqual(by_name["Huile d'olive"]["status"], "unit_mismatch")
        self.assertEqual(by_name["Huile d'olive"]["delivered_other_units"], ["2 pc"])
        self.assertEqual(by_name["Basilic"]["status"], "missing")
        self.assertEqual([item["product_name"] for item in body["not_ordered"]], ["Persil"])
        self.assertEqual(body["counts"], {"ok": 1, "short": 1, "over": 0, "missing": 1, "unit_mismatch": 1, "not_ordered": 1})

    def test_packs_ordered_and_weight_delivered(self):
        self.receipt("BL-1", DAY, lines=[("Mozza", "MZ25", "10", "kg", None)])
        mozza = self.check()["lines"][0]
        self.assertEqual((mozza["delivered"], mozza["status"]), ("4.000", "over"))  # 10 kg = 4 packs of 2.5 kg

    def test_candidates_window_supplier_and_selection(self):
        before = self.receipt("BL-0", DAY - dt.timedelta(days=1), lines=[("Mozza", "MZ25", "1", "pc", None)])
        same_day = self.receipt("BL-1", DAY, site=self.site, lines=[("Mozza", "MZ25", "2", "pc", None)])
        self.receipt("BL-OLD", DAY - dt.timedelta(days=5), lines=[("Mozza", "MZ25", "9", "pc", None)])
        self.receipt("BL-METRO", DAY, supplier=self.metro, lines=[("Mozza", "MZ25", "9", "pc", None)])
        body = self.check()
        self.assertEqual([r["delivery_note"] for r in body["receipts"]], ["BL-0", "BL-1"])
        self.assertEqual(body["lines"][0]["delivered"], "3.000")
        only_same_day = self.check(receipts=[same_day])
        self.assertEqual(only_same_day["lines"][0]["delivered"], "2.000")
        self.assertEqual([r["selected"] for r in only_same_day["receipts"]], [False, True])
        self.assertTrue(before)

    def test_order_without_linked_supplier(self):
        self.order.supplier = None
        self.order.save()
        body = self.check()
        self.assertFalse(body["supplier_linked"])
        self.assertEqual(body["receipts"], [])
        self.assertEqual({line["status"] for line in body["lines"]}, {"missing"})

    def test_bad_ids_and_other_organization(self):
        self.assertEqual(self.client.get(f"/api/v1/purchase-orders/{self.order.id}/receipt-check/?receipts=x").status_code, 400)
        other = Organization.objects.create(name="Other", slug="other")
        token = issue_access_token(organization_id=other.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get(f"/api/v1/purchase-orders/{self.order.id}/receipt-check/").status_code, 404)
        self.assertEqual(Decimal(PurchaseOrderLine.objects.count()), Decimal("4"))
