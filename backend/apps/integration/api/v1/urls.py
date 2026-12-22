from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.integration.api.v1.haccp_views import (
    HaccpColdPointDetailView,
    HaccpColdPointSyncView,
    HaccpColdPointListView,
    HaccpLabelProfileDetailView,
    HaccpLabelProfileListCreateView,
    HaccpLabelPrinterView,
    HaccpLabelSessionListCreateView,
    HaccpLifecycleEventListView,
    HaccpOcrQueueView,
    HaccpOcrValidateView,
    HaccpSiteSyncView,
    HaccpSectorDetailView,
    HaccpSectorListView,
    HaccpSectorSyncView,
    HaccpTemperatureReadingListView,
    HaccpTracciaReconciliationOverviewView,
    HaccpScheduleDetailView,
    HaccpNonConformityDetailView,
    HaccpControlPointDetailView,
    HaccpControlPointListView,
    HaccpControlRecordListView,
    HaccpNonConformityListView,
    HaccpScheduleListCreateView,
)
from apps.integration.api.v1.connector_views import (
    InvoiceConnectorDetailView,
    InvoiceConnectorListCreateView,
    InvoiceConnectorRegenerateAddressView,
    InvoiceConnectorRunView,
)
from apps.integration.api.v1.inbound_email_views import inbound_email_webhook, resend_inbound_webhook
from apps.traccia.freeze_views import FreezeCycleEndView, FreezeRegisterView
from apps.traccia.lot_views import (
    LotBlockView,
    LotCloseView,
    LotDateCorrectionView,
    LotRecallView,
    LotRegisterView,
    LotReopenView,
    LotShellfishView,
    LotsInUseView,
    LotUsageView,
)

# Reception check: kitchen data read in process (no proxy), see apps/traccia/reception_check.py.
from apps.traccia.reception_check_views import (
    ReceptionCheckLineResolutionView,
    ReceptionCheckListView,
    ReceptionCheckLotDecisionView,
)
from apps.integration.api.v1.fiches_link_views import FichesProductLinksView, FichesSupplierLinksView
from apps.integration.api.v1.cleaning_views import (
    CleaningBatchCompleteView,
    CleaningCategoryDetailView,
    CleaningCategoryListCreateView,
    CleaningElementDetailView,
    CleaningElementListCreateView,
    CleaningPlanDetailView,
    CleaningPlanGenerateView,
    CleaningPlanListCreateView,
    CleaningProcedureDetailView,
    CleaningProcedureListCreateView,
    CleaningProductHabitView,
    CleaningRoutineDetailView,
    CleaningRoutineListCreateView,
)
from apps.integration.api.v1.views import (
    DriveAssetImportView,
    ImportBatchDetailView,
    DocumentClaudeExtractView,
    DocumentExtractionViewSet,
    DocumentFileView,
    DocumentIngestViewSet,
    TraceabilityReconciliationDecisionListCreateView,
    DocumentReviewView,
    FicheSnapshotEnvelopeImportView,
    FicheSnapshotImportView,
    FicheRecipeTitleListView,
    IntegrationDocumentViewSet,
    TracciaAssetImportView,
)


router = DefaultRouter()
router.register("integration/documents", IntegrationDocumentViewSet, basename="integration-document")

