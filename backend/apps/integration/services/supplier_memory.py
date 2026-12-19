"""Recognize the supplier of a document from what the chef chose before.

- Customer number: the restaurant's account number at each supplier.

ATS documents print "Code client 1466" but no supplier name. The first time the chef picks the supplier in
the review, the number is remembered on that supplier (metadata.customer_numbers); the next documents with
the same number get that supplier proposed.
- Name read: AEM invoices print "ANGELA MARCO" (the brand) while the supplier is recorded as "AEM". When the
chef records a document with a supplier whose name differs from the name read, that name is remembered as an
alias (metadata.name_aliases) and the next documents printing it get that supplier proposed.

Deterministic, and always shown in the review: never a silent choice.
"""

from __future__ import annotations

import re

from apps.catalog.models import Supplier, normalize_supplier_name

METADATA_KEY = "customer_numbers"
ALIASES_KEY = "name_aliases"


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


def supplier_for_name_alias(organization_id, name) -> Supplier | None:
    """The only supplier of the organization that has this read name as alias; None when unknown or ambiguous."""
    key = normalize_supplier_name(name)
    if not key or not organization_id:
        return None
    matches = [
        supplier
        for supplier in Supplier.objects.filter(organization_id=organization_id).only("id", "name", "metadata")
        if key in ((supplier.metadata or {}).get(ALIASES_KEY) or [])
    ]
    return matches[0] if len(matches) == 1 else None


def remember_name_alias(supplier: Supplier, read_name) -> bool:
    """Stores the name read on the document as alias of the chosen supplier, when it differs; True when new."""
    key = normalize_supplier_name(read_name)
    if not key or key == normalize_supplier_name(supplier.name):
        return False
    metadata = dict(supplier.metadata or {})
    known = list(metadata.get(ALIASES_KEY) or [])
    if key in known:
        return False
    metadata[ALIASES_KEY] = [*known, key]
    supplier.metadata = metadata
    supplier.save(update_fields=["metadata", "updated_at"])
    return True


def propose_supplier(payload: dict, organization_id, is_own_name=lambda name: False) -> dict:
    """
    Extraction payload with the supplier proposed when the document gives no supplier the catalog knows:
    from the name read when it is a known alias, else (no name, or only the restaurant's own name) from the
    customer number. The name read is kept in supplier_name_read, to learn the alias when the chef chooses.
    """
    if not isinstance(payload, dict) or str(payload.get("supplier") or "").strip():
        return payload
    name = str(payload.get("supplier_name") or "").strip()
    if name and "supplier_name_read" not in payload:
        payload = {**payload, "supplier_name_read": name}
    if name and not is_own_name(name):
        if Supplier.find_by_normalized_name(name, organization_id=organization_id):
            return payload  # The name is a supplier's own name: matched as usual.
        aliased = supplier_for_name_alias(organization_id, name)
        if not aliased:
            return payload
        return {**payload, "supplier": str(aliased.id), "supplier_name": aliased.name, "supplier_source": "name_alias"}
    supplier = supplier_for_customer_number(organization_id, payload.get("customer_number"))
    if not supplier:
        return payload
    return {
        **payload,
        "supplier": str(supplier.id),
        "supplier_name": supplier.name,
        "supplier_source": "customer_number",
    }
