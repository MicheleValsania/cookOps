import { useEffect, useMemo, useState, type Dispatch, type SetStateAction } from "react";
import { apiFetch } from "../api/client";
import {
  extractInvoiceReferenceFromPayload,
  getDocumentFileUrl,
  normalizeDocumentDateToken,
  normalizeDocumentToken,
  normalizeReferenceToken,
} from "../lib/documents";
import { asNumber } from "../lib/numbers";
import {
  findBestInvoiceLineMatch,
  mergeReconciliationOverviews,
  normalizeHaccpReconciliationOverview,
  parseTraceabilityReconciliationHash,
  type HaccpReconciliationOverview,
  type HaccpReconciliationRow,
  type InvoiceRecord,
  type TraceabilityReconciliationDecision,
} from "../lib/reconciliation";
import { asRecord } from "../lib/records";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

/** The fields of a CookOps document this page reads (App's documents of the selected site). */
export type ReconciliationDocument = {
  id: string;
  filename: string;
  site: string;
  document_type: string;
  status: string;
  file_url?: string | null;
  file?: string | null;
  storage_path?: string | null;
  latest_extraction?: { normalized_payload?: Record<string, unknown> | null } | null;
};

type Props = {
  t: Translate;
  sites: Array<{ id: string; name: string; is_active: boolean }>;
  /** Site chosen in the header when the page opened: named in the intro when the address gives none. */
  defaultSiteId: string;
  documents: ReconciliationDocument[];
  suppliers: Array<{ id: string; name: string }>;
  /** Kept by App: the reports read them too (allocated quantity, linked invoice). */
  reconciliationDecisions: TraceabilityReconciliationDecision[];
  setReconciliationDecisions: Dispatch<SetStateAction<TraceabilityReconciliationDecision[]>>;
  ensureHaccpSiteSynced: (targetSiteId?: string) => Promise<boolean>;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
  onClose: () => void;
};

/**
 * Full-screen page (its own tab, from Traceability): the label photos of all sites against the delivery
 * notes and invoices, with the office's decisions and the candidate invoices to link.
 */
