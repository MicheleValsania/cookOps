import base64
import json
import os
import re
from dataclasses import dataclass
from typing import Any

from apps.integration.services.line_checks import apply_line_checks
from apps.integration.services.supplier_memory import propose_supplier
from apps.integration.services.vat import clean_payload_vat
from apps.integration.models import DocumentType, IntegrationDocument
from apps.integration.services import einvoice
from apps.integration.services.document_storage import read_document_bytes
from apps.catalog.categories import PURCHASING_PRODUCT_CATEGORIES



@dataclass
class ClaudeExtractionResult:
    status: str
    raw_payload: dict[str, Any]
    normalized_payload: dict[str, Any]
    confidence: float | None = None
    error_message: str = ""
    extractor_version: str = "claude-v1"
    extractor_name: str = "claude"


_LABEL_RULES = (
    "For a traceability label: dlc_date is the date printed after «à consommer jusqu'au» (date_kind DLC) or after "
    "«à consommer de préférence avant» / «à consommer de préférence avant fin» (date_kind DDM); when only a month "
    "and year are printed for a DDM, use the last day of that month. date_kind is null when no such wording is visible. "
    "health_mark is the oval identification mark (e.g. FR 83.118.001 CE). fao_area and catch_method are the fishing "
    "zone and method printed on fish labels. "
)


def _build_schema_hint(document_type: str) -> dict[str, Any]:
    if document_type == DocumentType.LABEL_CAPTURE:
        return {
            "site": "uuid|null",
            "product_guess": "string|null",
            "supplier_name": "string|null",
            "supplier_code": "string|null",
            "supplier_lot_code": "string|null",
            "origin_lot_code": "string|null",
            "dlc_date": "YYYY-MM-DD|null",
            # Which date the label prints: «à consommer jusqu'au» (DLC, use-by) or «à consommer de préférence avant»
            # / «à consommer de préférence avant fin» (DDM, best before). Only what is printed, never a guess.
            "date_kind": "DLC|DDM|null",
            "production_date": "YYYY-MM-DD|null",
            "health_mark": "string|null",
            "origin_country": "string|null",
            "fao_area": "string|null",
            "catch_method": "string|null",
            "packaging": "string|null",
            "storage_hint": "string|null",
            "allergens_text": "string|null",
            "weight_value": "string|null",
            "weight_unit": "kg|g|l|ml|cl|pc|null",
            "notes": "string|null",
            "metadata": {},
        }
    line_base = {
        "supplier_product": None,
        "supplier_code": None,
        "raw_product_name": "string",
        "product_category": f"{'|'.join(PURCHASING_PRODUCT_CATEGORIES)}|null",
        "description": None,
        "qty_value": "0.000",
        "qty_unit": "kg|g|l|ml|cl|pc",
        "weight_value": None,
        "weight_unit": None,
        "pieces_value": None,
        "packages_value": None,
        "billed_unit": None,
        "unit_price": None,
        "line_total": None,
        "vat_rate": None,
        "vat_code": None,
        "supplier_lot_code": None,
        "dlc_date": None,
        "note": None,
    }
    if document_type == DocumentType.GOODS_RECEIPT:
        return {
            "site": "uuid",
            "supplier": "uuid",
            "supplier_name": "string",
            "supplier_vat": "string|null",
            "document_number": "string",
            "delivery_note_number": "string",
            "document_date": "YYYY-MM-DD|null",
            "received_at": "YYYY-MM-DDTHH:MM:SSZ",
            "currency": "EUR|USD|...|null",
            "total_amount": None,
            "total_ht": None,
            "vat_amount": None,
            "vat_rate": None,
            "metadata": {},
            "lines": [line_base],
        }
    return {
        "site": "uuid",
        "supplier": "uuid",
        "supplier_name": "string",
        "supplier_vat": "string|null",
        "document_number": "string",
        "invoice_number": "string",
        "delivery_note_number": "string|null",
        "document_date": "YYYY-MM-DD|null",
        "invoice_date": "YYYY-MM-DD",
        "due_date": None,
        "currency": "EUR|USD|...|null",
        "total_amount": None,
        "total_ht": None,
        "vat_amount": None,
        "vat_rate": None,
        "payment_terms": None,
        "customer_number": None,
        "other_charges": [{"label": "string", "amount": None, "vat_rate": None}],
        "vat_summary": [{"vat_code": None, "vat_rate": None, "base_ht": None, "vat_amount": None}],
        "metadata": {},
        "lines": [line_base],
    }


