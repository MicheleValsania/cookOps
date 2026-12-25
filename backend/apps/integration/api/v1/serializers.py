import hashlib

from rest_framework import serializers

from apps.integration.services.cleaning_steps import (
    MAX_STEPS,
    MAX_TEXT,
    PRODUCT_TYPES,
    normalize_step,
    normalize_steps,
)
from apps.integration.services.vat import clean_payload_vat
from apps.integration.models import (
    CleaningCategory,
    CleaningElement,
    CleaningElementArea,
    CleaningPlan,
    CleaningProcedure,
    CleaningRoutine,
    DocumentExtraction,
    ExtractionStatus,
    IntegrationDocument,
    InvoiceConnector,
    TraceabilityReconciliationDecision,
)


class IntegrationDocumentSerializer(serializers.ModelSerializer):
    latest_extraction = serializers.SerializerMethodField()

    class Meta:
        model = IntegrationDocument
        fields = (
            "id",
            "site",
            "document_type",
            "source",
            "filename",
            "content_type",
            "file_size",
            "file",
            "storage_path",
            "status",
            "metadata",
            "content_sha256",
            "latest_extraction",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "content_sha256",
            "filename",
            "content_type",
            "file_size",
            "storage_path",
            "created_at",
            "updated_at",
        )

    def validate(self, attrs):
        source = attrs.get("source", "upload")
        request = self.context.get("request")
        site = attrs.get("site")
        if request and site and site.organization_id != request.user.organization_id:
            raise serializers.ValidationError({"site": "site not found."})
        if source == "upload" and not attrs.get("file"):
            raise serializers.ValidationError({"file": "file is required when source is upload."})
        return attrs

    def create(self, validated_data):
        file_obj = validated_data.get("file")
        if file_obj is not None:
            validated_data["filename"] = file_obj.name
            validated_data["content_type"] = getattr(file_obj, "content_type", None)
            validated_data["file_size"] = getattr(file_obj, "size", None)
            file_obj.seek(0)
            digest = hashlib.sha256()
            for chunk in file_obj.chunks():
                digest.update(chunk)
            metadata = validated_data.get("metadata") if isinstance(validated_data.get("metadata"), dict) else {}
            metadata = metadata.copy()
            metadata["file_sha256"] = digest.hexdigest()
            validated_data["metadata"] = metadata
            validated_data["content_sha256"] = metadata["file_sha256"]
            file_obj.seek(0)
        document = super().create(validated_data)
        if document.file:
            document.storage_path = document.file.name
            document.save(update_fields=["storage_path", "updated_at"])
        return document

    def get_latest_extraction(self, obj):
        extraction = obj.extractions.order_by("-created_at").first()
        if not extraction:
            return None
        return {
            "id": str(extraction.id),
            "extractor_name": extraction.extractor_name,
            "extractor_version": extraction.extractor_version,
            "status": extraction.status,
            "raw_payload": extraction.raw_payload,
            # Readings saved before the VAT rule (services/vat.py) are shown with the same rule applied.
            "normalized_payload": clean_payload_vat(extraction.normalized_payload),
            "confidence": str(extraction.confidence) if extraction.confidence is not None else None,
            "error_message": extraction.error_message,
            "created_at": extraction.created_at.isoformat(),
            "updated_at": extraction.updated_at.isoformat(),
        }


class DocumentExtractionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentExtraction
        fields = (
            "id",
            "document",
            "extractor_name",
            "extractor_version",
            "status",
            "raw_payload",
            "normalized_payload",
            "confidence",
            "error_message",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "document", "created_at", "updated_at")


class ExtractionIngestSerializer(serializers.Serializer):
    extraction_id = serializers.UUIDField()
    idempotency_key = serializers.CharField(max_length=255)
    target = serializers.ChoiceField(
        choices=("goods_receipt", "invoice"),
        required=False,
    )

    def validate(self, attrs):
        document = self.context["document"]
        extraction_id = attrs["extraction_id"]
        target = attrs.get("target") or document.document_type

        if target != document.document_type:
            raise serializers.ValidationError(
                {"target": "target must match document.document_type."}
            )

        try:
            extraction = document.extractions.get(pk=extraction_id)
        except DocumentExtraction.DoesNotExist as exc:
            raise serializers.ValidationError(
                {"extraction_id": "extraction_id does not belong to this document."}
            ) from exc

        if extraction.status != ExtractionStatus.SUCCEEDED:
            raise serializers.ValidationError(
                {"extraction_id": "Only succeeded extractions can be ingested."}
            )
        if not isinstance(extraction.normalized_payload, dict) or not extraction.normalized_payload:
            raise serializers.ValidationError(
                {"extraction_id": "normalized_payload must be a non-empty object."}
            )

        attrs["target"] = target
        attrs["extraction"] = extraction
        return attrs


class ClaudeExtractSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class DocumentReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("validated", "rejected"))
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    corrected_payload = serializers.JSONField(required=False)


class TracciaAssetImportSerializer(serializers.Serializer):
    site = serializers.UUIDField()
    limit = serializers.IntegerField(required=False, min_value=1, max_value=500, default=80)
    asset_type = serializers.ChoiceField(
        choices=("PHOTO_LABEL", "PHOTO_PRODUCT", "DELIVERY_NOTE", "INVOICE"),
        required=False,
        default="PHOTO_LABEL",
    )
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class DriveAssetImportSerializer(serializers.Serializer):
    site = serializers.UUIDField()
    limit = serializers.IntegerField(required=False, min_value=1, max_value=500, default=80)
    folder_id = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    document_type = serializers.ChoiceField(
        choices=("label_capture", "goods_receipt", "invoice"),
        required=False,
        default="label_capture",
    )
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class FicheSnapshotImportSerializer(serializers.Serializer):
    query = serializers.CharField(required=False, allow_blank=True, default="")
    limit = serializers.IntegerField(required=False, min_value=1, max_value=5000, default=500)
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="")
    refresh_existing = serializers.BooleanField(required=False, default=False)


class FicheSnapshotEnvelopeImportSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="")
    envelope = serializers.JSONField(required=False)
    refresh_existing = serializers.BooleanField(required=False, default=False)


class HaccpOcrValidationSerializer(serializers.Serializer):
    extraction_id = serializers.UUIDField(required=False)
    corrected_payload = serializers.JSONField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(choices=("pending", "validated", "rejected"), required=False, default="validated")


class HaccpScheduleSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    site = serializers.UUIDField()
    task_type = serializers.ChoiceField(choices=("label_print", "temperature_register", "cleaning"))
    title = serializers.CharField(max_length=255)
    area = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=128)
    sector = serializers.UUIDField(required=False, allow_null=True)
    cold_point = serializers.UUIDField(required=False, allow_null=True)
    sector_code = serializers.CharField(required=False, allow_blank=True, default="")
    sector_label = serializers.CharField(required=False, allow_blank=True, default="")
    cold_point_code = serializers.CharField(required=False, allow_blank=True, default="")
    cold_point_label = serializers.CharField(required=False, allow_blank=True, default="")
    equipment_type = serializers.ChoiceField(
        choices=("FRIDGE", "FREEZER", "COLD_ROOM", "OTHER"),
        required=False,
        allow_blank=True,
    )
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    recurrence_rule = serializers.JSONField(required=False)
    status = serializers.ChoiceField(choices=("planned", "done", "skipped", "cancelled"), required=False, default="planned")
    metadata = serializers.JSONField(required=False)


class HaccpSectorSerializer(serializers.Serializer):
    site = serializers.UUIDField(required=False)
    name = serializers.CharField(max_length=120, required=False)
    external_code = serializers.CharField(required=False, allow_blank=True, default="", max_length=64)
    sort_order = serializers.IntegerField(required=False, min_value=0)
    is_active = serializers.BooleanField(required=False)


class HaccpColdPointSerializer(serializers.Serializer):
    site = serializers.UUIDField(required=False)
    sector = serializers.UUIDField(required=False, allow_null=True)
    name = serializers.CharField(max_length=120, required=False)
    external_code = serializers.CharField(required=False, allow_blank=True, default="", max_length=64)
    equipment_type = serializers.ChoiceField(
        choices=("FRIDGE", "FREEZER", "COLD_ROOM", "OTHER"),
        required=False,
        allow_blank=True,
    )
    sort_order = serializers.IntegerField(required=False, min_value=0)
    min_temp_celsius = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True)
    max_temp_celsius = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)


