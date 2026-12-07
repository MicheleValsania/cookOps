"""Inventory session logic shared by the API views: per-product summary, closing, suggestions.

Stock is tracked per site, not per stock point. A count therefore corrects the stock only when it
covers the whole site: the quantities counted in every stock point are added up per product and
compared with the theoretical stock at that moment. A partial count (one sector or one point of a
site that has several) is kept as a record but never touches the stock, because comparing part of
the goods with the whole site's stock would wipe out what is stored elsewhere.
"""

from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone as dj_timezone

from apps.catalog.models import SupplierProduct
from apps.inventory.models import (
    InventoryCountLine,
    InventoryCountScope,
    InventoryMovement,
    InventorySector,
    InventorySession,
    InventorySessionStatus,
    MovementType,
    StockPoint,
)

CLOSE_REF_TYPE = "inventory_session_close"


def current_stock_map(site_id: str) -> dict[tuple[str, str], dict[str, Decimal | datetime | str]]:
    """Theoretical stock and last movement per (supplier_product_id, unit) for a site."""
    rows: dict[tuple[str, str], dict[str, Decimal | datetime | str]] = defaultdict(
        lambda: {"current_stock": Decimal("0"), "last_movement_at": None}
    )
    movements = (
        InventoryMovement.objects.select_related("supplier_product")
        .filter(Q(site_id=site_id) | Q(lot__site_id=site_id))
        .order_by("-happened_at", "-id")
    )
    for movement in movements:
        if not movement.supplier_product_id:
            continue
        key = (str(movement.supplier_product_id), str(movement.qty_unit or "").strip().lower())
        row = rows[key]
        qty = Decimal(str(movement.qty_value or "0"))
        if movement.movement_type == MovementType.OUT:
            row["current_stock"] = Decimal(str(row["current_stock"])) - qty
        else:
            row["current_stock"] = Decimal(str(row["current_stock"])) + qty
        if row["last_movement_at"] is None or movement.happened_at > row["last_movement_at"]:
            row["last_movement_at"] = movement.happened_at
    return rows


def current_stock_by_product(site_id) -> dict[tuple[str, str], Decimal]:
    return {key: Decimal(str(row["current_stock"])) for key, row in current_stock_map(site_id).items()}


def session_covers_whole_site(session: InventorySession) -> bool:
    if session.count_scope == InventoryCountScope.POINT:
        return False
    if not session.sector_id:
        return True
    # A sector count is complete when the site has no other active sector.
    return not InventorySector.objects.filter(site_id=session.site_id, is_active=True).exclude(id=session.sector_id).exists()


def session_summary(session: InventorySession) -> dict:
    """Counted quantities added up per product and compared with the current theoretical stock."""
    stock = current_stock_by_product(session.site_id)
    grouped: dict[tuple[str, str], dict] = {}
    lines = session.lines.select_related("supplier_product__supplier", "stock_point").order_by("supplier_product__name")
    for line in lines:
        unit = str(line.qty_unit or "").strip().lower()
        key = (str(line.supplier_product_id), unit)
        row = grouped.get(key)
        if row is None:
            product = line.supplier_product
            row = grouped[key] = {
                "supplier_product": str(product.id),
                "product_name": product.name,
                "supplier_code": product.supplier_sku,
                "supplier_name": product.supplier.name if product.supplier_id else "",
                "qty_unit": unit,
                "counted": Decimal("0"),
                "points": [],
            }
        qty = Decimal(str(line.qty_value or "0"))
        row["counted"] += qty
        row["points"].append({"stock_point": str(line.stock_point_id) if line.stock_point_id else None,
                              "stock_point_name": line.stock_point.name if line.stock_point_id else None,
                              "qty_value": f"{qty:.3f}"})
    products = []
    for key, row in grouped.items():
        expected = stock.get(key, Decimal("0"))
        delta = row["counted"] - expected
        products.append({**row, "counted": f"{row['counted']:.3f}", "expected": f"{expected:.3f}", "delta": f"{delta:.3f}"})
    products.sort(key=lambda item: (item["product_name"] or "").lower())
    full = session_covers_whole_site(session)
    return {
        "session_id": str(session.id),
        "covers_whole_site": full,
        "adjusts_stock": full,
        "product_count": len(products),
        "difference_count": sum(1 for item in products if Decimal(item["delta"]) != 0),
        "products": products,
    }


