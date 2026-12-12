import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site


class QtyUnit(models.TextChoices):
    KG = "kg", "kg"
    G = "g", "g"
    L = "l", "l"
    ML = "ml", "ml"
    CL = "cl", "cl"
    PC = "pc", "pc"


class GoodsReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="goods_receipts")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="goods_receipts")
    delivery_note_number = models.CharField(max_length=128)
    received_at = models.DateTimeField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_goods_receipt"
        ordering = ["-received_at", "delivery_note_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "supplier", "delivery_note_number"],
                name="uq_purchasing_gr_site_supplier_delivery_note",
            )
        ]

    def __str__(self) -> str:
        return f"{self.delivery_note_number}"


class GoodsReceiptLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    supplier_product = models.ForeignKey(
        SupplierProduct,
        on_delete=models.SET_NULL,
        related_name="goods_receipt_lines",
        blank=True,
        null=True,
    )
    raw_product_name = models.CharField(max_length=255, blank=True, null=True)
    supplier_code = models.CharField(max_length=128, blank=True, null=True)
    supplier_lot_code = models.CharField(max_length=128, blank=True, null=True)
    dlc_date = models.DateField(blank=True, null=True)
    qty_value = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    qty_unit = models.CharField(max_length=8, choices=QtyUnit.choices)
    unit_price = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_goods_receipt_line"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.receipt.delivery_note_number} - {self.qty_value} {self.qty_unit}"


class Invoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="invoices")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="invoices")
    invoice_number = models.CharField(max_length=128)
    invoice_date = models.DateField()
    due_date = models.DateField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_invoice"
        ordering = ["-invoice_date", "invoice_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "supplier", "invoice_number"],
                name="uq_purchasing_invoice_site_supplier_number",
            )
        ]

    def __str__(self) -> str:
        return self.invoice_number


class InvoiceLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    goods_receipt_line = models.ForeignKey(
        GoodsReceiptLine,
        on_delete=models.SET_NULL,
        related_name="invoice_lines",
        blank=True,
        null=True,
    )
    supplier_product = models.ForeignKey(
        SupplierProduct,
        on_delete=models.SET_NULL,
        related_name="invoice_lines",
        blank=True,
        null=True,
    )
    raw_product_name = models.CharField(max_length=255, blank=True, null=True)
    supplier_code = models.CharField(max_length=128, blank=True, null=True)
    qty_value = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    qty_unit = models.CharField(max_length=8, choices=QtyUnit.choices)
    unit_price = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    line_total = models.DecimalField(max_digits=14, decimal_places=4, blank=True, null=True)
    vat_rate = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    note = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_invoice_line"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.invoice.invoice_number} - {self.qty_value} {self.qty_unit}"


class ReconciliationStatus(models.TextChoices):
    MATCHED = "matched", "matched"
    PARTIAL = "partial", "partial"
    MISMATCH = "mismatch", "mismatch"
    MANUAL = "manual", "manual"


class InvoiceGoodsReceiptMatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice_line = models.ForeignKey(
        InvoiceLine,
        on_delete=models.CASCADE,
        related_name="reconciliation_matches",
    )
    goods_receipt_line = models.ForeignKey(
        GoodsReceiptLine,
        on_delete=models.CASCADE,
        related_name="reconciliation_matches",
    )
    status = models.CharField(
        max_length=16,
        choices=ReconciliationStatus.choices,
        default=ReconciliationStatus.MANUAL,
    )
    matched_qty_value = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    matched_amount = models.DecimalField(max_digits=14, decimal_places=4, blank=True, null=True)
    note = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_invoice_goods_receipt_match"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice_line", "goods_receipt_line"],
                name="uq_purchasing_invoice_goods_receipt_match_pair",
            )
        ]

    def __str__(self) -> str:
        return f"{self.invoice_line_id} <-> {self.goods_receipt_line_id} ({self.status})"


class PurchaseOrderStatus(models.TextChoices):
    DRAFT = "draft", "draft"
    SENT = "sent", "sent"


class ReceiptOutcome(models.TextChoices):
    NOT_CHECKED = "", "not checked"
    OK = "ok", "ok"
    ISSUE = "issue", "issue"


class PurchaseOrder(models.Model):
    """What the chef orders from one supplier for one delivery, decided on the Comande page.

    A draft can be saved again (its lines are replaced); once marked as sent it no longer changes, and a new
    order for the same supplier and day is a separate, supplementary order. Each line keeps the need, stock
    and pack size seen when it was saved, so the quantity can be understood later.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="purchase_orders")
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, related_name="purchase_orders", blank=True, null=True
    )
    supplier_name = models.CharField(max_length=255)  # as shown on the page (Fiches supplier)
    fiches_supplier_id = models.CharField(max_length=64, blank=True, default="")
    delivery_date = models.DateField()
    status = models.CharField(max_length=16, choices=PurchaseOrderStatus.choices, default=PurchaseOrderStatus.DRAFT)
    stock_site = models.ForeignKey(
        Site, on_delete=models.SET_NULL, related_name="purchase_orders_stock", blank=True, null=True
    )
    plan_date_from = models.DateField(blank=True, null=True)
    plan_date_to = models.DateField(blank=True, null=True)
    notes = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(blank=True, null=True)
    # What the chef concluded after comparing with the delivery notes (the comparison itself is computed).
    receipt_outcome = models.CharField(max_length=8, choices=ReceiptOutcome.choices, blank=True, default="")
    receipt_note = models.TextField(blank=True, default="")
    receipt_checked_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchasing_purchase_order"
        ordering = ["-delivery_date", "supplier_name", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "supplier_name", "delivery_date"],
                condition=models.Q(status="draft"),
                name="uq_purchasing_po_one_draft_per_supplier_day",
            )
        ]

    def __str__(self) -> str:
        return f"{self.supplier_name} {self.delivery_date} ({self.status})"


class PurchaseOrderLineSource(models.TextChoices):
    NEED = "need", "need"  # from the list computed by Fiches
    MANUAL = "manual", "manual"  # added by hand (cleaning products, drinks, forgotten items)


class PurchaseOrderLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=8, choices=PurchaseOrderLineSource.choices, default=PurchaseOrderLineSource.NEED)
    fiches_product_id = models.CharField(max_length=64, blank=True, default="")
    supplier_product = models.ForeignKey(
        SupplierProduct, on_delete=models.SET_NULL, related_name="purchase_order_lines", blank=True, null=True
    )
    product_name = models.CharField(max_length=255)
    supplier_code = models.CharField(max_length=128, blank=True, default="")
    # What is ordered: whole packs when the pack size is known, otherwise a quantity in the unit of the need.
    qty_packs = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    pack_qty = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    pack_unit = models.CharField(max_length=16, blank=True, default="")
    qty_value = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)  # in `unit`
    unit = models.CharField(max_length=32, blank=True, default="")
    # Snapshot when saved.
    need_qty = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    stock_qty = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    stock_partial = models.BooleanField(default=False)

    class Meta:
        db_table = "purchasing_purchase_order_line"
        ordering = ["position"]

    def __str__(self) -> str:
        return f"{self.product_name}: {self.qty_packs or self.qty_value}"

