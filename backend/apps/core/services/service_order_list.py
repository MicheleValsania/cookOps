"""Purchase needs of a service day, computed by Fiches (POST /orders/build-list).

Fiches is the only place where recipe quantities are read and computed (yields, sub-recipes, units).
CookOps sends the production plan (menu entries × planned portions) and shapes the answer for the
Comande page. The last answer of each plan is kept, so that the list is still available, with its date,
when Fiches does not answer.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.error import HTTPError, URLError

from django.core.cache import cache
from django.utils import timezone

from apps.integration.services import fiches_api

BUILD_LIST_PATH = "/orders/build-list"
MAX_LINES_PER_CALL = 100  # Fiches limit per request
CACHE_SECONDS = 60 * 60 * 24 * 45
NO_SUPPLIER = "Senza fornitore"
TO_CHECK_SUPPLIER = "Da verificare"

REASON_LABELS = {
    "fiche_not_found": "fiche non trovata in Fiches",
    "no_portions": "porzioni della fiche non indicate",
    "not_linked": "ingrediente non collegato a un prodotto",
    "no_qty": "quantità mancante",
    "ambiguous_qty": "quantità ambigua",
    "unit_mismatch": "unità diversa da quella del prodotto",
    "product_without_unit": "prodotto senza unità",
    "sub_recipe_not_found": "sotto-ricetta non trovata",
    "sub_recipe_no_yield": "sotto-ricetta senza resa né porzioni",
    "sub_recipe_cycle": "sotto-ricetta in ciclo",
    "sub_recipe_depth": "sotto-ricette troppo annidate",
}


class FichesUnavailable(Exception):
    """Fiches could not compute the list and no previous answer for this plan is kept."""


@dataclass
class PlannedDish:
    """One menu entry of the day, linked to a Fiches fiche."""

    key: str  # stable id of the menu entry
    fiche_id: str
    portions: Decimal
    row: dict  # recipe row to fill (space, section, title…); "ingredients" is added here


@dataclass
class OrderListResult:
    rows: list[dict]
    supplier_rows: list[dict]
    warnings: list[str] = field(default_factory=list)
    source: str = "fiches"  # or "cache"
    computed_at: str = ""


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _plan_lines(dishes: list[PlannedDish]) -> list[dict]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for dish in dishes:
        totals[dish.fiche_id] += dish.portions
    return [{"fiche_id": fiche_id, "portions": float(portions)} for fiche_id, portions in sorted(totals.items())]


def _cache_key(organization_id, plan: list[dict]) -> str:
    digest = hashlib.sha256(json.dumps(plan, sort_keys=True).encode("utf-8")).hexdigest()
    return f"service-order-list:{organization_id}:{digest}"


def _call_fiches(plan: list[dict]) -> dict:
    merged = {"lines": [], "unresolved": []}
    url = fiches_api.fiches_api_url(BUILD_LIST_PATH)
    for start in range(0, len(plan), MAX_LINES_PER_CALL):
        body = fiches_api.post_json(url, {"lines": plan[start : start + MAX_LINES_PER_CALL]})
        if not isinstance(body, dict) or not isinstance(body.get("lines"), list):
            raise ValueError("Risposta di Fiches non valida.")
        merged["lines"].extend(body.get("lines") or [])
        merged["unresolved"].extend(body.get("unresolved") or [])
    return merged


def fetch_order_list(organization_id, plan: list[dict]) -> tuple[dict, str, str]:
    """Fiches answer for the plan, from Fiches or, when it does not answer, from the last kept answer."""
    enabled, reason = fiches_api.fiches_service_enabled(organization_id)
    key = _cache_key(organization_id, plan)
    if enabled:
        try:
            answer = _call_fiches(plan)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            reason = f"Fiches non risponde ({exc})."
        else:
            computed_at = timezone.now().isoformat()
            cache.set(key, {"answer": answer, "computed_at": computed_at}, CACHE_SECONDS)
            return answer, "fiches", computed_at
    kept = cache.get(key)
    if kept:
        return kept["answer"], "cache", kept["computed_at"]
    raise FichesUnavailable(reason)


def _share_of(dish: PlannedDish, group_portions: Decimal) -> Decimal:
    return dish.portions / group_portions if group_portions > 0 else Decimal("0")


def build_service_order_list(organization_id, dishes: list[PlannedDish]) -> OrderListResult:
    """Purchase needs per dish and per supplier for the planned dishes of one day."""
    for dish in dishes:
        dish.row["ingredients"] = []
    if not dishes:
        return OrderListResult(rows=[], supplier_rows=[])

    plan = _plan_lines(dishes)
    answer, source, computed_at = fetch_order_list(organization_id, plan)
    result = OrderListResult(rows=[dish.row for dish in dishes], supplier_rows=[], source=source, computed_at=computed_at)
    if source == "cache":
        result.warnings.append(
            f"Fiches non risponde: lista calcolata il {computed_at[:16].replace('T', ' ')} (ultima disponibile)."
        )

    by_fiche: dict[str, list[PlannedDish]] = defaultdict(list)
    for dish in dishes:
        by_fiche[dish.fiche_id].append(dish)
    group_portions = {fiche_id: sum((d.portions for d in group), Decimal("0")) for fiche_id, group in by_fiche.items()}
    supplier_totals: dict[tuple, Decimal] = defaultdict(Decimal)
    product_of_row: dict[tuple, tuple[str, str]] = {}
    old_fiches_answer = False

    for line in answer.get("lines") or []:
        supplier = str(line.get("supplier_name") or "").strip() or NO_SUPPLIER
        code = str(line.get("supplier_code") or "").strip()
        name = str(line.get("product_name") or "").strip()
        unit = str(line.get("unit") or "").strip()
        total = _decimal(line.get("qty_gross"))
        product_id = str(line.get("product_id") or "")
        supplier_id = str(line.get("supplier_id") or "")
        supplier_totals[(supplier, name, code, unit, False)] += total
        product_of_row[(supplier, name, code, unit)] = (product_id, supplier_id)

        shares = [item for item in line.get("fiches") or [] if isinstance(item, dict)]
        if shares and all("qty_gross" in item for item in shares):
            parts = [(str(item.get("id")), _decimal(item.get("qty_gross"))) for item in shares]
        else:
            # Fiches without per-dish shares: the total stays right, the split per dish is not known.
            old_fiches_answer = True
            parts = [(str(shares[0].get("id")) if shares else "", total)]
        for fiche_id, qty in parts:
            group = by_fiche.get(fiche_id) or []
            for dish in group:
                dish.row["ingredients"].append(
                    {
                        "ingredient": name,
                        "supplier": supplier,
                        "supplier_code": code,
                        "qty_total": str(qty * _share_of(dish, group_portions[fiche_id])),
                        "unit": unit,
                        "product_id": product_id or None,
                        "supplier_id": supplier_id or None,
                        "not_costed": bool(line.get("not_costed")),
                        "source_type": "direct",
                        "source_recipe_title": None,
                        "source_recipe_category": None,
                    }
                )

    for item in answer.get("unresolved") or []:
        reason = str(item.get("reason") or "")
        root_id = str(item.get("root_fiche_id") or item.get("fiche_id") or "")
        group = by_fiche.get(root_id) or []
        title = str(item.get("root_fiche_title") or item.get("fiche_title") or root_id)
        ingredient = str(item.get("ingredient") or "").strip()
        label = REASON_LABELS.get(reason, reason)
        if not ingredient:
            result.warnings.append(f"'{title}': {label}.")
            continue
        inside = str(item.get("fiche_title") or "")
        where = f" (in '{inside}')" if inside and inside != title else ""
        result.warnings.append(f"'{title}': {ingredient}{where}, {item.get('qty') or '—'}: {label}.")
        unit = str(item.get("unit_needed") or "").strip()
        has_qty = "qty_needed_gross" in item or "qty_needed" in item
        total = _decimal(item.get("qty_needed_gross", item.get("qty_needed"))) if has_qty else None
        if total is not None:
            supplier_totals[(TO_CHECK_SUPPLIER, ingredient, "", unit, True)] += total
        for dish in group:
            dish.row["ingredients"].append(
                {
                    "ingredient": ingredient,
                    "supplier": TO_CHECK_SUPPLIER,
                    "supplier_code": "",
                    "qty_total": str(total * _share_of(dish, group_portions[root_id])) if total is not None else "",
                    "unit": unit,
                    "to_check": True,
                    "reason": reason,
                    "reason_label": label,
                    "source_type": "direct",
                    "source_recipe_title": None,
                    "source_recipe_category": None,
                }
            )

    if old_fiches_answer:
        result.warnings.append("Fiches da aggiornare: totali corretti, ma il dettaglio per piatto non è disponibile.")

    result.supplier_rows = [
        {
            "supplier": supplier,
            "ingredient": ingredient,
            "supplier_code": code or None,
            "qty_total": str(total),
            "unit": unit,
            "to_check": to_check,
            "product_id": product_of_row.get((supplier, ingredient, code, unit), ("", ""))[0] or None,
            "supplier_id": product_of_row.get((supplier, ingredient, code, unit), ("", ""))[1] or None,
            "source_type": "direct",
            "source_recipe_title": None,
        }
        for (supplier, ingredient, code, unit, to_check), total in sorted(
            supplier_totals.items(), key=lambda item: (item[0][4], item[0][0].lower(), item[0][1].lower())
        )
    ]
    return result