@transaction.atomic
def close_session(session: InventorySession) -> dict:
    """Close the session; when it covers the whole site, one stock adjustment per counted product."""
    summary = session_summary(session)
    now = dj_timezone.now()
    created = 0
    if summary["adjusts_stock"]:
        products = {str(p.id): p for p in SupplierProduct.objects.filter(id__in=[row["supplier_product"] for row in summary["products"]])}
        for row in summary["products"]:
            delta = Decimal(row["delta"])
            if delta == 0:
                continue
            product = products[row["supplier_product"]]
            InventoryMovement.objects.create(
                site=session.site,
                lot=None,
                supplier_product=product,
                supplier_code=product.supplier_sku,
                raw_product_name=product.name,
                movement_type=MovementType.IN if delta > 0 else MovementType.OUT,
                qty_value=abs(delta),
                qty_unit=row["qty_unit"],
                happened_at=now,
                ref_type=CLOSE_REF_TYPE,
                ref_id=str(session.id),
            )
            created += 1
    # Keep the per-line figures consistent with what was applied.
    expected_by_key = {(row["supplier_product"], row["qty_unit"]): Decimal(row["expected"]) for row in summary["products"]}
    for line in session.lines.all():
        expected = expected_by_key.get((str(line.supplier_product_id), str(line.qty_unit or "").strip().lower()), Decimal("0"))
        line.expected_qty = expected
        line.delta_qty = Decimal(str(line.qty_value or "0")) - expected
        line.save(update_fields=["expected_qty", "delta_qty", "updated_at"])
    session.status = InventorySessionStatus.CLOSED
    session.closed_at = now
    session.save(update_fields=["status", "closed_at", "updated_at"])
    return {
        "session_id": str(session.id),
        "created_adjustments": created,
        "adjusts_stock": summary["adjusts_stock"],
        "closed_at": now.isoformat().replace("+00:00", "Z"),
    }


def _product_payload(product: SupplierProduct, stock: dict) -> dict:
    unit = str(product.uom or "").strip().lower()
    return {
        "supplier_product": str(product.id),
        "product_name": product.name,
        "supplier_code": product.supplier_sku,
        "supplier_name": product.supplier.name if product.supplier_id else "",
        "category": product.category,
        "qty_unit": unit,
        "expected": f"{stock.get((str(product.id), unit), Decimal('0')):.3f}",
    }


def session_suggestions(session: InventorySession) -> dict:
    """Products to pre-load in the count.

    by_point: what was counted in each stock point at the previous closed inventory of the site.
    unplaced: products the site should have in stock (theoretical > 0, e.g. delivered since) that
    the previous inventory did not place anywhere.
    """
    stock = current_stock_by_product(session.site_id)
    previous = (
        InventorySession.objects.filter(site_id=session.site_id, status=InventorySessionStatus.CLOSED)
        .exclude(id=session.id)
        .order_by("-closed_at")
        .first()
    )
    by_point: dict[str, list[dict]] = defaultdict(list)
    placed: set[str] = set()
    if previous:
        previous_lines = (
            InventoryCountLine.objects.filter(session=previous, stock_point__isnull=False, stock_point__is_active=True)
            .select_related("supplier_product__supplier")
            .order_by("line_order", "supplier_product__name")
        )
        for line in previous_lines:
            product_id = str(line.supplier_product_id)
            if any(item["supplier_product"] == product_id for item in by_point[str(line.stock_point_id)]):
                continue
            payload = _product_payload(line.supplier_product, stock)
            payload["previous_qty"] = f"{Decimal(str(line.qty_value or '0')):.3f}"
            by_point[str(line.stock_point_id)].append(payload)
            placed.add(product_id)
    positive_ids = [product_id for (product_id, _unit), qty in stock.items() if qty > 0 and product_id not in placed]
    unplaced = [
        _product_payload(product, stock)
        for product in SupplierProduct.objects.filter(id__in=positive_ids).select_related("supplier").order_by("name")
    ]
    return {
        "previous_session": (
            {"id": str(previous.id), "label": previous.label, "closed_at": previous.closed_at.isoformat().replace("+00:00", "Z")}
            if previous and previous.closed_at
            else None
        ),
        "by_point": dict(by_point),
        "unplaced": unplaced,
    }


@transaction.atomic
def merge_stock_points(source: StockPoint, target: StockPoint) -> int:
    """Move every count of `source` into `target` (adding quantities counted twice), then delete `source`."""
    moved = 0
    for line in InventoryCountLine.objects.select_for_update().filter(stock_point=source):
        twin = InventoryCountLine.objects.filter(
            session_id=line.session_id, stock_point=target, supplier_product_id=line.supplier_product_id, qty_unit=line.qty_unit
        ).first()
        if twin:
            twin.qty_value = Decimal(str(twin.qty_value or "0")) + Decimal(str(line.qty_value or "0"))
            twin.save(update_fields=["qty_value", "updated_at"])
            line.delete()
        else:
            line.stock_point = target
            line.save(update_fields=["stock_point", "updated_at"])
        moved += 1
    source.delete()
    return moved
