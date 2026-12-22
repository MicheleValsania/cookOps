import { normalizeDocumentToken } from "./documents";
import { asNumber } from "./numbers";
import { asArray, asRecord } from "./records";

/** A product movement of the kitchen (label photo, lot) and the delivery notes and invoices found for it. */
export type HaccpReconciliationRow = {
  site_id?: string | null;
  site_name?: string | null;
  event_id: string;
  event_type: string;
  source_document_id?: string | null;
  source_document_filename?: string | null;
  happened_at: string;
  product_label: string;
  supplier_code?: string | null;
  qty_value: string;
  qty_unit: string;
  reconcile_status: "reconciled" | "documents_found" | "goods_receipt_only" | "invoice_only" | "missing";
  lot?: {
    internal_lot_code?: string | null;
    supplier_lot_code?: string | null;
    status?: string | null;
    dlc_date?: string | null;
  } | null;
  goods_receipts: Array<{
    id: string;
    delivery_note_number: string;
    received_at?: string | null;
  }>;
  invoices: Array<{
    id: string;
    invoice_number: string;
    invoice_date?: string | null;
  }>;
  matches: Array<{
    id: string;
    status: string;
  }>;
  alerts: string[];
};

/** The reconciliation of one site (or of all sites, merged): counts and rows. */
export type HaccpReconciliationOverview = {
  summary: {
    lifecycle_events: number;
    goods_receipt_lines: number;
    invoice_lines: number;
    matches: number;
    reconciled_events: number;
    goods_receipt_only_events: number;
    invoice_only_events: number;
    missing_events: number;
    documents_found_events: number;
    label_tasks_planned: number;
    label_tasks_done: number;
  };
  label_schedule_summary: {
    planned: number;
    done: number;
    skipped: number;
    cancelled: number;
  };
  results: HaccpReconciliationRow[];
};

/** What the office decided for a row: confirmed, to review or ignored, with the invoice it was linked to. */
export type TraceabilityReconciliationDecision = {
  id: string;
  site: string;
  event_id: string;
  decision_status: "review_required" | "ignored" | "matched";
  notes?: string | null;
  linked_document?: string | null;
  linked_match?: string | null;
  metadata?: Record<string, unknown> | null;
  updated_at?: string | null;
};

/** An invoice recorded in CookOps, with its lines. */
export type InvoiceRecord = {
  id: string;
  site: string;
  supplier: string;
  invoice_number: string;
  invoice_date: string;
  due_date?: string | null;
  lines: Array<{
    id: string;
    goods_receipt_line?: string | null;
    supplier_product?: string | null;
    supplier_code?: string | null;
    raw_product_name?: string | null;
    qty_value: string;
    qty_unit: string;
    unit_price?: string | null;
    line_total?: string | null;
    vat_rate?: string | null;
    vat_code?: string | null;
    note?: string | null;
  }>;
};

/** The invoice line that best fits a movement: same lot (6), same product (4), same unit (1). */
export function findBestInvoiceLineMatch(
  lines: Array<Record<string, unknown>>,
  row: HaccpReconciliationRow
): {
  line: Record<string, unknown> | null;
  qtyValue: number;
  qtyUnit: string;
  lineLabel: string;
  lineLot: string;
  score: number;
} {
  const productKey = normalizeDocumentToken(row.product_label);
  const lotKey = normalizeDocumentToken(row.lot?.supplier_lot_code || row.lot?.internal_lot_code);
  let best: {
    line: Record<string, unknown> | null;
    qtyValue: number;
    qtyUnit: string;
    lineLabel: string;
    lineLot: string;
    score: number;
  } = {
    line: null,
    qtyValue: 0,
    qtyUnit: "",
    lineLabel: "",
    lineLot: "",
    score: -1,
  };
  lines.forEach((line) => {
    const lineLabel = String(line.raw_product_name ?? line.description ?? line.name ?? line.product_name ?? "").trim();
    const lineLot = String(line.supplier_lot_code ?? line.lot ?? "").trim();
    const lineLabelKey = normalizeDocumentToken(lineLabel);
    const lineLotKey = normalizeDocumentToken(lineLot);
    let score = 0;
    if (lotKey && lineLotKey && lotKey === lineLotKey) score += 6;
    if (productKey && lineLabelKey && (lineLabelKey.includes(productKey) || productKey.includes(lineLabelKey))) score += 4;
    const qtyUnit = String(line.qty_unit ?? line.unit ?? "").trim().toLowerCase();
    if (qtyUnit && row.qty_unit && qtyUnit === String(row.qty_unit).trim().toLowerCase()) score += 1;
    if (score > best.score) {
      best = {
        line,
        qtyValue: asNumber(line.qty_value ?? line.quantity ?? "0"),
        qtyUnit,
        lineLabel,
        lineLot,
        score,
      };
    }
  });
  return best;
}

