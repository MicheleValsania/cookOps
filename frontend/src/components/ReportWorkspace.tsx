import { useEffect, useMemo, useState } from "react";
import { changeRangeEnd, changeRangeStart, localIsoDate } from "../lib/dates";
import { downloadCsv } from "../lib/export";
import { printHtml } from "../lib/print";
import { escapeHtml } from "../lib/text";
import { Panel } from "./Panel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

/** A label photo of the traceability queue, with what its extraction and reconciliation say. */
export type TraceabilityReportRow = {
  document_id: string;
  filename: string;
  document_status: string;
  validation_status: string;
  created_at?: string;
  extraction?: { status?: string | null } | null;
  productGuess: string;
  supplierName: string;
  originLotCode: string;
  supplierLotCode: string;
  productionDate: string;
  dlcDate: string;
  reviewNotes: string;
  reviewedAt: string;
  allocatedQty: string;
  allocatedUnit: string;
  linkedDocumentName: string;
};

/** A temperature reading, `isAlert` when above its reference. */
export type TemperatureReportRow = {
  id: string;
  register_name?: string | null;
  cold_point_name?: string | null;
  sector_name?: string | null;
  reference_temperature_celsius?: string | null;
  temperature_celsius?: string | null;
  unit?: string | null;
  observed_at?: string | null;
  source?: string | null;
  isAlert: boolean;
};

type Props = {
  traceabilityRows: TraceabilityReportRow[];
  temperatureRows: TemperatureReportRow[];
  siteName: string;
  /** BCP 47 locale for the date printed on PDFs (fr-FR, it-IT, en-GB). */
  locale: string;
  t: Translate;
  notifyError: (text: string) => void;
};

const FILTERS_STORAGE_KEY = "cookops_report_filters_v1";
const SCREEN_ROWS_TRACEABILITY = 80;
const SCREEN_ROWS_TEMPERATURE = 120;