export function TraceabilityReconciliationWorkspace({
  t,
  sites,
  defaultSiteId,
  documents,
  suppliers,
  reconciliationDecisions,
  setReconciliationDecisions,
  ensureHaccpSiteSynced,
  notifyOk,
  notifyWarn,
  notifyFailure,
  notifyCaught,
  onClose,
}: Props) {
  const [registeredInvoices, setRegisteredInvoices] = useState<InvoiceRecord[]>([]);
  const [reconciliationInitialSiteId, setReconciliationInitialSiteId] = useState(
    () => parseTraceabilityReconciliationHash(window.location.hash).siteId || defaultSiteId
  );
  const [centralReconciliationOverview, setCentralReconciliationOverview] = useState<HaccpReconciliationOverview | null>(null);
  const [isCentralReconciliationLoading, setIsCentralReconciliationLoading] = useState(false);
  const [reconciliationSearch, setReconciliationSearch] = useState("");
  const [reconciliationStatusFilter, setReconciliationStatusFilter] = useState("all");
  const [reconciliationOnlyAlerts, setReconciliationOnlyAlerts] = useState(false);
  const [reconciliationSiteFilter, setReconciliationSiteFilter] = useState(
    () => parseTraceabilityReconciliationHash(window.location.hash).siteId || ""
  );
  const [reconciliationSelections, setReconciliationSelections] = useState<Record<string, { goodsReceiptLineId: string; invoiceLineId: string }>>({});
  const [reconciliationDecisionNotes, setReconciliationDecisionNotes] = useState<Record<string, string>>({});
  const [selectedReconciliationEventId, setSelectedReconciliationEventId] = useState("");

  const archivedInvoices = useMemo(
    () => documents.filter((doc) => doc.document_type === "invoice" && doc.status !== "archived_duplicate"),
    [documents]
  );

  // A new address with ?site= (same tab) preselects that site.
  useEffect(() => {
    const syncHashSite = () => {
      const parsed = parseTraceabilityReconciliationHash(window.location.hash);
      if (parsed.siteId) {
        setReconciliationInitialSiteId(parsed.siteId);
        setReconciliationSiteFilter(parsed.siteId);
      }
    };
    window.addEventListener("hashchange", syncHashSite);
    return () => window.removeEventListener("hashchange", syncHashSite);
  }, []);

  useEffect(() => {
    if (sites.length === 0) return;
    void loadCentralTraceabilityReconciliation();
    void loadTraceabilityReconciliationDecisions();
    void loadRegisteredInvoices();
    // The loaders read the props of this render; they run again when the site list changes, as before.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sites]);

  async function loadRegisteredInvoices() {
    const activeSites = sites.filter((item) => item.is_active);
    if (activeSites.length === 0) {
      setRegisteredInvoices([]);
      return;
    }
    try {
      const responses = await Promise.all(
        activeSites.map(async (site) => {
          const res = await apiFetch(`/invoices/?site=${encodeURIComponent(site.id)}`);
          const body = await res.json();
          if (!res.ok) {
            throw new Error(body.detail ?? JSON.stringify(body));
          }
          return Array.isArray(body) ? (body as InvoiceRecord[]) : [];
        })
      );
      const deduped = new Map<string, InvoiceRecord>();
      responses.flat().forEach((invoice) => {
        deduped.set(invoice.id, invoice);
      });
      setRegisteredInvoices(Array.from(deduped.values()));
    } catch (error) {
      notifyFailure("op.loadInvoices", error instanceof Error ? error.message : "invoice load failed");
    }
  }

  async function loadCentralTraceabilityReconciliation() {
    if (sites.length === 0) return;
    setIsCentralReconciliationLoading(true);
    try {
      const activeSitesForReco = sites.filter((item) => item.is_active);
      const settled = await Promise.allSettled(
        activeSitesForReco.map(async (site) => {
          const synced = await ensureHaccpSiteSynced(site.id);
          if (!synced) {
            return null;
          }
          const res = await apiFetch(`/haccp/traccia/reconciliation-overview/?site=${encodeURIComponent(site.id)}&limit=80`);
          const body = await res.json();
          if (!res.ok) {
            return null;
          }
          return normalizeHaccpReconciliationOverview(body, { siteId: site.id, siteName: site.name });
        })
      );

      const overviews = settled
        .filter((item): item is PromiseFulfilledResult<HaccpReconciliationOverview | null> => item.status === "fulfilled")
        .map((item) => item.value)
        .filter((item): item is HaccpReconciliationOverview => Boolean(item));

      setCentralReconciliationOverview(mergeReconciliationOverviews(overviews));
    } finally {
      setIsCentralReconciliationLoading(false);
    }
  }

  async function loadTraceabilityReconciliationDecisions() {
    try {
      const res = await apiFetch("/integration/reconciliation-decisions/");
      const body = await res.json();
      if (!res.ok) {
        return;
      }
      const rows = Array.isArray(body?.results) ? (body.results as TraceabilityReconciliationDecision[]) : [];
      setReconciliationDecisions(rows);
    } catch {
      // keep page usable even if decisions fail to load
    }
  }

  const filteredReconciliationRows = useMemo(() => {
    const q = reconciliationSearch.trim().toLowerCase();
    return (centralReconciliationOverview?.results ?? []).filter((row) => {
      if (reconciliationSiteFilter && row.site_id !== reconciliationSiteFilter) return false;
      if (reconciliationStatusFilter !== "all" && row.reconcile_status !== reconciliationStatusFilter) return false;
      if (reconciliationOnlyAlerts && row.alerts.length === 0) return false;
      if (!q) return true;
      return [
        row.product_label,
        row.site_name,
        row.supplier_code,
        row.lot?.internal_lot_code,
        row.lot?.supplier_lot_code,
        row.goods_receipts.map((item) => item.delivery_note_number).join(" "),
        row.invoices.map((item) => item.invoice_number).join(" "),
        row.alerts.join(" "),
      ].some((value) => String(value || "").toLowerCase().includes(q));
    });
  }, [centralReconciliationOverview, reconciliationOnlyAlerts, reconciliationSearch, reconciliationSiteFilter, reconciliationStatusFilter]);
  const selectedReconciliationRow = useMemo(
    () => filteredReconciliationRows.find((row) => row.event_id === selectedReconciliationEventId) ?? filteredReconciliationRows[0] ?? null,
    [filteredReconciliationRows, selectedReconciliationEventId]
  );
  const selectedReconciliationSourceDocument = useMemo(() => {
    if (!selectedReconciliationRow?.source_document_id) return null;
    return documents.find((doc) => doc.id === selectedReconciliationRow.source_document_id) ?? null;
  }, [documents, selectedReconciliationRow]);
  const selectedReconciliationSourceDocumentUrl = useMemo(
    () => getDocumentFileUrl(selectedReconciliationSourceDocument),
    [selectedReconciliationSourceDocument]
  );
  const selectedReconciliationSourcePayload = useMemo(
    () => asRecord(selectedReconciliationSourceDocument?.latest_extraction?.normalized_payload ?? {}),
    [selectedReconciliationSourceDocument]
  );
  const selectedReconciliationInvoiceReference = useMemo(
    () => extractInvoiceReferenceFromPayload(selectedReconciliationSourcePayload),
    [selectedReconciliationSourcePayload]
  );
  useEffect(() => {
    if (!filteredReconciliationRows.length) {
      if (selectedReconciliationEventId) setSelectedReconciliationEventId("");
      return;
    }
    if (!selectedReconciliationEventId || !filteredReconciliationRows.some((row) => row.event_id === selectedReconciliationEventId)) {
      setSelectedReconciliationEventId(filteredReconciliationRows[0].event_id);
    }
  }, [filteredReconciliationRows, selectedReconciliationEventId]);

  function renderReconciliationStatusChip(value: string) {
    const normalized = String(value || "").trim().toLowerCase();
    const label =
      normalized === "reconciled"
        ? t("reco.state.reconciled")
        : normalized === "documents_found"
          ? t("reco.state.toConfirm")
          : normalized === "goods_receipt_only"
            ? t("reco.state.noteOnly")
            : normalized === "invoice_only"
              ? t("reco.state.invoiceOnly")
              : normalized === "missing"
                ? t("reco.state.missing")
                : normalized || "-";
    return <span className={`status-chip status-chip--${normalized || "neutral"}`}>{label}</span>;
  }

  function renderReconciliationDecisionChip(value?: string | null) {
    const normalized = String(value || "").trim().toLowerCase();
    const label =
      normalized === "matched"
        ? t("reco.decision.matched")
        : normalized === "review_required"
          ? t("reco.decision.review")
          : normalized === "ignored"
            ? t("reco.decision.ignored")
            : "-";
    return <span className={`status-chip status-chip--decision-${normalized || "neutral"}`}>{label}</span>;
  }

  function getReconciliationSelection(row: HaccpReconciliationRow) {
    const saved = reconciliationSelections[row.event_id];
    return {
      goodsReceiptLineId: saved?.goodsReceiptLineId || row.goods_receipts[0]?.id || "",
      invoiceLineId: saved?.invoiceLineId || row.invoices[0]?.id || "",
    };
  }

  function getReconciliationDecision(row: HaccpReconciliationRow) {
    return reconciliationDecisions.find((item) => item.site === row.site_id && item.event_id === row.event_id) ?? null;
  }

  function getReconciliationLinkedDocument(row: HaccpReconciliationRow): ReconciliationDocument | null {
    const linkedDocumentId = getReconciliationDecision(row)?.linked_document;
    if (!linkedDocumentId) return null;
    return documents.find((doc) => doc.id === linkedDocumentId) ?? null;
  }

  function getEffectiveReconciliationStatus(row: HaccpReconciliationRow) {
    const decision = getReconciliationDecision(row);
    if (decision?.decision_status === "matched") {
      return "reconciled";
    }
    return row.reconcile_status;
  }

  function getReconciliationSourceDocument(row: HaccpReconciliationRow): ReconciliationDocument | null {
    if (!row.source_document_id) return null;
    return documents.find((doc) => doc.id === row.source_document_id) ?? null;
  }

  function getInvoiceDocumentCandidates(row: HaccpReconciliationRow) {
    const lotKey = normalizeDocumentToken(row.lot?.supplier_lot_code || row.lot?.internal_lot_code);
    const sourcePayload = asRecord(getReconciliationSourceDocument(row)?.latest_extraction?.normalized_payload ?? {});
    const supplierKey = normalizeDocumentToken(sourcePayload.supplier_name ?? sourcePayload.supplier ?? "");
    const sourceInvoiceReference = normalizeReferenceToken(extractInvoiceReferenceFromPayload(sourcePayload));
    const siteInvoices = registeredInvoices.filter((invoice) => !row.site_id || invoice.site === row.site_id);
    const hasExactInvoiceReferenceMatch = Boolean(
      sourceInvoiceReference
      && siteInvoices.some(
        (invoice) =>
          normalizeReferenceToken(invoice.invoice_number)
          && normalizeReferenceToken(invoice.invoice_number) === sourceInvoiceReference
      )
    );
    const deduped = new Map<string, {
      invoice: InvoiceRecord;
      linkedDocument: ReconciliationDocument | null;
      score: number;
      reasons: string[];
      hasMeaningfulMatch: boolean;
      passesInvoiceReferenceGate: boolean;
      lineQtyValue: number;
      lineQtyUnit: string;
      lineLabel: string;
      lineLot: string;
      alreadyAllocatedQty: number;
      remainingQty: number;
      canAllocate: boolean;
      invoiceNumber: string;
      supplierName: string;
      duplicateCount: number;
    }>();
    siteInvoices
      .map((invoice) => {
        const lines = invoice.lines.map((line) => asRecord(line));
        const bestLine = findBestInvoiceLineMatch(lines, row);
        let score = 0;
        const reasons: string[] = [];
        const supplierName = suppliers.find((item) => item.id === invoice.supplier)?.name || "";
        const invoiceSupplier = normalizeDocumentToken(supplierName || invoice.supplier);
        const supplierHit = Boolean(supplierKey && invoiceSupplier && supplierKey === invoiceSupplier);
        const invoiceReferenceHit = Boolean(
          sourceInvoiceReference
          && normalizeReferenceToken(invoice.invoice_number)
          && normalizeReferenceToken(invoice.invoice_number) === sourceInvoiceReference
        );
        if (invoiceReferenceHit) {
          score += 8;
          reasons.push(t("reco.reason.invoiceNumber"));
        }
        if (supplierHit) {
          score += 4;
          reasons.push(t("reco.reason.supplier"));
        }
        const productHit = bestLine.score >= 4;
        if (productHit) {
          score += 3;
          reasons.push(t("reco.reason.product"));
        }
        const lotHit = Boolean(lotKey && bestLine.lineLot && normalizeDocumentToken(bestLine.lineLot) === lotKey);
        if (lotHit) {
          score += 5;
          reasons.push(t("reco.reason.lot"));
        }
        const dateDelta = Math.abs(
          new Date(String(invoice.invoice_date || 0)).getTime() - new Date(String(row.happened_at || 0)).getTime()
        );
        if (Number.isFinite(dateDelta) && dateDelta <= 1000 * 60 * 60 * 24 * 3) {
          score += 1;
          reasons.push(t("reco.reason.closeDate"));
        }
        const linkedDocument = archivedInvoices.find((doc) => {
          if (row.site_id && doc.site !== row.site_id) return false;
          const payload = asRecord(doc.latest_extraction?.normalized_payload ?? {});
          return normalizeDocumentToken(payload.invoice_number ?? payload.document_number) === normalizeDocumentToken(invoice.invoice_number);
        }) ?? null;
        const existingAllocatedQty = reconciliationDecisions
          .filter((decision) => {
            const metadata = asRecord(decision.metadata);
            return (
              String(metadata.registered_invoice_id ?? "") === invoice.id
              && decision.decision_status === "matched"
              && String(metadata.linked_document_line_lot ?? "") === String(bestLine.lineLot || "")
              && String(metadata.linked_document_line_label ?? "") === String(bestLine.lineLabel || "")
            );
          })
          .reduce((sum, decision) => {
            const metadata = asRecord(decision.metadata);
            return sum + asNumber(metadata.allocated_qty ?? "0");
          }, 0);
        const remainingQty = Math.max(bestLine.qtyValue - existingAllocatedQty, 0);
        return {
          invoice,
          linkedDocument,
          score,
          reasons,
          hasMeaningfulMatch: invoiceReferenceHit || supplierHit || productHit || lotHit,
          passesInvoiceReferenceGate: !hasExactInvoiceReferenceMatch || invoiceReferenceHit,
          lineQtyValue: bestLine.qtyValue,
          lineQtyUnit: bestLine.qtyUnit,
          lineLabel: bestLine.lineLabel,
          lineLot: bestLine.lineLot,
          alreadyAllocatedQty: existingAllocatedQty,
          remainingQty,
          canAllocate: bestLine.qtyValue <= 0 || asNumber(row.qty_value) <= remainingQty + 0.0001,
          invoiceNumber: String(invoice.invoice_number ?? "").trim(),
          supplierName: String(supplierName).trim(),
        };
      })
      .filter((item) => item.hasMeaningfulMatch && item.passesInvoiceReferenceGate)
      .forEach((item) => {
        const dedupeKey = [
          item.invoice.site,
          normalizeDocumentToken(item.supplierName),
          normalizeDocumentToken(item.invoiceNumber),
          normalizeDocumentDateToken(item.invoice.invoice_date),
        ].join("|");
        const existing = deduped.get(dedupeKey);
        if (!existing) {
          deduped.set(dedupeKey, { ...item, duplicateCount: 1 });
          return;
        }
        const replace =
          item.score > existing.score
          || (item.score === existing.score && String(item.invoice.invoice_date || "").localeCompare(String(existing.invoice.invoice_date || "")) > 0);
        if (replace) {
          deduped.set(dedupeKey, { ...item, duplicateCount: existing.duplicateCount + 1 });
        } else {
          deduped.set(dedupeKey, { ...existing, duplicateCount: existing.duplicateCount + 1 });
        }
      });
    return Array.from(deduped.values())
      .sort((a, b) => b.score - a.score || String(b.invoice.invoice_date || "").localeCompare(String(a.invoice.invoice_date || "")));
  }

  async function saveReconciliationDecision(
    row: HaccpReconciliationRow,
    decisionStatus: "review_required" | "ignored" | "matched",
    options?: { linkedMatchId?: string | null; linkedDocumentId?: string | null; metadata?: Record<string, unknown> }
  ) {
    if (!row.site_id) {
      notifyWarn(t("msg.reconciliationSiteMissing"));
      return;
    }
    try {
      const res = await apiFetch("/integration/reconciliation-decisions/", {
        method: "POST",
        body: JSON.stringify({
          site: row.site_id,
          event_id: row.event_id,
          decision_status: decisionStatus,
          notes: reconciliationDecisionNotes[row.event_id] || "",
          linked_document: options?.linkedDocumentId || null,
          linked_match: options?.linkedMatchId || null,
          metadata: {
            source: "traceability_reconciliation_ui",
            source_document_id: row.source_document_id || null,
            product_label: row.product_label,
            supplier_code: row.supplier_code || "",
            supplier_lot_code: row.lot?.supplier_lot_code || "",
            internal_lot_code: row.lot?.internal_lot_code || "",
            dlc_date: row.lot?.dlc_date || "",
            allocated_qty: row.qty_value || "",
            allocated_unit: row.qty_unit || "",
            happened_at: row.happened_at || "",
            ...(options?.metadata ?? {}),
          },
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveDecision", body);
        return;
      }
      const savedDecision = body as TraceabilityReconciliationDecision;
      setReconciliationDecisions((prev) => {
        const next = prev.filter((item) => !(item.site === row.site_id && item.event_id === row.event_id));
        next.unshift(savedDecision);
        return next;
      });
      notifyOk(t("msg.decisionSaved", { status: decisionStatus }));
      await loadCentralTraceabilityReconciliation();
    } catch (err) {
      notifyCaught("op.saveDecision", err);
    }
  }

  async function onCreateCentralReconciliationMatch(row: HaccpReconciliationRow) {
    const selection = getReconciliationSelection(row);
    if (!selection.goodsReceiptLineId || !selection.invoiceLineId) {
      notifyWarn(t("msg.selectReceiptAndInvoiceLine"));
      return;
    }
    try {
      const res = await apiFetch("/reconciliation/matches/", {
        method: "POST",
        body: JSON.stringify({
          invoice_line: selection.invoiceLineId,
          goods_receipt_line: selection.goodsReceiptLineId,
          status: "manual",
          note: `Conferma manuale da riconciliazione tracciabilita per evento ${row.event_id}`,
          metadata: {
            source: "traceability_reconciliation",
            event_id: row.event_id,
            site_id: row.site_id || null,
          },
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.createMatch", body);
        return;
      }
      notifyOk(t("msg.matchCreated"));
      await saveReconciliationDecision(row, "matched", { linkedMatchId: String(body.id || "") });
      await loadCentralTraceabilityReconciliation();
    } catch (err) {
      notifyCaught("op.createMatch", err);
    }
  }

  async function onLinkReconciliationRowToInvoiceDocument(
    row: HaccpReconciliationRow,
    candidate: ReturnType<typeof getInvoiceDocumentCandidates>[number]
  ) {
    if (!candidate.canAllocate) {
      notifyWarn(t("msg.insufficientResidualQty", { invoice: candidate.invoice.invoice_number }));
      return;
    }
    await saveReconciliationDecision(row, "matched", {
      linkedDocumentId: candidate.linkedDocument?.id || null,
      metadata: {
        linked_document_type: "invoice",
        linked_document_filename: candidate.linkedDocument?.filename || candidate.invoice.invoice_number,
        registered_invoice_id: candidate.invoice.id,
        registered_invoice_number: candidate.invoice.invoice_number,
        linked_document_line_label: candidate.lineLabel,
        linked_document_line_lot: candidate.lineLot,
        linked_document_line_qty: candidate.lineQtyValue,
        linked_document_line_unit: candidate.lineQtyUnit,
      },
    });
    notifyOk(t("msg.labelLinked", { invoice: candidate.invoice.invoice_number }));
  }

  async function onBulkLinkReconciliationRowsToInvoiceDocument(invoice: InvoiceRecord) {
    const candidateRows = filteredReconciliationRows.flatMap((row) => {
      if (row.reconcile_status === "reconciled") return [];
      const candidates = getInvoiceDocumentCandidates(row);
      const match = candidates.find((candidate) => candidate.invoice.id === invoice.id && candidate.canAllocate);
      return match ? [{ row, candidate: match }] : [];
    });
    if (candidateRows.length === 0) {
      notifyWarn(t("msg.noCompatibleLabel"));
      return;
    }
    for (const item of candidateRows) {
      await saveReconciliationDecision(item.row, "matched", {
        linkedDocumentId: item.candidate.linkedDocument?.id || null,
        metadata: {
          linked_document_type: "invoice",
          linked_document_filename: item.candidate.linkedDocument?.filename || invoice.invoice_number,
          registered_invoice_id: invoice.id,
          registered_invoice_number: invoice.invoice_number,
          linked_document_line_label: item.candidate.lineLabel,
          linked_document_line_lot: item.candidate.lineLot,
          linked_document_line_qty: item.candidate.lineQtyValue,
          linked_document_line_unit: item.candidate.lineQtyUnit,
          bulk_link: true,
        },
      });
    }
    notifyOk(t("msg.labelsLinked", { count: candidateRows.length, invoice: invoice.invoice_number }));
  }

  async function clearReconciliationDecision(row: HaccpReconciliationRow) {
    if (!row.site_id) {
      notifyWarn(t("msg.reconciliationSiteMissing"));
      return;
    }
    try {
      const res = await apiFetch(
        `/integration/reconciliation-decisions/?site=${encodeURIComponent(row.site_id)}&event_id=${encodeURIComponent(row.event_id)}`,
        { method: "DELETE" }
      );
      if (!res.ok && res.status !== 404) {
        let detail = `HTTP ${res.status}`;
        try {
          const body = await res.json();
          detail = String(body.detail ?? JSON.stringify(body));
        } catch {
          // keep generic detail
        }
        notifyFailure("op.clearDecision", detail);
        return;
      }
      setReconciliationDecisionNotes((prev) => {
        const next = { ...prev };
        delete next[row.event_id];
        return next;
      });
      setReconciliationDecisions((prev) => prev.filter((item) => !(item.site === row.site_id && item.event_id === row.event_id)));
      notifyOk(t("msg.decisionCleared"));
      await loadCentralTraceabilityReconciliation();
    } catch (err) {
      notifyCaught("op.clearDecision", err);
    }
  }

  return (
    <div className="grid grid-single">
      <section className="panel">
        <div className="menu-space-header-row">
          <div>
            <h2>{t("reco.pageTitle")}</h2>
            <p className="muted">
              {t("reco.pageIntro")}
              {reconciliationInitialSiteId ? ` ${t("reco.initialFilter", { site: sites.find((item) => item.id === reconciliationInitialSiteId)?.name || reconciliationInitialSiteId })}` : ""}
            </p>
          </div>
          <div className="entry-actions no-print">
            <button type="button" onClick={loadCentralTraceabilityReconciliation} disabled={isCentralReconciliationLoading}>
              {isCentralReconciliationLoading ? t("action.loading") : t("suppliers.refreshList")}
            </button>
            <button type="button" onClick={onClose}>{t("action.close")}</button>
          </div>
        </div>
      </section>

      {!centralReconciliationOverview || centralReconciliationOverview.results.length === 0 ? (
        <section className="panel">
          <p className="muted">{t("reco.noData")}</p>
        </section>
      ) : (
        <>
          <section className="panel">
            <div className="traceability-compact-summary">
              <span><strong>{filteredReconciliationRows.filter((row) => row.reconcile_status === "reconciled").length}</strong> {t("trace.count.reconciled")}</span>
              <span><strong>{filteredReconciliationRows.filter((row) => row.reconcile_status === "documents_found").length}</strong> {t("trace.count.toConfirm")}</span>
              <span><strong>{filteredReconciliationRows.filter((row) => row.reconcile_status === "goods_receipt_only").length}</strong> {t("reco.count.noteOnly")}</span>
              <span><strong>{filteredReconciliationRows.filter((row) => row.reconcile_status === "invoice_only").length}</strong> {t("reco.count.invoiceOnly")}</span>
              <span><strong>{filteredReconciliationRows.filter((row) => row.reconcile_status === "missing").length}</strong> {t("trace.count.missing")}</span>
            </div>
          </section>
          <section className="panel">
            <div className="grid grid-2">
              <div>
                <label>{t("common.site")}</label>
                <select value={reconciliationSiteFilter} onChange={(e) => setReconciliationSiteFilter(e.target.value)}>
                  <option value="">{t("common.allSites")}</option>
                  {sites.filter((item) => item.is_active).map((site) => (
                    <option key={site.id} value={site.id}>{site.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label>{t("report.search")}</label>
                <input
                  value={reconciliationSearch}
                  onChange={(e) => setReconciliationSearch(e.target.value)}
                  placeholder={t("reco.searchPlaceholder")}
                />
              </div>
              <div>
                <label>{t("report.statusFilter")}</label>
                <select value={reconciliationStatusFilter} onChange={(e) => setReconciliationStatusFilter(e.target.value)}>
                  <option value="all">{t("report.status.all")}</option>
                  <option value="reconciled">{t("reco.filter.reconciled")}</option>
                  <option value="documents_found">{t("reco.state.toConfirm")}</option>
                  <option value="goods_receipt_only">{t("reco.state.noteOnly")}</option>
                  <option value="invoice_only">{t("reco.state.invoiceOnly")}</option>
                  <option value="missing">{t("reco.filter.missing")}</option>
                </select>
              </div>
              <div className="checkline report-checkline">
                <input
                  type="checkbox"
                  checked={reconciliationOnlyAlerts}
                  onChange={(e) => setReconciliationOnlyAlerts(e.target.checked)}
                />
                <span>{t("reco.onlyAlerts")}</span>
              </div>
            </div>
          </section>
          <section className="panel">
            {filteredReconciliationRows.length === 0 ? (
              <p className="muted">{t("common.noRowsForFilters")}</p>
            ) : null}
            <div className="sheet-wrap">
              <table className="sheet-table">
                <thead>
                  <tr>
                    <th>{t("common.site")}</th>
                    <th>{t("table.date")}</th>
                    <th>{t("table.product")}</th>
                    <th>{t("report.lotFilter")}</th>
                    <th>{t("common.documents")}</th>
                    <th>{t("report.statusFilter")}</th>
                    <th>{t("reco.decision")}</th>
                    <th>{t("common.action")}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredReconciliationRows.map((row) => (
                    <tr key={`${row.site_id || "central"}-${row.event_id}`}>
                      <td>{row.site_name || "-"}</td>
                      <td>{String(row.happened_at).replace("T", " ").slice(0, 19)}</td>
                      <td>
                        <strong>{row.product_label}</strong>
                        <div className="muted">{row.qty_value} {row.qty_unit}{row.supplier_code ? ` · ${row.supplier_code}` : ""}</div>
                      </td>
                      <td>{row.lot?.internal_lot_code || row.lot?.supplier_lot_code || "-"}</td>
                      <td>
                        {row.goods_receipts.length > 0 ? `BL ${row.goods_receipts.length}` : ""}
                        {row.goods_receipts.length > 0 && row.invoices.length > 0 ? " · " : ""}
                        {row.invoices.length > 0 ? `FAC ${row.invoices.length}` : ""}
                        {row.goods_receipts.length === 0 && row.invoices.length === 0 ? "-" : ""}
                      </td>
                      <td>{renderReconciliationStatusChip(getEffectiveReconciliationStatus(row))}</td>
                      <td>{renderReconciliationDecisionChip(getReconciliationDecision(row)?.decision_status)}</td>
                      <td>
                        <div className="entry-actions">
                          <button type="button" onClick={() => setSelectedReconciliationEventId(row.event_id)}>
                            {t("reco.work")}
                          </button>
                        </div>
                        <details>
                          <summary>{t("common.open")}</summary>
                          <div className="reconciliation-detail">
                            <div><strong>{t("purchases.deliveryNotesPlural")}</strong> {row.goods_receipts.map((item) => item.delivery_note_number).join(", ") || "-"}</div>
                            <div><strong>{t("purchases.invoicesPlural")}</strong> {row.invoices.map((item) => item.invoice_number).join(", ") || "-"}</div>
                            <div><strong>{t("reco.matches")}</strong> {row.matches.length}</div>
                            <div><strong>{t("reco.alerts")}</strong> {row.alerts.join(" ") || "-"}</div>
                            <div><strong>{t("reco.decision")}</strong> {renderReconciliationDecisionChip(getReconciliationDecision(row)?.decision_status)}</div>
                            <div>
                              <label>{t("cleaning.procedureNotes")}</label>
                              <textarea
                                value={reconciliationDecisionNotes[row.event_id] ?? getReconciliationDecision(row)?.notes ?? ""}
                                onChange={(e) =>
                                  setReconciliationDecisionNotes((prev) => ({
                                    ...prev,
                                    [row.event_id]: e.target.value,
                                  }))
                                }
                                rows={2}
                              />
                            </div>
                            {row.matches.length === 0 && (row.goods_receipts.length > 0 || row.invoices.length > 0) ? (
                              <div className="reconciliation-actions">
                                <div>
                                  <label>{t("common.deliveryNote")}</label>
                                  <select
                                    value={getReconciliationSelection(row).goodsReceiptLineId}
                                    onChange={(e) =>
                                      setReconciliationSelections((prev) => ({
                                        ...prev,
                                        [row.event_id]: {
                                          goodsReceiptLineId: e.target.value,
                                          invoiceLineId: prev[row.event_id]?.invoiceLineId || row.invoices[0]?.id || "",
                                        },
                                      }))
                                    }
                                  >
                                    <option value="">{t("action.select")}</option>
                                    {row.goods_receipts.map((item) => (
                                      <option key={item.id} value={item.id}>{item.delivery_note_number}</option>
                                    ))}
                                  </select>
                                </div>
                                <div>
                                  <label>{t("purchases.invoice")}</label>
                                  <select
                                    value={getReconciliationSelection(row).invoiceLineId}
                                    onChange={(e) =>
                                      setReconciliationSelections((prev) => ({
                                        ...prev,
                                        [row.event_id]: {
                                          goodsReceiptLineId: prev[row.event_id]?.goodsReceiptLineId || row.goods_receipts[0]?.id || "",
                                          invoiceLineId: e.target.value,
                                        },
                                      }))
                                    }
                                  >
                                    <option value="">{t("action.select")}</option>
                                    {row.invoices.map((item) => (
                                      <option key={item.id} value={item.id}>{item.invoice_number}</option>
                                    ))}
                                  </select>
                                </div>
                                <div className="entry-actions">
                                  <button
                                    type="button"
                                    onClick={() => void onCreateCentralReconciliationMatch(row)}
                                    disabled={!getReconciliationSelection(row).goodsReceiptLineId || !getReconciliationSelection(row).invoiceLineId}
                                  >
                                    {row.goods_receipts.length === 1 && row.invoices.length === 1 ? t("reco.confirmMatch") : t("reco.linkManually")}
                                  </button>
                                </div>
                              </div>
                            ) : null}
                            <div className="reconciliation-actions reconciliation-actions--secondary">
                              <div className="entry-actions">
                                <button type="button" onClick={() => void saveReconciliationDecision(row, "review_required")}>
                                  {t("reco.markReview")}
                                </button>
                              </div>
                              <div className="entry-actions">
                                <button type="button" className="warning-btn" onClick={() => void saveReconciliationDecision(row, "ignored")}>
                                  {t("reco.ignore")}
                                </button>
                              </div>
                            </div>
                          </div>
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {selectedReconciliationRow ? (
              <div className="reconciliation-operate-panel">
                <div className="reconciliation-operate-panel__main">
                  <div className="doc-preview__head">
                    <div>
                      <h3>{selectedReconciliationRow.product_label}</h3>
                      <p className="muted">
                        {selectedReconciliationRow.qty_value} {selectedReconciliationRow.qty_unit}
                        {selectedReconciliationRow.lot?.supplier_lot_code ? ` · ${t("reco.lotInline", { lot: selectedReconciliationRow.lot.supplier_lot_code })}` : ""}
                        {selectedReconciliationRow.source_document_filename ? ` · ${selectedReconciliationRow.source_document_filename}` : ""}
                      </p>
                    </div>
                    <div className="reconciliation-sidepanel__chips">
                      {renderReconciliationStatusChip(getEffectiveReconciliationStatus(selectedReconciliationRow))}
                      {renderReconciliationDecisionChip(getReconciliationDecision(selectedReconciliationRow)?.decision_status)}
                    </div>
                  </div>
                  <div className="reconciliation-detail">
                    <div><strong>{t("reco.alerts")}</strong> {selectedReconciliationRow.alerts.join(" ") || "-"}</div>
                    <div><strong>{t("reco.candidateNotes")}</strong> {selectedReconciliationRow.goods_receipts.map((item) => item.delivery_note_number).join(", ") || "-"}</div>
                    <div><strong>{t("reco.localInvoiceLines")}</strong> {selectedReconciliationRow.invoices.map((item) => item.invoice_number).join(", ") || "-"}</div>
                    <div><strong>{t("reco.linkedInvoice")}</strong> {getReconciliationLinkedDocument(selectedReconciliationRow)?.filename || "-"}</div>
                    <div><strong>{t("reco.invoiceFromLabel")}</strong> {selectedReconciliationInvoiceReference || "-"}</div>
                  </div>
                  <div>
                    <label>{t("cleaning.procedureNotes")}</label>
                    <textarea
                      value={reconciliationDecisionNotes[selectedReconciliationRow.event_id] ?? getReconciliationDecision(selectedReconciliationRow)?.notes ?? ""}
                      onChange={(e) =>
                        setReconciliationDecisionNotes((prev) => ({
                          ...prev,
                          [selectedReconciliationRow.event_id]: e.target.value,
                        }))
                      }
                      rows={2}
                    />
                  </div>
                  <div className="reconciliation-actions reconciliation-actions--secondary">
                    <div className="entry-actions">
                      <button type="button" onClick={() => void saveReconciliationDecision(selectedReconciliationRow, "review_required")}>
                        {t("reco.markReview")}
                      </button>
                    </div>
                    <div className="entry-actions">
                      <button type="button" className="warning-btn" onClick={() => void saveReconciliationDecision(selectedReconciliationRow, "ignored")}>
                        {t("reco.ignore")}
                      </button>
                    </div>
                    {getReconciliationDecision(selectedReconciliationRow) ? (
                      <div className="entry-actions">
                        <button type="button" onClick={() => void clearReconciliationDecision(selectedReconciliationRow)}>
                          {t("reco.clearDecision")}
                        </button>
                      </div>
                    ) : null}
                  </div>
                  {selectedReconciliationRow.matches.length === 0 && (selectedReconciliationRow.goods_receipts.length > 0 || selectedReconciliationRow.invoices.length > 0) ? (
                    <div className="reconciliation-candidate-list">
                      <h4>{t("reco.matchTitle")}</h4>
                      <div className="reconciliation-actions">
                        <div>
                          <label>{t("common.deliveryNote")}</label>
                          <select
                            value={getReconciliationSelection(selectedReconciliationRow).goodsReceiptLineId}
                            onChange={(e) =>
                              setReconciliationSelections((prev) => ({
                                ...prev,
                                [selectedReconciliationRow.event_id]: {
                                  goodsReceiptLineId: e.target.value,
                                  invoiceLineId: prev[selectedReconciliationRow.event_id]?.invoiceLineId || selectedReconciliationRow.invoices[0]?.id || "",
                                },
                              }))
                            }
                          >
                            <option value="">{t("action.select")}</option>
                            {selectedReconciliationRow.goods_receipts.map((item) => (
                              <option key={item.id} value={item.id}>{item.delivery_note_number}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label>{t("purchases.invoice")}</label>
                          <select
                            value={getReconciliationSelection(selectedReconciliationRow).invoiceLineId}
                            onChange={(e) =>
                              setReconciliationSelections((prev) => ({
                                ...prev,
                                [selectedReconciliationRow.event_id]: {
                                  goodsReceiptLineId: prev[selectedReconciliationRow.event_id]?.goodsReceiptLineId || selectedReconciliationRow.goods_receipts[0]?.id || "",
                                  invoiceLineId: e.target.value,
                                },
                              }))
                            }
                          >
                            <option value="">{t("action.select")}</option>
                            {selectedReconciliationRow.invoices.map((item) => (
                              <option key={item.id} value={item.id}>{item.invoice_number}</option>
                            ))}
                          </select>
                        </div>
                        <div className="entry-actions">
                          <button
                            type="button"
                            onClick={() => void onCreateCentralReconciliationMatch(selectedReconciliationRow)}
                            disabled={!getReconciliationSelection(selectedReconciliationRow).goodsReceiptLineId || !getReconciliationSelection(selectedReconciliationRow).invoiceLineId}
                          >
                            {selectedReconciliationRow.goods_receipts.length === 1 && selectedReconciliationRow.invoices.length === 1 ? t("reco.confirmMatch") : t("reco.linkManually")}
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : null}
                </div>
                <aside className="reconciliation-operate-panel__side">
                  {selectedReconciliationSourceDocumentUrl ? (
                    <div className="reconciliation-preview">
                      <div className="doc-preview__head">
                        <h4>{t("reco.sourceLabel")}</h4>
                        <a className="doc-open-link" href={selectedReconciliationSourceDocumentUrl} target="_blank" rel="noreferrer">{t("reco.openPhoto")}</a>
                      </div>
                      <img
                        className="traceability-image traceability-image--compact"
                        src={selectedReconciliationSourceDocumentUrl}
                        alt={selectedReconciliationSourceDocument?.filename || selectedReconciliationRow.product_label}
                      />
                    </div>
                  ) : null}
                  <div className="reconciliation-candidate-list">
                    <div className="doc-preview__head">
                      <h4>{t("reco.candidateInvoices")}</h4>
                      <span className="muted">{t("reco.candidateInvoicesHint")}</span>
                    </div>
                    {selectedReconciliationInvoiceReference && getInvoiceDocumentCandidates(selectedReconciliationRow).length > 0 ? (
                      <div className="muted">
                        {t("reco.referenceRead", { reference: selectedReconciliationInvoiceReference })}
                        {" "}
                        {t("reco.candidatesExplain")}
                      </div>
                    ) : null}
                    {getInvoiceDocumentCandidates(selectedReconciliationRow).length === 0 ? (
                      <div className="reconciliation-warning">
                        {selectedReconciliationInvoiceReference
                          ? t("reco.noInvoiceForReference", { reference: selectedReconciliationInvoiceReference })
                          : t("reco.noCandidateInvoice")}
                      </div>
                    ) : (
                      getInvoiceDocumentCandidates(selectedReconciliationRow).map((candidate) => {
                        const { score, reasons } = candidate;
                        return (
                        <article key={candidate.invoice.id} className="reconciliation-candidate-card">
                          <div className="reconciliation-candidate-card__head">
                            <div>
                              <strong>{candidate.invoice.invoice_number || "-"}</strong>
                              <div className="muted">{String(candidate.invoice.invoice_date || "").slice(0, 10) || "-"}</div>
                              <div className="muted">
                                {candidate.linkedDocument?.filename || t("reco.recordedInvoice")}
                                {candidate.supplierName ? ` · ${candidate.supplierName}` : ""}
                                {candidate.duplicateCount > 1 ? ` · ${t("reco.duplicateCount", { count: candidate.duplicateCount })}` : ""}
                              </div>
                            </div>
                            <span className="status-chip status-chip--documents_found">{t("reco.score", { score })}</span>
                          </div>
                          <div className="muted">{t("reco.matchReasons", { reasons: reasons.join(", ") || t("reco.reason.site") })}</div>
                          <div className="muted">
                            {t("reco.lineLabel", { line: candidate.lineLabel || "-" })}
                            {candidate.lineLot ? ` · ${t("reco.lotInline", { lot: candidate.lineLot })}` : ""}
                          </div>
                          <div className="muted">
                            {t("reco.lineQty", { qty: candidate.lineQtyValue || 0, unit: candidate.lineQtyUnit || "" })}
                            {" · "}{t("reco.allocatedQty", { qty: candidate.alreadyAllocatedQty || 0, unit: candidate.lineQtyUnit || "" })}
                            {" · "}{t("reco.remainingQty", { qty: candidate.remainingQty || 0, unit: candidate.lineQtyUnit || "" })}
                          </div>
                          {!candidate.canAllocate ? (
                            <div className="reconciliation-warning">
                              {t("reco.qtyTooHigh")}
                            </div>
                          ) : null}
                          <div className="entry-actions">
                            <button
                              type="button"
                              onClick={() => void onLinkReconciliationRowToInvoiceDocument(selectedReconciliationRow, candidate)}
                              disabled={!candidate.canAllocate}
                            >
                              {t("reco.linkLabel")}
                            </button>
                            <button type="button" onClick={() => void onBulkLinkReconciliationRowsToInvoiceDocument(candidate.invoice)}>
                              {t("reco.linkSimilarLabels")}
                            </button>
                          </div>
                        </article>
                        );
                      })
                    )}
                  </div>
                </aside>
              </div>
            ) : null}
          </section>
        </>
      )}
    </div>
  );
}
