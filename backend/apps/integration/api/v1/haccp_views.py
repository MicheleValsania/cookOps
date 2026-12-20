import uuid
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.http import HttpRequest
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.integration.models import DocumentType, IntegrationDocument
from apps.core.api.tenancy import get_tenant_site, organization_id_for
from apps.integration.api.v1.serializers import (
    HaccpLabelPrinterSerializer,
    HaccpColdPointSerializer,
    HaccpLabelProfileSerializer,
    HaccpLabelSessionSerializer,
    HaccpOcrValidationSerializer,
    HaccpScheduleSerializer,
    HaccpSectorSerializer,
)
from apps.integration.services.traccia_client import TracciaClient, TracciaClientError
from apps.purchasing.models import GoodsReceiptLine, InvoiceGoodsReceiptMatch, InvoiceLine


def _pass_through_headers(request: HttpRequest):
    idempotency_key = request.headers.get("Idempotency-Key")
    headers = {"X-Organization-ID": str(organization_id_for(request))}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _proxy_error(exc: TracciaClientError):
    return Response(exc.payload, status=exc.status_code)


def _validate_tenant_site(request, site_id):
    return get_tenant_site(request, pk=site_id)


def _validate_sync_sites(request, items_key):
    """Collect every site referenced by a Traccia sync payload and check each belongs to the tenant.

    Traccia's sync endpoints carry the site on each item; a top-level ``site`` is optional.
    Returns an error Response, or None when all sites are valid.
    """
    items = request.data.get(items_key)
    if not isinstance(items, list) or not items:
        return Response({"detail": f"{items_key} is required."}, status=status.HTTP_400_BAD_REQUEST)
    site_ids = set()
    top_level = str(request.data.get("site") or "").strip()
    if top_level:
        site_ids.add(top_level)
    for item in items:
        item_site = str(item.get("site") or "").strip() if isinstance(item, dict) else ""
        if not item_site:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        site_ids.add(item_site)
    for site_id in site_ids:
        _validate_tenant_site(request, site_id)
    return None


