"""Read structured French e-invoices (Factur-X PDF, CII XML, UBL XML) without OCR or AI.

Since the 2026 e-invoicing reform, supplier invoices travel as structured data (EN 16931):
line items carry the supplier article code, quantity, unit and net price. This module turns
them into the same normalized payload produced by the AI extractor, so the existing review,
ingest and Fiches price flows are reused unchanged.

Only the Python standard library is used: the Factur-X XML is an embedded file stream of the
PDF (usually Flate-compressed), found by scanning the PDF streams.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.etree import ElementTree

EXTRACTOR_NAME = "einvoice"
EXTRACTOR_VERSION = "einvoice-v1"
MAX_XML_BYTES = 20 * 1024 * 1024

CII_NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}
UBL_NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
UBL_INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UBL_CREDIT_NOTE_NS = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"

# UNTDID 1001 document types that are credit notes.
CREDIT_NOTE_TYPE_CODES = {"381", "396", "261", "262", "296", "308", "532"}

# UN/ECE Recommendation 20 unit codes -> CookOps units. Packaging codes count as pieces.
UNIT_CODES = {
    "KGM": "kg",
    "GRM": "g",
    "LTR": "l",
    "MLT": "ml",
    "CLT": "cl",
    "C62": "pc",
    "H87": "pc",
    "EA": "pc",
    "PCE": "pc",
    "NAR": "pc",
    "XPP": "pc",
    "XBX": "pc",
    "XCT": "pc",
    "XCS": "pc",
    "XPK": "pc",
    "XPA": "pc",
    "XBO": "pc",
    "XBG": "pc",
    "XTN": "pc",
    "XSA": "pc",
    "XCR": "pc",
}

STREAM_RE = re.compile(rb"stream\r?\n")


class EInvoiceError(ValueError):
    """The file is a structured e-invoice but cannot be read safely."""


@dataclass
class ParsedEInvoice:
    syntax: str
    payload: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


# Namespaces that identify an invoice document. Searched in a generous prefix because some
# producers put long licence comments before the root element.
INVOICE_NAMESPACE_MARKERS = (
    CII_NS["rsm"].encode(),
    UBL_INVOICE_NS.encode(),
    UBL_CREDIT_NOTE_NS.encode(),
)
DETECTION_PREFIX_BYTES = 256 * 1024


def _looks_like_xml_invoice(data: bytes) -> bool:
    head = data[:DETECTION_PREFIX_BYTES]
    return head.startswith(b"<") and any(marker in head for marker in INVOICE_NAMESPACE_MARKERS)


def find_invoice_xml(file_bytes: bytes) -> bytes | None:
    """Return the invoice XML of a standalone XML file or of a Factur-X PDF, if any."""
    if not file_bytes:
        return None
    stripped = file_bytes.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"<"):
        return stripped if _looks_like_xml_invoice(stripped) else None
    if not file_bytes.startswith(b"%PDF"):
        return None
    for match in STREAM_RE.finditer(file_bytes):
        start = match.end()
        end = file_bytes.find(b"endstream", start)
        if end < 0:
            continue
        raw = file_bytes[start:end].strip(b"\r\n")
        candidates = [raw]
        try:
            candidates.insert(0, zlib.decompressobj().decompress(raw, MAX_XML_BYTES))
        except zlib.error:
            pass
        for content in candidates:
            text = content.lstrip(b"\xef\xbb\xbf \t\r\n")
            if _looks_like_xml_invoice(text):
                return text
    return None


def _parse_xml(xml_bytes: bytes) -> ElementTree.Element:
    if len(xml_bytes) > MAX_XML_BYTES:
        raise EInvoiceError("XML troppo grande.")
    # Invoices never need a DTD; refusing it avoids entity expansion attacks.
    upper = xml_bytes.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise EInvoiceError("XML con DOCTYPE/ENTITY rifiutato.")
    try:
        return ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise EInvoiceError(f"XML non valido: {exc}") from exc


def _text(node: ElementTree.Element | None, path: str, ns: dict[str, str]) -> str | None:
    if node is None:
        return None
    found = node.find(path, ns)
    if found is None or found.text is None:
        return None
    value = found.text.strip()
    return value or None


def _attr(node: ElementTree.Element | None, path: str, attribute: str, ns: dict[str, str]) -> str | None:
    if node is None:
        return None
    found = node.find(path, ns)
    return found.get(attribute) if found is not None else None


def _decimal(value: str | None) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _fmt(value: Decimal | None, places: str) -> str | None:
    return None if value is None else str(value.quantize(Decimal(places)))


def _cii_date(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) >= 8:
        return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}"
    return None


def _unit(code: str | None, warnings: list[str], line_label: str) -> str:
    unit = UNIT_CODES.get((code or "").strip().upper())
    if unit:
        return unit
    warnings.append(f"Unità '{code or '-'}' non riconosciuta per '{line_label}': registrata come pezzo.")
    return "pc"


def _signed(value: Decimal | None, negative: bool) -> Decimal | None:
    if value is None:
        return None
    return -abs(value) if negative else value


def _finalize_line(
    *,
    name: str,
    code: str | None,
    gtin: str | None,
    qty: Decimal | None,
    unit_code: str | None,
    net_price: Decimal | None,
    basis_qty: Decimal | None,
    line_total: Decimal | None,
    vat_rate: Decimal | None,
    description: str | None,
    credit_note: bool,
    warnings: list[str],
) -> dict[str, Any] | None:
    if qty is None or qty == 0:
        warnings.append(f"Riga '{name}' senza quantità: ignorata.")
        return None
    unit_price = net_price / basis_qty if net_price is not None and basis_qty and basis_qty > 0 else net_price
    # A negative quantity in an invoice is a return line; in a credit note every line is a return.
    negative = credit_note or qty < 0
    return {
        "supplier_product": None,
        "supplier_code": code or gtin,
        "raw_product_name": name,
        "product_category": None,
        "description": description,
        "qty_value": _fmt(_signed(abs(qty), negative), "0.001"),
        "qty_unit": _unit(unit_code, warnings, name),
        "unit_price": _fmt(abs(unit_price) if unit_price is not None else None, "0.0001"),
        "line_total": _fmt(_signed(abs(line_total) if line_total is not None else None, negative), "0.0001"),
        "vat_rate": _fmt(vat_rate, "0.01"),
        "supplier_lot_code": None,
        "dlc_date": None,
        "note": f"GTIN {gtin}" if gtin and code and gtin != code else None,
    }


def _parse_cii(root: ElementTree.Element) -> ParsedEInvoice:
    ns = CII_NS
    warnings: list[str] = []
    document = root.find("rsm:ExchangedDocument", ns)
    transaction = root.find("rsm:SupplyChainTradeTransaction", ns)
    if document is None or transaction is None:
        raise EInvoiceError("CII senza ExchangedDocument o SupplyChainTradeTransaction.")
    agreement = transaction.find("ram:ApplicableHeaderTradeAgreement", ns)
    delivery = transaction.find("ram:ApplicableHeaderTradeDelivery", ns)
    settlement = transaction.find("ram:ApplicableHeaderTradeSettlement", ns)
    seller = agreement.find("ram:SellerTradeParty", ns) if agreement is not None else None
    totals = settlement.find("ram:SpecifiedTradeSettlementHeaderMonetarySummation", ns) if settlement is not None else None

    type_code = _text(document, "ram:TypeCode", ns) or "380"
    credit_note = type_code in CREDIT_NOTE_TYPE_CODES
    vat = None
    for registration in seller.findall("ram:SpecifiedTaxRegistration", ns) if seller is not None else []:
        identifier = registration.find("ram:ID", ns)
        if identifier is not None and (identifier.get("schemeID") or "").upper() == "VA" and identifier.text:
            vat = identifier.text.strip()

    lines = []
    for item in transaction.findall("ram:IncludedSupplyChainTradeLineItem", ns):
        product = item.find("ram:SpecifiedTradeProduct", ns)
        line_agreement = item.find("ram:SpecifiedLineTradeAgreement", ns)
        line_delivery = item.find("ram:SpecifiedLineTradeDelivery", ns)
        line_settlement = item.find("ram:SpecifiedLineTradeSettlement", ns)
        name = _text(product, "ram:Name", ns) or _text(product, "ram:Description", ns) or "Articolo"
        row = _finalize_line(
            name=name,
            code=_text(product, "ram:SellerAssignedID", ns),
            gtin=_text(product, "ram:GlobalID", ns),
            qty=_decimal(_text(line_delivery, "ram:BilledQuantity", ns)),
            unit_code=_attr(line_delivery, "ram:BilledQuantity", "unitCode", ns),
            net_price=_decimal(_text(line_agreement, "ram:NetPriceProductTradePrice/ram:ChargeAmount", ns)),
            basis_qty=_decimal(_text(line_agreement, "ram:NetPriceProductTradePrice/ram:BasisQuantity", ns)),
            line_total=_decimal(
                _text(line_settlement, "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount", ns)
            ),
            vat_rate=_decimal(_text(line_settlement, "ram:ApplicableTradeTax/ram:RateApplicablePercent", ns)),
            description=_text(product, "ram:Description", ns),
            credit_note=credit_note,
            warnings=warnings,
        )
        if row:
            lines.append(row)

    payload = {
        "supplier_name": _text(seller, "ram:Name", ns),
        "supplier_vat": vat,
        "supplier_siren": _text(seller, "ram:SpecifiedLegalOrganization/ram:ID", ns),
        "document_number": _text(document, "ram:ID", ns),
        "invoice_number": _text(document, "ram:ID", ns),
        "delivery_note_number": _text(delivery, "ram:DespatchAdviceReferencedDocument/ram:IssuerAssignedID", ns),
        "invoice_date": _cii_date(_text(document, "ram:IssueDateTime/udt:DateTimeString", ns)),
        "due_date": _cii_date(_text(settlement, "ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString", ns)),
        "currency": _text(settlement, "ram:InvoiceCurrencyCode", ns),
        "total_ht": _text(totals, "ram:TaxBasisTotalAmount", ns),
        "vat_amount": _text(totals, "ram:TaxTotalAmount", ns),
        "total_amount": _text(totals, "ram:GrandTotalAmount", ns),
        "type_code": type_code,
        "lines": lines,
    }
    return ParsedEInvoice(syntax="CII", payload=payload, warnings=warnings)


def _parse_ubl(root: ElementTree.Element) -> ParsedEInvoice:
    ns = UBL_NS
    warnings: list[str] = []
    is_credit_note_root = root.tag == f"{{{UBL_CREDIT_NOTE_NS}}}CreditNote"
    type_code = _text(root, "cbc:CreditNoteTypeCode", ns) or _text(root, "cbc:InvoiceTypeCode", ns) or (
        "381" if is_credit_note_root else "380"
    )
    credit_note = is_credit_note_root or type_code in CREDIT_NOTE_TYPE_CODES
    party = root.find("cac:AccountingSupplierParty/cac:Party", ns)
    totals = root.find("cac:LegalMonetaryTotal", ns)

    lines = []
    line_tag, qty_tag = ("cac:CreditNoteLine", "cbc:CreditedQuantity") if is_credit_note_root else (
        "cac:InvoiceLine",
        "cbc:InvoicedQuantity",
    )
    for item in root.findall(line_tag, ns):
        product = item.find("cac:Item", ns)
        name = _text(product, "cbc:Name", ns) or _text(product, "cbc:Description", ns) or "Articolo"
        row = _finalize_line(
            name=name,
            code=_text(product, "cac:SellersItemIdentification/cbc:ID", ns),
            gtin=_text(product, "cac:StandardItemIdentification/cbc:ID", ns),
            qty=_decimal(_text(item, qty_tag, ns)),
            unit_code=_attr(item, qty_tag, "unitCode", ns),
            net_price=_decimal(_text(item, "cac:Price/cbc:PriceAmount", ns)),
            basis_qty=_decimal(_text(item, "cac:Price/cbc:BaseQuantity", ns)),
            line_total=_decimal(_text(item, "cbc:LineExtensionAmount", ns)),
            vat_rate=_decimal(_text(product, "cac:ClassifiedTaxCategory/cbc:Percent", ns)),
            description=_text(product, "cbc:Description", ns),
            credit_note=credit_note,
            warnings=warnings,
        )
        if row:
            lines.append(row)

    payload = {
        "supplier_name": _text(party, "cac:PartyName/cbc:Name", ns)
        or _text(party, "cac:PartyLegalEntity/cbc:RegistrationName", ns),
        "supplier_vat": _text(party, "cac:PartyTaxScheme/cbc:CompanyID", ns),
        "supplier_siren": _text(party, "cac:PartyLegalEntity/cbc:CompanyID", ns),
        "document_number": _text(root, "cbc:ID", ns),
        "invoice_number": _text(root, "cbc:ID", ns),
        "delivery_note_number": _text(root, "cac:DespatchDocumentReference/cbc:ID", ns),
        "invoice_date": _text(root, "cbc:IssueDate", ns),
        "due_date": _text(root, "cbc:DueDate", ns) or _text(root, "cac:PaymentMeans/cbc:PaymentDueDate", ns),
        "currency": _text(root, "cbc:DocumentCurrencyCode", ns),
        "total_ht": _text(totals, "cbc:TaxExclusiveAmount", ns),
        "vat_amount": _text(root, "cac:TaxTotal/cbc:TaxAmount", ns),
        "total_amount": _text(totals, "cbc:TaxInclusiveAmount", ns) or _text(totals, "cbc:PayableAmount", ns),
        "type_code": type_code,
        "lines": lines,
    }
    return ParsedEInvoice(syntax="UBL", payload=payload, warnings=warnings)


def parse_einvoice_xml(xml_bytes: bytes) -> ParsedEInvoice:
    root = _parse_xml(xml_bytes)
    if root.tag == f"{{{CII_NS['rsm']}}}CrossIndustryInvoice":
        parsed = _parse_cii(root)
    elif root.tag in {f"{{{UBL_INVOICE_NS}}}Invoice", f"{{{UBL_CREDIT_NOTE_NS}}}CreditNote"}:
        parsed = _parse_ubl(root)
    else:
        raise EInvoiceError(f"Formato XML non supportato: {root.tag}")

    payload = parsed.payload
    credit_note = payload.get("type_code") in CREDIT_NOTE_TYPE_CODES
    if credit_note:
        for key in ("total_ht", "vat_amount", "total_amount"):
            amount = _decimal(payload.get(key))
            payload[key] = _fmt(-abs(amount), "0.01") if amount is not None else None
    if not payload.get("invoice_number"):
        raise EInvoiceError("Numero fattura mancante.")
    if not payload.get("lines"):
        parsed.warnings.append("Nessuna riga articolo nella fattura.")
    payload["metadata"] = {
        "source": EXTRACTOR_NAME,
        "einvoice_syntax": parsed.syntax,
        "document_kind": "credit_note" if credit_note else "invoice",
        "type_code": payload.pop("type_code"),
        "supplier_siren": payload.pop("supplier_siren", None),
        "warnings": parsed.warnings,
    }
    return parsed


def extract_structured_invoice(file_bytes: bytes) -> ParsedEInvoice | None:
    """Parsed e-invoice, or None when the file carries no structured invoice."""
    xml_bytes = find_invoice_xml(file_bytes)
    if xml_bytes is None:
        return None
    return parse_einvoice_xml(xml_bytes)
