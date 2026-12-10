import hashlib
import json
import re
import uuid
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone as dt_timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote

from django.conf import settings
from django.utils.dateparse import parse_datetime

from apps.integration.services import fiches_api
from apps.integration.models import RecipeSnapshot


FICHES_TEXTUAL_ID_NAMESPACE = uuid.UUID("9a7b0c87-3d8f-4b29-a06d-3f5b0e33fd7f")


def _to_decimal(value: Any):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _snapshot_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _normalize_fiche_id(raw_value: Any) -> tuple[uuid.UUID | None, bool]:
    """
    Return a stable UUID for fiche IDs.
    - Native UUIDs are preserved.
    - Textual IDs are mapped deterministically via uuid5 namespace.
    """
    normalized = str(raw_value or "").strip()
    if not normalized:
        return None, False
    try:
        return uuid.UUID(normalized), False
    except (ValueError, TypeError, AttributeError):
        return uuid.uuid5(FICHES_TEXTUAL_ID_NAMESPACE, normalized), True


def _normalize_fiche_payload_from_v11(fiche: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": fiche.get("title") or "",
        "category": fiche.get("category"),
        "portions": fiche.get("portions"),
        "language": fiche.get("language"),
        "allergens": fiche.get("allergens") or [],
        "ingredients": fiche.get("ingredients") or [],
        "procedure_steps": fiche.get("procedure_steps") or [],
        "haccp_profiles": fiche.get("haccp_profiles") or [],
        "storage_profiles": fiche.get("storage_profiles") or [],
        "label_hints": fiche.get("label_hints"),
        "batch_yield": fiche.get("batch_yield"),
        "selling_price": fiche.get("selling_price"),
        "warnings": fiche.get("warnings") or [],
    }


def _normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _http_get_json(url: str) -> Any:
    return fiches_api.get_json(url)