def _payload_results(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        results = payload.get("results")
        if isinstance(results, list):
            return results
    return []


def _normalize_text(value) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _serialize_goods_receipt_line(line: GoodsReceiptLine):
    return {
        "id": str(line.id),
        "delivery_note_number": line.receipt.delivery_note_number,
        "received_at": line.receipt.received_at.isoformat(),
        "supplier_code": line.supplier_code,
        "raw_product_name": line.raw_product_name,
        "supplier_lot_code": line.supplier_lot_code,
        "qty_value": f"{line.qty_value:.3f}",
        "qty_unit": line.qty_unit,
    }


def _serialize_invoice_line(line: InvoiceLine):
    return {
        "id": str(line.id),
        "invoice_number": line.invoice.invoice_number,
        "invoice_date": line.invoice.invoice_date.isoformat(),
        "supplier_code": line.supplier_code,
        "raw_product_name": line.raw_product_name,
        "supplier_lot_code": line.goods_receipt_line.supplier_lot_code if line.goods_receipt_line_id else None,
        "qty_value": f"{line.qty_value:.3f}",
        "qty_unit": line.qty_unit,
        "goods_receipt_line": str(line.goods_receipt_line_id) if line.goods_receipt_line_id else None,
    }


def _serialize_match(match: InvoiceGoodsReceiptMatch):
    return {
        "id": str(match.id),
        "status": match.status,
        "invoice_line": str(match.invoice_line_id),
        "goods_receipt_line": str(match.goods_receipt_line_id),
        "matched_qty_value": f"{match.matched_qty_value:.3f}" if match.matched_qty_value is not None else None,
        "matched_amount": str(match.matched_amount) if match.matched_amount is not None else None,
    }


def _build_local_traceability_rows(site_id: str):
    rows = []
    documents = (
        IntegrationDocument.objects
        .filter(site_id=site_id, document_type=DocumentType.LABEL_CAPTURE, metadata__review_status="validated")
        .prefetch_related("extractions")
        .order_by("-updated_at", "-created_at")
    )
    for document in documents:
        extraction = document.extractions.order_by("-created_at").first()
        if not extraction or not isinstance(extraction.normalized_payload, dict) or not extraction.normalized_payload:
            continue
        payload = extraction.normalized_payload
        happened_at = (
            document.metadata.get("reviewed_at")
            if isinstance(document.metadata, dict)
            else None
        ) or document.updated_at.isoformat()
        qty_value = payload.get("weight_value") or payload.get("quantity") or "0"
        qty_unit = payload.get("weight_unit") or payload.get("unit") or ""
        rows.append(
            {
                "id": f"doc-{document.id}",
                "event_type": "label_capture_validated",
                "happened_at": happened_at,
                "product_label": payload.get("product_guess") or payload.get("product_name") or payload.get("label") or document.filename,
                "supplier_code": payload.get("supplier_code") or "",
                "qty_value": qty_value,
                "qty_unit": qty_unit,
                "lot": {
                    "internal_lot_code": payload.get("origin_lot_code") or "",
                    "supplier_lot_code": payload.get("supplier_lot_code") or payload.get("lot_code") or "",
                    "status": "validated",
                    "dlc_date": payload.get("dlc_date") or payload.get("expiry_date") or "",
                },
                "source_document_id": str(document.id),
                "source_document_filename": document.filename,
            }
        )
    return rows


class HaccpTracciaReconciliationOverviewView(APIView):
    MATCH_SCAN_LIMIT = 5

    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        limit = (request.query_params.get("limit") or "120").strip()

        try:
            client = TracciaClient()
            lifecycle_code, lifecycle_payload = client.request_json(
                "GET",
                "/api/v1/haccp/lifecycle-events/",
                params={"site": site_id, "limit": limit},
                headers=_pass_through_headers(request),
            )
            schedule_code, schedule_payload = client.request_json(
                "GET",
                "/api/v1/haccp/schedules/",
                params={"site": site_id, "task_type": "label_print"},
                headers=_pass_through_headers(request),
            )
            if lifecycle_code >= 400:
                return Response(lifecycle_payload, status=lifecycle_code)
            if schedule_code >= 400:
                return Response(schedule_payload, status=schedule_code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

        lifecycle_rows = _payload_results(lifecycle_payload)
        local_traceability_rows = _build_local_traceability_rows(site_id)
        seen_local_keys = {
            (
                _normalize_text((row.get("lot") or {}).get("supplier_lot_code") if isinstance(row.get("lot"), dict) else row.get("supplier_lot_code")),
                _normalize_text(row.get("product_label") or row.get("product_name") or row.get("label")),
                _normalize_text(row.get("supplier_code")),
            )
            for row in lifecycle_rows
            if isinstance(row, dict)
        }
        for row in local_traceability_rows:
            row_key = (
                _normalize_text((row.get("lot") or {}).get("supplier_lot_code") if isinstance(row.get("lot"), dict) else row.get("supplier_lot_code")),
                _normalize_text(row.get("product_label") or row.get("product_name") or row.get("label")),
                _normalize_text(row.get("supplier_code")),
            )
            if row_key in seen_local_keys:
                continue
            lifecycle_rows.append(row)
        schedule_rows = _payload_results(schedule_payload)

        goods_receipt_lines = list(
            GoodsReceiptLine.objects.select_related("receipt", "supplier_product", "receipt__supplier")
            .filter(receipt__site_id=site_id)
            .order_by("-receipt__received_at", "-created_at")
        )
        invoice_lines = list(
            InvoiceLine.objects.select_related("invoice", "supplier_product", "goods_receipt_line__receipt")
            .filter(invoice__site_id=site_id)
            .order_by("-invoice__invoice_date", "-created_at")
        )
        match_rows = list(
            InvoiceGoodsReceiptMatch.objects.select_related("invoice_line__invoice", "goods_receipt_line__receipt")
            .filter(invoice_line__invoice__site_id=site_id)
            .order_by("-created_at")
        )

        goods_by_code: dict[str, list[GoodsReceiptLine]] = {}
        goods_by_name: dict[str, list[GoodsReceiptLine]] = {}
        goods_by_lot: dict[str, list[GoodsReceiptLine]] = {}
        for line in goods_receipt_lines:
            code_key = _normalize_text(line.supplier_code)
            name_values = {
                _normalize_text(line.raw_product_name),
                _normalize_text(line.supplier_product.name if line.supplier_product_id else ""),
            }
            lot_key = _normalize_text(line.supplier_lot_code)
            if code_key:
                goods_by_code.setdefault(code_key, []).append(line)
            for name_key in name_values:
                if name_key:
                    goods_by_name.setdefault(name_key, []).append(line)
            if lot_key:
                goods_by_lot.setdefault(lot_key, []).append(line)

        invoice_by_code: dict[str, list[InvoiceLine]] = {}
        invoice_by_name: dict[str, list[InvoiceLine]] = {}
        invoice_by_lot: dict[str, list[InvoiceLine]] = {}
        for line in invoice_lines:
            code_key = _normalize_text(line.supplier_code)
            name_values = {
                _normalize_text(line.raw_product_name),
                _normalize_text(line.supplier_product.name if line.supplier_product_id else ""),
            }
            lot_key = _normalize_text(line.goods_receipt_line.supplier_lot_code if line.goods_receipt_line_id else "")
            if code_key:
                invoice_by_code.setdefault(code_key, []).append(line)
            for name_key in name_values:
                if name_key:
                    invoice_by_name.setdefault(name_key, []).append(line)
            if lot_key:
                invoice_by_lot.setdefault(lot_key, []).append(line)

        matches_by_gr: dict[str, list[InvoiceGoodsReceiptMatch]] = {}
        matches_by_invoice: dict[str, list[InvoiceGoodsReceiptMatch]] = {}
        for match in match_rows:
            matches_by_gr.setdefault(str(match.goods_receipt_line_id), []).append(match)
            matches_by_invoice.setdefault(str(match.invoice_line_id), []).append(match)

        overview_rows = []
        status_counter = Counter()

        for row in lifecycle_rows:
            lot = row.get("lot") if isinstance(row.get("lot"), dict) else {}
            supplier_code = _normalize_text(row.get("supplier_code"))
            product_label = _normalize_text(row.get("product_label") or row.get("product_name") or row.get("label"))
            supplier_lot_code = _normalize_text(lot.get("supplier_lot_code") or row.get("supplier_lot_code"))
            qty_unit = str(row.get("qty_unit") or row.get("unit") or "").strip().lower()
            event_qty = _to_decimal(row.get("qty_value") or row.get("quantity") or "0")

            candidate_goods: list[GoodsReceiptLine] = []
            candidate_invoices: list[InvoiceLine] = []

            for candidate in goods_by_lot.get(supplier_lot_code, []):
                if candidate not in candidate_goods:
                    candidate_goods.append(candidate)
            for candidate in goods_by_code.get(supplier_code, []):
                if candidate not in candidate_goods:
                    candidate_goods.append(candidate)
            for candidate in goods_by_name.get(product_label, []):
                if candidate not in candidate_goods:
                    candidate_goods.append(candidate)

            for candidate in invoice_by_lot.get(supplier_lot_code, []):
                if candidate not in candidate_invoices:
                    candidate_invoices.append(candidate)
            for candidate in invoice_by_code.get(supplier_code, []):
                if candidate not in candidate_invoices:
                    candidate_invoices.append(candidate)
            for candidate in invoice_by_name.get(product_label, []):
                if candidate not in candidate_invoices:
                    candidate_invoices.append(candidate)

            if not candidate_goods and product_label:
                for line in goods_receipt_lines:
                    name_key = _normalize_text(line.raw_product_name or (line.supplier_product.name if line.supplier_product_id else ""))
                    if name_key and (product_label in name_key or name_key in product_label):
                        candidate_goods.append(line)
                        if len(candidate_goods) >= self.MATCH_SCAN_LIMIT:
                            break

            if not candidate_invoices and product_label:
                for line in invoice_lines:
                    name_key = _normalize_text(line.raw_product_name or (line.supplier_product.name if line.supplier_product_id else ""))
                    if name_key and (product_label in name_key or name_key in product_label):
                        candidate_invoices.append(line)
                        if len(candidate_invoices) >= self.MATCH_SCAN_LIMIT:
                            break

            if qty_unit:
                candidate_goods = [line for line in candidate_goods if str(line.qty_unit).strip().lower() == qty_unit]
                candidate_invoices = [line for line in candidate_invoices if str(line.qty_unit).strip().lower() == qty_unit]

            matched_pairs: list[InvoiceGoodsReceiptMatch] = []
            alerts: list[str] = []
            goods_match_ids = set()
            invoice_match_ids = set()

            for line in candidate_goods:
                for match in matches_by_gr.get(str(line.id), []):
                    if str(match.id) not in goods_match_ids:
                        goods_match_ids.add(str(match.id))
                        matched_pairs.append(match)
            for line in candidate_invoices:
                for match in matches_by_invoice.get(str(line.id), []):
                    if str(match.id) not in invoice_match_ids and str(match.id) not in goods_match_ids:
                        invoice_match_ids.add(str(match.id))
                        matched_pairs.append(match)

            goods_qty = sum((line.qty_value for line in candidate_goods), Decimal("0"))

            if candidate_goods and not matched_pairs:
                alerts.append("Bolla trovata ma non ancora riconciliata con una fattura.")
            if candidate_invoices and not matched_pairs:
                alerts.append("Fattura trovata ma non ancora riconciliata con una bolla.")
            if supplier_lot_code and candidate_goods and not any(_normalize_text(line.supplier_lot_code) == supplier_lot_code for line in candidate_goods):
                alerts.append("Codice lotto Traccia non trovato sulle bolle locali.")
            if event_qty > 0 and goods_qty > 0 and qty_unit and abs(goods_qty - event_qty) > Decimal("0.001"):
                alerts.append("Quantita lifecycle diversa dal cumulato delle bolle candidate.")

            if matched_pairs:
                reconcile_status = "reconciled"
            elif candidate_goods and candidate_invoices:
                reconcile_status = "documents_found"
            elif candidate_goods:
                reconcile_status = "goods_receipt_only"
            elif candidate_invoices:
                reconcile_status = "invoice_only"
            else:
                reconcile_status = "missing"

            status_counter[reconcile_status] += 1

            overview_rows.append(
                {
                    "event_id": str(row.get("event_id") or row.get("id") or ""),
                    "event_type": str(row.get("event_type") or row.get("type") or "movement"),
                    "happened_at": row.get("happened_at") or row.get("created_at"),
                    "product_label": row.get("product_label") or row.get("product_name") or row.get("label") or "-",
                    "supplier_code": row.get("supplier_code") or "",
                    "source_document_id": row.get("source_document_id") or "",
                    "source_document_filename": row.get("source_document_filename") or "",
                    "qty_value": str(row.get("qty_value") or row.get("quantity") or "0"),
                    "qty_unit": row.get("qty_unit") or row.get("unit") or "",
                    "lot": {
                        "internal_lot_code": lot.get("internal_lot_code") or lot.get("code") or row.get("internal_lot_code") or "",
                        "supplier_lot_code": lot.get("supplier_lot_code") or row.get("supplier_lot_code") or "",
                        "status": lot.get("status") or "",
                        "dlc_date": lot.get("dlc_date") or "",
                    },
                    "reconcile_status": reconcile_status,
                    "goods_receipts": [_serialize_goods_receipt_line(line) for line in candidate_goods[: self.MATCH_SCAN_LIMIT]],
                    "invoices": [_serialize_invoice_line(line) for line in candidate_invoices[: self.MATCH_SCAN_LIMIT]],
                    "matches": [_serialize_match(match) for match in matched_pairs[: self.MATCH_SCAN_LIMIT]],
                    "alerts": alerts,
                }
            )

        schedule_counter = Counter(str(item.get("status") or "planned") for item in schedule_rows)

        return Response(
            {
                "site": site_id,
                "summary": {
                    "lifecycle_events": len(lifecycle_rows),
                    "goods_receipt_lines": len(goods_receipt_lines),
                    "invoice_lines": len(invoice_lines),
                    "matches": len(match_rows),
                    "reconciled_events": status_counter["reconciled"],
                    "goods_receipt_only_events": status_counter["goods_receipt_only"],
                    "invoice_only_events": status_counter["invoice_only"],
                    "missing_events": status_counter["missing"],
                    "documents_found_events": status_counter["documents_found"],
                    "label_tasks_planned": schedule_counter["planned"],
                    "label_tasks_done": schedule_counter["done"],
                },
                "label_schedule_summary": {
                    "planned": schedule_counter["planned"],
                    "done": schedule_counter["done"],
                    "skipped": schedule_counter["skipped"],
                    "cancelled": schedule_counter["cancelled"],
                },
                "results": overview_rows,
            },
            status=status.HTTP_200_OK,
        )


class HaccpOcrQueueView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        limit = (request.query_params.get("limit") or "100").strip()
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/ocr-results/",
                params={"site": site_id, "limit": limit},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpOcrValidateView(APIView):
    def post(self, request, document_id):
        serializer = HaccpOcrValidationSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        site_id = str(request.data.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                f"/api/v1/haccp/ocr-results/{document_id}/validate/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpLifecycleEventListView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        limit = (request.query_params.get("limit") or "200").strip()
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/lifecycle-events/",
                params={"site": site_id, "limit": limit},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpSectorListView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/sectors/",
                params={"site": site_id},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpSectorDetailView(APIView):
    def patch(self, request, sector_id):
        serializer = HaccpSectorSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        site_id = str(serializer.validated_data.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "PATCH",
                f"/api/v1/haccp/sectors/{sector_id}/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def delete(self, request, sector_id):
        site_id = str(request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "DELETE",
                f"/api/v1/haccp/sectors/{sector_id}/",
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpSiteSyncView(APIView):
    def post(self, request):
        rows = request.data.get("sites") if isinstance(request.data, dict) else None
        if not isinstance(rows, list) or not rows:
            return Response({"detail": "sites is required."}, status=status.HTTP_400_BAD_REQUEST)
        for row in rows:
            site_id = str((row or {}).get("external_id") or (row or {}).get("external_site_id") or "").strip()
            if not site_id:
                return Response({"detail": "site external_id is required."}, status=status.HTTP_400_BAD_REQUEST)
            _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/sites/sync/",
                data=request.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpColdPointListView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        sector_id = (request.query_params.get("sector") or "").strip()
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/cold-points/",
                params={"site": site_id, "sector": sector_id},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpColdPointDetailView(APIView):
    def patch(self, request, point_id):
        serializer = HaccpColdPointSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        site_id = str(serializer.validated_data.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "PATCH",
                f"/api/v1/haccp/cold-points/{point_id}/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def delete(self, request, point_id):
        site_id = str(request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "DELETE",
                f"/api/v1/haccp/cold-points/{point_id}/",
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpTemperatureReadingListView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/temperature-readings/",
                params={
                    "site": site_id,
                    "sector": (request.query_params.get("sector") or "").strip(),
                    "cold_point": (request.query_params.get("cold_point") or "").strip(),
                    "limit": (request.query_params.get("limit") or "120").strip(),
                },
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpSectorSyncView(APIView):
    def post(self, request):
        error = _validate_sync_sites(request, "sectors")
        if error:
            return error
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/sectors/sync/",
                data=request.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpColdPointSyncView(APIView):
    def post(self, request):
        error = _validate_sync_sites(request, "cold_points")
        if error:
            return error
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/cold-points/sync/",
                data=request.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpScheduleListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        task_type = (request.query_params.get("task_type") or "").strip()
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/schedules/",
                params={"site": site_id, "task_type": task_type},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def post(self, request):
        serializer = HaccpScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _validate_tenant_site(request, serializer.validated_data["site"])
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/schedules/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpScheduleDetailView(APIView):
    def patch(self, request, schedule_id):
        serializer = HaccpScheduleSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        site_id = str(serializer.validated_data.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "PATCH",
                f"/api/v1/haccp/schedules/{schedule_id}/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpNonConformityListView(APIView):
    """Non-conformities of a site, kept in Traccia (where temperatures and tasks are recorded)."""

    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        params = {"site": site_id, "status": (request.query_params.get("status") or "todo").strip()}
        try:
            code, payload = TracciaClient().request_json(
                "GET", "/api/v1/haccp/non-conformities/", params=params, headers=_pass_through_headers(request)
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpNonConformityDetailView(APIView):
    """Close, verify or reopen: the role is checked here (managers and up), Traccia records the name."""

    FIELDS = ("action", "root_cause", "corrective_action", "immediate_action", "verification_note")

    def patch(self, request, nc_id):
        site_id = str(request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        data = {key: request.data.get(key) for key in self.FIELDS if key in request.data}
        user = getattr(request.user, "user", None)
        data["actor_name"] = (user.get_full_name() or user.email) if user else ""
        try:
            code, payload = TracciaClient().request_json(
                "PATCH", f"/api/v1/haccp/non-conformities/{nc_id}/", data=data, headers=_pass_through_headers(request)
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


def _proxy(request, method, path, *, params=None, data=None):
    try:
        code, payload = TracciaClient().request_json(method, path, params=params, data=data, headers=_pass_through_headers(request))
        return Response(payload, status=code)
    except TracciaClientError as exc:
        return _proxy_error(exc)


class HaccpControlPointListView(APIView):
    """Fryers (and later other checked equipment) of a site, kept in Traccia."""

    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        params = {"site": site_id, "kind": (request.query_params.get("kind") or "").strip(), "active": request.query_params.get("active") or "1"}
        return _proxy(request, "GET", "/api/v1/haccp/control-points/", params=params)

    def post(self, request):
        site_id = str(request.data.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        data = {"site": site_id, "kind": request.data.get("kind"), "name": request.data.get("name")}
        return _proxy(request, "POST", "/api/v1/haccp/control-points/", data=data)


class HaccpControlPointDetailView(APIView):
    def patch(self, request, point_id):
        site_id = str(request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        data = {key: request.data.get(key) for key in ("name", "is_active", "sort_order") if key in request.data}
        return _proxy(request, "PATCH", f"/api/v1/haccp/control-points/{point_id}/", data=data)


class HaccpControlRecordListView(APIView):
    """Checks recorded on the phone (read only here: they are made in the kitchen)."""

    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        params = {key: (request.query_params.get(key) or "").strip() for key in ("kind", "from", "to")}
        params["site"] = site_id
        return _proxy(request, "GET", "/api/v1/haccp/controls/", params=params)


class HaccpLabelProfileListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/label-profiles/",
                params={"site": site_id},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def post(self, request):
        serializer = HaccpLabelProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _validate_tenant_site(request, serializer.validated_data["site"])
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/label-profiles/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpLabelProfileDetailView(APIView):
    def patch(self, request, profile_id):
        serializer = HaccpLabelProfileSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        site_id = str(serializer.validated_data.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "PATCH",
                f"/api/v1/haccp/label-profiles/{profile_id}/",
                # Only the fields sent: serializer.data fails on a partial body (missing required fields).
                data={key: str(value) if isinstance(value, uuid.UUID) else value for key, value in serializer.validated_data.items()},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def delete(self, request, profile_id):
        site_id = str(request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "DELETE",
                f"/api/v1/haccp/label-profiles/{profile_id}/",
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


class HaccpLabelSessionListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        _validate_tenant_site(request, site_id)
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "GET",
                "/api/v1/haccp/label-sessions/",
                params={"site": site_id},
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def post(self, request):
        serializer = HaccpLabelSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _validate_tenant_site(request, serializer.validated_data["site"])
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "POST",
                "/api/v1/haccp/label-sessions/",
                data=serializer.data,
                headers=_pass_through_headers(request),
            )
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)

    def delete(self, request, schedule_id):
        try:
            client = TracciaClient()
            code, payload = client.request_json(
                "DELETE",
                f"/api/v1/haccp/schedules/{schedule_id}/",
                headers=_pass_through_headers(request),
            )
            if code == status.HTTP_204_NO_CONTENT:
                return Response(status=code)
            return Response(payload, status=code)
        except TracciaClientError as exc:
            return _proxy_error(exc)


def _printer_settings_body(settings) -> dict:
    return {
        "site": str(settings.site_id),
        "label_width_mm": settings.label_width_mm,
        "label_height_mm": settings.label_height_mm,
        "printer_host": settings.printer_host,
        "printer_port": settings.printer_port,
    }


class HaccpLabelPrinterView(APIView):
    """
    Label roll format and printer address of a site (read by the web printout and by the phones).
    Read directly from apps.traccia (no proxy): writes need a write role (owner, admin, manager).
    """

    def get(self, request):
        from apps.traccia.label_zpl import site_printer_settings

        site = get_tenant_site(request, id=(request.query_params.get("site") or "").strip() or None)
        return Response(_printer_settings_body(site_printer_settings(site)))

    def put(self, request):
        from apps.traccia.label_zpl import site_printer_settings

        serializer = HaccpLabelPrinterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        site = get_tenant_site(request, id=data["site"])
        settings = site_printer_settings(site)
        settings.label_width_mm = data["label_width_mm"]
        settings.label_height_mm = data["label_height_mm"]
        settings.printer_host = data.get("printer_host", "")
        settings.printer_port = data.get("printer_port", 9100)
        settings.save()
        return Response(_printer_settings_body(settings))
