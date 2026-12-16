import datetime
import uuid

from django.conf import settings
from django.db import models

from apps.catalog.models import SupplierProduct
from apps.core.models import Organization, Site
from apps.purchasing.models import InvoiceGoodsReceiptMatch


class QtyUnit(models.TextChoices):
    KG = "kg", "kg"
    G = "g", "g"
    L = "l", "l"
    ML = "ml", "ml"
    CL = "cl", "cl"
    PC = "pc", "pc"


class IntegrationImportBatch(models.Model):
    class Status(models.TextChoices):
        STARTED = "started", "started"
        COMPLETED = "completed", "completed"
        FAILED = "failed", "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="integration_import_batches",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    source = models.CharField(max_length=64)
    import_type = models.CharField(max_length=64)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.STARTED)
    idempotency_key = models.CharField(max_length=255, blank=True, null=True)
    payload = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integration_import_batch"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.source}:{self.import_type}:{self.status}"


class RecipeSnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="recipe_snapshots",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    fiche_product_id = models.UUIDField()
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=128, blank=True, null=True)
    portions = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    snapshot_hash = models.CharField(max_length=128)
    source_updated_at = models.DateTimeField(blank=True, null=True)
    payload = models.JSONField(default=dict, blank=True)
    # False once a full synchronization no longer finds the fiche among Fiches' active fiches
    # (archived or deleted there). Kept for history and for menus that still use it.
    source_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "integration_recipe_snapshot"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "fiche_product_id", "snapshot_hash"],
                name="uq_integration_recipe_snapshot_org_fiche_hash",
            )
        ]

    def __str__(self) -> str:
        return f"{self.title} [{self.snapshot_hash}]"


class RecipeIngredientLink(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="recipe_ingredient_links",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    fiche_product_id = models.UUIDField()
    supplier_product = models.ForeignKey(
        SupplierProduct,
        on_delete=models.SET_NULL,
        related_name="ingredient_links",
        blank=True,
        null=True,
    )
    qty_value = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    qty_unit = models.CharField(max_length=8, choices=QtyUnit.choices)
    note = models.TextField(blank=True, null=True)
    snapshot_hash = models.CharField(max_length=128)

    class Meta:
        db_table = "integration_recipe_ingredient_link"
        ordering = ["fiche_product_id", "id"]

    def __str__(self) -> str:
        return f"{self.fiche_product_id} - {self.qty_value} {self.qty_unit}"


class DocumentType(models.TextChoices):
    GOODS_RECEIPT = "goods_receipt", "goods_receipt"
    INVOICE = "invoice", "invoice"
    LABEL_CAPTURE = "label_capture", "label_capture"


class DocumentSource(models.TextChoices):
    UPLOAD = "upload", "upload"
    EMAIL = "email", "email"
    API = "api", "api"
    DRIVE = "drive", "drive"


class DocumentStatus(models.TextChoices):
    UPLOADED = "uploaded", "uploaded"
    PROCESSING = "processing", "processing"
    EXTRACTED = "extracted", "extracted"
    FAILED = "failed", "failed"
    ARCHIVED_DUPLICATE = "archived_duplicate", "archived_duplicate"


class IntegrationDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="integration_documents")
    document_type = models.CharField(max_length=32, choices=DocumentType.choices)
    source = models.CharField(max_length=16, choices=DocumentSource.choices, default=DocumentSource.UPLOAD)
    filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128, blank=True, null=True)
    file_size = models.BigIntegerField(blank=True, null=True)
    file = models.FileField(upload_to="integration/documents/%Y/%m/%d", blank=True, null=True)
    storage_path = models.CharField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=24, choices=DocumentStatus.choices, default=DocumentStatus.UPLOADED)
    metadata = models.JSONField(default=dict, blank=True)
    # SHA-256 of the file: the same invoice arriving twice (e-mail and upload, or the same mail
    # forwarded again) is recognised whatever the source. Empty for documents older than this field.
    content_sha256 = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    # Identifier of the file at its source (e-mail message and attachment, platform invoice id).
    external_ref = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integration_document"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.document_type}:{self.filename}"


class ConnectorKind(models.TextChoices):
    # Recommended: a dedicated address (…@facture.chefside.fr) the customer forwards invoices to.
    INBOUND_EMAIL = "inbound_email", "inbound_email"
    # Fallback: CookOps reads a mailbox with its password (no automatic forwarding possible).
    EMAIL_IMAP = "email_imap", "email_imap"


