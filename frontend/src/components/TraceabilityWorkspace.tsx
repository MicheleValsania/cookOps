import { useEffect, useState } from "react";
import { Panel } from "./Panel";

type TraceabilityQueueItem = {
  document_id: string;
  filename: string;
  document_type: "goods_receipt" | "invoice" | "label_capture";
  document_status: string;
  validation_status: string;
  validation_notes?: string;
  extraction?: {
    confidence?: string | null;
    status?: string | null;
    normalized_payload?: Record<string, unknown>;
  } | null;
};

type TraceabilityLifecycleEvent = {
  event_id: string;
  happened_at: string;
  event_type: string;
  product_label: string;
  qty_value: string;
  qty_unit: string;
  lot?: {
    internal_lot_code?: string | null;
    supplier_lot_code?: string | null;
  } | null;
};

type TraceabilityReconciliationOverview = {
  summary: {
    reconciled_events: number;
    goods_receipt_only_events: number;
    invoice_only_events: number;
    missing_events: number;
    documents_found_events: number;
  };
  results: Array<{
    event_id: string;
    happened_at: string;
    product_label: string;
    reconcile_status: "reconciled" | "documents_found" | "goods_receipt_only" | "invoice_only" | "missing";
    alerts: string[];
    lot?: {
      internal_lot_code?: string | null;
      supplier_lot_code?: string | null;
    } | null;
  }>;
} | null;

type TraceabilityImportSummary = {
  created_count: number;
  skipped_existing: number;
  skipped_invalid: number;
  error_count: number;
  extracted_count: number;
};

type Props = {
  siteId: string;
  isLoading: boolean;
  isSaving: boolean;
  queue: TraceabilityQueueItem[];
  lifecycleEvents: TraceabilityLifecycleEvent[];
  reconciliationOverview: TraceabilityReconciliationOverview;
  selectedQueueItem: TraceabilityQueueItem | null;
  selectedDocumentId: string;
  selectedDocumentUrl: string;
  selectedDocumentContentType?: string | null;
  setSelectedDocumentId: (value: string) => void;
  onImportAssets: () => void | Promise<void>;
  onRefresh: () => void;
  onExtractDocument: (documentId: string) => void | Promise<void>;
  onValidateDocument: (
    documentId: string,
    statusValue: "validated" | "rejected",
    correctedPayload?: Record<string, unknown>,
    notes?: string
  ) => void;
  onDeleteDocument: (documentId: string) => void | Promise<void>;
  onOpenReconciliation: () => void;
  importSummary: TraceabilityImportSummary | null;
  importStatus: string;
  t: (key: string, vars?: Record<string, string | number>) => string;
};

function pickField(payload: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const value = String(payload[key] ?? "").trim();
    if (value) return value;
  }
  return "-";
}

function formatValidationStatus(value: string, t: (key: string) => string): string {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized === "validated") return t("trace.status.validated");
  if (normalized === "rejected") return t("trace.status.rejected");
  if (normalized === "pending_review") return t("report.status.pending");
  if (normalized === "failed") return t("trace.status.failed");
  return normalized || "-";
}

