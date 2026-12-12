"""VAT rates read from supplier documents.

Some suppliers (e.g. ATS Cash) print a VAT *code* (1, 2, 3…) in the "tva" column instead of the rate.
A value is accepted as a rate only if it is a French VAT rate (mainland, Corsica, overseas departments);
anything else is kept apart as a code and the rate stays empty. Nothing is guessed.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

FRENCH_VAT_RATES = frozenset(
    Decimal(value)
    for value in (
        "0", "20", "10", "5.5", "2.1",  # mainland France
        "13", "0.9",  # Corsica (10, 2.1 and 20 above)
        "8.5", "1.75", "1.05",  # Guadeloupe, Martinique, La Réunion (2.1 above)
    )
)

LINE_VAT_KEYS = ("vat_rate", "vat", "tva", "tax_rate")


def _decimal(value) -> Decimal | None:
    raw = str(value if value is not None else "").strip().replace("%", "").replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None


def is_vat_rate(value) -> bool:
    number = _decimal(value)
    return number is not None and number in FRENCH_VAT_RATES


def split_vat(value) -> tuple[str | None, str | None]:
    """(rate, code): the rate when the value is a real VAT rate, otherwise the raw value as a code."""
    if value is None or not str(value).strip():
        return None, None
    if is_vat_rate(value):
        return str(_decimal(value).quantize(Decimal("0.01"))), None
    return None, str(value).strip()[:16]


def clean_line_vat(line: dict) -> dict:
    """Line of an AI extraction with a trustworthy `vat_rate` (or none) and `vat_code` when it was a code."""
    if not isinstance(line, dict):
        return line
    raw = next((line[key] for key in LINE_VAT_KEYS if line.get(key) not in (None, "")), None)
    rate, code = split_vat(raw)
    cleaned = {key: value for key, value in line.items() if key not in ("vat", "tva", "tax_rate")}
    cleaned["vat_rate"] = rate
    if code is not None and not cleaned.get("vat_code"):
        cleaned["vat_code"] = code
    return cleaned


def clean_payload_vat(payload: dict) -> dict:
    """Apply `clean_line_vat` to every line of an extraction (top-level or invoice/delivery note blocks)."""
    if not isinstance(payload, dict):
        return payload
    out = dict(payload)
    if isinstance(out.get("lines"), list):
        out["lines"] = [clean_line_vat(line) for line in out["lines"]]
    for key in ("invoice", "goods_receipt"):
        block = out.get(key)
        if isinstance(block, dict) and isinstance(block.get("lines"), list):
            out[key] = {**block, "lines": [clean_line_vat(line) for line in block["lines"]]}
    return out
