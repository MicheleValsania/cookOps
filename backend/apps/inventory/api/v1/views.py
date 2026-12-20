from collections import defaultdict
from datetime import datetime, time, timezone
from decimal import Decimal, InvalidOperation
import uuid

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone as dj_timezone
from rest_framework import mixins, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import SupplierProduct
from apps.inventory.api.v1.serializers import (
    InventoryCountLineBulkUpsertSerializer,
    InventoryCountLineSerializer,
    InventoryMovementSerializer,
    InventorySectorSerializer,
    InventorySessionDetailSerializer,
    InventorySessionSerializer,
    StockPointSerializer,
)
from apps.inventory.models import (
    InventoryCountLine,
    InventoryMovement,
    InventorySector,
    InventorySession,
    InventorySessionStatus,
    MovementType,
    StockPoint,
)
from apps.integration.services.fiches_price_sync import line_purchase_unit_price
from apps.inventory.valuation import last_purchase_prices, period_consumption, value_session
from apps.inventory.sessions import (
    close_session,
    current_stock_map,
    merge_stock_points,
    session_covers_whole_site,
    session_suggestions,
    session_summary,
)
from apps.core.api.tenancy import get_tenant_site, organization_id_for
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, Invoice, InvoiceLine


class InventoryMovementViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = InventoryMovementSerializer
    queryset = InventoryMovement.objects.select_related("supplier_product", "lot").all()

    def get_queryset(self):
        organization_id = organization_id_for(self.request)
        queryset = super().get_queryset().filter(
            Q(site__organization_id=organization_id) | Q(lot__site__organization_id=organization_id)
        )
        site_id = (self.request.query_params.get("site") or "").strip()
        if site_id:
            queryset = queryset.filter(Q(site_id=site_id) | Q(lot__site_id=site_id))
        try:
            limit = int(self.request.query_params.get("limit", "200"))
        except ValueError:
            limit = 200
        limit = max(1, min(limit, 1000))
        return queryset.order_by("-happened_at", "-id")[:limit]


def _movement_label(m: InventoryMovement) -> str:
    if m.supplier_code:
        return str(m.supplier_code).strip()
    if m.supplier_product_id and m.supplier_product:
        if m.supplier_product.supplier_sku:
            return str(m.supplier_product.supplier_sku).strip()
        return m.supplier_product.name
    if m.raw_product_name:
        return m.raw_product_name
    return "UNSPECIFIED"


def _movement_display_name(m: InventoryMovement) -> str:
    if m.supplier_product_id and m.supplier_product:
        return m.supplier_product.name
    if m.raw_product_name:
        return m.raw_product_name
    return ""


def _movement_group_key(m: InventoryMovement) -> tuple[str, str]:
    unit = (m.qty_unit or "").strip().lower()
    if m.supplier_product_id and m.supplier_product:
        return (f"product:{m.supplier_product_id}", unit)
    return (_movement_label(m), unit)


