from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.integration.services.fiches_price_sync import push_invoice_prices_to_fiches
from apps.integration.import_batches import complete_batch, fail_batch, find_completed_batch, start_batch
import datetime as dt
import uuid

from django.shortcuts import get_object_or_404

from apps.core.api.tenancy import get_tenant_site, organization_id_for
from apps.purchasing.api.v1.serializers import (
    AutoReconciliationSerializer,
    GoodsReceiptSerializer,
    InvoiceGoodsReceiptMatchSerializer,
    InvoiceSerializer,
)
from apps.purchasing.models import GoodsReceipt, Invoice, InvoiceGoodsReceiptMatch
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services.order_receipt_check import check_order
from apps.purchasing.services.purchase_orders import (
    OrderConflict,
    OrderError,
    delete_draft,
    mark_sent,
    order_to_dict,
    save_draft,
    set_receipt_outcome,
)
from apps.purchasing.services.reconciliation_auto_match import auto_match_invoice_lines


class GoodsReceiptViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = GoodsReceipt.objects.select_related("site", "supplier").prefetch_related("lines").all()
    serializer_class = GoodsReceiptSerializer

    def get_queryset(self):
        queryset = super().get_queryset().filter(site__organization_id=organization_id_for(self.request))
        site_id = (self.request.query_params.get("site") or "").strip()
        if site_id:
            queryset = queryset.filter(site_id=site_id)
        return queryset.order_by("-received_at", "-created_at")

    def create(self, request, *args, **kwargs):
        organization_id = organization_id_for(request)
        source = "api"
        import_type = "goods_receipt"
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key:
            raise ValidationError({"idempotency_key": "Idempotency-Key header is required."})

        existing = find_completed_batch(organization_id, source, import_type, idempotency_key)
        if existing:
            result = existing.result or {}
            return Response(result.get("data", {}), status=result.get("status_code", status.HTTP_200_OK))

        batch = start_batch(organization_id, source, import_type, idempotency_key, request.data)

        try:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            instance = serializer.save()
            data = self.get_serializer(instance).data
            complete_batch(batch, status.HTTP_201_CREATED, data)
            headers = self.get_success_headers(data)
            return Response(data, status=status.HTTP_201_CREATED, headers=headers)
        except ValidationError as exc:
            fail_batch(batch, status.HTTP_400_BAD_REQUEST, exc.detail)
            raise
        except Exception as exc:
            fail_batch(batch, status.HTTP_500_INTERNAL_SERVER_ERROR, {"detail": str(exc)})
            raise


class InvoiceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Invoice.objects.select_related("site", "supplier").prefetch_related("lines").all()
    serializer_class = InvoiceSerializer

    def get_queryset(self):
        queryset = super().get_queryset().filter(site__organization_id=organization_id_for(self.request))
        site_id = (self.request.query_params.get("site") or "").strip()
        if site_id:
            queryset = queryset.filter(site_id=site_id)
        return queryset.order_by("-invoice_date", "-created_at")

    def create(self, request, *args, **kwargs):
        organization_id = organization_id_for(request)
        source = "api"
        import_type = "invoice"
        idempotency_key = request.headers.get("Idempotency-Key")
        if not idempotency_key:
            raise ValidationError({"idempotency_key": "Idempotency-Key header is required."})

        existing = find_completed_batch(organization_id, source, import_type, idempotency_key)
        if existing:
            result = existing.result or {}
            return Response(result.get("data", {}), status=result.get("status_code", status.HTTP_200_OK))

        batch = start_batch(organization_id, source, import_type, idempotency_key, request.data)

        try:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            instance = serializer.save()
            push_invoice_prices_to_fiches(instance)
            data = self.get_serializer(instance).data
            complete_batch(batch, status.HTTP_201_CREATED, data)
            headers = self.get_success_headers(data)
            return Response(data, status=status.HTTP_201_CREATED, headers=headers)
        except ValidationError as exc:
            fail_batch(batch, status.HTTP_400_BAD_REQUEST, exc.detail)
            raise
        except Exception as exc:
            fail_batch(batch, status.HTTP_500_INTERNAL_SERVER_ERROR, {"detail": str(exc)})
            raise


class InvoiceGoodsReceiptMatchViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = InvoiceGoodsReceiptMatch.objects.select_related(
        "invoice_line__invoice",
        "goods_receipt_line__receipt",
    ).all()
    serializer_class = InvoiceGoodsReceiptMatchSerializer

    def get_queryset(self):
        return super().get_queryset().filter(
            invoice_line__invoice__site__organization_id=organization_id_for(self.request)
        )


