from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct


class SupplierApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")

    def test_list_suppliers_returns_200(self):
        response = self.client.get("/api/v1/suppliers/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), [])

    def test_create_supplier_returns_201(self):
        payload = {
            "name": "Metro",
            "vat_number": "IT12345678901",
            "metadata": {"source": "manual"},
        }

        response = self.client.post("/api/v1/suppliers/", payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Supplier.objects.count(), 1)
        self.assertEqual(Supplier.objects.first().name, "Metro")

    def test_create_supplier_rejects_normalized_duplicate_name(self):
        Supplier.objects.create(name="ATSCASH")

        response = self.client.post(
            "/api/v1/suppliers/",
            {"name": "ATS CASH", "metadata": {"source": "manual"}},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.json()["field_errors"])

    def test_list_supplier_products_returns_200(self):
        supplier = Supplier.objects.create(name="Supplier A")
        SupplierProduct.objects.create(
            supplier=supplier,
            name="Tomatoes",
            uom="kg",
        )

        response = self.client.get(f"/api/v1/suppliers/{supplier.id}/products/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], "Tomatoes")

    def test_create_supplier_product_returns_201(self):
        supplier = Supplier.objects.create(name="Supplier B")
        payload = {
            "name": "Olive oil",
            "supplier_sku": "SKU-001",
            "ean": "1234567890123",
            "uom": "l",
            "pack_qty": "1.000",
            "active": True,
            "traceability_flag": False,
            "allergens": [],
            "metadata": {"origin": "IT"},
        }

        response = self.client.post(f"/api/v1/suppliers/{supplier.id}/products/", payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(SupplierProduct.objects.count(), 1)
        created = SupplierProduct.objects.first()
        self.assertEqual(created.supplier_id, supplier.id)
        self.assertEqual(created.name, "Olive oil")

    def test_patch_supplier_product_category_returns_200(self):
        supplier = Supplier.objects.create(name="Supplier C")
        product = SupplierProduct.objects.create(
            supplier=supplier,
            name="Crevettes surgelees",
            supplier_sku="SURG-01",
            uom="kg",
            category="poissons",
        )

        response = self.client.patch(
            f"/api/v1/suppliers/{supplier.id}/products/{product.id}/",
            {"category": "surgeles"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        product.refresh_from_db()
        self.assertEqual(product.category, "surgeles")


class SupplierDeleteApiTests(APITestCase):
    """A supplier can be deleted with its products, never while invoices or delivery notes point to it."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.supplier = Supplier.objects.create(name="Fournisseur créé par erreur")
        SupplierProduct.objects.create(supplier=self.supplier, name="Produit 1", uom="kg")
        SupplierProduct.objects.create(supplier=self.supplier, name="Produit 2", uom="pc")

    def test_unused_supplier_is_deleted_with_its_products(self):
        response = self.client.delete(f"/api/v1/suppliers/{self.supplier.id}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(response.json(), {"deleted_products": 2})
        self.assertFalse(Supplier.objects.filter(id=self.supplier.id).exists())
        self.assertEqual(SupplierProduct.objects.count(), 0)

    def test_supplier_with_an_invoice_is_kept(self):
        from apps.core.models import Site
        from apps.purchasing.models import Invoice

        site = Site.objects.create(name="Site test", code="SITE-DEL")
        Invoice.objects.create(site=site, supplier=self.supplier, invoice_number="F-1", invoice_date="2026-12-18")

        response = self.client.delete(f"/api/v1/suppliers/{self.supplier.id}/")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.json()["code"], "supplier_in_use")
        self.assertEqual(response.json()["invoices"], 1)
        self.assertTrue(Supplier.objects.filter(id=self.supplier.id).exists())
        self.assertEqual(SupplierProduct.objects.count(), 2)
