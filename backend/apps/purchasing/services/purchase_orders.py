"""Saving the orders decided on the Comande page: one draft per supplier and delivery day, then "sent".

The quantity is the chef's. The server never trusts the client for what it can compute itself: the linked
supplier product, the pack size and the stock come from `build_order_proposal`, at save time.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.core.services.order_proposal import MAX_LINES, NeedLine, build_order_proposal
from apps.purchasing.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderLineSource,
    PurchaseOrderStatus,
    ReceiptOutcome,
)

MAX_QTY = Decimal("1000000")


class OrderError(ValueError):
    """Invalid request: the message is shown to the user."""


class OrderConflict(Exception):
    """The order is not in a state that allows the operation (e.g. already sent)."""


@dataclass
class DraftLine:
    product_id: str
    product_name: str
    supplier_code: str
    unit: str
    need_qty: Decimal | None
    order_qty: Decimal
    in_packs: bool
    manual: bool = False
    supplier_product_id: str = ""


def _decimal(value, field: str, allow_none: bool = False) -> Decimal | None:
    if value in (None, "") and allow_none:
        return None
    try:
        result = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        raise OrderError(f"{field}: numero non valido.") from None
    if not result.is_finite() or result < 0 or result > MAX_QTY:
        raise OrderError(f"{field}: valore fuori limite.")
    return result


def _text(value, field: str, max_length: int, required: bool = False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise OrderError(f"{field}: obbligatorio.")
    if len(text) > max_length:
        raise OrderError(f"{field}: al massimo {max_length} caratteri.")
    return text


def _date(value, field: str, required: bool = False) -> dt.date | None:
    if not value:
        if required:
            raise OrderError(f"{field}: data obbligatoria (AAAA-MM-GG).")
        return None
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        raise OrderError(f"{field}: data non valida (AAAA-MM-GG).") from None


def parse_draft_lines(raw_lines) -> list[DraftLine]:
    if not isinstance(raw_lines, list):
        raise OrderError("lines: elenco atteso.")
    if len(raw_lines) > MAX_LINES:
        raise OrderError(f"lines: al massimo {MAX_LINES} righe.")
    lines = []
    for index, raw in enumerate(raw_lines):
        if not isinstance(raw, dict):
            raise OrderError(f"lines[{index}]: oggetto atteso.")
        order_in = str(raw.get("order_in") or "unit")
        if order_in not in {"packs", "unit"}:
            raise OrderError(f"lines[{index}].order_in: 'packs' o 'unit'.")
        source = str(raw.get("source") or PurchaseOrderLineSource.NEED)
        if source not in PurchaseOrderLineSource.values:
            raise OrderError(f"lines[{index}].source: 'need' o 'manual'.")
        manual = source == PurchaseOrderLineSource.MANUAL
        if manual and order_in == "packs":
            raise OrderError(f"lines[{index}]: una riga aggiunta a mano si ordina in un'unità (kg, pz, colis…).")
        lines.append(
            DraftLine(
                product_id=_text(raw.get("product_id"), f"lines[{index}].product_id", 64),
                product_name=_text(raw.get("product_name"), f"lines[{index}].product_name", 255, required=True),
                supplier_code=_text(raw.get("supplier_code"), f"lines[{index}].supplier_code", 128),
                unit=_text(raw.get("unit"), f"lines[{index}].unit", 32).lower(),
                need_qty=_decimal(raw.get("need_qty"), f"lines[{index}].need_qty", allow_none=True),
                order_qty=_decimal(raw.get("order_qty"), f"lines[{index}].order_qty"),
                in_packs=order_in == "packs",
                manual=manual,
                supplier_product_id=_text(raw.get("supplier_product_id"), f"lines[{index}].supplier_product_id", 64) if manual else "",
            )
        )
    return lines


def _resolve_supplier(organization_id, name: str, fiches_supplier_id: str) -> Supplier | None:
    if fiches_supplier_id:
        supplier = Supplier.objects.filter(
            organization_id=organization_id, metadata__fiches_supplier_id=fiches_supplier_id
        ).first()
        if supplier:
            return supplier
    return Supplier.find_by_normalized_name(name, organization_id=organization_id)


def _manual_products(organization_id, lines: list[DraftLine]) -> dict[str, SupplierProduct]:
    """Supplier products chosen for manual lines, checked against the organization."""
    wanted = {line.supplier_product_id for line in lines if line.manual and line.supplier_product_id}
    if not wanted:
        return {}
    try:
        ids = [str(uuid.UUID(value)) for value in wanted]
    except ValueError:
        raise OrderError("supplier_product_id non valido.") from None
    found = {
        str(product.id): product
        for product in SupplierProduct.objects.filter(id__in=ids, supplier__organization_id=organization_id)
    }
    if len(found) != len(ids):
        raise OrderError("Prodotto fornitore non trovato.")
    return found


def _build_lines(organization_id, stock_site: Site, fiches_supplier_id: str, lines: list[DraftLine]) -> list[PurchaseOrderLine]:
    manual_products = _manual_products(organization_id, lines)
    with_product = [line for line in lines if line.product_id and not line.manual]
    proposal = {}
    if with_product:
        needs = [NeedLine(line.product_id, fiches_supplier_id, line.need_qty or Decimal("0"), line.unit) for line in with_product]
        for need, result in zip(needs, build_order_proposal(organization_id, stock_site, needs)["lines"]):
            proposal[(need.product_id, need.unit)] = result

    built = []
    for position, line in enumerate(lines):
        if line.manual:
            product = manual_products.get(line.supplier_product_id)
            built.append(
                PurchaseOrderLine(
                    position=position,
                    source=PurchaseOrderLineSource.MANUAL,
                    supplier_product=product,
                    product_name=line.product_name,
                    supplier_code=line.supplier_code or ((product.supplier_sku or "") if product else ""),
                    unit=line.unit,
                    qty_value=line.order_qty,
                )
            )
            continue
        info = proposal.get((line.product_id, line.unit), {})
        product = info.get("supplier_product") or {}
        pack = info.get("pack") or {}
        stock = info.get("stock") or {}
        order_line = PurchaseOrderLine(
            position=position,
            fiches_product_id=line.product_id,
            supplier_product_id=product.get("id"),
            product_name=line.product_name,
            supplier_code=line.supplier_code or (product.get("sku") or ""),
            unit=line.unit,
            need_qty=line.need_qty,
            stock_qty=Decimal(stock["qty"]) if stock.get("qty") is not None else None,
            stock_partial=bool(stock.get("partial")),
        )
        if line.in_packs:
            pack_in_unit = pack.get("qty_in_need_unit")
            if not pack_in_unit:
                raise OrderError(f"{line.product_name}: collo non definito, indica la quantità in {line.unit or 'unità'}.")
            order_line.qty_packs = line.order_qty
            order_line.pack_qty = Decimal(pack["qty"])
            order_line.pack_unit = pack.get("unit") or ""
            order_line.qty_value = (line.order_qty * Decimal(pack_in_unit)).quantize(Decimal("0.001"))
        else:
            order_line.qty_value = line.order_qty
        built.append(order_line)
    return built


def save_draft(organization_id, site: Site, stock_site: Site | None, data: dict) -> tuple[PurchaseOrder, bool]:
    """Create the draft of (site, supplier, delivery day) or replace its content. Returns (order, created)."""
    supplier_name = _text(data.get("supplier_name"), "supplier_name", 255, required=True)
    fiches_supplier_id = _text(data.get("fiches_supplier_id"), "fiches_supplier_id", 64)
    delivery_date = _date(data.get("delivery_date"), "delivery_date", required=True)
    plan_from = _date(data.get("plan_date_from"), "plan_date_from")
    plan_to = _date(data.get("plan_date_to"), "plan_date_to")
    notes = _text(data.get("notes"), "notes", 2000)
    lines = parse_draft_lines(data.get("lines"))
    if not any(line.order_qty > 0 for line in lines):
        raise OrderError("Nessuna quantità da ordinare: la bozza non è stata salvata.")
    stock_site = stock_site or site
    built = _build_lines(organization_id, stock_site, fiches_supplier_id, lines)
    supplier = _resolve_supplier(organization_id, supplier_name, fiches_supplier_id)

    try:
        with transaction.atomic():
            order = (
                PurchaseOrder.objects.select_for_update()
                .filter(site=site, supplier_name=supplier_name, delivery_date=delivery_date, status=PurchaseOrderStatus.DRAFT)
                .first()
            )
            created = order is None
            if created:
                order = PurchaseOrder(site=site, supplier_name=supplier_name, delivery_date=delivery_date)
            order.supplier = supplier
            order.fiches_supplier_id = fiches_supplier_id
            order.stock_site = stock_site
            order.plan_date_from = plan_from
            order.plan_date_to = plan_to
            order.notes = notes
            order.save()
            if not created:
                order.lines.all().delete()
            for line in built:
                line.order = order
            PurchaseOrderLine.objects.bulk_create(built)
    except IntegrityError:
        # Two saves of the same new draft at the same moment: the other one won.
        raise OrderConflict("Bozza salvata nello stesso momento da un'altra pagina: ricarica e riprova.") from None
    return order, created


def mark_sent(order: PurchaseOrder) -> PurchaseOrder:
    with transaction.atomic():
        order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
        if order.status != PurchaseOrderStatus.DRAFT:
            raise OrderConflict("Ordine già segnato come inviato.")
        order.status = PurchaseOrderStatus.SENT
        order.sent_at = timezone.now()
        order.save(update_fields=["status", "sent_at", "updated_at"])
    return order


def set_receipt_outcome(order: PurchaseOrder, outcome, note) -> PurchaseOrder:
    """The chef's conclusion after comparing a sent order with its delivery notes."""
    if outcome not in (ReceiptOutcome.OK, ReceiptOutcome.ISSUE, ReceiptOutcome.NOT_CHECKED):
        raise OrderError("outcome: 'ok', 'issue' oppure '' (da rivedere).")
    note = _text(note, "note", 2000)
    with transaction.atomic():
        order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
        if order.status != PurchaseOrderStatus.SENT:
            raise OrderConflict("L'esito si registra solo su un ordine inviato.")
        order.receipt_outcome = outcome
        order.receipt_note = note
        order.receipt_checked_at = timezone.now() if outcome else None
        order.save(update_fields=["receipt_outcome", "receipt_note", "receipt_checked_at", "updated_at"])
    return order