class InventoryStockSummaryView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        get_tenant_site(request, pk=site_id)

        movements = list(
            InventoryMovement.objects.select_related("supplier_product", "supplier_product__supplier")
            .filter(Q(site_id=site_id) | Q(lot__site_id=site_id))
            .order_by("-happened_at", "-id")
        )
        goods_receipt_ref_ids = [m.ref_id for m in movements if str(m.ref_type or "") == "goods_receipt_line" and m.ref_id]
        invoice_ref_ids = [m.ref_id for m in movements if str(m.ref_type or "") == "invoice_line_fallback" and m.ref_id]
        # Price of each entry, for products without a catalogue link (linked products use last_purchase_prices).
        price_by_ref: dict[tuple[str, str], dict] = {}
        for line in GoodsReceiptLine.objects.filter(id__in=goods_receipt_ref_ids).select_related("receipt"):
            price_by_ref[("goods_receipt_line", str(line.id))] = {
                "unit_price": line_purchase_unit_price(line),
                "date": dj_timezone.localtime(line.receipt.received_at).date(),
                "document": line.receipt.delivery_note_number,
            }
        for line in InvoiceLine.objects.filter(id__in=invoice_ref_ids).select_related("invoice"):
            price_by_ref[("invoice_line_fallback", str(line.id))] = {
                "unit_price": line_purchase_unit_price(line),
                "date": line.invoice.invoice_date,
                "document": line.invoice.invoice_number,
            }
        grouped: dict[tuple[str, str], dict] = defaultdict(
            lambda: {
                "product_key": "",
                "product_label": "",
                "product_name": "",
                "supplier_code": "",
                "supplier_name": "",
                "product_category": "",
                "qty_unit": "",
                "total_in": Decimal("0"),
                "total_out": Decimal("0"),
                "in_from_docs": Decimal("0"),
                "in_from_invoice_fallback": Decimal("0"),
                "out_from_inventory": Decimal("0"),
                "out_other": Decimal("0"),
                "current_stock": Decimal("0"),
                "last_movement_at": None,
                "supplier_product_id": None,
                "last_entry_price": None,
            }
        )
        for m in movements:
            key = _movement_group_key(m)
            row = grouped[key]
            label = _movement_label(m)
            row["product_key"] = label
            row["product_label"] = label
            row["qty_unit"] = key[1]
            supplier_sku = ""
            if m.supplier_product_id and m.supplier_product and m.supplier_product.supplier_sku:
                supplier_sku = str(m.supplier_product.supplier_sku).strip()
            if not row["supplier_code"] and (supplier_sku or m.supplier_code):
                row["supplier_code"] = supplier_sku or str(m.supplier_code).strip()
            if not row["product_name"]:
                row["product_name"] = _movement_display_name(m)
            if not row["supplier_name"] and m.supplier_product_id and m.supplier_product and m.supplier_product.supplier:
                row["supplier_name"] = m.supplier_product.supplier.name
            if not row["product_category"] and m.supplier_product_id and m.supplier_product and m.supplier_product.category:
                row["product_category"] = str(m.supplier_product.category or "")
            if m.supplier_product_id and not row["supplier_product_id"]:
                row["supplier_product_id"] = str(m.supplier_product_id)
            qty = Decimal(str(m.qty_value or "0"))
            if row["last_movement_at"] is None or m.happened_at > row["last_movement_at"]:
                row["last_movement_at"] = m.happened_at
            if m.movement_type == "OUT":
                row["total_out"] += qty
                row["current_stock"] -= qty
                if str(m.ref_type or "") == "inventory_adjustment":
                    row["out_from_inventory"] += qty
                else:
                    row["out_other"] += qty
            else:
                row["total_in"] += qty
                row["current_stock"] += qty
                ref_type = str(m.ref_type or "")
                if ref_type == "invoice_line_fallback":
                    row["in_from_invoice_fallback"] += qty
                elif ref_type != "inventory_adjustment":
                    row["in_from_docs"] += qty
                # Movements come newest first: the first priced entry is the last purchase.
                entry_price = price_by_ref.get((ref_type, str(m.ref_id or "")))
                if row["last_entry_price"] is None and entry_price and entry_price["unit_price"] is not None:
                    row["last_entry_price"] = entry_price

        # Stock valued at the last purchase price, like inventories (decision of the chef, 19/12/2026).
        linked_ids = {row["supplier_product_id"] for row in grouped.values() if row["supplier_product_id"]}
        last_prices = last_purchase_prices(site_id, dj_timezone.localdate(), product_ids=linked_ids) if linked_ids else {}

        def row_price(row) -> dict | None:
            if row["supplier_product_id"]:
                return last_prices.get((row["supplier_product_id"], row["qty_unit"]))
            return row["last_entry_price"]

        def priced(row) -> dict:
            price = row_price(row)
            if not price:
                return {"last_unit_price": None, "price_date": None, "price_document": None, "stock_value": None}
            return {
                "last_unit_price": f"{price['unit_price']:.4f}",
                "price_date": price["date"].isoformat(),
                "price_document": price["document"] or None,
                "stock_value": f"{(row['current_stock'] * price['unit_price']):.2f}",
            }

        results = [
            {
                "product_key": row["product_key"],
                "product_label": row["product_label"],
                "product_name": row["product_name"],
                "supplier_code": row["supplier_code"] or None,
                "supplier_name": row["supplier_name"],
                "product_category": row["product_category"],
                "qty_unit": row["qty_unit"],
                "total_in": f"{row['total_in']:.3f}",
                "total_out": f"{row['total_out']:.3f}",
                "in_from_docs": f"{row['in_from_docs']:.3f}",
                "in_from_invoice_fallback": f"{row['in_from_invoice_fallback']:.3f}",
                "out_from_inventory": f"{row['out_from_inventory']:.3f}",
                "out_other": f"{row['out_other']:.3f}",
                "current_stock": f"{row['current_stock']:.3f}",
                **priced(row),
                "last_movement_at": row["last_movement_at"].isoformat().replace("+00:00", "Z")
                if row["last_movement_at"]
                else None,
            }
            for row in grouped.values()
        ]
        results.sort(key=lambda item: (item["product_key"], item["qty_unit"]))
        return Response({"results": results, "count": len(results)}, status=status.HTTP_200_OK)


class InventorySectorListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        queryset = InventorySector.objects.select_related("site").filter(
            site__organization_id=organization_id_for(request)
        )
        if site_id:
            queryset = queryset.filter(site_id=site_id)
        return Response(InventorySectorSerializer(queryset.order_by("sort_order", "name"), many=True).data)

    def post(self, request):
        serializer = InventorySectorSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        site = get_tenant_site(request, pk=serializer.validated_data["site"].id)
        sector = InventorySector.objects.create(
            site=site,
            name=str(serializer.validated_data["name"]).strip(),
            code=str(serializer.validated_data.get("code") or "").strip() or None,
            sort_order=serializer.validated_data.get("sort_order", 0),
            is_active=serializer.validated_data.get("is_active", True),
        )
        return Response(InventorySectorSerializer(sector).data, status=status.HTTP_201_CREATED)


class InventorySectorDetailView(APIView):
    def patch(self, request, sector_id):
        sector = get_object_or_404(
            InventorySector,
            pk=sector_id,
            site__organization_id=organization_id_for(request),
        )
        serializer = InventorySectorSerializer(sector, data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        for field in ("name", "sort_order", "is_active"):
            if field in serializer.validated_data:
                setattr(sector, field, serializer.validated_data[field])
        if "code" in serializer.validated_data:
            sector.code = str(serializer.validated_data.get("code") or "").strip() or None
        sector.save()
        return Response(InventorySectorSerializer(sector).data)


    def delete(self, request, sector_id):
        """Delete a zone and its stock points, only when no inventory used them (else deactivate or merge)."""
        sector = get_object_or_404(InventorySector, pk=sector_id, site__organization_id=organization_id_for(request))
        sessions = InventorySession.objects.filter(sector=sector).count()
        counted_lines = InventoryCountLine.objects.filter(stock_point__sector=sector).count()
        if sessions or counted_lines:
            return Response(
                {
                    "detail": "zone used by inventories: deactivate it instead.",
                    "code": "sector_in_use",
                    "sessions": sessions,
                    "count_lines": counted_lines,
                },
                status=status.HTTP_409_CONFLICT,
            )
        deleted_points = sector.stock_points.count()
        sector.delete()
        return Response({"deleted_stock_points": deleted_points})


class StockPointListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        sector_id = (request.query_params.get("sector") or "").strip()
        queryset = StockPoint.objects.select_related("site", "sector").filter(
            site__organization_id=organization_id_for(request)
        )
        if site_id:
            queryset = queryset.filter(site_id=site_id)
        if sector_id:
            queryset = queryset.filter(sector_id=sector_id)
        return Response(StockPointSerializer(queryset.order_by("sector__sort_order", "sort_order", "name"), many=True).data)

    def post(self, request):
        serializer = StockPointSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        site = get_tenant_site(request, pk=serializer.validated_data["site"].id)
        sector = get_object_or_404(InventorySector, pk=serializer.validated_data["sector"].id, site=site)
        point = StockPoint.objects.create(
            site=site,
            sector=sector,
            name=str(serializer.validated_data["name"]).strip(),
            code=str(serializer.validated_data.get("code") or "").strip() or None,
            sort_order=serializer.validated_data.get("sort_order", 0),
            is_active=serializer.validated_data.get("is_active", True),
            metadata=serializer.validated_data.get("metadata", {}),
        )
        return Response(StockPointSerializer(point).data, status=status.HTTP_201_CREATED)


class StockPointDetailView(APIView):
    def patch(self, request, point_id):
        point = get_object_or_404(
            StockPoint.objects.select_related("site"),
            pk=point_id,
            site__organization_id=organization_id_for(request),
        )
        serializer = StockPointSerializer(point, data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        if "sector" in serializer.validated_data:
            point.sector = get_object_or_404(InventorySector, pk=serializer.validated_data["sector"].id, site=point.site)
        for field in ("name", "sort_order", "is_active", "metadata"):
            if field in serializer.validated_data:
                setattr(point, field, serializer.validated_data[field])
        if "code" in serializer.validated_data:
            point.code = str(serializer.validated_data.get("code") or "").strip() or None
        point.save()
        return Response(StockPointSerializer(point).data)


    def delete(self, request, point_id):
        """Delete a stock point only when no inventory line counted in it (else deactivate or merge)."""
        point = get_object_or_404(StockPoint, pk=point_id, site__organization_id=organization_id_for(request))
        counted_lines = InventoryCountLine.objects.filter(stock_point=point).count()
        if counted_lines:
            return Response(
                {"detail": "stock point used by inventories: deactivate or merge it instead.", "code": "stock_point_in_use", "count_lines": counted_lines},
                status=status.HTTP_409_CONFLICT,
            )
        point.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InventoryProductSearchView(APIView):
    SEARCH_LIMIT = 120

    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        get_tenant_site(request, pk=site_id)
        q = str(request.query_params.get("q") or "").strip()
        supplier_id = str(request.query_params.get("supplier") or "").strip()
        category = str(request.query_params.get("category") or "").strip()
        active_only = str(request.query_params.get("active_only") or "1").strip().lower() not in {"0", "false", "no"}
        only_stocked = str(request.query_params.get("only_stocked") or "0").strip().lower() in {"1", "true", "yes"}

        stock_map = current_stock_map(site_id)
        queryset = SupplierProduct.objects.select_related("supplier").filter(
            supplier__organization_id=organization_id_for(request)
        )
        if active_only:
            queryset = queryset.filter(active=True)
        if supplier_id:
            queryset = queryset.filter(supplier_id=supplier_id)
        if category:
            queryset = queryset.filter(category__iexact=category)
        if q:
            queryset = queryset.filter(
                Q(name__icontains=q)
                | Q(supplier_sku__icontains=q)
                | Q(supplier__name__icontains=q)
                | Q(category__icontains=q)
            )
        products = []
        for product in queryset.order_by("supplier__name", "name")[: self.SEARCH_LIMIT * 3]:
            key = (str(product.id), str(product.uom or "").strip().lower())
            current_row = stock_map.get(key, {"current_stock": Decimal("0"), "last_movement_at": None})
            current_stock = Decimal(str(current_row.get("current_stock") or "0"))
            if only_stocked and current_stock == 0:
                continue
            last_movement_at = current_row.get("last_movement_at")
            products.append(
                {
                    "supplier_product_id": str(product.id),
                    "supplier_id": str(product.supplier_id),
                    "supplier_name": product.supplier.name,
                    "supplier_code": product.supplier_sku,
                    "product_name": product.name,
                    "category": product.category,
                    "qty_unit": product.uom,
                    "current_stock": f"{current_stock:.3f}",
                    "last_movement_at": last_movement_at.isoformat().replace("+00:00", "Z") if last_movement_at else None,
                    "active": bool(product.active),
                }
            )
            if len(products) >= self.SEARCH_LIMIT:
                break
        return Response({"results": products, "count": len(products)}, status=status.HTTP_200_OK)


class InventorySessionListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        status_filter = (request.query_params.get("status") or "").strip()
        queryset = InventorySession.objects.select_related("site", "sector").filter(
            site__organization_id=organization_id_for(request)
        )
        if site_id:
            queryset = queryset.filter(site_id=site_id)
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        return Response(InventorySessionSerializer(queryset.order_by("-started_at"), many=True).data)

    def post(self, request):
        serializer = InventorySessionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        site = get_tenant_site(request, pk=serializer.validated_data["site"].id)
        sector = None
        if serializer.validated_data.get("sector"):
            sector = get_object_or_404(InventorySector, pk=serializer.validated_data["sector"].id, site=site)
        session = InventorySession.objects.create(
            site=site,
            sector=sector,
            label=str(serializer.validated_data.get("label") or "").strip() or None,
            status=serializer.validated_data.get("status", InventorySessionStatus.DRAFT),
            source_app=str(serializer.validated_data.get("source_app") or "traccia_mobile").strip() or "traccia_mobile",
            count_scope=serializer.validated_data.get("count_scope", "site"),
            notes=str(serializer.validated_data.get("notes") or "").strip() or None,
            metadata=serializer.validated_data.get("metadata", {}),
        )
        return Response(InventorySessionSerializer(session).data, status=status.HTTP_201_CREATED)


class InventorySessionDetailView(APIView):
    def get(self, request, session_id):
        session = get_object_or_404(
            InventorySession.objects.select_related("site", "sector").prefetch_related("lines__supplier_product__supplier", "lines__stock_point"),
            pk=session_id,
            site__organization_id=organization_id_for(request),
        )
        return Response(InventorySessionDetailSerializer(session).data)

    def patch(self, request, session_id):
        session = get_object_or_404(
            InventorySession.objects.select_related("site", "sector"),
            pk=session_id,
            site__organization_id=organization_id_for(request),
        )
        if session.status == InventorySessionStatus.CLOSED:
            return Response({"detail": "closed session is not editable."}, status=status.HTTP_400_BAD_REQUEST)
        serializer = InventorySessionSerializer(session, data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        if "sector" in serializer.validated_data:
            sector_value = serializer.validated_data.get("sector")
            session.sector = (
                get_object_or_404(InventorySector, pk=sector_value.id, site=session.site)
                if sector_value
                else None
            )
        for field in ("label", "status", "source_app", "count_scope", "notes", "metadata"):
            if field in serializer.validated_data:
                value = serializer.validated_data[field]
                if field in {"label", "notes", "source_app"}:
                    value = str(value or "").strip() or None
                setattr(session, field, value)
        session.save()
        return Response(InventorySessionSerializer(session).data)

    @transaction.atomic
    def delete(self, request, session_id):
        session = get_object_or_404(
            InventorySession.objects.select_for_update(of=("self",)).select_related("site", "sector"),
            pk=session_id,
            site__organization_id=organization_id_for(request),
        )
        if session.status == InventorySessionStatus.CLOSED:
            InventoryMovement.objects.filter(
                ref_type="inventory_session_close",
                ref_id=str(session.id),
                site=session.site,
            ).delete()
        session.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InventorySessionLinesBulkUpsertView(APIView):
    def post(self, request, session_id):
        session = get_object_or_404(
            InventorySession.objects.select_related("site", "sector"),
            pk=session_id,
            site__organization_id=organization_id_for(request),
        )
        if session.status in {InventorySessionStatus.CLOSED, InventorySessionStatus.CANCELLED}:
            return Response({"detail": "session is not editable."}, status=status.HTTP_400_BAD_REQUEST)
        serializer = InventoryCountLineBulkUpsertSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        stock_map = current_stock_map(str(session.site_id))
        saved_lines = []
        for idx, row in enumerate(serializer.validated_data["lines"]):
            product = get_object_or_404(
                SupplierProduct.objects.select_related("supplier"),
                pk=row["supplier_product"],
                supplier__organization_id=organization_id_for(request),
            )
            stock_point = None
            if row.get("stock_point"):
                stock_point = get_object_or_404(StockPoint.objects.select_related("sector"), pk=row["stock_point"], site=session.site)
                if session.sector_id and stock_point.sector_id != session.sector_id:
                    return Response({"detail": "stock_point sector does not match session sector."}, status=status.HTTP_400_BAD_REQUEST)
            qty_unit = str(row["qty_unit"]).strip().lower()
            expected_qty = Decimal(str(stock_map.get((str(product.id), qty_unit), {}).get("current_stock") or "0"))
            qty_value = Decimal(str(row["qty_value"]))
            delta_qty = qty_value - expected_qty
            line = InventoryCountLine.objects.filter(
                session=session,
                stock_point=stock_point,
                supplier_product=product,
                qty_unit=qty_unit,
            ).first()
            if line:
                line.qty_value = qty_value
                line.expected_qty = expected_qty
                line.delta_qty = delta_qty
                line.line_order = row.get("line_order", idx)
                line.metadata = row.get("metadata", {})
                line.save()
            else:
                line = InventoryCountLine.objects.create(
                    session=session,
                    stock_point=stock_point,
                    supplier_product=product,
                    qty_value=qty_value,
                    qty_unit=qty_unit,
                    expected_qty=expected_qty,
                    delta_qty=delta_qty,
                    line_order=row.get("line_order", idx),
                    metadata=row.get("metadata", {}),
                )
            saved_lines.append(line)
        if session.status == InventorySessionStatus.DRAFT:
            session.status = InventorySessionStatus.IN_PROGRESS
            session.save(update_fields=["status", "updated_at"])
        return Response(
            {
                "saved_count": len(saved_lines),
                "lines": InventoryCountLineSerializer(saved_lines, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class InventorySessionLineDetailView(APIView):
    def delete(self, request, session_id, line_id):
        line = get_object_or_404(
            InventoryCountLine.objects.select_related("session", "session__site"),
            pk=line_id,
            session_id=session_id,
            session__site__organization_id=organization_id_for(request),
        )
        if line.session.status in {InventorySessionStatus.CLOSED, InventorySessionStatus.CANCELLED}:
            return Response({"detail": "session is not editable."}, status=status.HTTP_400_BAD_REQUEST)
        line.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _tenant_session(request, session_id, *, lock=False):
    queryset = InventorySession.objects.select_related("site", "sector")
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    return get_object_or_404(queryset, pk=session_id, site__organization_id=organization_id_for(request))


class InventorySessionSummaryView(APIView):
    def get(self, request, session_id):
        return Response(session_summary(_tenant_session(request, session_id)))


class InventorySessionValuationView(APIView):
    """Counted quantities valued at the last purchase price at the session date."""

    def get(self, request, session_id):
        return Response(value_session(_tenant_session(request, session_id)))


class InventorySessionConsumptionView(APIView):
    """Consumption between the previous closed whole-site inventory (or ?opening=<id>) and this one."""

    def get(self, request, session_id):
        closing = _tenant_session(request, session_id)
        if closing.status != InventorySessionStatus.CLOSED or not session_covers_whole_site(closing):
            return Response(
                {"detail": "consumption needs a closed inventory of the whole site.", "code": "not_closed_whole_site"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        opening = None
        opening_id = (request.query_params.get("opening") or "").strip()
        if opening_id:
            opening = _tenant_session(request, opening_id)
            if (
                opening.site_id != closing.site_id
                or opening.status != InventorySessionStatus.CLOSED
                or not session_covers_whole_site(opening)
                or opening.closed_at >= closing.closed_at
            ):
                return Response(
                    {"detail": "opening must be an earlier closed inventory of the same whole site.", "code": "invalid_opening"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response(period_consumption(closing, opening))


class InventorySessionSuggestionsView(APIView):
    def get(self, request, session_id):
        return Response(session_suggestions(_tenant_session(request, session_id)))


class InventorySessionCloseView(APIView):
    @transaction.atomic
    def post(self, request, session_id):
        session = _tenant_session(request, session_id, lock=True)
        if session.status == InventorySessionStatus.CLOSED:
            return Response({"detail": "session already closed."}, status=status.HTTP_400_BAD_REQUEST)
        if session.status == InventorySessionStatus.CANCELLED:
            return Response({"detail": "cancelled session cannot be closed."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(close_session(session), status=status.HTTP_200_OK)


class StockPointMergeView(APIView):
    def post(self, request, point_id):
        organization_id = organization_id_for(request)
        source = get_object_or_404(StockPoint, pk=point_id, site__organization_id=organization_id)
        target_id = str((request.data or {}).get("into") or "").strip()
        if not target_id:
            return Response({"detail": "into is required."}, status=status.HTTP_400_BAD_REQUEST)
        target = get_object_or_404(StockPoint, pk=target_id, site_id=source.site_id)
        if target.id == source.id:
            return Response({"detail": "cannot merge a stock point into itself."}, status=status.HTTP_400_BAD_REQUEST)
        moved = merge_stock_points(source, target)
        return Response({"merged_into": str(target.id), "moved_lines": moved}, status=status.HTTP_200_OK)


class InventoryApplyView(APIView):
    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        site_id = str(payload.get("site") or "").strip()
        lines = payload.get("lines") if isinstance(payload.get("lines"), list) else []
        happened_at_raw = str(payload.get("happened_at") or "").strip()
        scope = str(payload.get("scope") or "total").strip()

        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        site = get_tenant_site(request, pk=site_id)
        if not lines:
            return Response({"detail": "lines is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            happened_at = datetime.fromisoformat(happened_at_raw.replace("Z", "+00:00")) if happened_at_raw else datetime.now(timezone.utc)
        except ValueError:
            happened_at = datetime.now(timezone.utc)

        current_by_key: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
        current_movements = InventoryMovement.objects.select_related("supplier_product").filter(
            Q(site_id=site_id) | Q(lot__site_id=site_id)
        )
        for m in current_movements:
            label = _movement_label(m).strip()
            unit = str(m.qty_unit or "").strip().lower()
            key = (label, unit)
            qty = Decimal(str(m.qty_value or "0"))
            if m.movement_type == "OUT":
                current_by_key[key] -= qty
            else:
                current_by_key[key] += qty

        adjustment_id = str(uuid.uuid4())
        applied = []
        for idx, line in enumerate(lines):
            if not isinstance(line, dict):
                continue
            product_key = str(line.get("supplier_code") or line.get("product_key") or line.get("raw_product_name") or "").strip()
            qty_unit = str(line.get("qty_unit") or "").strip().lower()
            if not product_key or not qty_unit:
                continue
            raw_qty = str(line.get("qty_value") or "").replace(",", ".").strip()
            try:
                target_qty = Decimal(raw_qty)
            except (InvalidOperation, ValueError):
                continue
            current_qty = current_by_key.get((product_key, qty_unit), Decimal("0"))
            delta = target_qty - current_qty
            if delta == 0:
                continue
            movement_type = "IN" if delta > 0 else "OUT"
            InventoryMovement.objects.create(
                site=site,
                lot=None,
                supplier_product=None,
                supplier_code=product_key if line.get("supplier_code") else None,
                raw_product_name=product_key if not line.get("supplier_code") else str(line.get("raw_product_name") or ""),
                movement_type=movement_type,
                qty_value=abs(delta),
                qty_unit=qty_unit,
                happened_at=happened_at,
                ref_type="inventory_adjustment",
                ref_id=adjustment_id,
            )
            applied.append(
                {
                    "line": idx,
                    "product_key": product_key,
                    "qty_unit": qty_unit,
                    "current_qty": f"{current_qty:.3f}",
                    "target_qty": f"{target_qty:.3f}",
                    "delta": f"{delta:.3f}",
                    "movement_type": movement_type,
                }
            )

        return Response(
            {
                "adjustment_id": adjustment_id,
                "scope": scope,
                "applied_count": len(applied),
                "applied": applied,
            },
            status=status.HTTP_201_CREATED,
        )


class InventoryRebuildFromPurchasingView(APIView):
    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        site_id = str(payload.get("site") or request.query_params.get("site") or "").strip()
        if not site_id:
            return Response({"detail": "site is required."}, status=status.HTTP_400_BAD_REQUEST)
        site = get_tenant_site(request, pk=site_id)

        created_goods = 0
        created_invoices = 0
        skipped_goods = 0
        skipped_invoices = 0

        receipts = GoodsReceipt.objects.prefetch_related("lines").filter(site=site)
        for receipt in receipts:
            for line in receipt.lines.all():
                ref_id = str(line.id)
                if InventoryMovement.objects.filter(
                    site=site,
                    ref_type="goods_receipt_line",
                    ref_id=ref_id,
                ).exists():
                    skipped_goods += 1
                    continue
                InventoryMovement.objects.create(
                    site=receipt.site,
                    lot=None,
                    supplier_product=line.supplier_product,
                    supplier_code=line.supplier_code,
                    raw_product_name=line.raw_product_name,
                    movement_type=MovementType.IN,
                    qty_value=line.qty_value,
                    qty_unit=line.qty_unit,
                    happened_at=receipt.received_at,
                    ref_type="goods_receipt_line",
                    ref_id=ref_id,
                )
                created_goods += 1

        invoices = Invoice.objects.prefetch_related("lines").filter(site=site)
        for invoice in invoices:
            for line in invoice.lines.all():
                if line.goods_receipt_line_id:
                    continue
                ref_id = str(line.id)
                if InventoryMovement.objects.filter(
                    site=site,
                    ref_type="invoice_line_fallback",
                    ref_id=ref_id,
                ).exists():
                    skipped_invoices += 1
                    continue
                happened_at = datetime.combine(invoice.invoice_date, time.min, tzinfo=timezone.utc)
                movement_type = MovementType.OUT if line.qty_value < 0 else MovementType.IN
                InventoryMovement.objects.create(
                    site=invoice.site,
                    lot=None,
                    supplier_product=line.supplier_product,
                    supplier_code=line.supplier_code,
                    raw_product_name=line.raw_product_name,
                    movement_type=movement_type,
                    qty_value=abs(line.qty_value),
                    qty_unit=line.qty_unit,
                    happened_at=happened_at,
                    ref_type="invoice_line_fallback",
                    ref_id=ref_id,
                )
                created_invoices += 1

        return Response(
            {
                "site": site_id,
                "created_goods_receipts": created_goods,
                "created_invoice_fallbacks": created_invoices,
                "skipped_goods_receipts": skipped_goods,
                "skipped_invoice_fallbacks": skipped_invoices,
            },
            status=status.HTTP_200_OK,
        )
