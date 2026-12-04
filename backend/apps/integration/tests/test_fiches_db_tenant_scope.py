import uuid
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Organization
from apps.integration import fiches_catalog, fiches_db, fiches_titles


FICHES_TENANT = "tenant-chefside"


class _FakeCursor:
    def __init__(self, results):
        self._results = list(results)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, list(params or [])))

    def fetchall(self):
        return self._results.pop(0) if self._results else []


class _FakeConnections:
    def __init__(self, cursor):
        self.databases = {"default": {}, "fiches": {}}
        self._cursor = cursor

    def __getitem__(self, alias):
        assert alias == "fiches"
        return mock.Mock(cursor=mock.Mock(return_value=self._cursor))


class FichesDbGuardTests(TestCase):
    def test_disabled_when_fiches_db_not_configured(self):
        self.assertIsNone(fiches_db.fiches_db_tenant_id(settings.DEFAULT_ORGANIZATION_ID))
        self.assertEqual(fiches_db.fiches_db_unavailable_detail(), fiches_db.FICHES_DB_NOT_CONFIGURED)

    @override_settings(FICHES_DB_TENANT_ID="")
    def test_disabled_without_explicit_tenant(self):
        with mock.patch.object(fiches_db, "connections", _FakeConnections(_FakeCursor([]))):
            self.assertIsNone(fiches_db.fiches_db_tenant_id(settings.DEFAULT_ORGANIZATION_ID))
            self.assertEqual(
                fiches_db.fiches_db_unavailable_detail(), fiches_db.FICHES_DB_TENANT_NOT_CONFIGURED
            )

    @override_settings(FICHES_DB_TENANT_ID=FICHES_TENANT)
    def test_disabled_for_other_organizations(self):
        with mock.patch.object(fiches_db, "connections", _FakeConnections(_FakeCursor([]))):
            self.assertIsNone(fiches_db.fiches_db_tenant_id(uuid.uuid4()))
            self.assertEqual(
                fiches_db.fiches_db_tenant_id(settings.DEFAULT_ORGANIZATION_ID), FICHES_TENANT
            )


@override_settings(FICHES_DB_TENANT_ID=FICHES_TENANT)
class FichesCatalogImportTenantScopeTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.get(id=settings.DEFAULT_ORGANIZATION_ID)
        self.supplier_id = str(uuid.uuid4())
        self.product_id = str(uuid.uuid4())

    def _run(self, cursor):
        fake = _FakeConnections(cursor)
        with mock.patch.object(fiches_db, "connections", fake), mock.patch.object(
            fiches_catalog, "connections", fake
        ):
            return fiches_catalog.import_supplier_catalog_from_fiches(self.organization.id)

    def test_queries_are_filtered_by_fiches_tenant(self):
        cursor = _FakeCursor([[], []])
        result = self._run(cursor)

        self.assertTrue(result["ok"])
        self.assertEqual(len(cursor.calls), 2)
        for sql, params in cursor.calls:
            self.assertIn("tenant_id = %s", sql)
            self.assertEqual(params, [FICHES_TENANT])

    def test_source_price_is_not_stored_as_pack_qty(self):
        cursor = _FakeCursor(
            [
                [(self.supplier_id, "Metro")],
                [(self.product_id, self.supplier_id, "Beurre", "B01", "kg", "kg", "12.50", "12.50")],
            ]
        )
        result = self._run(cursor)

        self.assertTrue(result["ok"])
        product = SupplierProduct.objects.get(name="Beurre")
        self.assertIsNone(product.pack_qty)
        self.assertEqual(product.metadata["source_price"], "12.50")

    def test_reimport_clears_price_previously_stored_as_pack_qty(self):
        supplier = Supplier.objects.create(organization=self.organization, name="Metro")
        SupplierProduct.objects.create(
            supplier=supplier,
            name="Beurre",
            uom="kg",
            pack_qty=Decimal("12.500"),
            metadata={"source": "fiches"},
        )
        cursor = _FakeCursor(
            [
                [(self.supplier_id, "Metro")],
                [(self.product_id, self.supplier_id, "Beurre", "B01", "kg", "kg", "12.50", "12.50")],
            ]
        )
        result = self._run(cursor)

        self.assertEqual(result["pack_qty_cleared"], 1)
        self.assertIsNone(SupplierProduct.objects.get(name="Beurre").pack_qty)


@override_settings(FICHES_DB_TENANT_ID=FICHES_TENANT)
class FichesRecipeTitlesTenantScopeTests(TestCase):
    def test_titles_query_is_filtered_by_fiches_tenant(self):
        cursor = _FakeCursor([[("abc", "Fish burger", None, "")]])
        fake = _FakeConnections(cursor)
        with mock.patch.object(fiches_db, "connections", fake), mock.patch.object(
            fiches_titles, "connections", fake
        ):
            titles = fiches_titles.fetch_recipe_titles(settings.DEFAULT_ORGANIZATION_ID, query="fish")

        self.assertEqual(titles[0]["title"], "Fish burger")
        sql, params = cursor.calls[0]
        self.assertIn("tenant_id = %s", sql)
        self.assertEqual(params[0], FICHES_TENANT)
