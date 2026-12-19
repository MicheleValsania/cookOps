"""Inventory valuation at the last purchase price (decision of the chef, 19/12/2026).

A product is counted in the unit it is bought in (pc = package, kg, l), so the count, the stock and the
price share the same unit: value = counted quantity x last purchase price for (product, unit).

The last purchase price is the one of the most recent invoice or delivery-note line of the site dated
on or before the inventory date: an inventory of March is valued at March prices even when computed
later. A product never bought at that date has no price: it is reported, never guessed.

Period consumption (periodic method) = opening inventory value + purchases - closing inventory value,
between two closed inventories of the whole site.
"""

from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone as dj_timezone

from apps.integration.services.fiches_price_sync import line_purchase_unit_price
from apps.inventory.models import InventorySession
from apps.inventory.sessions import session_covers_whole_site, session_summary
from apps.purchasing.models import GoodsReceiptLine, Invoice, InvoiceLine

UNCATEGORIZED = ""


def _unit(value) -> str:
    return str(value or "").strip().lower()


def last_purchase_prices(site_id, as_of: date, product_ids=None) -> dict[tuple[str, str], dict]:
    """Last purchase price per (supplier_product_id, unit) for a site, on or before ``as_of``."""
    found: dict[tuple[str, str], dict] = {}

    def offer(key, price, when: date, ref_type: str, ref_id: str, document: str):
        if price is None:
            return
        current = found.get(key)
        if current is None or when > current["date"]:
            found[key] = {"unit_price": price, "date": when, "ref_type": ref_type, "ref_id": ref_id, "document": document}

    invoice_lines = InvoiceLine.objects.filter(
        invoice__site_id=site_id, invoice__invoice_date__lte=as_of, supplier_product__isnull=False
    ).select_related("invoice")
    receipt_lines = GoodsReceiptLine.objects.filter(
        receipt__site_id=site_id, receipt__received_at__date__lte=as_of, supplier_product__isnull=False
    ).select_related("receipt")
    if product_ids is not None:
        invoice_lines = invoice_lines.filter(supplier_product_id__in=product_ids)
        receipt_lines = receipt_lines.filter(supplier_product_id__in=product_ids)

    for line in invoice_lines:
        key = (str(line.supplier_product_id), _unit(line.qty_unit))
        offer(key, line_purchase_unit_price(line), line.invoice.invoice_date, "invoice_line", str(line.id), line.invoice.invoice_number)
    for line in receipt_lines:
        key = (str(line.supplier_product_id), _unit(line.qty_unit))
        offer(
            key,
            line_purchase_unit_price(line),
            dj_timezone.localtime(line.receipt.received_at).date(),
            "goods_receipt_line",
            str(line.id),
            line.receipt.delivery_note_number,
        )
    return found


def session_valuation_date(session: InventorySession) -> date:
    moment: datetime = session.closed_at or dj_timezone.now()
    return dj_timezone.localtime(moment).date()


def value_session(session: InventorySession) -> dict:
    """Counted quantities of the session valued at the last purchase price at the session date."""
    summary = session_summary(session)
    as_of = session_valuation_date(session)
    product_ids = [row["supplier_product"] for row in summary["products"]]
    prices = last_purchase_prices(session.site_id, as_of, product_ids=product_ids)
    categories = dict(
        session.lines.filter(supplier_product_id__in=product_ids).values_list("supplier_product_id", "supplier_product__category")
    )
    categories = {str(key): (value or UNCATEGORIZED) for key, value in categories.items()}

    rows = []
    total = Decimal("0")
    by_category: dict[str, Decimal] = {}
    missing = 0
    for row in summary["products"]:
        key = (row["supplier_product"], row["qty_unit"])
        counted = Decimal(row["counted"])
        price = prices.get(key)
        category = categories.get(row["supplier_product"], UNCATEGORIZED)
        value = (counted * price["unit_price"]).quantize(Decimal("0.01")) if price else None
        if value is None:
            missing += 1 if counted != 0 else 0
        else:
            total += value
            by_category[category] = by_category.get(category, Decimal("0")) + value
        rows.append(
            {
                "supplier_product": row["supplier_product"],
                "product_name": row["product_name"],
                "supplier_code": row["supplier_code"],
                "supplier_name": row["supplier_name"],
                "category": category,
                "qty_unit": row["qty_unit"],
                "counted": row["counted"],
                "unit_price": f"{price['unit_price']:.4f}" if price else None,
                "price_date": price["date"].isoformat() if price else None,
                "price_document": price["document"] if price else None,
                "value": f"{value:.2f}" if value is not None else None,
            }
        )
    return {
        "session_id": str(session.id),
        "valued_at": as_of.isoformat(),
        "covers_whole_site": summary["covers_whole_site"],
        "total_value": f"{total:.2f}",
        "missing_price_count": missing,
        "by_category": [{"category": key, "value": f"{value:.2f}"} for key, value in sorted(by_category.items())],
        "products": rows,
    }


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value).replace(",", ".")) if value not in (None, "") else None
    except (ArithmeticError, ValueError):
        return None