def delete_draft(order: PurchaseOrder) -> None:
    if order.status != PurchaseOrderStatus.DRAFT:
        raise OrderConflict("Un ordine inviato non si elimina: resta nello storico.")
    order.delete()


def _fmt(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def order_to_dict(order: PurchaseOrder) -> dict:
    return {
        "id": str(order.id),
        "site": str(order.site_id),
        "stock_site": str(order.stock_site_id) if order.stock_site_id else None,
        "supplier": str(order.supplier_id) if order.supplier_id else None,
        "supplier_name": order.supplier_name,
        "fiches_supplier_id": order.fiches_supplier_id or None,
        "delivery_date": order.delivery_date.isoformat(),
        "status": order.status,
        "plan_date_from": order.plan_date_from.isoformat() if order.plan_date_from else None,
        "plan_date_to": order.plan_date_to.isoformat() if order.plan_date_to else None,
        "notes": order.notes,
        "sent_at": order.sent_at.isoformat() if order.sent_at else None,
        "receipt_outcome": order.receipt_outcome,
        "receipt_note": order.receipt_note,
        "receipt_checked_at": order.receipt_checked_at.isoformat() if order.receipt_checked_at else None,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "lines": [
            {
                "source": line.source,
                "product_id": line.fiches_product_id or None,
                "supplier_product": str(line.supplier_product_id) if line.supplier_product_id else None,
                "product_name": line.product_name,
                "supplier_code": line.supplier_code or None,
                "qty_packs": _fmt(line.qty_packs),
                "pack_qty": _fmt(line.pack_qty),
                "pack_unit": line.pack_unit or None,
                "qty_value": _fmt(line.qty_value),
                "unit": line.unit,
                "need_qty": _fmt(line.need_qty),
                "stock_qty": _fmt(line.stock_qty),
                "stock_partial": line.stock_partial,
            }
            for line in order.lines.all()
        ],
    }
