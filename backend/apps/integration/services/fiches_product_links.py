"""Reconcile CookOps invoice products with the Fiches product catalog.

Fiches products were created without supplier codes. Each CookOps product seen on
invoices is linked once to a Fiches product (suggested by name similarity, confirmed
by a person). On confirmation the CookOps supplier code is written into Fiches, so
the code becomes the link key, and the latest invoice price is pushed.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any
from urllib.error import HTTPError, URLError

from django.db.models import Count, Max

from apps.catalog.models import Supplier, SupplierProduct, normalize_supplier_name
from apps.integration.services import fiches_api
from apps.integration.services.fiches_price_sync import line_purchase_unit_price, push_invoice_prices_to_fiches
from apps.purchasing.models import InvoiceLine

LINK_KEY = "fiches_link"
CATALOG_PATH = "/integration/catalog"
CODES_PATH = "/integration/supplier-product-codes"
MAX_CANDIDATES = 5
SUGGESTION_MIN_SCORE = 0.35
PACK_UNITS = {"kg", "g", "l", "cl", "ml"}

# Words that describe packaging or quality rather than the product itself.
STOP_TOKENS = {"de", "du", "des", "la", "le", "les", "a", "au", "aux", "et", "en", "x", "pce", "pc", "colis", "carton", "ct"}


MULTI_PACK_RE = re.compile(r"(\d+)\s*[xX]\s*(\d+(?:[.,]\d+)?)\s*(KG|G|L|CL|ML)\b", re.IGNORECASE)
SINGLE_PACK_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(KG|G|L|CL|ML)\b", re.IGNORECASE)


def suggest_pack_from_name(name: str | None) -> dict[str, str] | None:
    """Pack content read from a commercial label: "6X1L" -> 6 l, "SAC 25KG" -> 25 kg."""
    text = str(name or "")
    multi = MULTI_PACK_RE.search(text)
    if multi:
        count, size, unit = multi.groups()
        qty = Decimal(count) * Decimal(size.replace(",", "."))
        return {"qty": format(qty.normalize(), "f"), "unit": unit.lower()}
    matches = SINGLE_PACK_RE.findall(text)
    if matches:
        size, unit = matches[-1]
        return {"qty": format(Decimal(size.replace(",", ".")).normalize(), "f"), "unit": unit.lower()}
    return None


class FichesLinkError(Exception):
    def __init__(self, detail: str, status_code: int = 502):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(dt_timezone.utc).isoformat().replace("+00:00", "Z")


def _tokens(value: str | None) -> list[str]:
    text = "".join(
        char for char in unicodedata.normalize("NFD", str(value or "").lower()) if unicodedata.category(char) != "Mn"
    )
    text = re.sub(r"(\d)[,.](\d)", r"\1\2", text)
    return [token for token in re.split(r"[^a-z0-9%]+", text) if token and token not in STOP_TOKENS]


def name_similarity(left: str | None, right: str | None) -> float:
    """0..1 score mixing shared words and character similarity."""
    left_tokens, right_tokens = _tokens(left), _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    left_set, right_set = set(left_tokens), set(right_tokens)
    shared = len(left_set & right_set) / len(left_set | right_set)
    # Containment: a generic Fiches name fully contained in a long invoice label.
    containment = len(left_set & right_set) / min(len(left_set), len(right_set))
    chars = SequenceMatcher(None, " ".join(left_tokens), " ".join(right_tokens)).ratio()
    return round(0.4 * shared + 0.35 * containment + 0.25 * chars, 4)


def supplier_similarity(left: str | None, right: str | None) -> float:
    compact_left, compact_right = normalize_supplier_name(left), normalize_supplier_name(right)
    if not compact_left or not compact_right:
        return 0.0
    if compact_left == compact_right:
        return 1.0
    if compact_left in compact_right or compact_right in compact_left:
        return 0.9
    return name_similarity(left, right)


def fetch_fiches_catalog() -> list[dict[str, Any]]:
    try:
        payload = fiches_api.get_json(fiches_api.fiches_api_url(CATALOG_PATH))
    except HTTPError as exc:
        raise FichesLinkError(f"Fiches HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise FichesLinkError(f"Fiches non raggiungibile: {getattr(exc, 'reason', exc)}") from exc
    suppliers = payload.get("suppliers") if isinstance(payload, dict) else None
    if not isinstance(suppliers, list):
        raise FichesLinkError("Risposta catalogo Fiches non valida.")
    return suppliers


def _link_state(product: SupplierProduct) -> dict[str, Any]:
    metadata = product.metadata if isinstance(product.metadata, dict) else {}
    link = metadata.get(LINK_KEY) if isinstance(metadata.get(LINK_KEY), dict) else {}
    if link.get("status") in {"linked", "ignored"}:
        return link
    if metadata.get("fiches_product_id"):
        return {"status": "linked", "fiches_product_id": metadata["fiches_product_id"], "origin": "catalog_import"}
    return {"status": "pending"}


def _resolve_fiches_supplier(supplier: Supplier, fiches_suppliers: list[dict[str, Any]]):
    metadata = supplier.metadata if isinstance(supplier.metadata, dict) else {}
    linked_id = str(metadata.get("fiches_supplier_id") or "")
    by_id = {str(item.get("id")): item for item in fiches_suppliers}
    if linked_id and linked_id in by_id:
        return by_id[linked_id], "linked", 1.0
    best, best_score = None, 0.0
    for item in fiches_suppliers:
        score = supplier_similarity(supplier.name, item.get("name"))
        if score > best_score:
            best, best_score = item, score
    if best is not None and best_score >= 0.6:
        return best, "suggested", round(best_score, 4)
    return None, "none", 0.0


def _candidates(product: SupplierProduct, fiches_products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    code = normalize_supplier_name(product.supplier_sku)
    scored = []
    for item in fiches_products:
        item_code = normalize_supplier_name(item.get("supplier_code"))
        score = 1.0 if code and item_code == code else name_similarity(product.name, item.get("name"))
        scored.append(
            {
                "fiches_product_id": item.get("id"),
                "name": item.get("name"),
                "supplier_code": item.get("supplier_code"),
                "unit_price": item.get("unit_price"),
                "unit": item.get("unit"),
                "score": score,
                "same_code": bool(code and item_code == code),
            }
        )
    scored.sort(key=lambda row: row["score"], reverse=True)
    return scored[:MAX_CANDIDATES]


def build_link_overview(organization_id, *, status_filter: str = "pending") -> dict[str, Any]:
    fiches_suppliers = fetch_fiches_catalog()
    fiches_products_all = [
        {**product, "fiches_supplier_id": supplier.get("id"), "fiches_supplier_name": supplier.get("name")}
        for supplier in fiches_suppliers
        for product in supplier.get("products") or []
    ]
    fiches_by_id = {str(item.get("id")): item for item in fiches_products_all}

    invoice_stats = {
        row["supplier_product_id"]: row
        for row in InvoiceLine.objects.filter(
            invoice__site__organization_id=organization_id, supplier_product__isnull=False
        )
        .values("supplier_product_id")
        .annotate(lines=Count("id"), last_date=Max("invoice__invoice_date"))
    }
    products = (
        SupplierProduct.objects.select_related("supplier")
        .filter(supplier__organization_id=organization_id, id__in=list(invoice_stats))
        .order_by("supplier__name", "name")
    )

    supplier_rows: dict[str, dict[str, Any]] = {}
    items: list[dict[str, Any]] = []
    counts = {"pending": 0, "linked": 0, "ignored": 0}
    for product in products:
        state = _link_state(product)
        counts[state["status"]] = counts.get(state["status"], 0) + 1

        supplier_key = str(product.supplier_id)
        if supplier_key not in supplier_rows:
            fiches_supplier, match, score = _resolve_fiches_supplier(product.supplier, fiches_suppliers)
            supplier_rows[supplier_key] = {
                "supplier_id": supplier_key,
                "name": product.supplier.name,
                "fiches_supplier_id": fiches_supplier.get("id") if fiches_supplier else None,
                "fiches_supplier_name": fiches_supplier.get("name") if fiches_supplier else None,
                "match": match,
                "score": score,
                "pending": 0,
                "_fiches_products": (fiches_supplier or {}).get("products") or [],
            }
        supplier_row = supplier_rows[supplier_key]
        if state["status"] == "pending":
            supplier_row["pending"] += 1
        if status_filter != "all" and state["status"] != status_filter:
            continue

        stats = invoice_stats[product.id]
        last_line = (
            InvoiceLine.objects.filter(supplier_product=product)
            .select_related("invoice")
            .order_by("-invoice__invoice_date", "-created_at")
            .first()
        )
        last_price = line_purchase_unit_price(last_line) if last_line else None
        metadata = product.metadata if isinstance(product.metadata, dict) else {}
        pool = supplier_row["_fiches_products"] or fiches_products_all
        linked = fiches_by_id.get(str(state.get("fiches_product_id") or ""))
        items.append(
            {
                "supplier_product_id": str(product.id),
                "supplier_id": supplier_key,
                "supplier_name": product.supplier.name,
                "name": product.name,
                "supplier_code": product.supplier_sku,
                "uom": product.uom,
                "pack_qty": str(product.pack_qty) if product.pack_qty is not None else None,
                "pack_unit": metadata.get("pack_uom"),
                "suggested_pack": suggest_pack_from_name(product.name),
                "invoice_lines": stats["lines"],
                "last_invoice_date": stats["last_date"].isoformat() if stats["last_date"] else None,
                "last_unit_price": str(last_price) if last_price is not None else None,
                "last_unit": last_line.qty_unit if last_line else None,
                "link": {
                    **state,
                    "fiches_product_name": linked.get("name") if linked else None,
                    "fiches_unit": linked.get("unit") if linked else None,
                },
                "candidates": _candidates(product, pool) if state["status"] == "pending" else [],
                "candidates_scope": "supplier" if supplier_row["_fiches_products"] else "all",
            }
        )

    suppliers = []
    for row in supplier_rows.values():
        row["fiches_products"] = [
            {"id": item.get("id"), "name": item.get("name"), "unit": item.get("unit"), "supplier_code": item.get("supplier_code")}
            for item in row.pop("_fiches_products", None) or []
        ]
        suppliers.append(row)
    for item in items:
        best = item["candidates"][0] if item["candidates"] else None
        item["suggestion"] = best if best and best["score"] >= SUGGESTION_MIN_SCORE else None
    return {
        "counts": counts,
        "suggestion_min_score": SUGGESTION_MIN_SCORE,
        "fiches_suppliers": [{"id": item.get("id"), "name": item.get("name")} for item in fiches_suppliers],
        "suppliers": sorted(suppliers, key=lambda row: row["name"].lower()),
        "items": items,
    }


def _decimal_or_none(value) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed > 0 else None


def _write_code(fiches_product_id: str, supplier_code: str | None) -> dict[str, Any]:
    if not supplier_code:
        return {"status": "no_code"}
    try:
        response = fiches_api.post_json(
            fiches_api.fiches_api_url(CODES_PATH),
            {"updates": [{"fiches_product_id": fiches_product_id, "supplier_code": supplier_code}]},
        )
    except HTTPError as exc:
        return {"status": "failed", "reason": f"Fiches HTTP {exc.code}"}
    except (URLError, TimeoutError) as exc:
        return {"status": "failed", "reason": f"Fiches non raggiungibile: {getattr(exc, 'reason', exc)}"}
    results = response.get("results") if isinstance(response, dict) else None
    return results[0] if isinstance(results, list) and results else {"status": "failed", "reason": "Risposta non valida."}


def link_product(
    product: SupplierProduct, fiches_product_id: str, *, pack_qty=None, pack_unit: str | None = None
) -> dict[str, Any]:
    catalog = fetch_fiches_catalog()
    fiches_product, fiches_supplier = None, None
    for supplier in catalog:
        for item in supplier.get("products") or []:
            if str(item.get("id")) == str(fiches_product_id):
                fiches_product, fiches_supplier = item, supplier
    if fiches_product is None:
        raise FichesLinkError("Prodotto Fiches non trovato.", status_code=404)

    code_result = _write_code(str(fiches_product_id), (product.supplier_sku or "").strip() or None)

    metadata = dict(product.metadata) if isinstance(product.metadata, dict) else {}
    metadata["fiches_product_id"] = str(fiches_product_id)
    metadata[LINK_KEY] = {
        "status": "linked",
        "fiches_product_id": str(fiches_product_id),
        "fiches_supplier_id": str(fiches_supplier.get("id")),
        "code_status": code_result.get("status"),
        "linked_at": _now_iso(),
    }
    update_fields = ["metadata", "updated_at"]
    parsed_pack_qty = _decimal_or_none(pack_qty)
    normalized_pack_unit = str(pack_unit or "").strip().lower()
    if parsed_pack_qty is not None and normalized_pack_unit in PACK_UNITS:
        product.pack_qty = parsed_pack_qty
        metadata["pack_uom"] = normalized_pack_unit
        update_fields.append("pack_qty")
    product.metadata = metadata
    product.save(update_fields=update_fields)

    supplier = product.supplier
    supplier_metadata = dict(supplier.metadata) if isinstance(supplier.metadata, dict) else {}
    if str(supplier_metadata.get("fiches_supplier_id") or "") != str(fiches_supplier.get("id")):
        supplier_metadata["fiches_supplier_id"] = str(fiches_supplier.get("id"))
        supplier.metadata = supplier_metadata
        supplier.save(update_fields=["metadata", "updated_at"])

    latest_line = (
        InvoiceLine.objects.filter(supplier_product=product)
        .select_related("invoice__site", "invoice__supplier")
        .order_by("-invoice__invoice_date", "-created_at")
        .first()
    )
    price_sync = push_invoice_prices_to_fiches(latest_line.invoice) if latest_line else {"status": "skipped"}
    return {"link": metadata[LINK_KEY], "code": code_result, "price_sync": price_sync}


def set_product_state(product: SupplierProduct, status: str) -> dict[str, Any]:
    """Mark a product as ignored for Fiches, or reset it to pending."""
    metadata = dict(product.metadata) if isinstance(product.metadata, dict) else {}
    if status == "ignored":
        metadata[LINK_KEY] = {"status": "ignored", "at": _now_iso()}
    else:
        metadata.pop(LINK_KEY, None)
        metadata.pop("fiches_product_id", None)
    product.metadata = metadata
    product.save(update_fields=["metadata", "updated_at"])
    return _link_state(product)


def link_supplier(supplier: Supplier, fiches_supplier_id: str | None) -> dict[str, Any]:
    metadata = dict(supplier.metadata) if isinstance(supplier.metadata, dict) else {}
    if fiches_supplier_id:
        known = {str(item.get("id")) for item in fetch_fiches_catalog()}
        if str(fiches_supplier_id) not in known:
            raise FichesLinkError("Fornitore Fiches non trovato.", status_code=404)
        metadata["fiches_supplier_id"] = str(fiches_supplier_id)
    else:
        metadata.pop("fiches_supplier_id", None)
    supplier.metadata = metadata
    supplier.save(update_fields=["metadata", "updated_at"])
    return {"supplier_id": str(supplier.id), "fiches_supplier_id": metadata.get("fiches_supplier_id")}
