"""Order proposal: stock and pack sizes next to the Fiches needs; the chef decides the quantity."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core import units
from apps.core.models import Organization, Site
from apps.inventory.models import InventoryMovement, InventorySession

URL = "/api/v1/servizio/order-proposal"


class UnitConversionTests(TestCase):
    def test_converts_within_a_family_only(self):
        self.assertEqual(units.convert(Decimal("2.5"), "kg", "g"), Decimal("2500"))
        self.assertEqual(units.convert(Decimal("75"), "cl", "l"), Decimal("0.75"))
        self.assertEqual(units.convert(Decimal("3"), "PC", "pc"), Decimal("3"))
        self.assertIsNone(units.convert(Decimal("1"), "kg", "l"))
        self.assertIsNone(units.convert(Decimal("1"), "kg", "carton"))


class OrderProposalApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.authenticate(self.organization)
        self.kitchen = Site.objects.create(organization=self.organization, name="Cuisine", code="CUISINE")
        self.store = Site.objects.create(organization=self.organization, name="Compta centrale", code="COMPTA")
        self.fiches_supplier = str(uuid.uuid4())
        self.ats = Supplier.objects.create(
            organization=self.organization, name="ATS", metadata={"fiches_supplier_id": self.fiches_supplier}
        )
        self.other_supplier = Supplier.objects.create(organization=self.organization, name="Metro")
        self.mozza_id = str(uuid.uuid4())
        self.mozza = self.product(self.ats, "Mozza rapé 2,5kg", self.mozza_id, pack_qty="2.5", pack_uom="kg", sku="MZ25")

    def authenticate(self, organization):
        token = issue_access_token(organization_id=organization.id, role="owner", kind="test")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def product(self, supplier, name, fiches_id, pack_qty=None, pack_uom=None, sku=None):
        metadata = {"fiches_product_id": fiches_id}
        if pack_uom:
            metadata["pack_uom"] = pack_uom
        return SupplierProduct.objects.create(
            supplier=supplier, name=name, uom="kg", supplier_sku=sku, pack_qty=pack_qty, metadata=metadata
        )

    def move(self, product, movement_type, qty, unit, site=None):
        InventoryMovement.objects.create(
            site=site or self.store,
            supplier_product=product,
            movement_type=movement_type,
            qty_value=qty,
            qty_unit=unit,
            happened_at=timezone.now(),
        )

    def post(self, lines, site=None):
        return self.client.post(URL, {"stock_site": str((site or self.store).id), "lines": lines}, format="json")

    def need(self, product_id, qty, unit, supplier_id=None):
        return {"product_id": product_id, "qty": qty, "unit": unit, "supplier_id": supplier_id or self.fiches_supplier}

    def test_stock_and_packs_are_shown_without_deciding_the_order(self):
        self.move(self.mozza, "IN", "5", "kg")
        self.move(self.mozza, "OUT", "1.5", "kg")
        self.move(self.mozza, "IN", "100", "kg", site=self.kitchen)  # other site: ignored
        response = self.post([self.need(self.mozza_id, "6.4", "kg")])
        self.assertEqual(response.status_code, 200, response.content)
        line = response.json()["lines"][0]
        self.assertTrue(line["linked"])
        self.assertEqual(line["supplier_product"]["sku"], "MZ25")
        self.assertEqual(line["stock"], {"qty": "3.500", "unit": "kg", "partial": False})
        self.assertEqual(line["pack"]["qty_in_need_unit"], "2.500000")
        self.assertEqual(line["packs_for_need"], 3)  # 6.4 kg -> 3 packs of 2.5 kg, stock not subtracted
        self.assertEqual(line["packs_net_of_stock"], 2)  # future automatic mode: (6.4 - 3.5) / 2.5
        self.assertEqual(response.json()["stock_site"]["name"], "Compta centrale")

    def test_stock_is_converted_to_the_unit_of_the_need(self):
        self.move(self.mozza, "IN", "1500", "g")
        line = self.post([self.need(self.mozza_id, "6.4", "kg")]).json()["lines"][0]
        self.assertEqual(line["stock"]["qty"], "1.500")

    def test_stock_in_an_incompatible_unit_is_flagged_not_added(self):
        self.move(self.mozza, "IN", "2", "kg")
        self.move(self.mozza, "IN", "4", "pc")
        line = self.post([self.need(self.mozza_id, "6.4", "kg")]).json()["lines"][0]
        self.assertEqual(line["stock"], {"qty": "2.000", "unit": "kg", "partial": True})

    def test_stock_of_every_linked_product_counts_and_the_fiches_supplier_is_preferred(self):
        metro_mozza = self.product(self.other_supplier, "Mozza Metro 1kg", self.mozza_id, pack_qty="1", pack_uom="kg")
        self.move(metro_mozza, "IN", "2", "kg")
        self.move(self.mozza, "IN", "1", "kg")
        line = self.post([self.need(self.mozza_id, "6.4", "kg")]).json()["lines"][0]
        self.assertEqual(line["supplier_product"]["supplier"], "ATS")
        self.assertEqual(line["stock"]["qty"], "3.000")

    def test_unlinked_product_and_product_without_pack(self):
        loose_id = str(uuid.uuid4())
        self.product(self.ats, "Basilic", loose_id)
        response = self.post([self.need(str(uuid.uuid4()), "1", "kg"), self.need(loose_id, "0.2", "kg")])
        unlinked, loose = response.json()["lines"]
        self.assertFalse(unlinked["linked"])
        self.assertIsNone(unlinked["stock"])
        self.assertIsNone(unlinked["packs_for_need"])
        self.assertTrue(loose["linked"])
        self.assertIsNone(loose["pack"])
        self.assertIsNone(loose["stock"])  # no movement recorded: unknown, not zero

    def test_last_complete_inventory_date(self):
        closed = timezone.now() - timedelta(days=3)
        InventorySession.objects.create(site=self.store, status="closed", count_scope="site", closed_at=closed)
        InventorySession.objects.create(site=self.store, status="closed", count_scope="sector", closed_at=timezone.now())
        body = self.post([self.need(self.mozza_id, "1", "kg")]).json()
        self.assertEqual(body["last_complete_inventory_at"], closed.isoformat())

    def test_validation(self):
        self.assertEqual(self.post([]).status_code, 400)
        self.assertEqual(self.post([{"product_id": self.mozza_id, "qty": "-1"}]).status_code, 400)
        self.assertEqual(
            self.client.post(URL, {"stock_site": "nope", "lines": [self.need(self.mozza_id, "1", "kg")]}, format="json").status_code,
            400,
        )

    def test_other_organization_sees_neither_the_site_nor_the_products(self):
        other = Organization.objects.create(name="Restaurant Test", slug="restaurant-test")
        other_site = Site.objects.create(organization=other, name="Other", code="OTHER")
        self.assertEqual(self.post([self.need(self.mozza_id, "1", "kg")], site=other_site).status_code, 404)
        self.authenticate(other)
        line = self.post([self.need(self.mozza_id, "1", "kg")], site=other_site).json()["lines"][0]
        self.assertFalse(line["linked"])
