"""The restaurant's customer number at each supplier, to recognize documents that do not print the supplier.

ATS documents print "Code client 1466" but no supplier name. The first time the chef picks the supplier in
the review, the number is remembered on that supplier (metadata.customer_numbers); the next documents with
the same number get that supplier proposed. Deterministic, and always shown in the review: never a silent
choice.
"""

from __future__ import annotations

import re

from apps.catalog.models import Supplier

METADATA_KEY = "customer_numbers"


def normalize_customer_number(value) -> str:
    """'Code client : 1466 ' -> '1466'; letters kept, spaces and separators removed."""
    return re.sub(r"[^0-9A-Za-z]", "", str(value or "")).upper()


def supplier_for_customer_number(organization_id, customer_number) -> Supplier | None:
    """The only supplier of the organization that knows this number; None when unknown or ambiguous."""
    number = normalize_customer_number(customer_number)
    if not number or not organization_id:
        return None
    matches = [
        supplier
        for supplier in Supplier.objects.filter(organization_id=organization_id).only("id", "name", "metadata")
        if number in ((supplier.metadata or {}).get(METADATA_KEY) or [])
    ]
    return matches[0] if len(matches) == 1 else None


def remember_customer_number(supplier: Supplier, customer_number) -> bool:
    """Stores the number on the supplier; True when it was new."""
    number = normalize_customer_number(customer_number)
    if not number:
        return False
    metadata = dict(supplier.metadata or {})
    known = list(metadata.get(METADATA_KEY) or [])
    if number in known:
        return False
    metadata[METADATA_KEY] = [*known, number]
    supplier.metadata = metadata
    supplier.save(update_fields=["metadata", "updated_at"])
    return True


def propose_supplier(payload: dict, organization_id, is_own_name=lambda name: False) -> dict:
    """
    Extraction payload with the supplier proposed from the customer number, only when the document gives
    no usable supplier (none printed, or only the restaurant's own name).
    """
    if not isinstance(payload, dict) or str(payload.get("supplier") or "").strip():
        return payload
    name = str(payload.get("supplier_name") or "").strip()
    if name and not is_own_name(name):
        return payload
    supplier = supplier_for_customer_number(organization_id, payload.get("customer_number"))
    if not supplier:
        return payload
    return {
        **payload,
        "supplier": str(supplier.id),
        "supplier_name": supplier.name,
        "supplier_source": "customer_number",
    }
