import uuid
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from urllib.error import URLError

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Organization, Site
from apps.integration.services import fiches_price_sync
from apps.integration.services.fiches_price_sync import (
    build_price_updates,
    line_purchase_unit_price,
    push_invoice_prices_to_fiches,
)
from apps.purchasing.models import Invoice, InvoiceLine

FICHES_SETTINGS = {
    "FICHES_API_BASE_URL": "https://fiches.test/api",
    "FICHES_API_SERVICE_TOKEN": "service-secret",
}


def _fiches_ok(url, payload):
    return {
        "ok": True,
        "results": [
            {"ref": update["ref"], "status": "updated", "flagged": index == 0}
            for index, update in enumerate(payload["updates"])
        ],
    }


class FichesPriceSyncServiceTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Tournels", code="TOURNELS")
        self.fiches_supplier_id = str(uuid.uuid4())
        self.supplier = Supplier.objects.create(
            name="Metro", metadata={"source": "fiches", "fiches_supplier_id": self.fiches_supplier_id}
        )
        self.butter = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="Beurre",
            supplier_sku="B01",
            uom="kg",
            metadata={"fiches_product_id": "fiche-butter"},
        )
        self.sriracha = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="Sriracha 455ml",
            supplier_sku="S455",
            uom="pc",
            pack_qty=Decimal("455.000"),
            metadata={"pack_uom": "ml"},
        )
        self.invoice = Invoice.objects.create(
            site=self.site,
            supplier=self.supplier,
            invoice_number="FAC-100",
            invoice_date=date(2026, 12, 1),
        )

    def _line(self, **kwargs):
        defaults = {"invoice": self.invoice, "qty_value": Decimal("1.000"), "qty_unit": "kg"}
        defaults.update(kwargs)
        return InvoiceLine.objects.create(**defaults)

    def test_unit_price_prefers_line_total_over_unit_price(self):
        line = self._line(qty_value=Decimal("2.000"), unit_price=Decimal("26.0000"), line_total=Decimal("26.0000"))
        self.assertEqual(line_purchase_unit_price(line), Decimal("13.0000"))
        line = self._line(unit_price=Decimal("4.5000"))
        self.assertEqual(line_purchase_unit_price(line), Decimal("4.5000"))
        line = self._line(unit_price=Decimal("-3.0000"), line_total=Decimal("-3.0000"))
        self.assertIsNone(line_purchase_unit_price(line))

    def test_build_price_updates_maps_links_codes_and_packs(self):
        butter_line = self._line(supplier_product=self.butter, qty_value=Decimal("2.000"), line_total=Decimal("26.00"))
        sriracha_line = self._line(
            supplier_product=self.sriracha, qty_unit="pc", qty_value=Decimal("6.000"), unit_price=Decimal("3.64")
        )
        self._line(raw_product_name="Sans prix", supplier_code="X1")
        self._line(raw_product_name="Sans lien", unit_price=Decimal("2.00"))

        updates, skipped = build_price_updates(self.invoice)

        by_ref = {update["ref"]: update for update in updates}
        butter = by_ref[f"cookops:invoice-line:{butter_line.id}"]
        self.assertEqual(butter["unit_price"], "13.0000")
        self.assertEqual(butter["unit"], "kg")
        self.assertEqual(butter["fiches_product_id"], "fiche-butter")
        self.assertEqual(butter["fiches_supplier_id"], self.fiches_supplier_id)
        self.assertEqual(butter["supplier_code"], "B01")
        self.assertEqual(butter["effective_date"], "2026-12-01")
        self.assertEqual(butter["document_ref"], "FAC-100")
        sriracha = by_ref[f"cookops:invoice-line:{sriracha_line.id}"]
        self.assertEqual(sriracha["pack_qty"], "455.000")
        self.assertEqual(sriracha["pack_unit"], "ml")
        self.assertNotIn("fiches_product_id", sriracha)
        self.assertEqual(sorted(item["reason"] for item in skipped), ["missing_price", "no_product_link"])

    def test_disabled_without_configuration(self):
        self._line(supplier_product=self.butter, unit_price=Decimal("13"))
        result = push_invoice_prices_to_fiches(self.invoice, post_json=_fiches_ok)
        self.assertEqual(result["status"], "skipped")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.metadata["fiches_price_sync"]["status"], "skipped")

    @override_settings(**FICHES_SETTINGS)
    def test_disabled_for_other_organizations(self):
        other = Organization.objects.create(name="Other", slug="other")
        other_site = Site.objects.create(name="Other", code="OTHER", organization=other)
        invoice = Invoice.objects.create(
            site=other_site, supplier=self.supplier, invoice_number="FAC-OTHER", invoice_date=date(2026, 12, 1)
        )
        InvoiceLine.objects.create(
            invoice=invoice, supplier_product=self.butter, qty_value=1, qty_unit="kg", unit_price=13
        )
        sender_calls = []
        result = push_invoice_prices_to_fiches(invoice, post_json=lambda url, payload: sender_calls.append(url))
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(sender_calls, [])

    @override_settings(**FICHES_SETTINGS)
    def test_push_records_summary_and_attention_items(self):
        self._line(supplier_product=self.butter, unit_price=Decimal("13"))
        self._line(supplier_product=self.sriracha, qty_unit="pc", unit_price=Decimal("3.64"))
        calls = []

        def sender(url, payload):
            calls.append((url, payload))
            return {
                "results": [
                    {"ref": update["ref"], "status": "not_found"}
                    if update.get("supplier_code") == "S455"
                    else {"ref": update["ref"], "status": "updated", "flagged": True}
                    for update in payload["updates"]
                ]
            }

        result = push_invoice_prices_to_fiches(self.invoice, post_json=sender)

        self.assertEqual(calls[0][0], "https://fiches.test/api/integration/supplier-prices")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["summary"], {"updated": 1, "not_found": 1})
        self.assertEqual(result["flagged"], 1)
        self.assertEqual(result["needs_attention"][0]["key"], "S455")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.metadata["fiches_price_sync"]["status"], "completed")

    @override_settings(**FICHES_SETTINGS)
    def test_network_failure_is_recorded_without_raising(self):
        self._line(supplier_product=self.butter, unit_price=Decimal("13"))

        def failing(url, payload):
            raise URLError("connection refused")

        result = push_invoice_prices_to_fiches(self.invoice, post_json=failing)
        self.assertEqual(result["status"], "failed")
        self.assertIn("connection refused", result["reason"])

    @override_settings(**FICHES_SETTINGS)
    def test_backfill_command_runs_oldest_first_and_skips_completed(self):
        older = Invoice.objects.create(
            site=self.site, supplier=self.supplier, invoice_number="FAC-090", invoice_date=date(2026, 11, 1)
        )
        InvoiceLine.objects.create(
            invoice=older, supplier_product=self.butter, qty_value=1, qty_unit="kg", unit_price=11
        )
        self._line(supplier_product=self.butter, unit_price=Decimal("13"))
        sent_dates = []

        def sender(url, payload):
            sent_dates.append(payload["updates"][0]["effective_date"])
            return _fiches_ok(url, payload)

        with patch.object(fiches_price_sync, "_http_post_json", side_effect=sender):
            call_command("push_invoice_prices_to_fiches", stdout=StringIO())
            self.assertEqual(sent_dates, ["2026-11-01", "2026-12-01"])
            call_command("push_invoice_prices_to_fiches", "--only-pending", stdout=StringIO())
            self.assertEqual(len(sent_dates), 2)