export function TraceabilityWorkspace(props: Props) {
  const {
    siteId,
    isLoading,
    isSaving,
    queue,
    lifecycleEvents,
    reconciliationOverview,
    selectedQueueItem,
    selectedDocumentId,
    selectedDocumentUrl,
    selectedDocumentContentType,
    setSelectedDocumentId,
    onImportAssets,
    onRefresh,
    onExtractDocument,
    onValidateDocument,
    onDeleteDocument,
    onOpenReconciliation,
    importSummary,
    importStatus,
    t,
  } = props;
  const [isZoomOpen, setIsZoomOpen] = useState(false);
  const [zoomLevel, setZoomLevel] = useState(1);
  const [editPayload, setEditPayload] = useState<Record<string, string>>({});
  const [reviewNotes, setReviewNotes] = useState("");

  const extractedCount = queue.filter((item) => String(item.extraction?.status || "").trim() === "succeeded").length;
  const pendingCount = queue.filter((item) => {
    const status = String(item.validation_status || "").trim().toLowerCase();
    return status === "pending" || status === "pending_review";
  }).length;
  const failedCount = queue.filter((item) => String(item.extraction?.status || "").trim() === "failed").length;
  const payload = (selectedQueueItem?.extraction?.normalized_payload ?? {}) as Record<string, unknown>;
  const isImagePreview =
    String(selectedDocumentContentType || "").toLowerCase().startsWith("image/")
    || /\.(png|jpe?g|gif|webp)$/i.test(String(selectedQueueItem?.filename || ""));
  const canConfirm = selectedQueueItem?.validation_status !== "validated";
  const canReject = selectedQueueItem?.validation_status !== "rejected";

  useEffect(() => {
    setEditPayload({});
    setReviewNotes(String(selectedQueueItem?.validation_notes ?? ""));
  }, [selectedQueueItem?.document_id]);

  function readEditableField(key: string, fallbackKeys: string[]) {
    const localValue = String(editPayload[key] ?? "").trim();
    if (localValue) return localValue;
    return pickField(payload, fallbackKeys) === "-" ? "" : pickField(payload, fallbackKeys);
  }

  function buildCorrectedPayload() {
    return {
      ...payload,
      product_guess: readEditableField("product_guess", ["product_guess", "product_name", "label"]) || null,
      supplier_name: readEditableField("supplier_name", ["supplier_name", "supplier", "vendor_name"]) || null,
      origin_lot_code: readEditableField("origin_lot_code", ["origin_lot_code", "source_lot_code", "lot_origin"]) || null,
      supplier_lot_code: readEditableField("supplier_lot_code", ["supplier_lot_code", "lot_code", "lot"]) || null,
      production_date: readEditableField("production_date", ["production_date", "manufactured_at", "packed_at"]) || null,
      dlc_date: readEditableField("dlc_date", ["dlc_date", "expiry_date", "best_before_date"]) || null,
      weight_value: readEditableField("weight_value", ["weight_value"]) || null,
      weight_unit: readEditableField("weight_unit", ["weight_unit"]) || null,
      packaging: readEditableField("packaging", ["packaging"]) || null,
      storage_hint: readEditableField("storage_hint", ["storage_hint", "storage"]) || null,
      notes: readEditableField("notes", ["notes"]) || null,
    };
  }

  return (
    <div className="grid grid-single">
      {!siteId ? (
        <section className="panel">
          <p className="muted">{t("validation.selectSite")}</p>
        </section>
      ) : (
        <>
          <section className="panel traceability-toolbar-panel">
            <div className="traceability-toolbar">
              <div className="entry-actions no-print">
                <button type="button" onClick={() => void onImportAssets()} disabled={!siteId || isLoading || isSaving}>
                  {isSaving ? t("action.loading") : t("trace.importDrive")}
                </button>
                <button type="button" onClick={onRefresh} disabled={!siteId || isLoading}>
                  {isLoading ? t("action.loading") : t("suppliers.refreshList")}
                </button>
                <button type="button" onClick={onOpenReconciliation} disabled={!siteId}>
                  {t("trace.openReconciliation")}
                </button>
              </div>
            </div>
          </section>

          <div className="grid">
            <Panel id="trace.foto" t={t} title={t("trace.photos")}>
              {queue.length === 0 ? (
                <p className="muted">{t("trace.noPhotos")}</p>
              ) : (
                <div className="sheet-wrap">
                  <table className="sheet-table">
                    <thead>
                      <tr>
                        <th>{t("common.photo")}</th>
                        <th>{t("common.ocr")}</th>
                        <th>{t("common.validation")}</th>
                        <th title={t("common.confidence")}>{t("common.confidenceShort")}</th>
                        <th>{t("common.action")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {queue.slice(0, 40).map((row) => (
                        <tr
                          key={row.document_id}
                          className={row.document_id === selectedDocumentId ? "traceability-row--active" : undefined}
                        >
                          <td><strong>{row.filename}</strong></td>
                          <td>{String(row.extraction?.status || row.document_status || "-")}</td>
                          <td>{formatValidationStatus(row.validation_status, t)}</td>
                          <td>{row.extraction?.confidence || "-"}</td>
                          <td>
                            <div className="entry-actions">
                              <button type="button" onClick={() => setSelectedDocumentId(row.document_id)}>{t("common.open")}</button>
                              <button type="button" onClick={() => void onExtractDocument(row.document_id)}>{t("trace.extract")}</button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel
              id="trace.dettaglio"
              t={t}
              title={t("trace.detail")}
              actions={
                <>
                {selectedQueueItem ? (
                  <div className="entry-actions no-print">
                    <button type="button" onClick={() => void onExtractDocument(selectedQueueItem.document_id)}>{t("trace.rerunOcr")}</button>
                    {isImagePreview ? <button type="button" onClick={() => setIsZoomOpen(true)}>{t("common.zoom")}</button> : null}
                    <button type="button" onClick={() => onValidateDocument(selectedQueueItem.document_id, "validated", buildCorrectedPayload(), reviewNotes)} disabled={!canConfirm}>{t("common.confirm")}</button>
                    <button type="button" className="warning-btn" onClick={() => onValidateDocument(selectedQueueItem.document_id, "rejected", undefined, reviewNotes)} disabled={!canReject}>{t("common.reject")}</button>
                    <button type="button" className="danger-btn" onClick={() => void onDeleteDocument(selectedQueueItem.document_id)}>{t("action.delete")}</button>
                  </div>
                ) : null}
                </>
              }
            >
              {!selectedQueueItem ? (
                <p className="muted">{t("trace.selectPhoto")}</p>
              ) : (
                <>
                  <div className="traceability-preview">
                    {selectedDocumentUrl ? (
                      isImagePreview ? (
                        <img className="traceability-image" src={selectedDocumentUrl} alt={selectedQueueItem.filename} />
                      ) : (
                        <iframe className="doc-frame" src={selectedDocumentUrl} title={selectedQueueItem.filename} />
                      )
                    ) : (
                      <p className="muted">{t("common.previewUnavailable")}</p>
                    )}
                  </div>
                  <div className="doc-preview">
                    <div className="doc-preview__grid">
                      <div>
                        <span>{t("table.product")}</span>
                        <input value={readEditableField("product_guess", ["product_guess", "product_name", "label"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, product_guess: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("table.supplier")}</span>
                        <input value={readEditableField("supplier_name", ["supplier_name", "supplier", "vendor_name"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, supplier_name: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.originLot")}</span>
                        <input value={readEditableField("origin_lot_code", ["origin_lot_code", "source_lot_code", "lot_origin"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, origin_lot_code: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.supplierLot")}</span>
                        <input value={readEditableField("supplier_lot_code", ["supplier_lot_code", "lot_code", "lot"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, supplier_lot_code: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("nav.area.production")}</span>
                        <input value={readEditableField("production_date", ["production_date", "manufactured_at", "packed_at"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, production_date: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.dlc")}</span>
                        <input value={readEditableField("dlc_date", ["dlc_date", "expiry_date", "best_before_date"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, dlc_date: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.weight")}</span>
                        <input value={readEditableField("weight_value", ["weight_value"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, weight_value: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("table.unit")}</span>
                        <input value={readEditableField("weight_unit", ["weight_unit"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, weight_unit: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.packaging")}</span>
                        <input value={readEditableField("packaging", ["packaging"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, packaging: e.target.value }))} />
                      </div>
                      <div>
                        <span>{t("trace.field.storage")}</span>
                        <input value={readEditableField("storage_hint", ["storage_hint", "storage"])} onChange={(e) => setEditPayload((prev) => ({ ...prev, storage_hint: e.target.value }))} />
                      </div>
                      <div className="traceability-grid-span">
                        <span>{t("trace.field.reviewNotes")}</span>
                        <textarea value={reviewNotes} onChange={(e) => setReviewNotes(e.target.value)} rows={2} />
                      </div>
                    </div>
                  </div>
                </>
              )}
            </Panel>
          </div>

          <div className="grid">
            <Panel
              id="trace.riconciliazione"
              t={t}
              title={t("trace.reconciliation")}
              actions={
                <>
                <div className="entry-actions no-print">
                  <button type="button" onClick={onOpenReconciliation}>{t("trace.openPage")}</button>
                </div>
                </>
              }
            >
              <div className="traceability-compact-summary">
                <span><strong>{reconciliationOverview?.summary.reconciled_events ?? 0}</strong> {t("trace.count.reconciled")}</span>
                <span><strong>{reconciliationOverview?.summary.documents_found_events ?? 0}</strong> {t("trace.count.toConfirm")}</span>
                <span><strong>{reconciliationOverview?.summary.missing_events ?? 0}</strong> {t("trace.count.missing")}</span>
              </div>
            </Panel>

            <Panel id="trace.eventi" t={t} title={t("trace.events")}>
              {lifecycleEvents.length === 0 ? (
                <p className="muted">{t("trace.noEvents")}</p>
              ) : (
                <div className="sheet-wrap">
                  <table className="sheet-table">
                    <thead>
                      <tr>
                        <th>{t("table.date")}</th>
                        <th>{t("common.event")}</th>
                        <th>{t("table.product")}</th>
                        <th>{t("table.qty")}</th>
                        <th>{t("report.lotFilter")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lifecycleEvents.slice(0, 20).map((event) => (
                        <tr key={event.event_id}>
                          <td>{String(event.happened_at).replace("T", " ").slice(0, 19)}</td>
                          <td>{event.event_type}</td>
                          <td>{event.product_label}</td>
                          <td>{event.qty_value} {event.qty_unit}</td>
                          <td>{event.lot?.internal_lot_code || event.lot?.supplier_lot_code || "-"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>

          <section className="panel traceability-status-panel">
            <div className="traceability-compact-summary">
              <span><strong>{queue.length}</strong> {t("trace.count.photos")}</span>
              <span><strong>{extractedCount}</strong> {t("trace.count.extracted")}</span>
              <span><strong>{pendingCount}</strong> {t("trace.count.toValidate")}</span>
              <span><strong>{failedCount}</strong> {t("trace.count.failed")}</span>
              {importSummary ? (
                <span>
                  <strong>{importSummary.created_count}</strong> {t("trace.count.new")},
                  {" "}{importSummary.skipped_existing} {t("trace.count.existing")},
                  {" "}{importSummary.extracted_count} {t("trace.count.queued")}
                </span>
              ) : importStatus ? (
                <span>{importStatus}</span>
              ) : null}
            </div>
          </section>
        </>
      )}

      {isZoomOpen && selectedDocumentUrl ? (
        <div className="image-zoom-modal" role="dialog" aria-modal="true">
          <div className="image-zoom-toolbar">
            <button type="button" onClick={() => setZoomLevel((value) => Math.max(1, value - 0.25))}>-</button>
            <button type="button" onClick={() => setZoomLevel(1)}>{t("common.resetZoom")}</button>
            <button type="button" onClick={() => setZoomLevel((value) => Math.min(3, value + 0.25))}>+</button>
            <button type="button" className="danger-btn" onClick={() => setIsZoomOpen(false)}>{t("action.close")}</button>
          </div>
          <div className="image-zoom-canvas">
            <img
              className="traceability-image traceability-image--zoomed"
              src={selectedDocumentUrl}
              alt={selectedQueueItem?.filename || t("common.zoom")}
              style={{ transform: `scale(${zoomLevel})` }}
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