def _extract_json_blob(text: str) -> dict[str, Any]:
    if not text:
        return {}
    cleaned = text.strip()

    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        pass

    fenced_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fenced_match:
        fenced_payload = fenced_match.group(1).strip()
        try:
            parsed = json.loads(fenced_payload)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    candidates: list[str] = []
    stack = 0
    start_idx = -1
    for idx, ch in enumerate(cleaned):
        if ch == "{":
            if stack == 0:
                start_idx = idx
            stack += 1
        elif ch == "}":
            if stack > 0:
                stack -= 1
                if stack == 0 and start_idx >= 0:
                    candidates.append(cleaned[start_idx : idx + 1])
                    start_idx = -1

    for candidate in sorted(candidates, key=len, reverse=True):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return {}


def _read_document_bytes(document: IntegrationDocument) -> bytes:
    file_bytes, _content_type = read_document_bytes(document)
    return file_bytes


# Model used when ANTHROPIC_MODEL is not set on the server.
DEFAULT_MODEL = "claude-sonnet-5-5"


def _buyer_names(document: IntegrationDocument) -> list[str]:
    """Names of the restaurant (organization and sites): the buyer, never the supplier."""
    from apps.core.models import Site

    site = document.site
    names = [site.organization.name] if getattr(site, "organization", None) else []
    names += list(Site.objects.filter(organization_id=site.organization_id).values_list("name", flat=True))
    return sorted({name.strip() for name in names if name and name.strip()})


def _propose_supplier(document: IntegrationDocument, payload: dict) -> dict:
    """Supplier proposed from the customer number when the document prints none: see services/supplier_memory.py."""
    if document.document_type not in (DocumentType.INVOICE, DocumentType.GOODS_RECEIPT):
        return payload
    from apps.integration.api.v1.views import is_own_company_name

    organization_id = document.site.organization_id
    return propose_supplier(payload, organization_id, lambda name: is_own_company_name(name, organization_id))


def _purchase_rules(document: IntegrationDocument) -> str:
    """Rules for invoices and delivery notes, learned on real documents (Sysco, ATS, Laurent Primeurs)."""
    buyer = "; ".join(_buyer_names(document)) or "the restaurant"
    return (
        "SUPPLIER: supplier_name is the company that ISSUED the document (letterhead, logo text, seller's SIRET/VAT, "
        "'reglement a adresser', bank details). The BUYER is never the supplier: ignore the names in 'Adresse de facturation', "
        "'Adresse de livraison', 'Client', 'Facture a', 'Livre a' and the customer number. "
        f"The buyer of this document is: {buyer} (also with legal forms such as EURL/SARL and other spellings). "
        "If the issuer's name is not printed anywhere, set supplier_name to null; never use the buyer's name. "
        "supplier_vat is the issuer's VAT number only; ignore the buyer's ('V/TVA', 'Votre TVA', 'TVA client'). "
        "customer_number is the buyer's account number at this supplier ('Code client', 'N° client', 'Client n°', "
        "'Compte client'), copied exactly; null when not printed. "
        "LINES: supplier_code is the supplier's article code printed on the line (Code, Ref., Code PDT, Article), copied exactly "
        "with leading zeros, letters and dashes; null when the line has none. "
        "QUANTITIES: copy every quantity column printed on the line, without converting anything: qty_value = the quantity "
        "column (QT, Qte, Quantite); weight_value and weight_unit = the net weight column (Poids, Poid, Poids net) when printed; "
        "pieces_value = the pieces column (Pieces totales); packages_value = the packages column (Colis, Nombre colis, Cartons); "
        "billed_unit = the billing unit printed for the line (U.F., Unite facturee: KG, PC, ST, SE, K, P...). "
        "Sizes in the product name ('170G', '5KG', '24X33CL', '8X150GR') are part of the name: never turn them into quantities. "
        "qty_unit is the unit of qty_value as printed (pc when the document gives none). "
        "unit_price is the net unit price after discounts as printed; line_total is the line amount excluding VAT as printed. "
        "Section headings printed between lines (Frais, Surgeles, Epicerie, Non alimentaire...) help product_category. "
        "TOTALS: total_ht, vat_amount and total_amount as printed. Amounts included in the total excluding VAT that are not "
        "article lines (INTERFEL, TFP, transport, administrative fees, packaging) go in other_charges with label, amount and vat_rate. "
        "Only amounts actually billed and included in the total: leave out costs borne by the supplier ('a notre charge', "
        "'franco', 'offert', 'gratuit') and summaries such as 'remises totales' (discounts are already in the net prices). "
        "The lines plus other_charges must add up to total_ht. "
        "vat_summary is the VAT table printed at the bottom (code, rate, base, amount), one entry per rate. "
        "A VAT column on the lines holds a VAT code only when the document's VAT table or legend uses that code; "
        "otherwise (e.g. a running number) leave vat_code and vat_rate null. "
    )


