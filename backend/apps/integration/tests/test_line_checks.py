"""Billed quantity and totals of purchase lines.

The values are invented; only the layouts copy real supplier documents (ATS "COMMANDE", Laurent Primeurs,
Sysco). Real invoices are not stored in this public repository.
"""

from decimal import Decimal

from django.test import SimpleTestCase

from apps.integration.services.line_checks import (
    DOC_LINES_TOTAL_MISMATCH,
    LINE_PRICE_MISSING,
    LINE_TOTAL_MISMATCH,
    apply_line_checks,
    choose_billed_quantity,
    to_decimal,
)


class ToDecimalTests(SimpleTestCase):
    def test_reads_french_and_english_numbers(self):
        self.assertEqual(to_decimal("1 234.50"), Decimal("1234.50"))
        self.assertEqual(to_decimal("15,364"), Decimal("15.364"))
        self.assertEqual(to_decimal("1.234,75"), Decimal("1234.75"))
        self.assertEqual(to_decimal("1,234.75"), Decimal("1234.75"))
        self.assertEqual(to_decimal(12.5), Decimal("12.5"))
        self.assertIsNone(to_decimal("abc"))
        self.assertIsNone(to_decimal(""))


class BilledQuantityTests(SimpleTestCase):
    def test_pieces_line_keeps_its_quantity(self):
        # ATS: "170G TARTARE" 10 x 3.75 = 37.50 is billed per piece.
        line = choose_billed_quantity(
            {"raw_product_name": "170G TARTARE", "qty_value": "10", "qty_unit": "pc", "unit_price": "3.75", "line_total": "37.50"}
        )
        self.assertEqual(line["qty_value"], "10.000")
        self.assertEqual(line["qty_unit"], "pc")
        self.assertNotIn("checks", line)

    def test_weight_column_is_billed_when_the_total_says_so(self):
        # ATS: "KG FROMAGE" QT 1, PU 12.00, Poid 2.50, total 30.00.
        line = choose_billed_quantity(
            {"qty_value": "1", "qty_unit": "pc", "weight_value": "2.50", "unit_price": "12.00", "line_total": "30.00"}
        )
        self.assertEqual(line["qty_value"], "2.500")
        self.assertEqual(line["qty_unit"], "kg")
        self.assertEqual(line["billed_quantity_source"], "weight_value")

    def test_printed_billing_unit_picks_pieces_or_weight(self):
        # Laurent Primeurs: colis, pieces, net weight and "unite facturee" K or P.
        by_weight = choose_billed_quantity(
            {"packages_value": "1,00", "pieces_value": "20,00", "weight_value": "4,00", "billed_unit": "K", "unit_price": "3,00", "line_total": "12,00"}
        )
        self.assertEqual((by_weight["qty_value"], by_weight["qty_unit"]), ("4.000", "kg"))
        by_piece = choose_billed_quantity(
            {"packages_value": "0,50", "pieces_value": "6,00", "weight_value": "0,00", "billed_unit": "P", "unit_price": "1,00", "line_total": "6,00"}
        )
        self.assertEqual((by_piece["qty_value"], by_piece["qty_unit"]), ("6.000", "pc"))

    def test_supplier_rounding_is_accepted(self):
        # Sysco style: 7,123 KG x 10,383 = 73,958... printed 73,96.
        line = choose_billed_quantity({"qty_value": "7,123", "qty_unit": "KG", "unit_price": "10,383", "line_total": "73,96"})
        self.assertEqual((line["qty_value"], line["qty_unit"]), ("7.123", "kg"))
        self.assertNotIn("checks", line)

    def test_nothing_matches_keeps_the_printed_quantity_and_flags_it(self):
        line = choose_billed_quantity({"qty_value": "3", "qty_unit": "pc", "unit_price": "2.00", "line_total": "9.00"})
        self.assertEqual(line["qty_value"], "3")
        self.assertEqual(line["checks"], [LINE_TOTAL_MISMATCH])

    def test_missing_price_is_flagged_not_invented(self):
        line = choose_billed_quantity({"qty_value": "2", "qty_unit": "pc", "line_total": "9.00"})
        self.assertNotIn("unit_price", line)
        self.assertEqual(line["checks"], [LINE_PRICE_MISSING])

    def test_zero_lines_are_fine(self):
        # Returnable crate at 0.00.
        line = choose_billed_quantity({"pieces_value": "1", "billed_unit": "P", "unit_price": "0,00", "line_total": "0,00"})
        self.assertEqual((line["qty_value"], line["qty_unit"]), ("1.000", "pc"))
        self.assertNotIn("checks", line)


class DocumentChecksTests(SimpleTestCase):
    def test_other_charges_complete_the_lines(self):
        # Laurent Primeurs: INTERFEL and TFP are in the total excl. VAT but are not product lines.
        payload = apply_line_checks(
            {
                "total_ht": "104,50",
                "other_charges": [{"label": "INTERFEL", "amount": "0,50"}, {"label": "TFP", "amount": "4,00"}],
                "lines": [
                    {"qty_value": "10", "qty_unit": "pc", "unit_price": "6", "line_total": "60"},
                    {"qty_value": "8", "qty_unit": "kg", "unit_price": "5", "line_total": "40"},
                ],
            }
        )
        self.assertNotIn("checks", payload)

    def test_a_small_missing_fee_on_a_large_invoice_is_reported(self):
        # 2 EUR of administrative fees missing on 1 000 EUR: 0.2 % would have hidden it.
        payload = apply_line_checks(
            {"total_ht": "1002.00", "lines": [{"qty_value": "100", "qty_unit": "pc", "unit_price": "10", "line_total": "1000"}]}
        )
        self.assertEqual(payload["checks"][0]["code"], DOC_LINES_TOTAL_MISMATCH)

    def test_missing_line_is_reported(self):
        payload = apply_line_checks(
            {
                "total_ht": "150.00",
                "lines": [{"qty_value": "10", "qty_unit": "pc", "unit_price": "10", "line_total": "100"}],
            }
        )
        self.assertEqual(payload["checks"], [{"code": DOC_LINES_TOTAL_MISMATCH, "expected": "150.00", "computed": "100.00"}])


class SupplierBorneChargesTests(SimpleTestCase):
    def test_transport_at_supplier_charge_is_set_aside_not_counted(self):
        out = apply_line_checks(
            {
                "total_ht": "104.00",
                "lines": [{"qty_value": "1", "unit_price": "100", "line_total": "100"}],
                "other_charges": [
                    {"label": "Frais de transport à NOTRE charge", "amount": "60.00"},
                    {"label": "Frais administratifs", "amount": "2.00"},
                    {"label": "Emballage", "amount": "2.00"},
                ],
            }
        )
        self.assertEqual([c["label"] for c in out["other_charges"]], ["Frais administratifs", "Emballage"])
        self.assertEqual(out["excluded_charges"][0]["amount"], "60.00")
        self.assertNotIn("checks", out)

    def test_charge_billed_to_the_buyer_is_kept(self):
        out = apply_line_checks(
            {
                "total_ht": "112.00",
                "lines": [{"qty_value": "1", "unit_price": "100", "line_total": "100"}],
                "other_charges": [{"label": "Transport à votre charge", "amount": "12.00"}],
            }
        )
        self.assertEqual(len(out["other_charges"]), 1)
        self.assertNotIn("excluded_charges", out)
