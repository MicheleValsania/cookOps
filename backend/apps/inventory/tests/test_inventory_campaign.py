from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.inventory.models import InventoryCountLine, InventoryMovement, InventorySector, InventorySession, StockPoint


class InventoryCampaignTests(APITestCase):
    """A site counted across several zones and stock points, as at Compta centrale."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        supplier = Supplier.objects.create(name="Metro")
        self.butter = SupplierProduct.objects.create(supplier=supplier, name="Beurre", supplier_sku="BEU-1", uom="kg")
        self.flour = SupplierProduct.objects.create(supplier=supplier, name="Farine", supplier_sku="FAR-1", uom="kg")
        self.garage = InventorySector.objects.create(site=self.site, name="Garage")
        self.snack = InventorySector.objects.create(site=self.site, name="Snack bar")
        self.cold_room = StockPoint.objects.create(site=self.site, sector=self.garage, name="Chambre froide 1")
        self.snack_fridge = StockPoint.objects.create(site=self.site, sector=self.snack, name="Frigo snack")
        self._receive(self.butter, "10.000")

    def _receive(self, product, qty):
        InventoryMovement.objects.create(
            site=self.site, supplier_product=product, supplier_code=product.supplier_sku, raw_product_name=product.name,
            movement_type="IN", qty_value=qty, qty_unit="kg", happened_at="2026-12-01T08:00:00Z",
            ref_type="goods_receipt_line", ref_id=f"seed-{product.id}",
        )

    def _session(self, **extra):
        payload = {"site": str(self.site.id), "count_scope": "site", "source_app": "cookops_web", **extra}
        response = self.client.post("/api/v1/inventory/sessions/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.json()["id"]

    def _count(self, session_id, point, product, qty):
        response = self.client.post(
            f"/api/v1/inventory/sessions/{session_id}/lines/bulk-upsert/",
            {"lines": [{"stock_point": str(point.id), "supplier_product": str(product.id), "qty_value": qty, "qty_unit": "kg"}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def _stock(self, product):
        total = 0
        for m in InventoryMovement.objects.filter(site=self.site, supplier_product=product):
            total += -m.qty_value if m.movement_type == "OUT" else m.qty_value
        return total

    def test_counts_in_several_points_are_added_up_at_close(self):
        session_id = self._session()
        self._count(session_id, self.cold_room, self.butter, "6.000")
        self._count(session_id, self.snack_fridge, self.butter, "4.000")

        summary = self.client.get(f"/api/v1/inventory/sessions/{session_id}/summary/").json()
        self.assertTrue(summary["adjusts_stock"])
        self.assertEqual(summary["products"][0]["counted"], "10.000")
        self.assertEqual(summary["products"][0]["delta"], "0.000")

        response = self.client.post(f"/api/v1/inventory/sessions/{session_id}/close/", {}, format="json")
        self.assertEqual(response.json()["created_adjustments"], 0)
        self.assertEqual(self._stock(self.butter), 10)

    def test_expected_stock_is_taken_at_close_not_at_count(self):
        session_id = self._session()
        self._count(session_id, self.cold_room, self.butter, "13.000")
        self._receive(self.butter, "3.000")  # delivery recorded after the line was counted

        self.client.post(f"/api/v1/inventory/sessions/{session_id}/close/", {}, format="json")

        self.assertEqual(self._stock(self.butter), 13)
        line = InventoryCountLine.objects.get(session_id=session_id)
        self.assertEqual(str(line.expected_qty), "13.000")

    def test_partial_count_is_recorded_without_touching_stock(self):
        session_id = self._session(sector=str(self.garage.id), count_scope="sector")
        self._count(session_id, self.cold_room, self.butter, "6.000")

        response = self.client.post(f"/api/v1/inventory/sessions/{session_id}/close/", {}, format="json")

        self.assertFalse(response.json()["adjusts_stock"])
        self.assertEqual(InventorySession.objects.get(id=session_id).status, "closed")
        self.assertEqual(self._stock(self.butter), 10)

    def test_suggestions_reuse_previous_points_and_list_unplaced_stock(self):
        first = self._session()
        self._count(first, self.cold_room, self.butter, "10.000")
        self.client.post(f"/api/v1/inventory/sessions/{first}/close/", {}, format="json")
        self._receive(self.flour, "25.000")

        second = self._session()
        suggestions = self.client.get(f"/api/v1/inventory/sessions/{second}/suggestions/").json()

        self.assertEqual(suggestions["previous_session"]["id"], first)
        point_items = suggestions["by_point"][str(self.cold_room.id)]
        self.assertEqual([item["product_name"] for item in point_items], ["Beurre"])
        self.assertEqual(point_items[0]["previous_qty"], "10.000")
        self.assertEqual([item["product_name"] for item in suggestions["unplaced"]], ["Farine"])

    def test_merge_stock_points_moves_counts_and_adds_duplicates(self):
        duplicate = StockPoint.objects.create(site=self.site, sector=self.garage, name="Chambre froide 1 bis")
        session_id = self._session()
        self._count(session_id, self.cold_room, self.butter, "6.000")
        self._count(session_id, duplicate, self.butter, "1.500")

        response = self.client.post(
            f"/api/v1/inventory/stock-points/{duplicate.id}/merge/", {"into": str(self.cold_room.id)}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(StockPoint.objects.filter(id=duplicate.id).exists())
        line = InventoryCountLine.objects.get(session_id=session_id)
        self.assertEqual(line.stock_point_id, self.cold_room.id)
        self.assertEqual(str(line.qty_value), "7.500")

    def test_merge_refuses_points_of_another_site(self):
        other_site = Site.objects.create(name="Other", code="OTHER")
        other_sector = InventorySector.objects.create(site=other_site, name="X")
        other_point = StockPoint.objects.create(site=other_site, sector=other_sector, name="Y")

        response = self.client.post(
            f"/api/v1/inventory/stock-points/{self.cold_room.id}/merge/", {"into": str(other_point.id)}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