def period_purchases(site_id, after: date, until: date) -> dict:
    """
    Purchases of a site with a document date after ``after`` and up to ``until`` (both inventory dates:
    goods bought on the day of the opening inventory are in that count).

    Invoice lines count at their total, by product category; the invoice's other charges (transport,
    fees, INTERFEL...) count apart. Delivery-note lines count only when no invoice line is linked to them,
    so a delivery invoiced later is not counted twice.
    """
    by_category: dict[str, Decimal] = {}
    lines_total = Decimal("0")
    charges_total = Decimal("0")
    invoice_count = 0
    unpriced_lines = 0

    invoices = Invoice.objects.filter(site_id=site_id, invoice_date__gt=after, invoice_date__lte=until).prefetch_related(
        "lines__supplier_product"
    )
    for invoice in invoices:
        invoice_count += 1
        for line in invoice.lines.all():
            amount = _decimal(line.line_total)
            if amount is None:
                price = line_purchase_unit_price(line)
                qty = _decimal(line.qty_value)
                amount = (price * qty).quantize(Decimal("0.01")) if price is not None and qty is not None else None
            if amount is None:
                unpriced_lines += 1
                continue
            category = (line.supplier_product.category if line.supplier_product_id else None) or UNCATEGORIZED
            by_category[category] = by_category.get(category, Decimal("0")) + amount
            lines_total += amount
        charges = (invoice.metadata or {}).get("other_charges") if isinstance(invoice.metadata, dict) else None
        for charge in charges if isinstance(charges, list) else []:
            amount = _decimal(charge.get("amount")) if isinstance(charge, dict) else None
            if amount is not None:
                charges_total += amount

    receipt_lines = GoodsReceiptLine.objects.filter(
        receipt__site_id=site_id,
        receipt__received_at__date__gt=after,
        receipt__received_at__date__lte=until,
        invoice_lines__isnull=True,
    ).select_related("supplier_product")
    for line in receipt_lines:
        price = line_purchase_unit_price(line)
        qty = _decimal(line.qty_value)
        if price is None or qty is None:
            unpriced_lines += 1
            continue
        amount = (price * qty).quantize(Decimal("0.01"))
        category = (line.supplier_product.category if line.supplier_product_id else None) or UNCATEGORIZED
        by_category[category] = by_category.get(category, Decimal("0")) + amount
        lines_total += amount

    return {
        "by_category": by_category,
        "lines_total": lines_total,
        "charges_total": charges_total,
        "invoice_count": invoice_count,
        "unpriced_lines": unpriced_lines,
    }


def previous_whole_site_session(session: InventorySession) -> InventorySession | None:
    """The closed whole-site inventory of the same site just before this one."""
    candidates = (
        InventorySession.objects.filter(site_id=session.site_id, status="closed", closed_at__lt=session.closed_at)
        .exclude(id=session.id)
        .order_by("-closed_at")
    )
    for candidate in candidates:
        if session_covers_whole_site(candidate):
            return candidate
    return None


def period_consumption(closing: InventorySession, opening: InventorySession | None = None) -> dict:
    """
    Consumption between two closed whole-site inventories: opening value + purchases - closing value,
    in total and by category. Without an opening inventory (first count of the season) there is no
    consumption yet: the first count is the starting point (decision of the chef, 19/12/2026).
    """
    opening = opening or previous_whole_site_session(closing)
    closing_value = value_session(closing)
    if opening is None:
        return {
            "closing_session_id": str(closing.id),
            "opening_session_id": None,
            "status": "no_opening_inventory",
            "closing_value": closing_value["total_value"],
        }
    opening_value = value_session(opening)
    start, end = date.fromisoformat(opening_value["valued_at"]), date.fromisoformat(closing_value["valued_at"])
    purchases = period_purchases(closing.site_id, start, end)

    def by_cat(valuation):
        return {row["category"]: Decimal(row["value"]) for row in valuation["by_category"]}

    opening_by, closing_by, purchases_by = by_cat(opening_value), by_cat(closing_value), purchases["by_category"]
    categories = sorted(set(opening_by) | set(closing_by) | set(purchases_by))
    rows = []
    for category in categories:
        o, p, c = opening_by.get(category, Decimal("0")), purchases_by.get(category, Decimal("0")), closing_by.get(category, Decimal("0"))
        rows.append(
            {"category": category, "opening": f"{o:.2f}", "purchases": f"{p:.2f}", "closing": f"{c:.2f}", "consumption": f"{o + p - c:.2f}"}
        )
    opening_total, closing_total = Decimal(opening_value["total_value"]), Decimal(closing_value["total_value"])
    purchases_total = purchases["lines_total"] + purchases["charges_total"]
    return {
        "closing_session_id": str(closing.id),
        "opening_session_id": str(opening.id),
        "status": "ok",
        "period": {"after": start.isoformat(), "until": end.isoformat()},
        "opening_value": f"{opening_total:.2f}",
        "purchases_lines": f"{purchases['lines_total']:.2f}",
        "purchases_other_charges": f"{purchases['charges_total']:.2f}",
        "purchases_total": f"{purchases_total:.2f}",
        "closing_value": f"{closing_total:.2f}",
        "consumption": f"{opening_total + purchases_total - closing_total:.2f}",
        "by_category": rows,
        "invoice_count": purchases["invoice_count"],
        "warnings": {
            "opening_missing_prices": opening_value["missing_price_count"],
            "closing_missing_prices": closing_value["missing_price_count"],
            "unpriced_purchase_lines": purchases["unpriced_lines"],
        },
    }