class HaccpLabelProfileSerializer(serializers.Serializer):
    site = serializers.UUIDField()
    name = serializers.CharField(max_length=255)
    category = serializers.CharField(required=False, allow_blank=True, default="", max_length=120)
    template_type = serializers.ChoiceField(
        choices=("PREPARATION", "RAW_MATERIAL", "TRANSFORMATION", "VACUUM", "FREEZE", "THAW", "OPENING", "TAKEAWAY")
    )
    shelf_life_value = serializers.IntegerField(required=False, allow_null=True)
    shelf_life_unit = serializers.ChoiceField(choices=("hours", "days", "months"), required=False, default="days")
    packaging = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    storage_hint = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    allergens_text = serializers.CharField(required=False, allow_blank=True, default="")
    # No default: a partial update without them leaves them as they are.
    creates_production_lot = serializers.BooleanField(required=False)
    supplier_product = serializers.UUIDField(required=False, allow_null=True)
    fiche_product = serializers.UUIDField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)


class HaccpLabelSessionSerializer(serializers.Serializer):
    site = serializers.UUIDField()
    profile_id = serializers.UUIDField()
    planned_schedule_id = serializers.UUIDField(required=False, allow_null=True)
    source_lot_code = serializers.CharField(required=False, allow_blank=True, default="", max_length=128)
    quantity = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=("planned", "done", "cancelled"), required=False, default="planned")
    produced_at = serializers.DateTimeField(required=False)
    label_name = serializers.CharField(required=False, allow_blank=True, max_length=160)
    origin_lot_codes = serializers.ListField(child=serializers.CharField(max_length=64), required=False, max_length=30)


