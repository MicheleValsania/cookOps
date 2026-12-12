"""Conversions between the quantity units used in CookOps (kg, g, l, cl, ml, pc).

One place for magnitude conversions: never convert across families (mass, volume, pieces).
"""

from __future__ import annotations

from decimal import Decimal

# unit -> (family, factor to the smallest unit of the family)
_UNITS = {
    "kg": ("mass", Decimal("1000")),
    "g": ("mass", Decimal("1")),
    "l": ("volume", Decimal("1000")),
    "cl": ("volume", Decimal("10")),
    "ml": ("volume", Decimal("1")),
    "pc": ("count", Decimal("1")),
}


def normalize(unit: str | None) -> str | None:
    value = str(unit or "").strip().lower()
    return value if value in _UNITS else None


def convert(qty: Decimal, from_unit: str | None, to_unit: str | None) -> Decimal | None:
    """`qty` expressed in `to_unit`, or None when the units are unknown or of different families."""
    source, target = normalize(from_unit), normalize(to_unit)
    if source is None or target is None:
        return None
    (source_family, source_factor), (target_family, target_factor) = _UNITS[source], _UNITS[target]
    if source_family != target_family:
        return None
    return qty * source_factor / target_factor
