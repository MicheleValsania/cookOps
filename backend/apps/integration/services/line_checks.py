"""Billed quantity and arithmetic checks for the lines of a purchase document.

Suppliers print several quantities on a line and bill only one of them:
- ATS: QT (pieces) and, for goods sold by weight, "Poid" (kg); the total is price x weight.
- Laurent Primeurs: colis, pieces and net weight, plus "unite facturee" K or P.
- Sysco: one quantity in its billing unit (PC, KG, SE, ST).

The extraction transcribes what is printed; this module picks the quantity for which
quantity x unit price = line total, and reports what does not add up. It never invents a value:
when nothing matches, the line keeps its printed quantity and gets a check to review.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from apps.catalog.models import normalize_supplier_name

# Printed billing units ("unite facturee", "U.F.") and what they mean.
BILLED_UNIT_ALIASES = {
    "k": "kg",
    "kg": "kg",
    "kgs": "kg",
    "g": "g",
    "gr": "g",
    "l": "l",
    "lt": "l",
    "ml": "ml",
    "cl": "cl",
    "p": "pc",
    "pc": "pc",
    "pce": "pc",
    "pcs": "pc",
    "u": "pc",
    "un": "pc",
    "unite": "pc",
}

# Line checks (codes are stable: the review screen translates them).
LINE_TOTAL_MISMATCH = "qty_price_total_mismatch"
LINE_PRICE_MISSING = "unit_price_missing"
LINE_TOTAL_MISSING = "line_total_missing"
# Document checks.
DOC_LINES_TOTAL_MISMATCH = "lines_total_mismatch"
DOC_VAT_TOTAL_MISMATCH = "vat_total_mismatch"


def to_decimal(value) -> Decimal | None:
    """Reads "1 529.07", "15,364", "1.167,75" or 12.5; None when it is not a number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    raw = str(value).strip().replace("\u00a0", "").replace(" ", "").replace("€", "")
    if not raw:
        return None
    if "," in raw and "." in raw:
        # The last separator is the decimal one: "1.167,75" or "1,167.75".
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    else:
        raw = raw.replace(",", ".")
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None


def billed_unit(value) -> str | None:
    key = str(value or "").strip().lower().replace(".", "")
    return BILLED_UNIT_ALIASES.get(key) or (key or None)


def amounts_match(expected: Decimal, actual: Decimal) -> bool:
    """A line: equal to the cent, allowing the supplier's rounding of weights and prices (2 cents or 0.2 %)."""
    tolerance = max(Decimal("0.02"), abs(actual) * Decimal("0.002"))
    return abs(expected - actual) <= tolerance


# A document's lines are already rounded: their sum is the printed total to a few cents. A percentage would
# hide a missing 2 EUR fee on a 1 000 EUR invoice.
DOCUMENT_TOLERANCE = Decimal("0.05")


def totals_match(expected: Decimal, actual: Decimal) -> bool:
    return abs(expected - actual) <= DOCUMENT_TOLERANCE


def _candidates(line: dict) -> list[tuple[Decimal, str, str]]:
    """(quantity, unit, source) printed on the line, the billed unit's quantity first."""
    printed_unit = billed_unit(line.get("billed_unit"))
    qty_unit = billed_unit(line.get("qty_unit")) or "pc"
    found: list[tuple[Decimal, str, str]] = []

    def add(value, unit, source):
        number = to_decimal(value)
        if number is not None and number > 0:
            found.append((number, unit, source))

    weight_unit = billed_unit(line.get("weight_unit")) or "kg"
    add(line.get("weight_value"), weight_unit, "weight_value")
    add(line.get("qty_value"), qty_unit, "qty_value")
    add(line.get("pieces_value"), "pc", "pieces_value")
    add(line.get("packages_value"), "pc", "packages_value")
    if printed_unit:
        # Quantities in the printed billing unit are tried first.
        found.sort(key=lambda item: 0 if item[1] == printed_unit else 1)
    return found


