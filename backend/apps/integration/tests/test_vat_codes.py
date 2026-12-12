"""Supplier VAT codes (e.g. ATS prints 1–5 in its "tva" column) are never stored as VAT rates."""

from django.test import SimpleTestCase

from apps.integration.api.v1.views import _normalize_lines
from apps.integration.services.vat import clean_payload_vat, split_vat


class VatRuleTests(SimpleTestCase):
    def test_only_french_rates_are_rates(self):
        self.assertEqual(split_vat("5,5"), ("5.50", None))
        self.assertEqual(split_vat("20 %"), ("20.00", None))
        self.assertEqual(split_vat("2.10"), ("2.10", None))
        self.assertEqual(split_vat("0"), ("0.00", None))
        self.assertEqual(split_vat("13"), ("13.00", None))  # Corsica
        for code in ("1", "2", "3", "4", "5", "A", "7"):
            self.assertEqual(split_vat(code), (None, code))
        self.assertEqual(split_vat(None), (None, None))
        self.assertEqual(split_vat(""), (None, None))

    def test_ai_reading_moves_codes_apart(self):
        payload = {
            "invoice_number": "17739565",
            "lines": [
                {"raw_product_name": "1KG CHAPELURE", "vat_rate": "4"},
                {"raw_product_name": "CREME 30%", "tva": "5.5"},
                {"raw_product_name": "OEUFS", "vat": "3"},
                {"raw_product_name": "SANS TVA"},
            ],
        }
        lines = clean_payload_vat(payload)["lines"]
        self.assertEqual((lines[0]["vat_rate"], lines[0]["vat_code"]), (None, "4"))
        self.assertEqual((lines[1]["vat_rate"], lines[1].get("vat_code")), ("5.50", None))
        self.assertEqual((lines[2]["vat_rate"], lines[2]["vat_code"]), (None, "3"))
        self.assertNotIn("vat", lines[2])
        self.assertIsNone(lines[3]["vat_rate"])
        self.assertEqual(payload["lines"][0]["vat_rate"], "4")  # the stored reading is not modified

    def test_ingest_stores_no_rate_for_a_code(self):
        rows = _normalize_lines(
            [
                {"raw_product_name": "1KG CHAPELURE", "qty_value": "4", "qty_unit": "pc", "unit_price": "2.35", "vat_rate": "4"},
                {"raw_product_name": "CREME", "qty_value": "5", "qty_unit": "l", "unit_price": "5.15", "vat_rate": "5.5"},
            ],
            "invoice",
        )
        self.assertNotIn("vat_rate", rows[0])  # empty values are dropped from the row
        self.assertEqual(rows[1]["vat_rate"], "5.50")
