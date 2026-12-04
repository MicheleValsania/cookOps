from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tenancy import organization_id_for
from apps.integration.services.fiches_api import fiches_service_enabled
from apps.integration.services.fiches_product_links import (
    FichesLinkError,
    build_link_overview,
    link_product,
    link_supplier,
    set_product_state,
)

STATUS_FILTERS = {"pending", "linked", "ignored", "all"}
PRODUCT_ACTIONS = {"link", "ignore", "reset"}


def _service_unavailable(request):
    enabled, reason = fiches_service_enabled(organization_id_for(request))
    if enabled:
        return None
    return Response({"detail": reason}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class FichesProductLinksView(APIView):
    """Invoice products of the organization and their link to Fiches products."""

    def get(self, request):
        unavailable = _service_unavailable(request)
        if unavailable:
            return unavailable
        status_filter = (request.query_params.get("status") or "pending").strip().lower()
        if status_filter not in STATUS_FILTERS:
            return Response({"detail": "status must be pending, linked, ignored or all."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            data = build_link_overview(organization_id_for(request), status_filter=status_filter)
        except FichesLinkError as exc:
            return Response({"detail": exc.detail}, status=exc.status_code)
        return Response(data)

    def post(self, request):
        unavailable = _service_unavailable(request)
        if unavailable:
            return unavailable
        action = str(request.data.get("action") or "").strip().lower()
        if action not in PRODUCT_ACTIONS:
            return Response({"detail": "action must be link, ignore or reset."}, status=status.HTTP_400_BAD_REQUEST)
        product = get_object_or_404(
            SupplierProduct.objects.select_related("supplier"),
            id=request.data.get("supplier_product_id"),
            supplier__organization_id=organization_id_for(request),
        )
        if action == "link":
            fiches_product_id = str(request.data.get("fiches_product_id") or "").strip()
            if not fiches_product_id:
                return Response({"detail": "fiches_product_id is required."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                result = link_product(
                    product,
                    fiches_product_id,
                    pack_qty=request.data.get("pack_qty"),
                    pack_unit=request.data.get("pack_unit"),
                )
            except FichesLinkError as exc:
                return Response({"detail": exc.detail}, status=exc.status_code)
            return Response(result)
        return Response({"link": set_product_state(product, "ignored" if action == "ignore" else "pending")})


class FichesSupplierLinksView(APIView):
    def post(self, request):
        unavailable = _service_unavailable(request)
        if unavailable:
            return unavailable
        supplier = get_object_or_404(
            Supplier,
            id=request.data.get("supplier_id"),
            organization_id=organization_id_for(request),
        )
        fiches_supplier_id = str(request.data.get("fiches_supplier_id") or "").strip() or None
        try:
            return Response(link_supplier(supplier, fiches_supplier_id))
        except FichesLinkError as exc:
            return Response({"detail": exc.detail}, status=exc.status_code)