def _run_claude_extraction(document: IntegrationDocument, file_bytes: bytes) -> ClaudeExtractionResult:
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={},
            normalized_payload={},
            error_message="ANTHROPIC_API_KEY is not configured.",
        )

    try:
        from anthropic import Anthropic
    except Exception:
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={},
            normalized_payload={},
            error_message="anthropic SDK not installed.",
        )

    model = (os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL).strip()
    try:
        max_tokens = int((os.getenv("ANTHROPIC_MAX_TOKENS", "12000") or "12000").strip())
    except ValueError:
        max_tokens = 12000
    schema_hint = _build_schema_hint(document.document_type)
    if document.document_type == DocumentType.INVOICE:
        document_label = "invoice"
    elif document.document_type == DocumentType.GOODS_RECEIPT:
        document_label = "delivery note"
    else:
        document_label = "food traceability label"
    prompt = (
        "You are an OCR extraction engine for restaurant purchasing documents. "
        f"Extract data from this {document_label} and return exactly one JSON object. "
        "No markdown, no prose, no code fences, JSON only. "
        "Rules: keep decimal values as strings using dot separator; use null when not found; preserve line ordering; "
        "extract every visible line item with quantity and unit if present. "
        f"When a product category can be inferred from the line item, set product_category using only one of these values: {', '.join(PURCHASING_PRODUCT_CATEGORIES)}. "
        "Use French grocery semantics for categorization. In particular: eggs, egg yolk, egg white, milk, butter, cream, yogurt, cheese, mozzarella, comte, parmesan, emmental and similar dairy products should be categorized as bof. "
        "Fresh fish, seafood, shrimp, prawns, salmon, tuna, octopus and similar marine products should be categorized as poissons. "
        "Ice cream, gelato, sorbet and similar frozen desserts should be categorized as glaces. "
        "Other frozen items should be categorized as surgeles when the product name indicates frozen storage; words such as surgele, surgeles, surgelé, IQF, congelé or frozen are strong signals for surgeles even if the item is fish, meat or grocery. "
        "Use null when the category is not reasonably inferable from the product name. "
        "vat_rate is a VAT percentage (e.g. 5.5, 10, 20). Some suppliers print a VAT code (1, 2, 3...) in the VAT column instead: "
        "then put that value in vat_code and leave vat_rate null; never convert a code into a rate. "
        "Return compact JSON (single line) and omit optional fields that are null at line level. "
        "If supplier/site UUIDs are not present in the file, keep them as null. "
        f"{_purchase_rules(document) if document.document_type in (DocumentType.INVOICE, DocumentType.GOODS_RECEIPT) else ''}"
        f"{_LABEL_RULES if document.document_type == DocumentType.LABEL_CAPTURE else ''}"
        f"Target schema: {json.dumps(schema_hint)}"
    )
    content_type = (document.content_type or "application/pdf").strip().lower()
    encoded = base64.b64encode(file_bytes).decode("ascii")
    client = Anthropic(api_key=api_key)
    supported_image_types = {"image/jpeg", "image/png", "image/gif", "image/webp"}
    if content_type in supported_image_types:
        source_block = {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": content_type,
                "data": encoded,
            },
        }
    else:
        source_block = {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": encoded,
            },
        }

    try:
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            temperature=0,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        source_block,
                    ],
                }
            ],
        )
    except Exception as exc:
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={"error": str(exc)},
            normalized_payload={},
            error_message=f"Claude API call failed: {exc}",
        )

    text_chunks: list[str] = []
    for block in getattr(response, "content", []) or []:
        block_type = getattr(block, "type", "")
        if block_type == "text":
            text_chunks.append(getattr(block, "text", ""))
    output_text = "\n".join(chunk for chunk in text_chunks if chunk)
    normalized = _extract_json_blob(output_text)
    if not normalized and output_text:
        repair_prompt = (
            "Rewrite the following content as one valid JSON object only. "
            "No markdown, no prose. Keep extracted values, drop broken/truncated trailing fragments, do not invent missing data.\n\n"
            f"Target schema: {json.dumps(schema_hint)}\n\n"
            f"CONTENT:\n{output_text}"
        )
        try:
            repair_response = client.messages.create(
                model=model,
                max_tokens=4096,
                temperature=0,
                messages=[{"role": "user", "content": [{"type": "text", "text": repair_prompt}]}],
            )
            repair_chunks: list[str] = []
            for block in getattr(repair_response, "content", []) or []:
                if getattr(block, "type", "") == "text":
                    repair_chunks.append(getattr(block, "text", ""))
            repaired_text = "\n".join(chunk for chunk in repair_chunks if chunk)
            repaired_json = _extract_json_blob(repaired_text)
            if repaired_json:
                normalized = repaired_json
                output_text = repaired_text
        except Exception:
            pass
    if not normalized:
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={"response_text": output_text},
            normalized_payload={},
            error_message="Claude response did not contain a valid JSON object.",
        )
    return ClaudeExtractionResult(
        status="succeeded",
        raw_payload={"response_text": output_text},
        # A VAT code read as a rate (e.g. "4" on ATS invoices) is moved to vat_code: see services/vat.py.
        # The billed quantity of each line is the printed one for which quantity x price = total,
        # and what does not add up is reported in `checks`: see services/line_checks.py.
        normalized_payload=_propose_supplier(document, apply_line_checks(clean_payload_vat(normalized))),
        confidence=None,
        extractor_version=model,
    )