/** The server's reconciliation overview, with defaults for missing fields; `context` names the site of its rows. */
export function normalizeHaccpReconciliationOverview(body: unknown, context?: { siteId?: string; siteName?: string }): HaccpReconciliationOverview {
  const record = asRecord(body);
  const summary = asRecord(record.summary);
  const labelScheduleSummary = asRecord(record.label_schedule_summary);
  const results = asArray(record.results);
  return {
    summary: {
      lifecycle_events: Number(summary.lifecycle_events ?? 0),
      goods_receipt_lines: Number(summary.goods_receipt_lines ?? 0),
      invoice_lines: Number(summary.invoice_lines ?? 0),
      matches: Number(summary.matches ?? 0),
      reconciled_events: Number(summary.reconciled_events ?? 0),
      goods_receipt_only_events: Number(summary.goods_receipt_only_events ?? 0),
      invoice_only_events: Number(summary.invoice_only_events ?? 0),
      missing_events: Number(summary.missing_events ?? 0),
      documents_found_events: Number(summary.documents_found_events ?? 0),
      label_tasks_planned: Number(summary.label_tasks_planned ?? 0),
      label_tasks_done: Number(summary.label_tasks_done ?? 0),
    },
    label_schedule_summary: {
      planned: Number(labelScheduleSummary.planned ?? 0),
      done: Number(labelScheduleSummary.done ?? 0),
      skipped: Number(labelScheduleSummary.skipped ?? 0),
      cancelled: Number(labelScheduleSummary.cancelled ?? 0),
    },
    results: results.map((row) => {
      const lot = asRecord(row.lot);
      return {
        site_id: context?.siteId ?? "",
        site_name: context?.siteName ?? "",
        event_id: String(row.event_id ?? row.id ?? ""),
        event_type: String(row.event_type ?? row.type ?? "movement"),
        source_document_id: String(row.source_document_id ?? ""),
        source_document_filename: String(row.source_document_filename ?? ""),
        happened_at: String(row.happened_at ?? ""),
        product_label: String(row.product_label ?? row.product_name ?? row.label ?? "-"),
        supplier_code: String(row.supplier_code ?? ""),
        qty_value: String(row.qty_value ?? "0"),
        qty_unit: String(row.qty_unit ?? ""),
        reconcile_status: String(row.reconcile_status ?? "missing") as HaccpReconciliationRow["reconcile_status"],
        lot: {
          internal_lot_code: String(lot.internal_lot_code ?? ""),
          supplier_lot_code: String(lot.supplier_lot_code ?? ""),
          status: String(lot.status ?? ""),
          dlc_date: String(lot.dlc_date ?? ""),
        },
        goods_receipts: asArray(row.goods_receipts).map((item) => {
          const value = asRecord(item);
          return {
            id: String(value.id ?? ""),
            delivery_note_number: String(value.delivery_note_number ?? "-"),
            received_at: String(value.received_at ?? ""),
          };
        }),
        invoices: asArray(row.invoices).map((item) => {
          const value = asRecord(item);
          return {
            id: String(value.id ?? ""),
            invoice_number: String(value.invoice_number ?? "-"),
            invoice_date: String(value.invoice_date ?? ""),
          };
        }),
        matches: asArray(row.matches).map((item) => {
          const value = asRecord(item);
          return {
            id: String(value.id ?? ""),
            status: String(value.status ?? "-"),
          };
        }),
        alerts: asArray(row.alerts).map((item) => String(item ?? "")).filter((item) => item.trim().length > 0),
      };
    }).filter((row) => row.event_id.trim().length > 0),
  };
}

/** The overviews of several sites as one: counts added, rows from the most recent. */
export function mergeReconciliationOverviews(overviews: HaccpReconciliationOverview[]): HaccpReconciliationOverview {
  return {
    summary: {
      lifecycle_events: overviews.reduce((acc, item) => acc + item.summary.lifecycle_events, 0),
      goods_receipt_lines: overviews.reduce((acc, item) => acc + item.summary.goods_receipt_lines, 0),
      invoice_lines: overviews.reduce((acc, item) => acc + item.summary.invoice_lines, 0),
      matches: overviews.reduce((acc, item) => acc + item.summary.matches, 0),
      reconciled_events: overviews.reduce((acc, item) => acc + item.summary.reconciled_events, 0),
      goods_receipt_only_events: overviews.reduce((acc, item) => acc + item.summary.goods_receipt_only_events, 0),
      invoice_only_events: overviews.reduce((acc, item) => acc + item.summary.invoice_only_events, 0),
      missing_events: overviews.reduce((acc, item) => acc + item.summary.missing_events, 0),
      documents_found_events: overviews.reduce((acc, item) => acc + item.summary.documents_found_events, 0),
      label_tasks_planned: overviews.reduce((acc, item) => acc + item.summary.label_tasks_planned, 0),
      label_tasks_done: overviews.reduce((acc, item) => acc + item.summary.label_tasks_done, 0),
    },
    label_schedule_summary: {
      planned: overviews.reduce((acc, item) => acc + item.label_schedule_summary.planned, 0),
      done: overviews.reduce((acc, item) => acc + item.label_schedule_summary.done, 0),
      skipped: overviews.reduce((acc, item) => acc + item.label_schedule_summary.skipped, 0),
      cancelled: overviews.reduce((acc, item) => acc + item.label_schedule_summary.cancelled, 0),
    },
    results: overviews.flatMap((item) => item.results).sort((a, b) => String(b.happened_at).localeCompare(String(a.happened_at))),
  };
}

/** Address of the full-screen reconciliation page (opened in its own tab, `?site=` preselects a site). */
export const TRACEABILITY_RECONCILIATION_HASH = "#traceability-reconciliation";

export function parseTraceabilityReconciliationHash(rawHash: string) {
  const hash = String(rawHash || "");
  if (!hash.startsWith(TRACEABILITY_RECONCILIATION_HASH)) {
    return { active: false, siteId: "" };
  }
  const queryIndex = hash.indexOf("?");
  if (queryIndex === -1) {
    return { active: true, siteId: "" };
  }
  const params = new URLSearchParams(hash.slice(queryIndex + 1));
  return {
    active: true,
    siteId: String(params.get("site") || "").trim(),
  };
}
