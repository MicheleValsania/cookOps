"""From purchase needs (Fiches) to an order the chef decides.

For each Fiches product of the list: the CookOps supplier products linked to it, the stock CookOps knows
for the chosen site and the pack size. Nothing is ordered automatically: the page shows the stock next to
the need and proposes the need rounded up to whole packs; the chef types the quantity to order.

The stock is what CookOps records: last complete inventory plus purchases recorded since, minus other
recorded exits. Service consumption is not recorded, so between two inventories it is higher than reality.
`packs_net_of_stock` is computed for a future option (restaurants recording every entry and exit daily)
but is not used by the page today.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from django.db.models import Q, Sum

from apps.catalog.models import SupplierProduct
from apps.core import units
from apps.core.models import Site
from apps.inventory.models import InventoryCountScope, InventoryMovement, InventorySession, InventorySessionStatus

MAX_LINES = 1000


@dataclass
class NeedLine:
    product_id: str  # Fiches product
    supplier_id: str  # Fiches supplier, to prefer the matching CookOps supplier product
    qty: Decimal  # gross need
    unit: str  # unit of the Fiches product


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def parse_need_lines(raw_lines) -> list[NeedLine]:
    """Validated need lines; raises ValueError with a readable message."""
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ValueError("lines: elenco dei prodotti mancante.")
    if len(raw_lines) > MAX_LINES:
        raise ValueError(f"lines: al massimo {MAX_LINES} prodotti.")
    lines = []
    for index, raw in enumerate(raw_lines):
        if not isinstance(raw, dict):
            raise ValueError(f"lines[{index}]: oggetto atteso.")
        product_id = str(raw.get("product_id") or "").strip()
        qty = _decimal(raw.get("qty"))
        if not product_id or qty is None or qty < 0:
            raise ValueError(f"lines[{index}]: product_id e qty (>= 0) obbligatori.")
        lines.append(
            NeedLine(
                product_id=product_id,
                supplier_id=str(raw.get("supplier_id") or "").strip(),
                qty=qty,
                unit=str(raw.get("unit") or "").strip().lower(),
            )
        )
    return lines


def _ceil(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def _fmt(value: Decimal | None, places: str = "0.001") -> str | None:
    return None if value is None else str(value.quantize(Decimal(places)))


def _stock_by_product(site: Site, product_ids: list) -> dict:
    """{supplier_product_id: {unit: qty}} — same rule as the stock page: entries minus exits."""
    totals: dict = defaultdict(lambda: defaultdict(Decimal))
    rows = (
        InventoryMovement.objects.filter(Q(site=site) | Q(lot__site=site), supplier_product_id__in=product_ids)
        .values("supplier_product_id", "movement_type", "qty_unit")
        .annotate(total=Sum("qty_value"))
    )
    for row in rows:
        sign = Decimal("-1") if row["movement_type"] == "OUT" else Decimal("1")
        totals[row["supplier_product_id"]][str(row["qty_unit"] or "").lower()] += sign * (row["total"] or Decimal("0"))
    return totals


def _last_complete_inventory(site: Site):
    session = (
        InventorySession.objects.filter(
            site=site, status=InventorySessionStatus.CLOSED, count_scope=InventoryCountScope.SITE
        )
        .exclude(closed_at__isnull=True)
        .order_by("-closed_at")
        .first()
    )
    return session.closed_at if session else None


def build_order_proposal(organization_id, stock_site: Site, lines: list[NeedLine]) -> dict:
    fiches_ids = sorted({line.product_id for line in lines})
    linked: dict[str, list[SupplierProduct]] = defaultdict(list)
    for product in SupplierProduct.objects.select_related("supplier").filter(
        supplier__organization_id=organization_id, metadata__fiches_product_id__in=fiches_ids
    ):
        linked[str((product.metadata or {}).get("fiches_product_id"))].append(product)

    stock = _stock_by_product(stock_site, [p.id for products in linked.values() for p in products])
    result_lines = []
    for line in lines:
        products = linked.get(line.product_id, [])
        # The product bought from the same supplier as in Fiches first, then those with a pack size.
        products.sort(
            key=lambda p: (
                str((p.supplier.metadata or {}).get("fiches_supplier_id") or "") != line.supplier_id,
                p.pack_qty is None,
                not p.active,
                p.name.lower(),
            )
        )
        chosen = products[0] if products else None

        stock_qty: Decimal | None = None
        stock_unconverted = False
        for product in products:
            for unit, qty in stock.get(product.id, {}).items():
                converted = units.convert(qty, unit, line.unit)
                if converted is None:
                    stock_unconverted = stock_unconverted or qty != 0
                    continue
                stock_qty = (stock_qty or Decimal("0")) + converted

        pack = None
        packs_for_need = packs_net = None
        net_need = max(Decimal("0"), line.qty - stock_qty) if stock_qty is not None else None
        if chosen is not None and chosen.pack_qty:
            pack_unit = str((chosen.metadata or {}).get("pack_uom") or "").lower()
            pack_in_need_unit = units.convert(Decimal(chosen.pack_qty), pack_unit, line.unit)
            pack = {
                "qty": _fmt(Decimal(chosen.pack_qty)),
                "unit": pack_unit or None,
                "qty_in_need_unit": _fmt(pack_in_need_unit, "0.000001"),
            }
            if pack_in_need_unit and pack_in_need_unit > 0:
                packs_for_need = _ceil(line.qty / pack_in_need_unit)
                if net_need is not None:
                    packs_net = _ceil(net_need / pack_in_need_unit)

        result_lines.append(
            {
                "product_id": line.product_id,
                "need": {"qty": _fmt(line.qty), "unit": line.unit},
                "linked": bool(products),
                "supplier_product": (
                    {"id": str(chosen.id), "name": chosen.name, "sku": chosen.supplier_sku or None, "supplier": chosen.supplier.name}
                    if chosen
                    else None
                ),
                "stock": (
                    {"qty": _fmt(stock_qty), "unit": line.unit, "partial": stock_unconverted}
                    if stock_qty is not None
                    else ({"qty": None, "unit": line.unit, "partial": True} if stock_unconverted else None)
                ),
                "pack": pack,
                "packs_for_need": packs_for_need,
                "packs_net_of_stock": packs_net,
            }
        )

    last_inventory = _last_complete_inventory(stock_site)
    return {
        "stock_site": {"id": str(stock_site.id), "name": stock_site.name},
        "last_complete_inventory_at": last_inventory.isoformat() if last_inventory else None,
        "lines": result_lines,
    }