def run_claude_extraction(document: IntegrationDocument) -> ClaudeExtractionResult:
    # Deterministic bypass for local tests/manual dry runs without external API calls.
    mock_payload = document.metadata.get("mock_claude_normalized_payload") if isinstance(document.metadata, dict) else None
    if isinstance(mock_payload, dict) and mock_payload:
        return ClaudeExtractionResult(
            status="succeeded",
            raw_payload={"source": "mock"},
            normalized_payload=mock_payload,
            confidence=99.0,
            extractor_version="mock",
        )

    file_bytes = _read_document_bytes(document)
    if not file_bytes:
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={},
            normalized_payload={},
            error_message="Document file is missing or empty.",
        )
    if document.document_type == DocumentType.INVOICE:
        structured = _structured_invoice_result(file_bytes)
        if structured is not None:
            return structured
    return _run_claude_extraction(document, file_bytes)


def _structured_invoice_result(file_bytes: bytes) -> ClaudeExtractionResult | None:
    """Exact data from a Factur-X/CII/UBL e-invoice, without calling the AI."""
    try:
        parsed = einvoice.extract_structured_invoice(file_bytes)
    except einvoice.EInvoiceError as exc:
        # Structured but unreadable: say so instead of silently guessing with the AI.
        return ClaudeExtractionResult(
            status="failed",
            raw_payload={"source": einvoice.EXTRACTOR_NAME},
            normalized_payload={},
            error_message=f"Fattura elettronica non leggibile: {exc}",
            extractor_version=einvoice.EXTRACTOR_VERSION,
            extractor_name=einvoice.EXTRACTOR_NAME,
        )
    if parsed is None:
        return None
    return ClaudeExtractionResult(
        status="succeeded",
        raw_payload={"source": einvoice.EXTRACTOR_NAME, "syntax": parsed.syntax, "warnings": parsed.warnings},
        normalized_payload=parsed.payload,
        confidence=100.0,
        extractor_version=einvoice.EXTRACTOR_VERSION,
        extractor_name=einvoice.EXTRACTOR_NAME,
    )
