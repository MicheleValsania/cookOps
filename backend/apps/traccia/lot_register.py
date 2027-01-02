"""Register of lots, recall and «lots in use on day D» (step 7 of docs/tracciabilita_piano.md).

Observed data (read on the label, printed on an internal label, typed by a person) are kept apart from deduced data
(product matched by name, possible points, periods after the last label). In doubt, a recall includes.

A site sees the lots of its network: its own, those of the sites supplying it and of the sites it supplies.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core import org_settings

from .kitchen_time import KITCHEN_TZ
from .lot_actions import set_block
from .lot_rules import closure, date_kind, is_blocked
from .lot_usage import CLOSED_STATUSES, label_jobs, lot_usage
from .models import LabelPrintJob, Lot, LotStatus, NonConformity, NonConformitySource
from .supply import lot_site_ids, supplied_site_ids

SHELLFISH_KEEP_DAYS = 60
SEVERITIES = ("minor", "major", "critical")


def network_site_ids(site) -> list:
    return list({*lot_site_ids(site), *supplied_site_ids(site)})


# --- one lot ------------------------------------------------------------------------------------------------------


def _read(lot: Lot) -> dict:
    return (lot.ai_payload or {}).get("read_payload") or {}


def _closed_on(lot: Lot) -> date | None:
    return timezone.localtime(lot.closed_at, KITCHEN_TZ).date() if lot.closed_at else None


def is_live_shellfish(lot: Lot, keywords: list[str]) -> bool:
    if (lot.ai_payload or {}).get("live_shellfish"):
        return True
    text = " ".join([lot.category_snapshot or "", lot.fiche_product.title if lot.fiche_product_id else "",
                     str((lot.ai_payload or {}).get("product_guess") or "")]).lower()
    return any(word.lower() in text for word in keywords if word)


def keep_label_until(lot: Lot, keywords: list[str]) -> str | None:
    """Live bivalve molluscs: keep the original label 60 days (853/2004), counted from the end of the bag."""
    if not is_live_shellfish(lot, keywords):
        return None
    end = _closed_on(lot) or lot.dlc_date or lot.received_date
    return (end + timedelta(days=SHELLFISH_KEEP_DAYS)).isoformat()


def keep_record_until(lot: Lot, retention: dict, label_until: str | None) -> str:
    """Until when the lot record is kept: date on the lot (or reception) + the months of the setting; never before
    the end of the 60 days of a live shellfish label."""
    from .labels import add_months

    if lot.dlc_date:
        until = add_months(lot.dlc_date, int(retention.get("months_after_date") or 6))
    else:
        until = add_months(lot.received_date, int(retention.get("months_without_date") or 60))
    return max(until.isoformat(), label_until or "")


def lot_row(lot: Lot, *, keywords: list[str], points: int | None = None, retention: dict | None = None) -> dict:
    payload = lot.ai_payload or {}
    read = _read(lot)
    return {
        "id": str(lot.id),
        "internal_lot_code": lot.internal_lot_code,
        "site": {"id": str(lot.site_id), "code": lot.site.code, "name": lot.site.name},
        "status": lot.status,
        "received_date": lot.received_date.isoformat() if lot.received_date else None,
        "dlc_date": lot.dlc_date.isoformat() if lot.dlc_date else None,
        "date_kind": date_kind(lot),
        "blocked": is_blocked(lot),
        "closure": closure(lot),
        "to_check": payload.get("to_check") or [],
        "corrections": len(payload.get("corrections") or []),
        "source": payload.get("source") or ("label_photo" if payload.get("reading") else "manual"),
        # What the label (or a person) says.
        "observed": {
            "supplier_name": lot.supplier_name,
            "supplier_lot_code": lot.supplier_lot_code,
            "health_mark": read.get("health_mark") or "",
            "origin_country": read.get("origin_country") or "",
            "fao_area": read.get("fao_area") or "",
            "product_on_label": payload.get("product_guess") or payload.get("label_name") or "",
            "quantity": f"{lot.quantity_value} {lot.quantity_unit}".strip() if lot.quantity_value is not None else "",
        },
        # What the system deduced.
        "deduced": {
            "product": lot.fiche_product.title if lot.fiche_product_id else "",
            "category": lot.category_snapshot,
            "points": points,
        },
        "origin_lot_codes": [origin.internal_lot_code for origin in lot.origin_lots.all()],
        "document_ids": payload.get("source_document_ids") or ([payload["source_document_id"]] if payload.get("source_document_id") else []),
        # Confirmed at the reception check (M5): the delivery note, and through it the invoice.
        "delivery_note": (
            {"line_id": str(lot.goods_receipt_line_id), "receipt_id": str(lot.goods_receipt_line.receipt_id),
             "number": lot.goods_receipt_line.receipt.delivery_note_number}
            if lot.goods_receipt_line_id else None
        ),
        "keep_label_until": keep_label_until(lot, keywords),
        "keep_record_until": keep_record_until(lot, retention or {}, keep_label_until(lot, keywords)),
    }


def _keywords(organization) -> list[str]:
    return list(org_settings.read(organization)["traceability_live_shellfish_keywords"])


# --- register -----------------------------------------------------------------------------------------------------


def register(site, *, q: str = "", date_from=None, date_to=None, point_id=None, state: str = "", limit: int = 300) -> list[dict]:
    lots = (
        Lot.objects.filter(site_id__in=network_site_ids(site)).exclude(status=LotStatus.DRAFT, ai_payload__reading="failed")
        .select_related("site", "fiche_product", "goods_receipt_line__receipt").prefetch_related("origin_lots")
    )
    if date_from:
        lots = lots.filter(received_date__gte=date_from)
    if date_to:
        lots = lots.filter(received_date__lte=date_to)
    text = (q or "").strip()
    if text:
        lots = lots.filter(
            Q(internal_lot_code__icontains=text) | Q(supplier_lot_code__icontains=text) | Q(supplier_name__icontains=text)
            | Q(fiche_product__title__icontains=text) | Q(category_snapshot__icontains=text)
            | Q(ai_payload__product_guess__icontains=text) | Q(ai_payload__read_payload__health_mark__icontains=text)
        )
    if point_id:
        used = LabelPrintJob.objects.filter(site_id=point_id).values("origin_lots")
        lots = lots.filter(Q(id__in=used) | Q(site_id=point_id))
    if state == "open":
        lots = lots.filter(status=LotStatus.ACTIVE)
    elif state == "closed":
        lots = lots.filter(status__in=CLOSED_STATUSES)
    elif state == "blocked":
        lots = lots.filter(status=LotStatus.BLOCKED)
    elif state == "to_check":
        lots = lots.exclude(ai_payload__to_check=[]).filter(ai_payload__has_key="to_check")
    lots = lots.order_by(F("received_date").desc(nulls_last=True), "-created_at")[:limit]
    keywords = _keywords(site.organization)
    retention = org_settings.read(site.organization)["traceability_retention"]
    rows = []
    lots = list(lots)
    point_counts = _point_counts([lot.id for lot in lots])
    for lot in lots:
        rows.append(lot_row(lot, keywords=keywords, points=point_counts.get(lot.id, 0), retention=retention))
    if state == "keep_label":
        rows = [row for row in rows if row["keep_label_until"]]
    return rows


def _point_counts(lot_ids) -> dict:
    counts: dict = {}
    pairs = LabelPrintJob.objects.filter(origin_lots__id__in=lot_ids).values_list("origin_lots__id", "site_id").distinct()
    for lot_id, site_id in pairs:
        if lot_id in lot_ids:
            counts.setdefault(lot_id, set()).add(site_id)
    return {lot_id: len(sites) for lot_id, sites in counts.items()}


CSV_COLUMNS = [
    ("internal_lot_code", "Lot interne"), ("site", "Site"), ("status", "Statut"), ("received_date", "Réception"),
    ("dlc_date", "Date"), ("date_kind", "Type de date"), ("supplier_name", "Fournisseur"), ("supplier_lot_code", "Lot fournisseur"),
    ("health_mark", "Estampille"), ("product_on_label", "Produit (étiquette)"), ("product", "Produit (déduit)"),
    ("points", "Points (étiquettes)"), ("blocked", "Bloqué"), ("closure", "Fin"), ("to_check", "À vérifier"),
    ("keep_label_until", "Étiquette à garder jusqu'au"), ("keep_record_until", "Conserver jusqu'au"),
]


def register_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow([title for _key, title in CSV_COLUMNS])
    for row in rows:
        flat = {
            **row, **row["observed"], **row["deduced"], "site": row["site"]["name"],
            "blocked": "oui" if row["blocked"] else "",
            "closure": (row["closure"] or {}).get("outcome", ""),
            "to_check": ", ".join(row["to_check"]),
        }
        writer.writerow(["" if flat.get(key) is None else flat.get(key) for key, _title in CSV_COLUMNS])
    return out.getvalue()


# --- recall -------------------------------------------------------------------------------------------------------


DOWNSTREAM_SAFETY_LIMIT = 5000


def _downstream(lot: Lot) -> tuple[list[Lot], bool]:
    """Lots made from this one, then from those (production lots of the labels), breadth first.

    The whole descent is followed (a lot seen once is not visited again, so a loop cannot run forever). Returns
    the lots and whether the search is complete: only a descent beyond DOWNSTREAM_SAFETY_LIMIT stops early, and
    then says so, instead of silently leaving lots out of a recall (audit 02/01/2027, R5).
    """
    seen, queue, found = {lot.id}, [lot], []
    while queue:
        if len(found) >= DOWNSTREAM_SAFETY_LIMIT:
            return found, False
        current = queue.pop(0)
        for child in current.derived_lots.select_related("site", "fiche_product").all():
            if child.id not in seen:
                seen.add(child.id)
                found.append(child)
                queue.append(child)
    return found, True


def recall(lot: Lot) -> dict:
    keywords = _keywords(lot.site.organization)
    retention = org_settings.read(lot.site.organization)["traceability_retention"]
    derived, complete = _downstream(lot)
    usages = [lot_usage(item) for item in [lot, *derived]]
    points: dict[str, dict] = {}
    for usage in usages:
        for row in usage["points"]:
            entry = points.setdefault(row["site"]["id"], {"site": row["site"], "observed": True, "from": row["first_label_at"],
                                                         "until": row["deduced_until"], "lots": []})
            entry["observed"] = True  # a point first seen as possible (no label for an earlier lot) has a label here
            entry["from"] = min(filter(None, [entry["from"], row["first_label_at"]]))
            entry["until"] = max(filter(None, [entry["until"], row["deduced_until"]]), default=None)
            entry["lots"].append(usage["internal_lot_code"])
        for site_row in usage["possible_points"]:
            points.setdefault(site_row["id"], {"site": site_row, "observed": False, "from": None, "until": None, "lots": []})
    preparations = []
    for item in [lot, *derived]:
        for job in label_jobs(item):
            preparations.append({
                "id": str(job.id), "site": job.site.name, "label_name": job.label_name, "template_type": job.template_type,
                "produced_at": job.produced_at.isoformat(), "dlc_date": job.dlc_date.isoformat() if job.dlc_date else None,
                "copies": job.copies, "lot_code": job.lot_internal_code, "from_lot": item.internal_lot_code,
            })
    unique = {row["id"]: row for row in preparations}
    lot_ids = [str(item.id) for item in [lot, *derived]]
    ncs = [
        {"id": str(nc.id), "title": nc.title, "status": nc.status, "severity": nc.severity, "opened_at": nc.opened_at.isoformat()}
        for nc in NonConformity.objects.filter(site__organization_id=lot.site.organization_id, lots__id__in=lot_ids)
        .distinct()
        .order_by("opened_at")
    ]
    return {
        "lot": lot_row(lot, keywords=keywords, retention=retention),
        "upstream": [lot_row(origin, keywords=keywords, retention=retention) for origin in lot.origin_lots.select_related("site", "fiche_product")],
        "derived": [lot_row(item, keywords=keywords, retention=retention) for item in derived],
        "derived_complete": complete,
        "points": sorted(points.values(), key=lambda row: (not row["observed"], row["site"]["name"])),
        "preparations": sorted(unique.values(), key=lambda row: row["produced_at"]),
        "non_conformities": ncs,
    }


@transaction.atomic
def start_recall(lot: Lot, *, reason: str, severity: str, by: str, user=None, site=None) -> NonConformity:
    """Block the lot and every lot made from it, open one non-conformity listing them."""
    if severity not in SEVERITIES:
        raise ValueError(f"severity: {', '.join(SEVERITIES)}.")
    if not reason.strip():
        raise ValueError("a reason is required.")
    derived, complete = _downstream(lot)
    targets = [lot, *derived]
    blocked, not_active = [], []
    for item in targets:
        if item.status == LotStatus.ACTIVE:
            set_block(item, blocked=True, reason=f"rappel: {reason}", by=by)
            blocked.append(item)
        else:
            not_active.append(item)  # already blocked, finished, returned…: concerned, but not blocked now
    action = "Lots bloqués : " + (", ".join(item.internal_lot_code for item in blocked) or "aucun")
    if not_active:
        action += " · Lots concernés non bloqués (déjà bloqués, terminés ou retirés) : " + ", ".join(
            f"{item.internal_lot_code} ({item.status})" for item in not_active
        )
    if not complete:
        action += f" · RECHERCHE INCOMPLÈTE : plus de {DOWNSTREAM_SAFETY_LIMIT} lots dérivés, compléter à la main."
    nc = NonConformity.objects.create(
        site=site or lot.site,
        source=NonConformitySource.TRACEABILITY,
        title=f"Rappel / retrait — lot {lot.internal_lot_code}"[:255],
        description=reason.strip()[:2000],
        immediate_action=action[:4000],
        opened_by=user,
        severity=severity,
        # metadata keeps a copy of lots and severity (read by older code paths until the columns are checked)
        metadata={"kind": "recall", "lot_ids": [str(item.id) for item in targets], "severity": severity, "opened_by_name": by,
                  "blocked_lot_ids": [str(item.id) for item in blocked], "search_complete": complete},
    )
    nc.lots.set(targets)
    return nc


# --- lots in use on day D -----------------------------------------------------------------------------------------


def lots_in_use(site, day: date) -> list[dict]:
    """Lots that may have been used on ``day`` in the network: labelled that day (observed), or received before and
    neither finished nor past their use-by date (deduced)."""
    keywords = _keywords(site.organization)
    retention = org_settings.read(site.organization)["traceability_retention"]
    from .kitchen_time import kitchen_day_end, kitchen_day_start

    labelled = set(
        LabelPrintJob.objects.filter(site_id__in=network_site_ids(site), produced_at__gte=kitchen_day_start(day),
                                     produced_at__lt=kitchen_day_end(day)).values_list("origin_lots", flat=True)
    )
    candidates = (
        Lot.objects.filter(site_id__in=network_site_ids(site), received_date__lte=day)
        .exclude(status=LotStatus.DRAFT)
        .select_related("site", "fiche_product").prefetch_related("origin_lots")
    )
    rows = []
    for lot in candidates:
        observed = lot.id in labelled
        closed = _closed_on(lot)
        in_date = lot.dlc_date is None or lot.dlc_date >= day or date_kind(lot) == "DDM"
        open_then = (lot.status not in CLOSED_STATUSES or (closed is not None and closed >= day)) and in_date
        if lot.status == LotStatus.TRANSFORMED and not observed:
            open_then = False
        if observed or open_then:
            rows.append({**lot_row(lot, keywords=keywords, retention=retention), "evidence": "label" if observed else "open"})
    return sorted(rows, key=lambda row: (row["evidence"] != "label", row["internal_lot_code"]))