def choose_billed_quantity(line: dict) -> dict:
    """
    Line with `qty_value`/`qty_unit` set to the quantity that is actually billed, and `checks`.

    The printed columns stay on the line (weight_value, pieces_value…) so the review shows them.
    """
    if not isinstance(line, dict):
        return line
    out = dict(line)
    checks: list[str] = [c for c in out.get("checks") or [] if c not in (LINE_TOTAL_MISMATCH, LINE_PRICE_MISSING, LINE_TOTAL_MISSING)]
    price = to_decimal(out.get("unit_price"))
    total = to_decimal(out.get("line_total"))
    candidates = _candidates(out)

    if price is None and total not in (None, Decimal("0")):
        checks.append(LINE_PRICE_MISSING)
    if total is None and price not in (None, Decimal("0")):
        checks.append(LINE_TOTAL_MISSING)

    if price is not None and total is not None and candidates:
        match = next(((qty, unit, source) for qty, unit, source in candidates if amounts_match(qty * price, total)), None)
        if match:
            qty, unit, source = match
            out["qty_value"] = str(qty.quantize(Decimal("0.001")))
            out["qty_unit"] = unit
            if source != "qty_value":
                out["billed_quantity_source"] = source
        else:
            checks.append(LINE_TOTAL_MISMATCH)
    elif candidates and not out.get("qty_value"):
        qty, unit, _ = candidates[0]
        out["qty_value"] = str(qty.quantize(Decimal("0.001")))
        out["qty_unit"] = unit

    if checks:
        out["checks"] = sorted(set(checks))
    else:
        out.pop("checks", None)
    return out


def document_checks(payload: dict, lines: list[dict]) -> list[dict]:
    """Checks on the whole document: lines + other charges = total excl. VAT; VAT by rate = VAT total."""
    issues: list[dict] = []
    total_ht = to_decimal(payload.get("total_ht"))
    line_totals = [to_decimal(line.get("line_total")) for line in lines if isinstance(line, dict)]
    if total_ht is not None and line_totals and all(value is not None for value in line_totals):
        charges = sum(
            (to_decimal(charge.get("amount")) or Decimal("0"))
            for charge in payload.get("other_charges") or []
            if isinstance(charge, dict)
        )
        computed = sum(line_totals, Decimal("0")) + charges
        if not totals_match(computed, total_ht):
            issues.append(
                {
                    "code": DOC_LINES_TOTAL_MISMATCH,
                    "expected": str(total_ht.quantize(Decimal("0.01"))),
                    "computed": str(computed.quantize(Decimal("0.01"))),
                }
            )

    vat_total = to_decimal(payload.get("vat_amount"))
    summary = [row for row in payload.get("vat_summary") or [] if isinstance(row, dict)]
    if vat_total is not None and summary:
        amounts = [to_decimal(row.get("vat_amount")) for row in summary]
        if all(value is not None for value in amounts):
            computed_vat = sum(amounts, Decimal("0"))
            if not totals_match(computed_vat, vat_total):
                issues.append(
                    {
                        "code": DOC_VAT_TOTAL_MISMATCH,
                        "expected": str(vat_total.quantize(Decimal("0.01"))),
                        "computed": str(computed_vat.quantize(Decimal("0.01"))),
                    }
                )
    return issues


# Costs printed on the invoice but paid by the supplier: they are not part of the total to pay.
# Matched on the label without accents, spaces or case ("Frais de transport à NOTRE charge").
SUPPLIER_BORNE_MARKERS = ("NOTRECHARGE", "NOSTROCARICO", "FRANCO", "OFFERT", "GRATUIT", "GRATIS")


def is_supplier_borne(label) -> bool:
    key = normalize_supplier_name(str(label or ""))
    return any(marker in key for marker in SUPPLIER_BORNE_MARKERS)


def set_aside_supplier_borne_charges(payload: dict) -> dict:
    """Moves charges paid by the supplier out of other_charges into excluded_charges (shown, never counted)."""
    charges = payload.get("other_charges")
    if not isinstance(charges, list):
        return payload
    kept = [c for c in charges if not (isinstance(c, dict) and is_supplier_borne(c.get("label")))]
    if len(kept) == len(charges):
        return payload
    excluded = [c for c in charges if isinstance(c, dict) and is_supplier_borne(c.get("label"))]
    return {**payload, "other_charges": kept, "excluded_charges": excluded}


def apply_line_checks(payload: dict) -> dict:
    """Extraction payload with billed quantities chosen on every line and `checks` at document level."""
    if not isinstance(payload, dict):
        return payload
    out = set_aside_supplier_borne_charges(dict(payload))
    if isinstance(out.get("lines"), list):
        out["lines"] = [choose_billed_quantity(line) for line in out["lines"]]
        issues = document_checks(out, out["lines"])
        if issues:
            out["checks"] = issues
        else:
            out.pop("checks", None)
    return out
