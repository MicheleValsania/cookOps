"""Saved orders: one draft per supplier and delivery day, then sent (frozen)."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, Site
from apps.inventory.models import InventoryMovement
from apps.purchasing.models import PurchaseOrder

DRAFTS = "/api/v1/purchase-orders/drafts/"
DAY = "2026-12-14"


class OrderFixtures(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.authenticate(self.organization)
        self.site = Site.objects.create(organization=self.organization, name="Cuisine", code="CUISINE")
        self.store = Site.objects.create(organization=self.organization, name="Compta centrale", code="COMPTA")
        self.fiches_supplier = str(uuid.uuid4())
        self.ats = Supplier.objects.create(
            organization=self.organization, name="ATS Cash", metadata={"fiches_supplier_id": self.fiches_supplier}
        )
        self.mozza_id = str(uuid.uuid4())
        self.mozza = SupplierProduct.objects.create(
            supplier=self.ats, name="Mozza 2,5kg", uom="kg", supplier_sku="MZ25", pack_qty="2.5",
            metadata={"fiches_product_id": self.mozza_id, "pack_uom": "kg"},
        )
        InventoryMovement.objects.create(
            site=self.store, supplier_product=self.mozza, movement_type="IN", qty_value="3.5", qty_unit="kg",
            happened_at=timezone.now(),
        )

    def authenticate(self, organization):
        token = issue_access_token(organization_id=organization.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def payload(self, lines=None, **extra):
        body = {
            "site": str(self.site.id),
            "stock_site": str(self.store.id),
            "supplier_name": "ATS",
            "fiches_supplier_id": self.fiches_supplier,
            "delivery_date": DAY,
            "plan_date_from": "2026-12-14",
            "plan_date_to": "2026-12-15",
            "lines": lines
            if lines is not None
            else [
                {"product_id": self.mozza_id, "product_name": "Mozza rapé 2,5kg", "supplier_code": "MZ25",
                 "unit": "kg", "need_qty": "6.4", "order_qty": "3", "order_in": "packs"},
                {"product_id": str(uuid.uuid4()), "product_name": "Basilic", "unit": "kg",
                 "need_qty": "0.2", "order_qty": "0,25", "order_in": "unit"},
            ],
        }
        body.update(extra)
        return body


class PurchaseOrderApiTests(OrderFixtures):
    def test_draft_keeps_quantity_and_snapshot_computed_by_the_server(self):
        response = self.client.post(DRAFTS, self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        order = response.json()
        self.assertEqual((order["status"], order["supplier"], order["delivery_date"]), ("draft", str(self.ats.id), DAY))
        mozza, basil = order["lines"]
        self.assertEqual(mozza["supplier_product"], str(self.mozza.id))
        self.assertEqual((mozza["qty_packs"], mozza["pack_qty"], mozza["pack_unit"]), ("3.000", "2.500", "kg"))
        self.assertEqual(mozza["qty_value"], "7.500")  # 3 packs of 2.5 kg
        self.assertEqual((mozza["need_qty"], mozza["stock_qty"]), ("6.400", "3.500"))
        self.assertIsNone(basil["qty_packs"])
        self.assertEqual((basil["qty_value"], basil["unit"]), ("0.250", "kg"))

    def test_saving_again_replaces_the_draft_of_the_same_supplier_and_day(self):
        first = self.client.post(DRAFTS, self.payload(), format="json").json()
        lines = self.payload()["lines"][:1]
        lines[0]["order_qty"] = "2"
        second = self.client.post(DRAFTS, self.payload(lines=lines), format="json")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["id"], first["id"])
        self.assertEqual([line["qty_packs"] for line in second.json()["lines"]], ["2.000"])
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_sent_order_is_frozen_and_a_new_save_is_a_supplementary_draft(self):
        order = self.client.post(DRAFTS, self.payload(), format="json").json()
        sent = self.client.post(f"/api/v1/purchase-orders/{order['id']}/mark-sent/")
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(sent.json()["status"], "sent")
        self.assertIsNotNone(sent.json()["sent_at"])
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{order['id']}/mark-sent/").status_code, 409)
        self.assertEqual(self.client.delete(f"/api/v1/purchase-orders/{order['id']}/").status_code, 409)
        again = self.client.post(DRAFTS, self.payload(), format="json")
        self.assertEqual(again.status_code, 201)
        self.assertNotEqual(again.json()["id"], order["id"])
        listed = self.client.get(f"/api/v1/purchase-orders/?site={self.site.id}&delivery_date={DAY}").json()["results"]
        self.assertEqual(sorted(item["status"] for item in listed), ["draft", "sent"])

    def test_draft_can_be_deleted(self):
        order = self.client.post(DRAFTS, self.payload(), format="json").json()
        self.assertEqual(self.client.delete(f"/api/v1/purchase-orders/{order['id']}/").status_code, 204)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_validation(self):
        no_qty = self.payload()["lines"]
        for line in no_qty:
            line["order_qty"] = "0"
        self.assertEqual(self.client.post(DRAFTS, self.payload(lines=no_qty), format="json").status_code, 400)
        packs_without_pack = self.payload()["lines"][1:]
        packs_without_pack[0]["order_in"] = "packs"
        self.assertEqual(self.client.post(DRAFTS, self.payload(lines=packs_without_pack), format="json").status_code, 400)
        self.assertEqual(self.client.post(DRAFTS, self.payload(delivery_date="14/12"), format="json").status_code, 400)
        bad_qty = self.payload()["lines"][:1]
        bad_qty[0]["order_qty"] = "-1"
        self.assertEqual(self.client.post(DRAFTS, self.payload(lines=bad_qty), format="json").status_code, 400)
        self.assertEqual(self.client.get(f"/api/v1/purchase-orders/?site={self.site.id}&delivery_date=x").status_code, 400)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_other_organization_cannot_see_or_change_orders(self):
        order = self.client.post(DRAFTS, self.payload(), format="json").json()
        other = Organization.objects.create(name="Restaurant Test", slug="restaurant-test")
        self.authenticate(other)
        self.assertEqual(self.client.get(f"/api/v1/purchase-orders/{order['id']}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/purchase-orders/{order['id']}/mark-sent/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/v1/purchase-orders/{order['id']}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/purchase-orders/?site={self.site.id}").json()["results"], [])
        self.assertEqual(self.client.post(DRAFTS, self.payload(), format="json").status_code, 404)
        self.assertEqual(Decimal(PurchaseOrder.objects.get().lines.first().qty_packs), Decimal("3"))


class PurchaseOrderManualLinesAndOutcomeTests(OrderFixtures):
    def manual(self, name, qty, unit, product=None):
        line = {"source": "manual", "product_name": name, "unit": unit, "order_qty": qty, "order_in": "unit"}
        if product:
            line["supplier_product_id"] = str(product.id)
        return line

    def test_manual_lines_are_saved_next_to_the_need(self):
        lines = self.payload()["lines"][:1] + [self.manual("Liquide vaisselle", "2", "pc", self.mozza), self.manual("Citrons", "3", "kg")]
        order = self.client.post(DRAFTS, self.payload(lines=lines), format="json").json()
        need, product_line, free_line = order["lines"]
        self.assertEqual(need["source"], "need")
        self.assertEqual((product_line["source"], product_line["supplier_product"], product_line["supplier_code"]), ("manual", str(self.mozza.id), "MZ25"))
        self.assertEqual((free_line["qty_value"], free_line["unit"], free_line["need_qty"], free_line["qty_packs"]), ("3.000", "kg", None, None))

    def test_manual_line_rules(self):
        other = Organization.objects.create(name="Other", slug="other")
        foreign = SupplierProduct.objects.create(
            supplier=Supplier.objects.create(organization=other, name="X"), name="X", uom="kg"
        )
        for bad in (
            self.manual("X", "1", "kg", foreign),
            {**self.manual("Citrons", "1", "kg"), "order_in": "packs"},
            {**self.manual("Citrons", "1", "kg"), "source": "other"},
        ):
            response = self.client.post(DRAFTS, self.payload(lines=[bad]), format="json")
            self.assertEqual(response.status_code, 400, bad)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_receipt_outcome_only_on_sent_orders(self):
        order = self.client.post(DRAFTS, self.payload(), format="json").json()
        url = f"/api/v1/purchase-orders/{order['id']}/receipt-outcome/"
        self.assertEqual(self.client.post(url, {"outcome": "ok"}, format="json").status_code, 409)
        self.client.post(f"/api/v1/purchase-orders/{order['id']}/mark-sent/")
        self.assertEqual(self.client.post(url, {"outcome": "maybe"}, format="json").status_code, 400)
        issue = self.client.post(url, {"outcome": "issue", "note": "Mozza: 1 colis manquant, avoir demandé"}, format="json")
        self.assertEqual(issue.status_code, 200)
        body = issue.json()
        self.assertEqual((body["receipt_outcome"], body["receipt_note"]), ("issue", "Mozza: 1 colis manquant, avoir demandé"))
        self.assertIsNotNone(body["receipt_checked_at"])
        reset = self.client.post(url, {"outcome": ""}, format="json").json()
        self.assertEqual((reset["receipt_outcome"], reset["receipt_checked_at"]), ("", None))