urlpatterns = [
    path("integration/inbound-email/", inbound_email_webhook, name="integration-inbound-email"),
    path("integration/inbound-email/resend/", resend_inbound_webhook, name="integration-inbound-email-resend"),
    path(
        "integration/connectors/<uuid:connector_id>/regenerate-address/",
        InvoiceConnectorRegenerateAddressView.as_view(),
        name="integration-connector-regenerate-address",
    ),
    path("integration/connectors/", InvoiceConnectorListCreateView.as_view(), name="integration-connectors"),
    path(
        "integration/connectors/<uuid:connector_id>/",
        InvoiceConnectorDetailView.as_view(),
        name="integration-connector-detail",
    ),
    path(
        "integration/connectors/<uuid:connector_id>/run/",
        InvoiceConnectorRunView.as_view(),
        name="integration-connector-run",
    ),
    path(
        "integration/fiches/snapshots/import/",
        FicheSnapshotImportView.as_view(),
        name="integration-fiches-snapshot-import",
    ),
    path(
        "integration/fiches/snapshots/import-envelope/",
        FicheSnapshotEnvelopeImportView.as_view(),
        name="integration-fiches-snapshot-envelope-import",
    ),
    path(
        "integration/fiches/product-links/",
        FichesProductLinksView.as_view(),
        name="integration-fiches-product-links",
    ),
    path(
        "integration/fiches/supplier-links/",
        FichesSupplierLinksView.as_view(),
        name="integration-fiches-supplier-links",
    ),
    path(
        "integration/fiches/recipe-titles/",
        FicheRecipeTitleListView.as_view(),
        name="integration-fiches-recipe-titles",
    ),
    path(
        "integration/traccia-assets/import/",
        TracciaAssetImportView.as_view(),
        name="integration-traccia-asset-import",
    ),
    path(
        "integration/drive-assets/import/",
        DriveAssetImportView.as_view(),
        name="integration-drive-asset-import",
    ),
    path(
        "integration/import-batches/<uuid:batch_id>/",
        ImportBatchDetailView.as_view(),
        name="integration-import-batch-detail",
    ),
    path(
        "integration/documents/<uuid:document_id>/file/",
        DocumentFileView.as_view(),
        name="integration-document-file",
    ),
    path(
        "integration/documents/<uuid:document_id>/extractions/",
        DocumentExtractionViewSet.as_view({"post": "create"}),
        name="integration-document-extraction-create",
    ),
    path(
        "integration/documents/<uuid:document_id>/ingest/",
        DocumentIngestViewSet.as_view({"post": "create"}),
        name="integration-document-ingest-create",
    ),
    path(
        "integration/documents/<uuid:document_id>/extract-claude/",
        DocumentClaudeExtractView.as_view(),
        name="integration-document-claude-extract",
    ),
    path(
        "integration/documents/<uuid:document_id>/review/",
        DocumentReviewView.as_view(),
        name="integration-document-review",
    ),
    path(
        "integration/reconciliation-decisions/",
        TraceabilityReconciliationDecisionListCreateView.as_view(),
        name="integration-traceability-reconciliation-decision-list-create",
    ),
    path(
        "haccp/traccia/ocr-queue/",
        HaccpOcrQueueView.as_view(),
        name="haccp-traccia-ocr-queue",
    ),
    path(
        "haccp/traccia/ocr-queue/<uuid:document_id>/validate/",
        HaccpOcrValidateView.as_view(),
        name="haccp-traccia-ocr-validate",
    ),
    path(
        "haccp/traccia/lifecycle/",
        HaccpLifecycleEventListView.as_view(),
        name="haccp-traccia-lifecycle-list",
    ),
    path(
        "haccp/traccia/sectors/",
        HaccpSectorListView.as_view(),
        name="haccp-traccia-sector-list",
    ),
    path(
        "haccp/traccia/sectors/<uuid:sector_id>/",
        HaccpSectorDetailView.as_view(),
        name="haccp-traccia-sector-detail",
    ),
    path(
        "haccp/traccia/sites/sync/",
        HaccpSiteSyncView.as_view(),
        name="haccp-traccia-site-sync",
    ),
    path(
        "haccp/traccia/sectors/sync/",
        HaccpSectorSyncView.as_view(),
        name="haccp-traccia-sector-sync",
    ),
    path(
        "haccp/traccia/cold-points/",
        HaccpColdPointListView.as_view(),
        name="haccp-traccia-cold-point-list",
    ),
    path(
        "haccp/traccia/cold-points/<uuid:point_id>/",
        HaccpColdPointDetailView.as_view(),
        name="haccp-traccia-cold-point-detail",
    ),
    path(
        "haccp/traccia/cold-points/sync/",
        HaccpColdPointSyncView.as_view(),
        name="haccp-traccia-cold-point-sync",
    ),
    path(
        "haccp/traccia/temperature-readings/",
        HaccpTemperatureReadingListView.as_view(),
        name="haccp-traccia-temperature-reading-list",
    ),
    path(
        "haccp/traccia/reconciliation-overview/",
        HaccpTracciaReconciliationOverviewView.as_view(),
        name="haccp-traccia-reconciliation-overview",
    ),
    path(
        "haccp/schedules/",
        HaccpScheduleListCreateView.as_view(),
        name="haccp-schedule-list-create",
    ),
    path(
        "haccp/schedules/<uuid:schedule_id>/",
        HaccpScheduleDetailView.as_view(),
        name="haccp-schedule-detail",
    ),
    path("haccp/non-conformities/", HaccpNonConformityListView.as_view(), name="haccp-non-conformity-list"),
    path("haccp/control-points/", HaccpControlPointListView.as_view(), name="haccp-control-point-list"),
    path("haccp/control-points/<uuid:point_id>/", HaccpControlPointDetailView.as_view(), name="haccp-control-point-detail"),
    path("haccp/controls/", HaccpControlRecordListView.as_view(), name="haccp-control-list"),
    path(
        "haccp/non-conformities/<uuid:nc_id>/",
        HaccpNonConformityDetailView.as_view(),
        name="haccp-non-conformity-detail",
    ),
    path(
        "haccp/cleaning/sites/<uuid:site_id>/product-habits/",
        CleaningProductHabitView.as_view(),
        name="haccp-cleaning-product-habits",
    ),
    path(
        "haccp/cleaning/categories/",
        CleaningCategoryListCreateView.as_view(),
        name="haccp-cleaning-category-list-create",
    ),
    path(
        "haccp/cleaning/categories/<uuid:category_id>/",
        CleaningCategoryDetailView.as_view(),
        name="haccp-cleaning-category-detail",
    ),
    path(
        "haccp/cleaning/procedures/",
        CleaningProcedureListCreateView.as_view(),
        name="haccp-cleaning-procedure-list-create",
    ),
    path(
        "haccp/cleaning/procedures/<uuid:procedure_id>/",
        CleaningProcedureDetailView.as_view(),
        name="haccp-cleaning-procedure-detail",
    ),
    path(
        "haccp/cleaning/routines/",
        CleaningRoutineListCreateView.as_view(),
        name="haccp-cleaning-routine-list-create",
    ),
    path(
        "haccp/cleaning/routines/<uuid:routine_id>/",
        CleaningRoutineDetailView.as_view(),
        name="haccp-cleaning-routine-detail",
    ),
    path(
        "haccp/cleaning/elements/",
        CleaningElementListCreateView.as_view(),
        name="haccp-cleaning-element-list-create",
    ),
    path(
        "haccp/cleaning/elements/<uuid:element_id>/",
        CleaningElementDetailView.as_view(),
        name="haccp-cleaning-element-detail",
    ),
    path(
        "haccp/cleaning/plans/",
        CleaningPlanListCreateView.as_view(),
        name="haccp-cleaning-plan-list-create",
    ),
    path(
        "haccp/cleaning/plans/<uuid:plan_id>/",
        CleaningPlanDetailView.as_view(),
        name="haccp-cleaning-plan-detail",
    ),
    path(
        "haccp/cleaning/plans/generate/",
        CleaningPlanGenerateView.as_view(),
        name="haccp-cleaning-plan-generate",
    ),
    path(
        "haccp/cleaning/schedules/complete/",
        CleaningBatchCompleteView.as_view(),
        name="haccp-cleaning-schedule-complete",
    ),
    path(
        "haccp/label-profiles/",
        HaccpLabelProfileListCreateView.as_view(),
        name="haccp-label-profile-list-create",
    ),
    path(
        "haccp/label-profiles/<uuid:profile_id>/",
        HaccpLabelProfileDetailView.as_view(),
        name="haccp-label-profile-detail",
    ),
    path("haccp/label-printer/", HaccpLabelPrinterView.as_view(), name="haccp-label-printer"),
    path("haccp/reception-checks/", ReceptionCheckListView.as_view(), name="haccp-reception-check-list"),
    path("haccp/reception-checks/lots/<uuid:lot_id>/", ReceptionCheckLotDecisionView.as_view(), name="haccp-reception-check-lot"),
    path("haccp/reception-checks/lines/<uuid:line_id>/", ReceptionCheckLineResolutionView.as_view(), name="haccp-reception-check-line"),
    path("haccp/lots/<uuid:lot_id>/usage/", LotUsageView.as_view(), name="haccp-lot-usage"),
    path("haccp/freeze-cycles/", FreezeRegisterView.as_view(), name="haccp-freeze-register"),
    path("haccp/freeze-cycles/<uuid:job_id>/", FreezeCycleEndView.as_view(), name="haccp-freeze-cycle-end"),
    path("haccp/lots/<uuid:lot_id>/close/", LotCloseView.as_view(), name="haccp-lot-close"),
    path("haccp/lots/<uuid:lot_id>/reopen/", LotReopenView.as_view(), name="haccp-lot-reopen"),
    path("haccp/lots/<uuid:lot_id>/date/", LotDateCorrectionView.as_view(), name="haccp-lot-date"),
    path("haccp/lots/<uuid:lot_id>/block/", LotBlockView.as_view(), name="haccp-lot-block"),
    path("haccp/lots/<uuid:lot_id>/shellfish/", LotShellfishView.as_view(), name="haccp-lot-shellfish"),
    path("haccp/lots/<uuid:lot_id>/recall/", LotRecallView.as_view(), name="haccp-lot-recall"),
    path("haccp/lot-register/", LotRegisterView.as_view(), name="haccp-lot-register"),
    path("haccp/lots-in-use/", LotsInUseView.as_view(), name="haccp-lots-in-use"),
    path(
        "haccp/label-sessions/",
        HaccpLabelSessionListCreateView.as_view(),
        name="haccp-label-session-list-create",
    ),
]

urlpatterns += router.urls
