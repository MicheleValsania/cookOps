import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { PRODUCT_CATEGORY_OPTIONS, productCategoryLabel } from "../lib/categories";
import { getDocumentFileUrl } from "../lib/documents";
import {
  type CheckDelivery,
  type CheckException,
  type CheckLot,
  type CheckResponse,
  exceptionCounts,
  isoDay,
  LINE_REASONS,
  lineChoices,
  lotsOfLine,
  sortedExceptions,
} from "../lib/receptionCheck";
import { Panel } from "./Panel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Props = {
  siteId: string;
  locale: string;
  t: Translate;
  notifyError: (text: string) => void;
};

function daysAgo(days: number): string {
  const day = new Date();
  day.setDate(day.getDate() - days);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}

async function errorText(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return String(body?.detail ?? response.statusText);
  } catch {
    return response.statusText;
  }
}

/**
 * Reception check: replaces the manual label ↔ invoice reconciliation. Lines and photos are linked
 * automatically; this page lists the deliveries and, for each, only what needs a decision.
 */
export function ReceptionCheckWorkspace({ siteId, locale, t, notifyError }: Props) {
  const [dateFrom, setDateFrom] = useState(() => daysAgo(6));
  const [dateTo, setDateTo] = useState(() => daysAgo(0));
  const [onlyToReview, setOnlyToReview] = useState(true);
  const [data, setData] = useState<CheckResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [editingCategories, setEditingCategories] = useState(false);
  const [lineNotes, setLineNotes] = useState<Record<string, string>>({});
  // The parent gives new functions at each render: kept aside so that loading depends only on site and period.
  const report = useRef({ t, notifyError });
  report.current = { t, notifyError };

  const load = useCallback(async () => {
    if (!siteId) return;
    setLoading(true);
    try {
      const query = new URLSearchParams({ site: siteId, date_from: dateFrom, date_to: dateTo });
      const response = await apiFetch(`/haccp/reception-checks/?${query.toString()}`);
      if (!response.ok) {
        report.current.notifyError(report.current.t("receptionCheck.loadFailed", { detail: await errorText(response) }));
        return;
      }
      setData((await response.json()) as CheckResponse);
    } catch (error) {
      report.current.notifyError(report.current.t("receptionCheck.loadFailed", { detail: error instanceof Error ? error.message : String(error) }));
    } finally {
      setLoading(false);
    }
  }, [siteId, dateFrom, dateTo]);

  useEffect(() => {
    void load();
  }, [load]);

  async function post(path: string, body: Record<string, unknown>, key: string) {
    setBusy(key);
    try {
      const response = await apiFetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ site: siteId, ...body }) });
      if (!response.ok) {
        notifyError(t("receptionCheck.saveFailed", { detail: await errorText(response) }));
        return;
      }
      await load();
    } finally {
      setBusy("");
    }
  }

  const decideLot = (lotId: string, action: string, lineId?: string) =>
    post(`/haccp/reception-checks/lots/${lotId}/`, { action, line_id: lineId }, `lot:${lotId}`);
  const resolveLine = (lineId: string, reason: string) =>
    post(`/haccp/reception-checks/lines/${lineId}/`, { reason, note: lineNotes[lineId] ?? "" }, `line:${lineId}`);

  async function saveCategories(categories: string[]) {
    const response = await apiFetch("/organization/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ traceability_sensitive_categories: categories }),
    });
    if (!response.ok) {
      notifyError(t("receptionCheck.saveFailed", { detail: await errorText(response) }));
      return;
    }
    await load();
  }

  const deliveries = useMemo(
    () => (data?.deliveries ?? []).filter((delivery) => !onlyToReview || delivery.status !== "ok"),
    [data, onlyToReview],
  );
  const counts = useMemo(() => exceptionCounts(data?.deliveries ?? []), [data]);
  const okCount = (data?.deliveries ?? []).filter((delivery) => delivery.status === "ok").length;

  const time = (value: string | null) =>
    value ? new Date(value).toLocaleString(locale, { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";

  const lotLabel = (lot: CheckLot | undefined) =>
    lot ? [lot.internal_lot_code, lot.product, lot.supplier_lot_code && t("receptionCheck.lot", { lot: lot.supplier_lot_code }), lot.dlc_date && `DLC ${isoDay(lot.dlc_date)}`].filter(Boolean).join(" · ") : "";

  function photoLinks(lot: CheckLot | undefined) {
    return (lot?.document_ids ?? []).map((id, index) => (
      <a key={id} href={getDocumentFileUrl({ id })} target="_blank" rel="noreferrer">
        {t("receptionCheck.photo", { n: index + 1 })}
      </a>
    ));
  }

  function exceptionRow(delivery: CheckDelivery, exception: CheckException, index: number) {
    const lotById = new Map(delivery.lots.map((lot) => [lot.id, lot]));
    const lineById = new Map(delivery.lines.map((line) => [line.id, line]));
    const key = `${delivery.key}:${index}`;
    if (exception.kind === "missing_photo") {
      const line = lineById.get(exception.line_id);
      return (
        <li key={key} className="reception-check__exception reception-check__exception--critical">
          <strong>{t("receptionCheck.kind.missing_photo")}</strong> — {line?.name} ({line?.qty_value} {line?.qty_unit})
          <p className="muted">{t("receptionCheck.help.missing_photo")}</p>
          <div className="entry-actions no-print">
            <input
              placeholder={t("receptionCheck.notePlaceholder")}
              value={lineNotes[exception.line_id] ?? ""}
              onChange={(event) => setLineNotes((current) => ({ ...current, [exception.line_id]: event.target.value }))}
            />
            {LINE_REASONS.map((reason) => (
              <button key={reason} type="button" disabled={Boolean(busy)} onClick={() => void resolveLine(exception.line_id, reason)}>
                {t(`receptionCheck.reason.${reason}`)}
              </button>
            ))}
          </div>
        </li>
      );
    }
    if (exception.kind === "photo_without_line" || exception.kind === "doubtful") {
      const lot = lotById.get(exception.lot_id);
      const proposed = exception.kind === "doubtful" ? lineById.get(exception.line_id) : undefined;
      return (
        <li key={key} className="reception-check__exception">
          <strong>{t(`receptionCheck.kind.${exception.kind}`)}</strong> — {lotLabel(lot)} {photoLinks(lot)}
          {proposed ? <p>{t("receptionCheck.proposed", { line: proposed.name })}</p> : <p className="muted">{t("receptionCheck.help.photo_without_line")}</p>}
          <div className="entry-actions no-print">
            {proposed ? (
              <button type="button" disabled={Boolean(busy)} onClick={() => void decideLot(exception.lot_id, "link", proposed.id)}>
                {t("receptionCheck.confirm")}
              </button>
            ) : null}
            {delivery.lines.length ? (
              <select
                value=""
                disabled={Boolean(busy)}
                onChange={(event) => event.target.value && void decideLot(exception.lot_id, "link", event.target.value)}
              >
                <option value="">{t("receptionCheck.linkTo")}</option>
                {lineChoices(delivery)
                  .filter((line) => line.id !== proposed?.id)
                  .map((line) => (
                    <option key={line.id} value={line.id}>
                      {line.name} ({line.qty_value} {line.qty_unit})
                    </option>
                  ))}
              </select>
            ) : null}
            <button type="button" disabled={Boolean(busy)} onClick={() => void decideLot(exception.lot_id, "no_line")}>
              {t("receptionCheck.notThisNote")}
            </button>
          </div>
        </li>
      );
    }
    if (exception.kind === "lot_incomplete") {
      const lot = lotById.get(exception.lot_id);
      const what = lot?.status === "DRAFT" ? t("receptionCheck.unread") : (lot?.to_check ?? []).map((field) => t(`receptionCheck.field.${field}`)).join(", ");
      return (
        <li key={key} className="reception-check__exception">
          <strong>{t("receptionCheck.kind.lot_incomplete")}</strong> — {lotLabel(lot)} : {what} {photoLinks(lot)}
          <p className="muted">{t("receptionCheck.help.lot_incomplete")}</p>
        </li>
      );
    }
    return (
      <li key={key} className="reception-check__exception">
        <strong>{t(`receptionCheck.kind.${exception.kind}`)}</strong>
        <p className="muted">{t(`receptionCheck.help.${exception.kind}`)}</p>
      </li>
    );
  }

  const categories = data?.sensitive_categories ?? [];

  return (
    <Panel
      id="trace.receptionCheck"
      className="reception-check"
      t={t}
      title={t("receptionCheck.title")}
      subtitle={t("receptionCheck.subtitle")}
      actions={
        <div className="entry-actions no-print">
          <label>
            {t("receptionCheck.from")} <input type="date" value={dateFrom} max={dateTo} onChange={(event) => setDateFrom(event.target.value)} />
          </label>
          <label>
            {t("receptionCheck.to")} <input type="date" value={dateTo} min={dateFrom} onChange={(event) => setDateTo(event.target.value)} />
          </label>
          <label>
            <input type="checkbox" checked={onlyToReview} onChange={(event) => setOnlyToReview(event.target.checked)} /> {t("receptionCheck.onlyToReview")}
          </label>
          <button type="button" onClick={() => void load()} disabled={loading}>
            {loading ? t("receptionCheck.loading") : t("receptionCheck.refresh")}
          </button>
        </div>
      }
    >
      <div className="traceability-compact-summary">
        <span>
          <strong>{okCount}</strong> {t("receptionCheck.count.ok")}
        </span>
        {(Object.keys(counts) as CheckException["kind"][]).map((kind) => (
          <span key={kind}>
            <strong>{counts[kind]}</strong> {t(`receptionCheck.kind.${kind}`)}
          </span>
        ))}
      </div>

      <p className="muted">
        {t("receptionCheck.categories", { list: categories.map((slug) => productCategoryLabel(t, slug)).join(", ") || "—" })}{" "}
        <button type="button" className="link-btn no-print" onClick={() => setEditingCategories((value) => !value)}>
          {t("action.edit")}
        </button>
      </p>
      {editingCategories ? (
        <div className="entry-actions no-print">
          {PRODUCT_CATEGORY_OPTIONS.filter(Boolean).map((slug) => (
            <label key={slug}>
              <input
                type="checkbox"
                checked={categories.includes(slug)}
                onChange={(event) =>
                  void saveCategories(event.target.checked ? [...categories, slug] : categories.filter((item) => item !== slug))
                }
              />{" "}
              {productCategoryLabel(t, slug)}
            </label>
          ))}
          <p className="muted">{t("receptionCheck.categoriesHelp")}</p>
        </div>
      ) : null}

      {!deliveries.length ? <p className="muted">{loading ? t("receptionCheck.loading") : t(onlyToReview ? "receptionCheck.nothingToReview" : "receptionCheck.none")}</p> : null}

      {deliveries.map((delivery) => (
        <article key={delivery.key} className={`reception-check__delivery reception-check__delivery--${delivery.status}`}>
          <h3>
            {time(delivery.received_at)} · {delivery.supplier_name || t("receptionCheck.unknownSupplier")} ·{" "}
            {delivery.receipt ? t("receptionCheck.note", { number: delivery.receipt.delivery_note_number }) : t("receptionCheck.noNote")}
            {delivery.receipt?.invoices.length ? ` · ${delivery.receipt.invoices.map((invoice) => t("receptionCheck.invoice", { number: invoice.invoice_number })).join(", ")}` : ""}
            {" — "}
            <span className={delivery.status === "ok" ? "status-ok" : "status-warn"}>
              {delivery.status === "ok" ? t("receptionCheck.status.ok") : t("receptionCheck.status.to_review", { count: delivery.exceptions.length })}
            </span>
          </h3>

          {delivery.exceptions.length ? <ul className="reception-check__exceptions">{sortedExceptions(delivery.exceptions).map((exception, index) => exceptionRow(delivery, exception, index))}</ul> : null}

          {delivery.lines.some((line) => line.sensitive) ? (
            <div className="sheet-wrap">
              <table className="sheet-table">
                <thead>
                  <tr>
                    <th>{t("receptionCheck.col.product")}</th>
                    <th>{t("receptionCheck.col.qty")}</th>
                    <th>{t("receptionCheck.col.lots")}</th>
                  </tr>
                </thead>
                <tbody>
                  {delivery.lines
                    .filter((line) => line.sensitive)
                    .map((line) => (
                      <tr key={line.id}>
                        <td>
                          {line.name}
                          {line.category ? <span className="muted"> · {productCategoryLabel(t, line.category)}</span> : null}
                        </td>
                        <td>
                          {line.qty_value} {line.qty_unit}
                        </td>
                        <td>
                          {lotsOfLine(delivery, line).map(({ link, lot }) => (
                            <div key={lot.id}>
                              {lotLabel(lot)} <span className="muted">({t(`receptionCheck.how.${link.how}`)})</span>{" "}
                              {link.how === "confirmed" ? (
                                <button type="button" className="link-btn no-print" disabled={Boolean(busy)} onClick={() => void decideLot(lot.id, "reset")}>
                                  {t("receptionCheck.undo")}
                                </button>
                              ) : (
                                <button type="button" className="link-btn no-print" disabled={Boolean(busy)} onClick={() => void decideLot(lot.id, "unlink", line.id)}>
                                  {t("receptionCheck.notThisLine")}
                                </button>
                              )}
                            </div>
                          ))}
                          {line.resolution ? (
                            <div className="muted">
                              {t(`receptionCheck.reason.${line.resolution.reason}`)}
                              {line.resolution.note ? ` — ${line.resolution.note}` : ""}
                              {!line.resolution.auto ? (
                                <>
                                  {" "}
                                  <button type="button" className="link-btn no-print" disabled={Boolean(busy)} onClick={() => void resolveLine(line.id, "")}>
                                    {t("receptionCheck.undo")}
                                  </button>
                                </>
                              ) : null}
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {delivery.lots.some((lot) => lot.decision?.action === "no_line") ? (
            <p className="muted">
              {t("receptionCheck.putAside")}{" "}
              {delivery.lots
                .filter((lot) => lot.decision?.action === "no_line")
                .map((lot) => (
                  <button key={lot.id} type="button" className="link-btn no-print" disabled={Boolean(busy)} onClick={() => void decideLot(lot.id, "reset")}>
                    {lot.internal_lot_code} ↺
                  </button>
                ))}
            </p>
          ) : null}
        </article>
      ))}
    </Panel>
  );
}
