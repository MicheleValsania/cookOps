from django.db import transaction
from django.db.models import ProtectedError
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.catalog.api.v1.serializers import SupplierProductSerializer, SupplierSerializer
from apps.catalog.models import Supplier, SupplierProduct


class SupplierViewSet(viewsets.ModelViewSet):
    serializer_class = SupplierSerializer

    def get_queryset(self):
        return Supplier.objects.filter(organization_id=self.request.user.organization_id).order_by("name")

    def perform_create(self, serializer):
        serializer.save(organization_id=self.request.user.organization_id)

    def destroy(self, request, *args, **kwargs):
        """
        Deletes a supplier and its products, only when nothing recorded points to it: invoices and delivery
        notes are kept for the accounts and the stock, so such a supplier cannot be deleted (409).
        Purchase orders keep their lines without the supplier.
        """
        supplier = self.get_object()
        invoices = supplier.invoices.count()
        goods_receipts = supplier.goods_receipts.count()
        if invoices or goods_receipts:
            return Response(
                {
                    "code": "supplier_in_use",
                    "detail": f"{supplier.name} has {invoices} invoice(s) and {goods_receipts} delivery note(s): delete them first.",
                    "invoices": invoices,
                    "goods_receipts": goods_receipts,
                },
                status=status.HTTP_409_CONFLICT,
            )
        try:
            with transaction.atomic():
                products = supplier.products.count()
                supplier.delete()
        except ProtectedError:
            # Another record still uses one of its products (e.g. a stock movement).
            return Response(
                {"code": "supplier_in_use", "detail": f"{supplier.name} is still used by recorded data.", "invoices": 0, "goods_receipts": 0},
                status=status.HTTP_409_CONFLICT,
            )
        return Response({"deleted_products": products}, status=status.HTTP_200_OK)


class SupplierProductViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = SupplierProductSerializer

    def get_supplier(self) -> Supplier:
        supplier_id = self.kwargs.get("supplier_id")
        try:
            return Supplier.objects.get(pk=supplier_id, organization_id=self.request.user.organization_id)
        except Supplier.DoesNotExist as exc:
            raise NotFound("Supplier not found.") from exc

    def get_queryset(self):
        return SupplierProduct.objects.filter(supplier=self.get_supplier()).order_by("name")

    def perform_create(self, serializer):
        serializer.save(supplier=self.get_supplier())


class SupplierProductCatalogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = SupplierProductSerializer

    def get_queryset(self):
        queryset = SupplierProduct.objects.select_related("supplier").filter(
            supplier__organization_id=self.request.user.organization_id
        ).order_by("name")
        active_only = self.request.query_params.get("active")
        if active_only in {"1", "true", "True"}:
            queryset = queryset.filter(active=True)
        query = (self.request.query_params.get("q") or "").strip()
        if query:
            queryset = queryset.filter(name__icontains=query)
        return queryset