class CleaningRoutineSerializer(serializers.ModelSerializer):
    class Meta:
        model = CleaningRoutine
        fields = (
            "id",
            "category",
            "procedure",
            "cadence",
            "due_time",
            "executed_by",
            "checked_by",
            "source_note",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        request = self.context.get("request")
        if not request:
            return attrs
        organization_id = request.user.organization_id
        category = attrs.get("category") or getattr(self.instance, "category", None)
        procedure = attrs.get("procedure")
        if not category or category.organization_id != organization_id:
            raise serializers.ValidationError({"category": "category not found."})
        if self.instance and "category" in attrs and attrs["category"].id != self.instance.category_id:
            raise serializers.ValidationError({"category": "a routine cannot move to another category."})
        if procedure and procedure.organization_id != organization_id:
            raise serializers.ValidationError({"procedure": "procedure not found."})
        return attrs


class CleaningCategorySerializer(serializers.ModelSerializer):
    routines = CleaningRoutineSerializer(many=True, read_only=True)

    class Meta:
        model = CleaningCategory
        fields = ("id", "name", "description", "is_active", "routines", "created_at", "updated_at")
        read_only_fields = ("id", "routines", "created_at", "updated_at")


class CleaningProcedureSerializer(serializers.ModelSerializer):
    class Meta:
        model = CleaningProcedure
        fields = ("id", "category", "name", "steps", "notes", "is_active", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_steps(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("steps must be a list.")
        if len(value) > MAX_STEPS:
            raise serializers.ValidationError(f"At most {MAX_STEPS} steps.")
        steps = []
        for raw in value:
            if not isinstance(raw, (str, dict)):
                raise serializers.ValidationError("Each step is a text or an object with text and product_type.")
            step = normalize_step(raw)
            if not step:
                continue
            if len(step["text"]) > MAX_TEXT:
                raise serializers.ValidationError(f"A step is at most {MAX_TEXT} characters.")
            if step["product_type"] and step["product_type"] not in PRODUCT_TYPES:
                raise serializers.ValidationError(f"Unknown product type: {step['product_type']}.")
            steps.append(step)
        return steps

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["steps"] = normalize_steps(instance.steps)
        return data

    def validate(self, attrs):
        request = self.context.get("request")
        category = attrs.get("category")
        if request and category and category.organization_id != request.user.organization_id:
            raise serializers.ValidationError({"category": "category not found."})
        return attrs


class CleaningElementAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = CleaningElementArea
        fields = ("id", "sector_id", "sector_name", "sort_order", "is_active")
        read_only_fields = ("id",)


class CleaningElementSerializer(serializers.ModelSerializer):
    areas = CleaningElementAreaSerializer(many=True, required=False)

    class Meta:
        model = CleaningElement
        fields = (
            "id",
            "site",
            "name",
            "category",
            "procedure",
            "is_global",
            "is_active",
            "metadata",
            "areas",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        request = self.context.get("request")
        if not request:
            return attrs
        organization_id = request.user.organization_id
        site = attrs.get("site") or getattr(self.instance, "site", None)
        category = attrs.get("category")
        procedure = attrs.get("procedure")
        if not site or site.organization_id != organization_id:
            raise serializers.ValidationError({"site": "site not found."})
        if category and category.organization_id != organization_id:
            raise serializers.ValidationError({"category": "category not found."})
        if procedure and procedure.organization_id != organization_id:
            raise serializers.ValidationError({"procedure": "procedure not found."})
        return attrs

    def create(self, validated_data):
        areas_data = validated_data.pop("areas", [])
        element = super().create(validated_data)
        self._sync_areas(element, areas_data)
        return element

    def update(self, instance, validated_data):
        areas_data = validated_data.pop("areas", None)
        element = super().update(instance, validated_data)
        if areas_data is not None:
            self._sync_areas(element, areas_data)
        return element

    def _sync_areas(self, element: CleaningElement, areas_data: list[dict]):
        incoming = []
        for raw in areas_data:
            sector_id = raw.get("sector_id")
            sector_name = str(raw.get("sector_name") or "").strip()
            if not sector_id or not sector_name:
                continue
            incoming.append(
                {
                    "sector_id": sector_id,
                    "sector_name": sector_name,
                    "sort_order": int(raw.get("sort_order") or 0),
                    "is_active": bool(raw.get("is_active", True)),
                }
            )
        # Replace strategy for simplicity
        element.areas.all().delete()
        CleaningElementArea.objects.bulk_create(
            [CleaningElementArea(element=element, **row) for row in incoming]
        )


class CleaningPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = CleaningPlan
        fields = (
            "id",
            "site",
            "element",
            "routine",
            "procedure",
            "time_overridden",
            "sector_id",
            "sector_name",
            "cadence",
            "due_time",
            "start_date",
            "timezone",
            "is_active",
            "metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "routine", "time_overridden", "created_at", "updated_at")

    def validate(self, attrs):
        request = self.context.get("request")
        if not request:
            return attrs
        organization_id = request.user.organization_id
        site = attrs.get("site") or getattr(self.instance, "site", None)
        element = attrs.get("element") or getattr(self.instance, "element", None)
        if not site or site.organization_id != organization_id:
            raise serializers.ValidationError({"site": "site not found."})
        if not element or element.site.organization_id != organization_id:
            raise serializers.ValidationError({"element": "element not found."})
        if element.site_id != site.id:
            raise serializers.ValidationError({"element": "element must belong to the selected site."})
        procedure = attrs.get("procedure")
        if procedure and procedure.organization_id != organization_id:
            raise serializers.ValidationError({"procedure": "procedure not found."})
        if self.instance and self.instance.routine_id:
            # A plan from the category protocol: the element may only switch it off or keep its own time.
            locked = set(attrs) - {"is_active", "due_time"}
            if locked:
                raise serializers.ValidationError(
                    {"detail": "This plan follows its category protocol: change the category instead.", "fields": sorted(locked)}
                )
        return attrs


class CleaningPlanGenerateSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField()
    horizon_days = serializers.IntegerField(required=False, min_value=1, max_value=365, default=60)


class CleaningBatchCompleteSerializer(serializers.Serializer):
    """Office validation of cleaning tasks: one zone at a time, always signed and explained."""

    site = serializers.UUIDField()
    schedule_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=200)
    validated_by = serializers.CharField(max_length=120, trim_whitespace=True)
    note = serializers.CharField(max_length=500, trim_whitespace=True)


class TraceabilityReconciliationDecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TraceabilityReconciliationDecision
        fields = (
            "id",
            "site",
            "event_id",
            "decision_status",
            "notes",
            "linked_document",
            "linked_match",
            "metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class InvoiceConnectorSerializer(serializers.ModelSerializer):
    """Settings and last run of a connector. The secret itself is never read nor returned."""

    secret_configured = serializers.SerializerMethodField()
    inbound_address = serializers.SerializerMethodField()
    site_name = serializers.CharField(source="site.name", read_only=True)

    class Meta:
        model = InvoiceConnector
        fields = (
            "id",
            "site",
            "site_name",
            "kind",
            "name",
            "enabled",
            "document_type",
            "config",
            "secret_env",
            "secret_configured",
            "inbound_address",
            "last_run_at",
            "last_status",
            "last_result",
            "last_error",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "site_name",
            "secret_configured",
            "inbound_address",
            "last_run_at",
            "last_status",
            "last_result",
            "last_error",
            "created_at",
            "updated_at",
        )

    def get_inbound_address(self, obj) -> str:
        from apps.integration.services.invoice_connectors import inbound_address

        return inbound_address(obj)

    def get_secret_configured(self, obj) -> bool:
        from apps.integration.connectors.base import ConnectorError, secret_from_env
        from apps.integration.services.invoice_connectors import connector_class

        try:
            if not connector_class(obj.kind).needs_secret:
                return True
        except ValueError:
            return False
        try:
            secret_from_env(obj.secret_env)
        except ConnectorError:
            return False
        return True

    def validate(self, attrs):
        from apps.integration.connectors.base import SECRET_ENV_PREFIX
        from apps.integration.services.invoice_connectors import connector_class

        request = self.context.get("request")
        site = attrs.get("site") or getattr(self.instance, "site", None)
        if request and site and site.organization_id != request.user.organization_id:
            raise serializers.ValidationError({"site": "site not found."})
        kind = attrs.get("kind") or getattr(self.instance, "kind", "")
        if self.instance is not None and "kind" in attrs and attrs["kind"] != self.instance.kind:
            raise serializers.ValidationError({"kind": "Il tipo di un connettore non si cambia: creane uno nuovo."})
        try:
            cls = connector_class(kind)
        except ValueError as exc:
            raise serializers.ValidationError({"kind": str(exc)}) from exc
        config = attrs.get("config", getattr(self.instance, "config", {}))
        try:
            attrs["config"] = cls.clean_config(config)
        except ValueError as exc:
            raise serializers.ValidationError({"config": str(exc)}) from exc
        if not cls.needs_secret:
            attrs["secret_env"] = ""
            return attrs
        secret_env = str(attrs.get("secret_env", getattr(self.instance, "secret_env", "")) or "").strip()
        if not secret_env.startswith(SECRET_ENV_PREFIX) or not secret_env.replace("_", "").isalnum() or not secret_env.isupper():
            raise serializers.ValidationError(
                {"secret_env": f"Nome della variabile Railway che contiene la password: deve iniziare con {SECRET_ENV_PREFIX}."}
            )
        attrs["secret_env"] = secret_env
        return attrs

    def create(self, validated_data):
        from apps.integration.models import ConnectorKind
        from apps.integration.services.invoice_connectors import assign_new_inbound_address

        connector = super().create(validated_data)
        if connector.kind == ConnectorKind.INBOUND_EMAIL:
            assign_new_inbound_address(connector)
        return connector

    def update(self, instance, validated_data):
        # Another mailbox or folder: the saved position no longer means anything.
        old = instance.config if isinstance(instance.config, dict) else {}
        new = validated_data.get("config", old)
        if any(str(old.get(key)) != str(new.get(key)) for key in ("host", "username", "folder")) or (
            "site" in validated_data and validated_data["site"] != instance.site
        ):
            instance.cursor = {}
        return super().update(instance, validated_data)



class HaccpLabelPrinterSerializer(serializers.Serializer):
    """Label roll of a site: width 19–63 mm (TD-2 media), height 15–150 mm; printer on the local network."""

    site = serializers.UUIDField()
    label_width_mm = serializers.IntegerField(min_value=19, max_value=63)
    label_height_mm = serializers.IntegerField(min_value=15, max_value=150)
    printer_host = serializers.RegexField(r"^[A-Za-z0-9.\-]*$", max_length=255, required=False, allow_blank=True)
    printer_port = serializers.IntegerField(min_value=1, max_value=65535, required=False, default=9100)