@override_settings(**FICHES_SETTINGS)
class InvoiceCreationPushesPricesTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Site", code="SITE-PRICE")
        self.supplier = Supplier.objects.create(name="Metro")
        self.product = SupplierProduct.objects.create(
            supplier=self.supplier, name="Beurre", supplier_sku="B01", uom="kg"
        )

    def test_invoice_api_creation_pushes_prices(self):
        with patch.object(fiches_price_sync, "_http_post_json", side_effect=_fiches_ok) as sender:
            response = self.client.post(
                "/api/v1/invoices/",
                {
                    "site": str(self.site.id),
                    "supplier": str(self.supplier.id),
                    "invoice_number": "INV-PRICE-1",
                    "invoice_date": "2026-12-02",
                    "lines": [
                        {
                            "supplier_product": str(self.product.id),
                            "raw_product_name": "Beurre",
                            "qty_value": "2.000",
                            "qty_unit": "kg",
                            "unit_price": "13.0000",
                            "line_total": "26.0000",
                        }
                    ],
                },
                format="json",
                HTTP_IDEMPOTENCY_KEY="inv-price-1",
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        sender.assert_called_once()
        update = sender.call_args.args[1]["updates"][0]
        self.assertEqual(update["supplier_code"], "B01")
        self.assertEqual(update["unit_price"], "13.0000")
        self.assertEqual(response.json()["metadata"]["fiches_price_sync"]["status"], "completed")
        self.assertEqual(str(settings.DEFAULT_ORGANIZATION_ID), str(self.site.organization_id))
