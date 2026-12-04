"""Push purchase prices from CookOps invoices to the Fiches product catalog.

Fiches owns the theoretical food cost; its product prices must follow the real
purchase prices. Each invoice line becomes one price update, identified by a
stable ``ref`` so that Fiches can ignore replays. Fiches converts units,
ignores updates older than the last applied invoice and flags large changes.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

from apps.purchasing.models import Invoice

FICHES_PRICE_PATH = "/integration/supplier-prices"
FICHES_PRICE_BATCH_SIZE = 500
FICHES_PRICE_TIMEOUT_SECONDS = 15
METADATA_KEY = "fiches_price_sync"

# Statuses returned by Fiches that need an operator action on the product mapping.
ATTENTION_STATUSES = {"not_found", "ambiguous", "unit_mismatch", "invalid"}

PostJson = Callable[[str, dict[str, Any]], dict[str, Any]]


def _now_iso() -> str:
    return datetime.now(dt_timezone.utc).isoformat().replace("+00:00", "Z")


def _decimal_or_none(value) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def line_purchase_unit_price(line) -> Decimal | None:
    """Net price per ``line.qty_unit``.

    ``line_total / qty`` is preferred: ingest may convert quantities (e.g. 2 pc -> 2 kg)
    without touching ``unit_price``, while the line total stays correct.
    """
    qty = _decimal_or_none(line.qty_value)
    total = _decimal_or_none(line.line_total)
    if qty and qty > 0 and total is not None and total > 0:
        return (total / qty).quantize(Decimal("0.0001"))
    unit_price = _decimal_or_none(line.unit_price)
    if unit_price is not None and unit_price > 0:
        return unit_price.quantize(Decimal("0.0001"))
    return None


def fiches_price_sync_enabled(organization_id) -> tuple[bool, str]:
    if not getattr(settings, "FICHES_API_BASE_URL", "").strip():
        return False, "FICHES_API_BASE_URL non configurato."
    if not getattr(settings, "FICHES_API_SERVICE_TOKEN", "").strip():
        return False, "FICHES_API_SERVICE_TOKEN non configurato."
    # The Fiches service token is bound to the ChefSide tenant only.
    if str(organization_id) != str(settings.DEFAULT_ORGANIZATION_ID):
        return False, "Sincronizzazione prezzi Fiches disponibile solo per l'organizzazione ChefSide."
    return True, ""


def build_price_updates(invoice: Invoice) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    supplier = invoice.supplier
    supplier_metadata = supplier.metadata if isinstance(supplier.metadata, dict) else {}
    updates: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for line in invoice.lines.select_related("supplier_product").order_by("id"):
        label = line.raw_product_name or (line.supplier_product.name if line.supplier_product else "")
        price = line_purchase_unit_price(line)
        if price is None:
            skipped.append({"line_id": str(line.id), "label": label, "reason": "missing_price"})
            continue

        product = line.supplier_product
        product_metadata = product.metadata if product and isinstance(product.metadata, dict) else {}
        supplier_code = (line.supplier_code or (product.supplier_sku if product else "") or "").strip()
        fiches_product_id = str(product_metadata.get("fiches_product_id") or "").strip()
        if not fiches_product_id and not supplier_code:
            skipped.append({"line_id": str(line.id), "label": label, "reason": "no_product_link"})
            continue

        update: dict[str, Any] = {
            "ref": f"cookops:invoice-line:{line.id}",
            "unit_price": str(price),
            "unit": line.qty_unit,
            "effective_date": invoice.invoice_date.isoformat(),
            "document_ref": invoice.invoice_number,
            "supplier_name": supplier.name,
        }
        if fiches_product_id:
            update["fiches_product_id"] = fiches_product_id
        if supplier_metadata.get("fiches_supplier_id"):
            update["fiches_supplier_id"] = str(supplier_metadata["fiches_supplier_id"])
        if supplier_code:
            update["supplier_code"] = supplier_code
        if product is not None and product.pack_qty and product_metadata.get("pack_uom"):
            update["pack_qty"] = str(product.pack_qty)
            update["pack_unit"] = str(product_metadata["pack_uom"])
        updates.append(update)

    return updates, skipped


def _http_post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Service-Token": settings.FICHES_API_SERVICE_TOKEN.strip(),
        },
    )
    with urlopen(request, timeout=FICHES_PRICE_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def _save_result(invoice: Invoice, result: dict[str, Any]) -> dict[str, Any]:
    metadata = dict(invoice.metadata) if isinstance(invoice.metadata, dict) else {}
    metadata[METADATA_KEY] = result
    invoice.metadata = metadata
    invoice.save(update_fields=["metadata", "updated_at"])
    return result


def push_invoice_prices_to_fiches(invoice: Invoice, *, post_json: PostJson | None = None) -> dict[str, Any]:
    """Send the invoice prices to Fiches and store the outcome in ``invoice.metadata``.

    Never raises: price sync must not break invoice ingestion.
    """
    enabled, reason = fiches_price_sync_enabled(invoice.site.organization_id)
    if not enabled:
        return _save_result(invoice, {"status": "skipped", "reason": reason, "at": _now_iso()})

    updates, skipped = build_price_updates(invoice)
    if not updates:
        return _save_result(
            invoice,
            {"status": "skipped", "reason": "Nessuna riga con prezzo collegabile.", "skipped": skipped, "at": _now_iso()},
        )

    sender = post_json or _http_post_json
    url = f"{settings.FICHES_API_BASE_URL.strip().rstrip('/')}{FICHES_PRICE_PATH}"
    summary: dict[str, int] = {}
    attention: list[dict[str, Any]] = []
    flagged = 0
    labels = {update["ref"]: update.get("supplier_code") or update.get("fiches_product_id") for update in updates}

    try:
        for start in range(0, len(updates), FICHES_PRICE_BATCH_SIZE):
            response = sender(url, {"updates": updates[start:start + FICHES_PRICE_BATCH_SIZE]})
            for item in response.get("results", []):
                item_status = str(item.get("status") or "unknown")
                summary[item_status] = summary.get(item_status, 0) + 1
                if item.get("flagged"):
                    flagged += 1
                if item_status in ATTENTION_STATUSES:
                    attention.append({"ref": item.get("ref"), "status": item_status, "key": labels.get(item.get("ref"))})
    except HTTPError as exc:
        return _save_result(invoice, {"status": "failed", "reason": f"Fiches HTTP {exc.code}", "at": _now_iso()})
    except (URLError, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        return _save_result(invoice, {"status": "failed", "reason": f"Fiches non raggiungibile: {reason}", "at": _now_iso()})
    except (ValueError, TypeError, AttributeError) as exc:
        return _save_result(invoice, {"status": "failed", "reason": f"Risposta Fiches non valida: {exc}", "at": _now_iso()})

    return _save_result(
        invoice,
        {
            "status": "completed",
            "at": _now_iso(),
            "sent": len(updates),
            "summary": summary,
            "flagged": flagged,
            "needs_attention": attention,
            "skipped": skipped,
        },
    )