class ConnectorRunStatus(models.TextChoices):
    NEVER = "never", "never"
    RUNNING = "running", "running"
    OK = "ok", "ok"
    PARTIAL = "partial", "partial"
    ERROR = "error", "error"


class InvoiceConnector(models.Model):
    """An external source that brings purchase documents into CookOps (mailbox today; Sage, Pennylane later).

    Only non-secret settings are stored here. The password or token stays in a Railway variable whose name
    is in `secret_env` and must start with COOKOPS_CONNECTOR_SECRET_, so a connector can never be made to
    read another secret of the server.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="invoice_connectors")
    kind = models.CharField(max_length=32, choices=ConnectorKind.choices)
    name = models.CharField(max_length=120)
    enabled = models.BooleanField(default=True)
    document_type = models.CharField(max_length=32, choices=DocumentType.choices, default=DocumentType.INVOICE)
    config = models.JSONField(default=dict, blank=True)
    secret_env = models.CharField(max_length=120, blank=True, default="")
    # Dedicated address (inbound_email): local part before @COOKOPS_INBOUND_EMAIL_DOMAIN. Random, so it
    # cannot be guessed; regenerating it cuts off whoever has the old one.
    inbound_local_part = models.CharField(max_length=64, blank=True, null=True, unique=True)
    cursor = models.JSONField(default=dict, blank=True)
    last_run_at = models.DateTimeField(blank=True, null=True)
    last_status = models.CharField(max_length=16, choices=ConnectorRunStatus.choices, default=ConnectorRunStatus.NEVER)
    last_result = models.JSONField(default=dict, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integration_invoice_connector"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["site", "name"], name="uq_integration_invoice_connector_site_name"),
        ]

    def __str__(self) -> str:
        return f"{self.kind}:{self.name}"


class ExtractionStatus(models.TextChoices):
    PENDING = "pending", "pending"
    SUCCEEDED = "succeeded", "succeeded"
    FAILED = "failed", "failed"


class DocumentExtraction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(IntegrationDocument, on_delete=models.CASCADE, related_name="extractions")
    extractor_name = models.CharField(max_length=64)
    extractor_version = models.CharField(max_length=32, blank=True, null=True)
    status = models.CharField(max_length=16, choices=ExtractionStatus.choices, default=ExtractionStatus.PENDING)
    raw_payload = models.JSONField(default=dict, blank=True)
    normalized_payload = models.JSONField(default=dict, blank=True)
    confidence = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integration_document_extraction"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.document_id}:{self.extractor_name}:{self.status}"


class ReconciliationDecisionStatus(models.TextChoices):
    REVIEW_REQUIRED = "review_required", "review_required"
    IGNORED = "ignored", "ignored"
    MATCHED = "matched", "matched"


class TraceabilityReconciliationDecision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="traceability_reconciliation_decisions")
    event_id = models.CharField(max_length=128)
    decision_status = models.CharField(max_length=24, choices=ReconciliationDecisionStatus.choices)
    notes = models.TextField(blank=True, null=True)
    linked_document = models.ForeignKey(
        IntegrationDocument,
        on_delete=models.SET_NULL,
        related_name="reconciliation_decisions",
        blank=True,
        null=True,
    )
    linked_match = models.ForeignKey(
        InvoiceGoodsReceiptMatch,
        on_delete=models.SET_NULL,
        related_name="traceability_decisions",
        blank=True,
        null=True,
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integration_traceability_reconciliation_decision"
        ordering = ["-updated_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "event_id"],
                name="uq_integration_traceability_reconciliation_decision_site_event",
            )
        ]

    def __str__(self) -> str:
        return f"{self.site_id}:{self.event_id}:{self.decision_status}"


class CleaningCadence(models.TextChoices):
    AFTER_USE = "after_use", "after_use"
    END_OF_SERVICE = "end_of_service", "end_of_service"
    DAILY = "daily", "daily"
    TWICE_WEEKLY = "twice_weekly", "twice_weekly"
    WEEKLY = "weekly", "weekly"
    FORTNIGHTLY = "fortnightly", "fortnightly"
    MONTHLY = "monthly", "monthly"
    QUARTERLY = "quarterly", "quarterly"
    SEMIANNUAL = "semiannual", "semiannual"
    ANNUAL = "annual", "annual"


class CleaningProductHabit(models.Model):
    """Product of the site for a kind of cleaning product (usage = product type key).

    Dilution and contact time are copied by the chef from the technical data sheet; the sheets
    themselves are referenced by link (supplier page or document kept elsewhere), not stored here.
    """

    site = models.ForeignKey(Site, on_delete=models.CASCADE)
    usage = models.CharField(max_length=160)
    product = models.CharField(max_length=200)
    dilution = models.CharField(max_length=120, blank=True, default="")
    contact_time = models.CharField(max_length=80, blank=True, default="")
    technical_sheet_url = models.URLField(max_length=500, blank=True, default="")
    safety_sheet_url = models.URLField(max_length=500, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["site", "usage"], name="uq_cleaning_product_habit_site_usage")]


class CleaningCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="cleaning_categories",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_category"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class CleaningProcedure(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="cleaning_procedures",
        default=settings.DEFAULT_ORGANIZATION_ID,
    )
    category = models.ForeignKey(
        CleaningCategory,
        on_delete=models.SET_NULL,
        related_name="procedures",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=200)
    steps = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_procedure"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class CleaningRoutine(models.Model):
    """One line of a category's cleaning protocol: what (procedure), how often, at what time.

    Every element of the category gets one plan per routine and per zone; changing a routine
    changes those plans (future tasks only), except where an element has its own exception.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(CleaningCategory, on_delete=models.CASCADE, related_name="routines")
    procedure = models.ForeignKey(
        CleaningProcedure,
        on_delete=models.SET_NULL,
        related_name="routines",
        blank=True,
        null=True,
    )
    cadence = models.CharField(max_length=32, choices=CleaningCadence.choices, default=CleaningCadence.DAILY)
    due_time = models.TimeField(default=datetime.time(22, 0))
    # Who does it and who checks it, by job and not by name (GBPH restaurateur, p. 18).
    executed_by = models.CharField(max_length=120, blank=True, default="")
    checked_by = models.CharField(max_length=120, blank=True, default="")
    # Where the proposed values come from (e.g. "GBPH 2015 p. 22"); empty when the chef wrote them.
    source_note = models.CharField(max_length=160, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_routine"
        ordering = ["sort_order", "created_at"]

    def __str__(self) -> str:
        return f"{self.category_id}:{self.cadence}"


class CleaningElement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="cleaning_elements")
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        CleaningCategory,
        on_delete=models.SET_NULL,
        related_name="elements",
        blank=True,
        null=True,
    )
    procedure = models.ForeignKey(
        CleaningProcedure,
        on_delete=models.SET_NULL,
        related_name="elements",
        blank=True,
        null=True,
    )
    is_global = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_element"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.site_id})"