class InvoiceAutoMatchView(APIView):
    def post(self, request):
        serializer = AutoReconciliationSerializer(data=request.data or {}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        invoice = serializer.context["invoice"]
        qty_tolerance_ratio = serializer.validated_data["qty_tolerance_ratio"]
        outcome = auto_match_invoice_lines(invoice, qty_tolerance_ratio=qty_tolerance_ratio)
        return Response(
            {
                "invoice_id": str(invoice.id),
                "created_matches": outcome.created_matches,
                "linked_invoice_lines": outcome.linked_invoice_lines,
                "match_ids": outcome.match_ids,
                "warnings": outcome.warnings,
            },
            status=status.HTTP_200_OK,
        )


def _uuid_or_none(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError):
        return None


def _tenant_orders(request):
    return PurchaseOrder.objects.select_related("site").prefetch_related("lines").filter(
        site__organization_id=organization_id_for(request)
    )


class PurchaseOrderListView(APIView):
    """Saved orders of a site: GET ?site=&delivery_date=&status=."""

    def get(self, request):
        site_id = _uuid_or_none(request.query_params.get("site"))
        if not site_id:
            return Response({"detail": "site obbligatorio."}, status=status.HTTP_400_BAD_REQUEST)
        queryset = _tenant_orders(request).filter(site_id=site_id)
        delivery_date = (request.query_params.get("delivery_date") or "").strip()
        if delivery_date:
            try:
                queryset = queryset.filter(delivery_date=dt.date.fromisoformat(delivery_date))
            except ValueError:
                return Response({"detail": "delivery_date non valida (AAAA-MM-GG)."}, status=status.HTTP_400_BAD_REQUEST)
        order_status = (request.query_params.get("status") or "").strip()
        if order_status:
            queryset = queryset.filter(status=order_status)
        try:
            limit = max(1, min(int(request.query_params.get("limit") or 100), 500))
        except ValueError:
            limit = 100
        return Response({"results": [order_to_dict(order) for order in queryset[:limit]]})


class PurchaseOrderDraftView(APIView):
    """Save the draft of one supplier for one delivery day (created, or its lines replaced)."""

    def post(self, request):
        site_id = _uuid_or_none(request.data.get("site"))
        if not site_id:
            return Response({"detail": "site obbligatorio."}, status=status.HTTP_400_BAD_REQUEST)
        site = get_tenant_site(request, id=site_id)
        stock_site = None
        if request.data.get("stock_site"):
            stock_site_id = _uuid_or_none(request.data.get("stock_site"))
            if not stock_site_id:
                return Response({"detail": "stock_site non valido."}, status=status.HTTP_400_BAD_REQUEST)
            stock_site = get_tenant_site(request, id=stock_site_id)
        try:
            order, created = save_draft(organization_id_for(request), site, stock_site, request.data)
        except OrderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except OrderConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        order = _tenant_orders(request).get(pk=order.pk)
        return Response(order_to_dict(order), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class PurchaseOrderDetailView(APIView):
    def get(self, request, order_id):
        return Response(order_to_dict(get_object_or_404(_tenant_orders(request), pk=order_id)))

    def delete(self, request, order_id):
        order = get_object_or_404(_tenant_orders(request), pk=order_id)
        try:
            delete_draft(order)
        except OrderConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PurchaseOrderMarkSentView(APIView):
    def post(self, request, order_id):
        order = get_object_or_404(_tenant_orders(request), pk=order_id)
        try:
            mark_sent(order)
        except OrderConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(order_to_dict(_tenant_orders(request).get(pk=order.pk)))


class PurchaseOrderReceiptCheckView(APIView):
    """Ordered vs delivered: GET ?receipts=<id>,<id> (default: every delivery note of the supplier around the day)."""

    def get(self, request, order_id):
        order = get_object_or_404(_tenant_orders(request).select_related("site"), pk=order_id)
        raw = (request.query_params.get("receipts") or "").strip()
        receipt_ids = None
        if raw:
            receipt_ids = [_uuid_or_none(item) for item in raw.split(",")]
            if None in receipt_ids:
                return Response({"detail": "receipts: identificativi non validi."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(check_order(order, receipt_ids))


class PurchaseOrderReceiptOutcomeView(APIView):
    """POST {outcome: "ok" | "issue" | "", note}: the chef's conclusion after the comparison (sent orders only)."""

    def post(self, request, order_id):
        order = get_object_or_404(_tenant_orders(request), pk=order_id)
        try:
            set_receipt_outcome(order, request.data.get("outcome", ""), request.data.get("note", ""))
        except OrderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except OrderConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(order_to_dict(_tenant_orders(request).get(pk=order.pk)))

