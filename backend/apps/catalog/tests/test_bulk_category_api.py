from django.conf import settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization

URL = "/api/v1/supplier-products/bulk-category/"


class SupplierProductBulkCategoryTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.other = Organization.objects.create(name="Autre restaurant", slug="autre-restaurant")
        supplier = Supplier.objects.create(organization=self.org, name="Boucherie Test")
        other_supplier = Supplier.objects.create(organization=self.other, name="Autre fournisseur")
        self.a = SupplierProduct.objects.create(supplier=supplier, name="ENTRECOTE", uom="kg")
        self.b = SupplierProduct.objects.create(supplier=supplier, name="BAVETTE", uom="kg", category="epicerie")
        self.foreign = SupplierProduct.objects.create(supplier=other_supplier, name="AUTRE", uom="kg")
        token = issue_access_token(organization_id=str(self.org.id), role="owner")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_sets_one_category_on_many_products(self):
        response = self.client.post(URL, {"ids": [str(self.a.id), str(self.b.id)], "category": "viande"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["updated"], 2)
        self.a.refresh_from_db()
        self.b.refresh_from_db()
        self.assertEqual((self.a.category, self.b.category), ("viande", "viande"))

    def test_empty_category_removes_it(self):
        response = self.client.post(URL, {"ids": [str(self.b.id)], "category": ""}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.b.refresh_from_db()
        self.assertIsNone(self.b.category)

    def test_products_of_another_organization_are_not_changed(self):
        response = self.client.post(URL, {"ids": [str(self.a.id), str(self.foreign.id)], "category": "viande"}, format="json")
        self.assertEqual(response.json(), {"updated": 1, "ignored": 1, "category": "viande"})
        self.foreign.refresh_from_db()
        self.assertIsNone(self.foreign.category)

    def test_unknown_category_and_bad_ids_are_refused(self):
        for body in (
            {"ids": [str(self.a.id)], "category": "dessert"},
            {"ids": [], "category": "viande"},
            {"ids": ["not-an-id"], "category": "viande"},
        ):
            self.assertEqual(self.client.post(URL, body, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.a.refresh_from_db()
        self.assertIsNone(self.a.category)
