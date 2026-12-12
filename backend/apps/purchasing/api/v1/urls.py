from django.urls import path

from apps.purchasing.api.v1.views import (
    GoodsReceiptViewSet,
    InvoiceAutoMatchView,
    InvoiceGoodsReceiptMatchViewSet,
    InvoiceViewSet,
    PurchaseOrderDetailView,
    PurchaseOrderDraftView,
    PurchaseOrderListView,
    PurchaseOrderMarkSentView,
    PurchaseOrderReceiptCheckView,
    PurchaseOrderReceiptOutcomeView,
)


urlpatterns = [
    path(
        "goods-receipts/",
        GoodsReceiptViewSet.as_view({"get": "list", "post": "create"}),
        name="goods-receipt-create",
    ),
    path(
        "invoices/",
        InvoiceViewSet.as_view({"get": "list", "post": "create"}),
        name="invoice-create",
    ),
    path(
        "reconciliation/matches/",
        InvoiceGoodsReceiptMatchViewSet.as_view({"get": "list", "post": "create"}),
        name="reconciliation-match-create",
    ),
    path(
        "reconciliation/auto-match/",
        InvoiceAutoMatchView.as_view(),
        name="reconciliation-auto-match",
    ),
    path("purchase-orders/", PurchaseOrderListView.as_view(), name="purchase-order-list"),
    path("purchase-orders/drafts/", PurchaseOrderDraftView.as_view(), name="purchase-order-draft"),
    path("purchase-orders/<uuid:order_id>/", PurchaseOrderDetailView.as_view(), name="purchase-order-detail"),
    path("purchase-orders/<uuid:order_id>/mark-sent/", PurchaseOrderMarkSentView.as_view(), name="purchase-order-mark-sent"),
    path(
        "purchase-orders/<uuid:order_id>/receipt-check/",
        PurchaseOrderReceiptCheckView.as_view(),
        name="purchase-order-receipt-check",
    ),
    path(
        "purchase-orders/<uuid:order_id>/receipt-outcome/",
        PurchaseOrderReceiptOutcomeView.as_view(),
        name="purchase-order-receipt-outcome",
    ),
]