class CleaningElementArea(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    element = models.ForeignKey(CleaningElement, on_delete=models.CASCADE, related_name="areas")
    sector_id = models.UUIDField()
    sector_name = models.CharField(max_length=160)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_element_area"
        ordering = ["sort_order", "sector_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["element", "sector_id"],
                name="uq_cleaning_element_area_element_sector",
            )
        ]

    def __str__(self) -> str:
        return f"{self.element_id}:{self.sector_name}"


class CleaningPlan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="cleaning_plans")
    element = models.ForeignKey(CleaningElement, on_delete=models.CASCADE, related_name="plans")
    # Set when the plan comes from the element's category protocol; empty for a plan made by hand.
    routine = models.ForeignKey(
        CleaningRoutine,
        on_delete=models.SET_NULL,
        related_name="plans",
        blank=True,
        null=True,
    )
    # What is done: the routine's procedure; for a plan made by hand, the element's own procedure.
    procedure = models.ForeignKey(
        CleaningProcedure,
        on_delete=models.SET_NULL,
        related_name="plans",
        blank=True,
        null=True,
    )
    # The element keeps its own time instead of the routine's (an exception).
    time_overridden = models.BooleanField(default=False)
    sector_id = models.UUIDField(blank=True, null=True)
    sector_name = models.CharField(max_length=160, blank=True, null=True)
    cadence = models.CharField(max_length=32, choices=CleaningCadence.choices, default=CleaningCadence.DAILY)
    due_time = models.TimeField()
    start_date = models.DateField()
    timezone = models.CharField(max_length=64, default="Europe/Paris")
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cleaning_plan"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["site", "cadence"], name="idx_cleaning_plan_site_cadence"),
        ]

    def __str__(self) -> str:
        return f"{self.site_id}:{self.element_id}:{self.cadence}"