def _map_fiche_to_v11_export(fiche: dict[str, Any], fallback_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    summary = fallback_summary or {}
    ingredients = fiche.get("ingredients") if isinstance(fiche.get("ingredients"), list) else []
    haccp_profiles = fiche.get("haccpProfiles") if isinstance(fiche.get("haccpProfiles"), list) else []
    storage_profiles = fiche.get("storageProfiles") if isinstance(fiche.get("storageProfiles"), list) else []
    return {
        "fiche_id": fiche.get("id") or summary.get("id") or "",
        "updated_at": fiche.get("updatedAt") or summary.get("updatedAt"),
        "title": fiche.get("title") or summary.get("title") or "",
        "portions": fiche.get("portions"),
        "language": fiche.get("language") or "fr",
        "category": fiche.get("category") or summary.get("category"),
        "allergens": fiche.get("allergens") or [],
        "ingredients": [
            {
                "ingredient_name_raw": ingredient.get("name") or "",
                "quantity_raw": ingredient.get("qty"),
                "note": ingredient.get("note"),
                "supplier_name": ingredient.get("supplier"),
                "supplier_id": ingredient.get("supplierId"),
                "supplier_product_id": ingredient.get("supplierProductId"),
                "supplier_code": ingredient.get("supplierCode"),
                "unit_price_value": ingredient.get("unitPrice"),
                "unit_price_unit": ingredient.get("unitPriceUnit"),
                "sub_fiche_id": ingredient.get("subFicheId") or None,
                "yield_pct": ingredient.get("yieldPct"),
            }
            for ingredient in ingredients
            if isinstance(ingredient, dict)
        ],
        "batch_yield": (
            {"value": fiche.get("batchYieldQty"), "unit": fiche.get("batchYieldUnit")}
            if fiche.get("batchYieldQty") and fiche.get("batchYieldUnit")
            else None
        ),
        "selling_price": (
            {"ttc": fiche.get("sellingPriceTtc"), "vat_rate_pct": fiche.get("vatRatePct") or 10}
            if fiche.get("sellingPriceTtc")
            else None
        ),
        "procedure_steps": fiche.get("steps") or [],
        "haccp_profiles": haccp_profiles,
        "storage_profiles": storage_profiles,
        "label_hints": fiche.get("labelHints"),
        "warnings": [],
    }


def import_recipe_snapshots_from_api(
    organization_id, query: str = "", limit: int = 500, refresh_existing: bool = False
) -> dict[str, Any]:
    base_url = getattr(settings, "FICHES_API_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        return {"ok": False, "detail": "FICHES API non configurata."}

    try:
        listing = _http_get_json(f"{base_url}/fiches")
    except HTTPError as exc:
        return {"ok": False, "detail": f"Fiches API HTTP error: {exc.code}"}
    except URLError as exc:
        return {"ok": False, "detail": f"Fiches API unreachable: {exc.reason}"}
    except Exception as exc:
        return {"ok": False, "detail": f"Fiches API read failed: {exc}"}

    if not isinstance(listing, list):
        return {"ok": False, "detail": "Fiches API returned an invalid listing payload."}

    query_norm = _normalize_text(query)
    filtered = []
    for item in listing:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if query_norm and query_norm not in _normalize_text(title):
            continue
        filtered.append(item)
    limit = max(1, min(int(limit), 5000))
    # Only a complete read of the active fiches says which ones are gone from Fiches.
    is_full_listing = not query_norm and len(filtered) <= limit
    filtered = filtered[:limit]

    fiches_export: list[dict[str, Any]] = []
    for item in filtered:
        fiche_id = str(item.get("id") or "").strip()
        if not fiche_id:
            continue
        try:
            fiche_payload = _http_get_json(f"{base_url}/fiches/{quote(fiche_id, safe='')}")
        except Exception:
            continue
        if not isinstance(fiche_payload, dict):
            continue
        fiches_export.append(_map_fiche_to_v11_export(fiche_payload, item))

    envelope = {
        "export_version": "1.1",
        "exported_at": datetime.now(dt_timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_app": "fiches-recettes",
        "fiches": fiches_export,
        "warnings": [],
    }
    result = import_recipe_snapshots_from_v11_envelope(
        envelope,
        organization_id=organization_id,
        refresh_existing=refresh_existing,
    )
    if result.get("ok") and is_full_listing and len(fiches_export) == len(filtered):
        result.update(_sync_source_active(organization_id, fiches_export))
    return result


def _sync_source_active(organization_id, fiches_export: list[dict[str, Any]]) -> dict[str, int]:
    """Mark the snapshots of fiches no longer active in Fiches (archived or deleted), and the
    ones active again, after a complete read of the active fiches."""
    active_ids = {fiche_id for fiche_id, _ in (_normalize_fiche_id(f.get("fiche_id")) for f in fiches_export) if fiche_id}
    snapshots = RecipeSnapshot.objects.filter(organization_id=organization_id)
    deactivated = snapshots.filter(source_active=True).exclude(fiche_product_id__in=active_ids)
    deactivated_fiches = deactivated.values("fiche_product_id").distinct().count()
    deactivated.update(source_active=False)
    reactivated = snapshots.filter(source_active=False, fiche_product_id__in=active_ids)
    reactivated_fiches = reactivated.values("fiche_product_id").distinct().count()
    reactivated.update(source_active=True)
    return {"deactivated": deactivated_fiches, "reactivated": reactivated_fiches}


def import_recipe_snapshots(
    organization_id, query: str = "", limit: int = 500, refresh_existing: bool = False
) -> dict[str, Any]:
    """Import recipe snapshots from the Fiches API (the only source besides a JSON v1.1 file)."""
    if not getattr(settings, "FICHES_API_BASE_URL", "").strip():
        return {"ok": False, "detail": "FICHES_API_BASE_URL non configurato: sincronizzazione delle fiches impossibile."}
    return import_recipe_snapshots_from_api(
        organization_id=organization_id,
        query=query,
        limit=limit,
        refresh_existing=refresh_existing,
    )


def import_recipe_snapshots_from_v11_envelope(
    envelope: dict[str, Any], organization_id, refresh_existing: bool = False
) -> dict[str, Any]:
    export_version = str(envelope.get("export_version") or "").strip()
    if export_version != "1.1":
        return {"ok": False, "detail": "Unsupported export_version. Expected '1.1'."}

    source_app = str(envelope.get("source_app") or "").strip()
    if source_app and source_app != "fiches-recettes":
        return {"ok": False, "detail": "Unsupported source_app. Expected 'fiches-recettes'."}

    fiches = envelope.get("fiches")
    if not isinstance(fiches, list):
        return {"ok": False, "detail": "Invalid envelope: 'fiches' must be an array."}

    created = 0
    refreshed = 0
    skipped_existing = 0
    invalid_ids = 0
    remapped_ids = 0
    invalid_payloads = 0
    examples: list[str] = []

    for fiche in fiches:
        if not isinstance(fiche, dict):
            invalid_payloads += 1
            continue

        fiche_id_raw = fiche.get("fiche_id")
        fiche_id, was_remapped = _normalize_fiche_id(fiche_id_raw)
        if not fiche_id:
            invalid_ids += 1
            continue
        if was_remapped:
            remapped_ids += 1

        payload = _normalize_fiche_payload_from_v11(fiche)
        snapshot_hash = _snapshot_hash(payload)
        title = str(fiche.get("title") or "").strip()
        source_updated_at = parse_datetime(str(fiche.get("updated_at") or "")) if fiche.get("updated_at") else None
        portions = _to_decimal(fiche.get("portions"))

        snapshot, was_created = RecipeSnapshot.objects.get_or_create(
            organization_id=organization_id,
            fiche_product_id=fiche_id,
            snapshot_hash=snapshot_hash,
            defaults={
                "title": title,
                "category": fiche.get("category"),
                "portions": portions,
                "source_updated_at": source_updated_at,
                "payload": payload,
            },
        )
        if was_created:
            created += 1
            if len(examples) < 5:
                examples.append(title or str(fiche_id))
        else:
            if refresh_existing:
                update_fields: list[str] = []
                if snapshot.title != title:
                    snapshot.title = title
                    update_fields.append("title")
                if snapshot.category != fiche.get("category"):
                    snapshot.category = fiche.get("category")
                    update_fields.append("category")
                if snapshot.portions != portions:
                    snapshot.portions = portions
                    update_fields.append("portions")
                if snapshot.source_updated_at != source_updated_at:
                    snapshot.source_updated_at = source_updated_at
                    update_fields.append("source_updated_at")
                if snapshot.payload != payload:
                    snapshot.payload = payload
                    update_fields.append("payload")
                if update_fields:
                    snapshot.save(update_fields=update_fields)
                    refreshed += 1
                else:
                    skipped_existing += 1
            else:
                skipped_existing += 1

    return {
        "ok": True,
        "total_read": len(fiches),
        "created": created,
        "refreshed": refreshed,
        "skipped_existing": skipped_existing,
        "invalid_ids": invalid_ids,
        "remapped_ids": remapped_ids,
        "invalid_payloads": invalid_payloads,
        "examples": examples,
    }