function storedFilters(): Record<string, unknown> | null {
  try {
    const raw = localStorage.getItem(FILTERS_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function dateTime(value: unknown): string {
  return String(value || "-").replace("T", " ").slice(0, 19);
}

function allocated(row: TraceabilityReportRow): string {
  return row.allocatedQty !== "-" ? `${row.allocatedQty} ${row.allocatedUnit !== "-" ? row.allocatedUnit : ""}`.trim() : "-";
}

function includes(value: unknown, query: string): boolean {
  return String(value || "").toLowerCase().includes(query);
}

/**
 * Reports: label photos (traceability) and temperature readings of the site, filtered by dates, status and
 * text, on screen and exported as PDF or CSV with the same columns.
 */
export function ReportWorkspace({ traceabilityRows, temperatureRows, siteName, locale, t, notifyError }: Props) {
  // Reports open on today; the other filters are remembered.
  const [dateFrom, setDateFrom] = useState(() => localIsoDate());
  const [dateTo, setDateTo] = useState(() => localIsoDate());
  const [reviewStatus, setReviewStatus] = useState(() => String(storedFilters()?.review_status ?? "all"));
  const [search, setSearch] = useState(() => String(storedFilters()?.search ?? ""));
  const [onlyAnomalies, setOnlyAnomalies] = useState(() => Boolean(storedFilters()?.only_anomalies ?? false));
  const [supplierSearch, setSupplierSearch] = useState(() => String(storedFilters()?.supplier_search ?? ""));
  const [productSearch, setProductSearch] = useState(() => String(storedFilters()?.product_search ?? ""));
  const [lotSearch, setLotSearch] = useState(() => String(storedFilters()?.lot_search ?? ""));

  useEffect(() => {
    try {
      localStorage.setItem(
        FILTERS_STORAGE_KEY,
        JSON.stringify({
          date_from: dateFrom,
          date_to: dateTo,
          review_status: reviewStatus,
          search,
          only_anomalies: onlyAnomalies,
          supplier_search: supplierSearch,
          product_search: productSearch,
          lot_search: lotSearch,
        }),
      );
    } catch {
      // Storage unavailable (private browsing): filters are simply not remembered.
    }
  }, [dateFrom, dateTo, reviewStatus, search, onlyAnomalies, supplierSearch, productSearch, lotSearch]);

  const filteredTraceability = useMemo(() => {
    const q = search.trim().toLowerCase();
    const supplierQ = supplierSearch.trim().toLowerCase();
    const productQ = productSearch.trim().toLowerCase();
    const lotQ = lotSearch.trim().toLowerCase();
    return traceabilityRows.filter((row) => {
      const createdAt = String(row.created_at || "").slice(0, 10);
      if (dateFrom && createdAt && createdAt < dateFrom) return false;
      if (dateTo && createdAt && createdAt > dateTo) return false;
      if (reviewStatus !== "all" && row.validation_status !== reviewStatus) return false;
      if (onlyAnomalies && !["rejected", "failed", "pending_review"].includes(row.validation_status)) return false;
      if (supplierQ && !includes(row.supplierName, supplierQ)) return false;
      if (productQ && !includes(row.productGuess, productQ)) return false;
      if (lotQ && !includes(row.originLotCode, lotQ) && !includes(row.supplierLotCode, lotQ)) return false;
      if (!q) return true;
      return [row.filename, row.productGuess, row.supplierName, row.originLotCode, row.supplierLotCode, row.dlcDate, row.reviewNotes].some(
        (value) => includes(value, q),
      );
    });
  }, [traceabilityRows, dateFrom, dateTo, reviewStatus, search, onlyAnomalies, supplierSearch, productSearch, lotSearch]);

  const filteredTemperatures = useMemo(() => {
    const q = search.trim().toLowerCase();
    return temperatureRows.filter((row) => {
      const observedAt = String(row.observed_at || "").slice(0, 10);
      if (dateFrom && observedAt && observedAt < dateFrom) return false;
      if (dateTo && observedAt && observedAt > dateTo) return false;
      if ((reviewStatus === "alert_only" || onlyAnomalies) && !row.isAlert) return false;
      if (!q) return true;
      return [row.sector_name, row.cold_point_name, row.register_name, row.source].some((value) => includes(value, q));
    });
  }, [temperatureRows, dateFrom, dateTo, reviewStatus, search, onlyAnomalies]);

  function resetFilters() {
    setDateFrom(localIsoDate());
    setDateTo(localIsoDate());
    setReviewStatus("all");
    setSearch("");
    setOnlyAnomalies(false);
    setSupplierSearch("");
    setProductSearch("");
    setLotSearch("");
  }

  function showToday() {
    const today = localIsoDate();
    setDateFrom(today);
    setDateTo(today);
  }

  function showCurrentMonth() {
    const today = localIsoDate();
    setDateFrom(`${today.slice(0, 8)}01`);
    setDateTo(today);
  }

  function statusLabel(value: string) {
    const normalized = String(value || "").trim().toLowerCase();
    if (normalized === "validated") return t("trace.status.validated");
    if (normalized === "rejected") return t("trace.status.rejected");
    if (normalized === "pending_review") return t("report.status.pending");
    if (normalized === "failed") return t("trace.status.failed");
    return normalized || "-";
  }

  // Source of a reading as the kitchen app sends it (apps/traccia, SOURCE_CHOICES).
  function sourceLabel(source: string | null | undefined) {
    const key = String(source || "").trim().toUpperCase();
    if (key === "MANUAL_PRESET") return t("report.temp.sourceManual");
    if (key === "MANUAL_OUT_OF_RANGE") return t("report.temp.sourceManualOutOfRange");
    if (key === "OCR_PHOTO_CONFIRMED") return t("report.temp.sourcePhoto");
    return source || "-";
  }

  // Same columns, in the same order, on screen, in print/PDF and in the CSV export.
  function traceabilityHeaders() {
    return [
      t("common.photo"),
      t("table.product"),
      t("table.supplier"),
      t("trace.field.originLot"),
      t("trace.field.supplierLot"),
      t("trace.field.productionDate"),
      t("trace.field.dlc"),
      t("report.trace.allocatedQty"),
      t("report.trace.linkedDocument"),
      t("common.ocr"),
      t("report.trace.validation"),
      t("trace.field.reviewNotes"),
      t("report.trace.reviewedAt"),
    ];
  }

  function traceabilityCells(row: TraceabilityReportRow): string[] {
    return [
      row.filename,
      row.productGuess,
      row.supplierName,
      row.originLotCode,
      row.supplierLotCode,
      row.productionDate,
      row.dlcDate,
      allocated(row),
      row.linkedDocumentName,
      String(row.extraction?.status || row.document_status || "-"),
      statusLabel(row.validation_status),
      row.reviewNotes,
      dateTime(row.reviewedAt),
    ];
  }

  function temperatureHeaders() {
    return [
      t("report.temp.sector"),
      t("report.temp.coldPoint"),
      t("report.temp.temperature"),
      t("report.temp.status"),
      t("report.temp.reference"),
      t("report.temp.observedAt"),
      t("report.temp.source"),
    ];
  }

  function temperatureCells(row: TemperatureReportRow): string[] {
    return [
      row.sector_name || "-",
      row.cold_point_name || row.register_name || "-",
      `${row.temperature_celsius || "-"} ${row.unit || "C"}`,
      t(row.isAlert ? "report.temp.alert" : "report.temp.ok"),
      row.reference_temperature_celsius || "-",
      dateTime(row.observed_at),
      sourceLabel(row.source),
    ];
  }

  function exportPdf(title: string, headers: string[], rows: string[][]) {
    const head = headers.map((item) => `<th>${escapeHtml(item)}</th>`).join("");
    const body = rows.map((row) => `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
    const filters = `${dateFrom || t("report.pdf.all")} → ${dateTo || t("report.pdf.all")} / ${reviewStatus}`;
    const html = `<!doctype html><html><head><meta charset="utf-8" /><title>${escapeHtml(title)}</title>
  <style>
    body { font-family: Arial, sans-serif; color: #0f172a; margin: 24px; }
    h1 { font-size: 24px; margin: 0 0 8px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { border: 1px solid #cbd5e1; padding: 8px; text-align: left; vertical-align: top; }
    th { background: #eef5df; }
    .meta { display: flex; gap: 16px; margin-bottom: 16px; font-size: 12px; color: #475569; }
    .meta strong { display: block; font-size: 11px; text-transform: uppercase; color: #64748b; }
    @page { size: A4 landscape; margin: 12mm; }
  </style></head><body>
  <h1>${escapeHtml(title)}</h1>
  <div class="meta">
    <div><strong>${escapeHtml(t("report.pdf.site"))}</strong>${escapeHtml(siteName || "-")}</div>
    <div><strong>${escapeHtml(t("report.pdf.generatedAt"))}</strong>${escapeHtml(new Date().toLocaleString(locale))}</div>
    <div><strong>${escapeHtml(t("report.pdf.filters"))}</strong>${escapeHtml(filters)}</div>
  </div>
  <table><thead><tr>${head}</tr></thead>
  <tbody>${body || `<tr><td colspan="${headers.length}">${escapeHtml(t("report.pdf.noData"))}</td></tr>`}</tbody></table>
</body></html>`;
    if (!printHtml(html)) notifyError(t("msg.pdfWindowBlocked"));
  }

  const period = `${dateFrom || "all"}-${dateTo || "all"}`;

  return (
    <div className="grid grid-single">
      <Panel
        id="report.filters"
        t={t}
        title={t("report.filtersTitle")}
        subtitle={t("report.filtersIntro")}
        canExpand={false}
        actions={
          <>
            <button type="button" onClick={showToday}>{t("report.today")}</button>
            <button type="button" onClick={showCurrentMonth}>{t("report.currentMonth")}</button>
            <button type="button" onClick={resetFilters}>{t("report.resetFilters")}</button>
            <button type="button" onClick={() => window.print()}>{t("report.printPage")}</button>
          </>
        }
      >
        <div className="filters-grid">
          <div>
            <label>{t("report.dateFrom")}</label>
            <input type="date" value={dateFrom} onChange={(e) => changeRangeStart(e.target.value, dateTo, setDateFrom, setDateTo)} />
          </div>
          <div>
            <label>{t("report.dateTo")}</label>
            <input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => changeRangeEnd(e.target.value, dateFrom, setDateFrom, setDateTo)} />
          </div>
          <div>
            <label>{t("report.statusFilter")}</label>
            <select value={reviewStatus} onChange={(e) => setReviewStatus(e.target.value)}>
              <option value="all">{t("report.status.all")}</option>
              <option value="pending_review">{t("report.status.pending")}</option>
              <option value="validated">{t("report.status.validated")}</option>
              <option value="rejected">{t("report.status.rejected")}</option>
              <option value="failed">{t("report.status.ocrFailed")}</option>
              <option value="alert_only">{t("report.status.alertOnly")}</option>
            </select>
          </div>
          <div>
            <label>{t("report.search")}</label>
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("report.searchPlaceholder")} />
          </div>
          <div>
            <label>{t("report.supplierFilter")}</label>
            <input value={supplierSearch} onChange={(e) => setSupplierSearch(e.target.value)} placeholder="Marée Provençale..." />
          </div>
          <div>
            <label>{t("report.productFilter")}</label>
            <input value={productSearch} onChange={(e) => setProductSearch(e.target.value)} placeholder="Dorade, filet..." />
          </div>
          <div>
            <label>{t("report.lotFilter")}</label>
            <input value={lotSearch} onChange={(e) => setLotSearch(e.target.value)} placeholder="TOURN-2026-003..." />
          </div>
          <div className="checkline report-checkline">
            <input type="checkbox" checked={onlyAnomalies} onChange={(e) => setOnlyAnomalies(e.target.checked)} />
            <span>{t("report.onlyAnomalies")}</span>
          </div>
        </div>
      </Panel>

      <Panel
        id="report.traceability"
        t={t}
        title={`1. ${t("report.traceTitle")}`}
        subtitle={t("report.traceIntro")}
        actions={
          <>
            <button type="button" onClick={() => exportPdf(t("report.traceTitle"), traceabilityHeaders(), filteredTraceability.map(traceabilityCells))}>
              {t("report.pdf")}
            </button>
            <button
              type="button"
              onClick={() => downloadCsv(`report-tracciabilita-${period}.csv`, traceabilityHeaders(), filteredTraceability.map(traceabilityCells))}
            >
              {t("report.csv")}
            </button>
          </>
        }
      >
        {filteredTraceability.length === 0 ? (
          traceabilityRows.length === 0 ? (
            <p className="muted">{t("report.trace.empty")}</p>
          ) : (
            <div className="muted">
              <p>{t("report.trace.noMatch")}</p>
              <p>{t("report.trace.totalCount", { count: traceabilityRows.length })}</p>
            </div>
          )
        ) : (
          <div className="sheet-wrap">
            <table className="sheet-table">
              <thead>
                <tr>
                  {traceabilityHeaders().map((label) => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filteredTraceability.slice(0, SCREEN_ROWS_TRACEABILITY).map((row) => {
                  const cells = traceabilityCells(row);
                  const status = String(row.validation_status || "").trim().toLowerCase();
                  return (
                    <tr key={row.document_id}>
                      {cells.slice(0, 10).map((cell, index) => (
                        <td key={index}>{cell}</td>
                      ))}
                      <td>
                        <span className={`status-chip status-chip--report-${status || "neutral"}`}>{cells[10]}</span>
                      </td>
                      <td className="report-note-cell">{cells[11]}</td>
                      <td>{cells[12]}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        id="report.temperature"
        t={t}
        title={`2. ${t("report.temp.title")}`}
        subtitle={t("report.temp.intro")}
        actions={
          <>
            <button type="button" onClick={() => exportPdf(t("report.temp.title"), temperatureHeaders(), filteredTemperatures.map(temperatureCells))}>
              {t("report.pdf")}
            </button>
            <button
              type="button"
              onClick={() => downloadCsv(`report-temperature-${period}.csv`, temperatureHeaders(), filteredTemperatures.map(temperatureCells))}
            >
              {t("report.csv")}
            </button>
          </>
        }
      >
        {filteredTemperatures.length === 0 ? (
          <p className="muted">{t("report.temp.empty")}</p>
        ) : (
          <div className="sheet-wrap">
            <table className="sheet-table">
              <thead>
                <tr>
                  {temperatureHeaders().map((header) => (
                    <th key={header}>{header}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filteredTemperatures.slice(0, SCREEN_ROWS_TEMPERATURE).map((row) => {
                  const cells = temperatureCells(row);
                  return (
                    <tr key={row.id} className={row.isAlert ? "report-row--alert" : undefined}>
                      <td>{cells[0]}</td>
                      <td>{cells[1]}</td>
                      <td>{cells[2]}</td>
                      <td>
                        <span className={`status-chip ${row.isAlert ? "status-chip--report-alert" : "status-chip--report-ok"}`}>{cells[3]}</span>
                      </td>
                      <td>{cells[4]}</td>
                      <td>{cells[5]}</td>
                      <td>{cells[6]}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
