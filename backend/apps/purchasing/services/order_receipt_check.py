"""Order ↔ delivery note: what was ordered, what was delivered, line by line. Read-only and deterministic.

Receipt lines are matched to order lines the same way invoice lines are matched to receipt lines
(`reconciliation_auto_match`): supplier product first, then supplier code, then name. Quantities are
compared in the unit of the order (packs when the order is in packs and the note counts pieces).
Nothing is written: the chef reads the differences and decides (call the supplier, ask a credit note).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from apps.core import units
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder
from apps.purchasing.services.reconciliation_auto_match import _norm_text

TOLERANCE = Decimal("0.05")  # same default as the invoice ↔ delivery note matching
DAYS_BEFORE = 1
DAYS_AFTER = 3


def candidate_receipts(order: PurchaseOrder):
    """Delivery notes of the same supplier around the delivery day, any site of the organization."""
    if order.supplier_id is None:
        return GoodsReceipt.objects.none()
    start = order.delivery_date - dt.timedelta(days=DAYS_BEFORE)
    end = order.delivery_date + dt.timedelta(days=DAYS_AFTER)
    return (
        GoodsReceipt.objects.select_related("site")
        .prefetch_related("lines")
        .filter(
            site__organization_id=order.site.organization_id,
            supplier_id=order.supplier_id,
            received_at__date__gte=start,
            received_at__date__lte=end,
        )
        .order_by("received_at")
    )


@dataclass
class _Delivered:
    qty: Decimal = Decimal("0")
    unconverted: list[str] = field(default_factory=list)
    lines: list[GoodsReceiptLine] = field(default_factory=list)


def _matches(order_line, receipt_line: GoodsReceiptLine) -> bool:
    if order_line.supplier_product_id and order_line.supplier_product_id == receipt_line.supplier_product_id:
        return True
    order_code, receipt_code = _norm_text(order_line.supplier_code), _norm_text(receipt_line.supplier_code)
    if order_code and receipt_code:
        return order_code == receipt_code
    order_name, receipt_name = _norm_text(order_line.product_name), _norm_text(receipt_line.raw_product_name)
    return bool(order_name) and order_name == receipt_name


def _in_order_unit(order_line, qty: Decimal, receipt_unit: str) -> Decimal | None:
    """Delivered quantity in the unit of the order line (packs, or the unit of the need), or None."""
    if order_line.qty_packs is None:
        return units.convert(qty, receipt_unit, order_line.unit)
    if receipt_unit == "pc":
        return qty  # the note counts packs
    if not order_line.qty_value or not order_line.qty_packs:
        return None
    per_pack = order_line.qty_value / order_line.qty_packs  # in the unit of the need
    in_need_unit = units.convert(qty, receipt_unit, order_line.unit)
    return None if in_need_unit is None else in_need_unit / per_pack


def _fmt(value: Decimal | None) -> str | None:
    return None if value is None else str(value.quantize(Decimal("0.001")))


def check_order(order: PurchaseOrder, receipt_ids: list[str] | None = None) -> dict:
    candidates = list(candidate_receipts(order))
    selected = [r for r in candidates if receipt_ids is None or str(r.id) in receipt_ids]
    receipt_lines = [line for receipt in selected for line in receipt.lines.all()]
    used: set = set()

    lines = []
    for order_line in order.lines.all():
        in_packs = order_line.qty_packs is not None
        ordered = order_line.qty_packs if in_packs else order_line.qty_value
        if not ordered:
            continue
        delivered = _Delivered()
        for receipt_line in receipt_lines:
            if receipt_line.id in used or not _matches(order_line, receipt_line):
                continue
            used.add(receipt_line.id)
            delivered.lines.append(receipt_line)
            receipt_unit = str(receipt_line.qty_unit or "").lower()
            converted = _in_order_unit(order_line, receipt_line.qty_value, receipt_unit)
            if converted is None:
                delivered.unconverted.append(f"{receipt_line.qty_value.normalize()} {receipt_unit}")
            else:
                delivered.qty += converted

        if not delivered.lines:
            status, diff = "missing", -ordered
        elif delivered.unconverted and delivered.qty == 0:
            status, diff = "unit_mismatch", None
        else:
            diff = delivered.qty - ordered
            if abs(diff) <= ordered * TOLERANCE:
                status = "ok"
            else:
                status = "short" if diff < 0 else "over"
            if delivered.unconverted:
                status = "unit_mismatch"
        lines.append(
            {
                "product_name": order_line.product_name,
                "supplier_code": order_line.supplier_code or None,
                "ordered": _fmt(ordered),
                "in_packs": in_packs,
                "unit": order_line.unit,
                "delivered": _fmt(delivered.qty) if delivered.lines else None,
                "delivered_other_units": delivered.unconverted,
                "difference": _fmt(diff),
                "status": status,
                "receipt_lines": [
                    {"name": line.raw_product_name or "", "qty": _fmt(line.qty_value), "unit": line.qty_unit}
                    for line in delivered.lines
                ],
            }
        )

    not_ordered = [
        {
            "product_name": line.raw_product_name or "",
            "supplier_code": line.supplier_code or None,
            "qty": _fmt(line.qty_value),
            "unit": line.qty_unit,
            "delivery_note": line.receipt.delivery_note_number,
        }
        for line in receipt_lines
        if line.id not in used
    ]
    counts = {status: sum(1 for line in lines if line["status"] == status) for status in ("ok", "short", "over", "missing", "unit_mismatch")}
    return {
        "order": str(order.id),
        "supplier_linked": order.supplier_id is not None,
        "receipts": [
            {
                "id": str(receipt.id),
                "delivery_note": receipt.delivery_note_number,
                "received_at": receipt.received_at.isoformat(),
                "site": receipt.site.name,
                "lines": len(receipt.lines.all()),
                "selected": receipt in selected,
            }
            for receipt in candidates
        ],
        "lines": lines,
        "not_ordered": not_ordered,
        "counts": {**counts, "not_ordered": len(not_ordered)},
    }
