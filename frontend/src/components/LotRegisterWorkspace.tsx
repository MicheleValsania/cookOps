import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { getDocumentFileUrl } from "../lib/documents";
import {
  CLOSE_OUTCOMES,
  lotState,
  productName,
  type Recall,
  REGISTER_STATES,
  type RegisterLot,
  registerQuery,
  SEVERITIES,
} from "../lib/lotRegister";
import { Panel } from "./Panel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type SiteRow = { id: string; name: string; code: string; is_active: boolean };

type Props = {
  siteId: string;
  sites: SiteRow[];
  locale: string;
  t: Translate;
  notifyError: (text: string) => void;
  notifyOk: (text: string) => void;
};

function today(): string {
  const day = new Date();
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}

async function detailOf(response: Response): Promise<string> {
  const body = await response.json().catch(() => ({}));
  return String(body?.detail ?? response.statusText);
}

/**
 * Register of lots (observed / deduced), recall of a lot over points and transformations, lots in use on a day,
 * and what the person in charge records on a lot (finished, date read wrong, block, live shellfish, recall).
 */
export function LotRegisterWorkspace({ siteId, sites, locale, t, notifyError, notifyOk }: Props) {
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [point, setPoint] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [rows, setRows] = useState<RegisterLot[]>([]);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<string>("");
  const [recall, setRecall] = useState<Recall | null>(null);
  const [day, setDay] = useState(today);
  const [inUse, setInUse] = useState<(RegisterLot & { evidence: string })[] | null>(null);
  const [reason, setReason] = useState("");
  const [newDate, setNewDate] = useState("");
  const [newKind, setNewKind] = useState("");
  const [outcome, setOutcome] = useState<string>("consumed");
  const [severity, setSeverity] = useState<string>("major");
  const [busy, setBusy] = useState(false);
  const report = useRef({ t, notifyError });
  report.current = { t, notifyError };

  const filters = useCallback(
    () => ({ site: siteId, q, state, point, date_from: dateFrom, date_to: dateTo }),
    [siteId, q, state, point, dateFrom, dateTo],
  );

  const load = useCallback(async () => {
    if (!siteId) return;
    setLoading(true);
    try {
      const response = await apiFetch(`/haccp/lot-register/?${registerQuery(filters())}`);
      if (!response.ok) {
        report.current.notifyError(report.current.t("register.loadFailed", { detail: await detailOf(response) }));
        return;
      }
      setRows(((await response.json()) as { results: RegisterLot[] }).results);
    } finally {
      setLoading(false);
    }
  }, [siteId, filters]);

  const loadRecall = useCallback(
    async (lotId: string) => {
      if (!lotId) {
        setRecall(null);
        return;
      }
      const response = await apiFetch(`/haccp/lots/${lotId}/recall/?site=${encodeURIComponent(siteId)}`);
      if (!response.ok) {
        report.current.notifyError(report.current.t("register.loadFailed", { detail: await detailOf(response) }));
        return;
      }
      setRecall((await response.json()) as Recall);
    },
    [siteId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void loadRecall(selected);
  }, [selected, loadRecall]);

  async function downloadCsv() {
    const response = await apiFetch(`/haccp/lot-register/?${registerQuery({ ...filters(), export: "csv" })}`, {}, false);
    if (!response.ok) {
      notifyError(t("register.loadFailed", { detail: await detailOf(response) }));
      return;
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `registre-lots-${today()}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function loadInUse() {
    const response = await apiFetch(`/haccp/lots-in-use/?${registerQuery({ site: siteId, day })}`);
    if (!response.ok) {
      notifyError(t("register.loadFailed", { detail: await detailOf(response) }));
      return;
    }
    setInUse(((await response.json()) as { results: (RegisterLot & { evidence: string })[] }).results);
  }

  async function act(path: string, body: Record<string, unknown>, done: string) {
    if (!selected) return;
    setBusy(true);
    try {
      const response = await apiFetch(`/haccp/lots/${selected}/${path}/`, { method: "POST", body: JSON.stringify({ site: siteId, ...body }) });
      if (!response.ok) {
        notifyError(t("register.actionFailed", { detail: await detailOf(response) }));
        return;
      }
      notifyOk(t(done));
      setReason("");
      await Promise.all([load(), loadRecall(selected)]);
    } finally {
      setBusy(false);
    }
  }

  const date = (value: string | null | undefined) => (value ? new Date(value).toLocaleDateString(locale) : "");
  const time = (value: string | null | undefined) =>
    value ? new Date(value).toLocaleString(locale, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
  const stateLabel = (lot: RegisterLot) => {
    const current = lotState(lot);
    const text = current === "closed" && lot.closure ? t(`register.outcome.${lot.closure.outcome}`) : t(`register.state.${current}`);
    return <span className={current === "open" ? "status-ok" : "status-warn"}>{text}</span>;
  };

  function lotTable(list: (RegisterLot & { evidence?: string })[]) {
    return (
      <table className="data-table table-cards">
        <thead>
          <tr>
            <th>{t("register.lot")}</th>
            <th>{t("register.product")}</th>
            <th>{t("register.supplier")}</th>
            <th>{t("register.healthMark")}</th>
            <th>{t("register.received")}</th>
            <th>{t("register.date")}</th>
            <th>{t("register.status")}</th>
            <th>{t("register.points")}</th>
          </tr>
        </thead>
        <tbody>
          {list.map((lot) => (
            <tr
              key={lot.id}
              className={lot.id === selected ? "is-selected" : undefined}
              onClick={() => setSelected(lot.id === selected ? "" : lot.id)}
              style={{ cursor: "pointer" }}
            >
              <td className="card-title">
                {lot.internal_lot_code}
                <div className="muted">{lot.site.name}</div>
              </td>
              <td data-label={t("register.product")}>
                {productName(lot)}
                {lot.deduced.product && lot.observed.product_on_label ? <div className="muted">{t("register.onLabel", { text: lot.observed.product_on_label })}</div> : null}
              </td>
              <td data-label={t("register.supplier")}>
                {lot.observed.supplier_name}
                {lot.observed.supplier_lot_code ? <div className="muted">{t("register.supplierLot", { lot: lot.observed.supplier_lot_code })}</div> : null}
              </td>
              <td data-label={t("register.healthMark")}>{lot.observed.health_mark}</td>
              <td data-label={t("register.received")}>{date(lot.received_date)}</td>
              <td data-label={t("register.date")}>
                {lot.dlc_date ? `${lot.date_kind} ${date(lot.dlc_date)}` : t("register.noDate")}
                {lot.keep_label_until ? <div className="muted">{t("register.keepLabel", { date: date(lot.keep_label_until) })}</div> : null}
              </td>
              <td data-label={t("register.status")}>
                {stateLabel(lot)}
                {lot.evidence ? <div className="muted">{t(`register.evidence.${lot.evidence}`)}</div> : null}
              </td>
              <td data-label={t("register.points")}>{lot.deduced.points ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  function detail() {
    if (!recall) return null;
    const lot = recall.lot;
    const closed = lotState(lot) === "closed";
    return (
      <article className="reception-check__delivery">
        <h3>
          {t("register.detailTitle", { lot: lot.internal_lot_code, product: productName(lot) })} — {stateLabel(lot)}
        </h3>
        <p className="muted">
          {[
            lot.observed.origin_country && t("register.origin", { value: lot.observed.origin_country }),
            lot.observed.fao_area && t("register.fao", { value: lot.observed.fao_area }),
            lot.observed.quantity,
            lot.to_check.length ? t("register.toCheck", { fields: lot.to_check.join(", ") }) : "",
            lot.corrections ? t("register.corrections", { count: lot.corrections }) : "",
            t("register.keepRecord", { date: date(lot.keep_record_until) }),
          ]
            .filter(Boolean)
            .join(" · ")}{" "}
          {lot.document_ids.map((id, index) => (
            <a key={id} href={getDocumentFileUrl({ id })} target="_blank" rel="noreferrer" style={{ marginLeft: "0.5rem" }}>
              {t("receptionCheck.photo", { n: index + 1 })}
            </a>
          ))}
        </p>

        <h4>{t("register.recallPoints")}</h4>
        <ul>
          {recall.points.map((row) => (
            <li key={row.site.id}>
              <strong>{row.site.name}</strong> —{" "}
              {row.observed
                ? t("register.pointObserved", { from: time(row.from), until: date(row.until) || "?", lots: row.lots.join(", ") })
                : t("register.pointPossible")}
            </li>
          ))}
        </ul>
        {recall.upstream.length ? <p>{t("register.upstream", { lots: recall.upstream.map((row) => row.internal_lot_code).join(", ") })}</p> : null}
        {recall.derived_complete === false ? <p className="inv-notice is-warn">{t("register.derivedIncomplete")}</p> : null}
        {recall.derived.length ? <p>{t("register.derived", { lots: recall.derived.map((row) => `${row.internal_lot_code} (${row.site.name})`).join(", ") })}</p> : null}
        {recall.preparations.length ? (
          <details>
            <summary>{t("register.preparations", { count: recall.preparations.length })}</summary>
            <ul>
              {recall.preparations.map((row) => (
                <li key={row.id}>
                  {time(row.produced_at)} · {row.site} · {row.label_name} ×{row.copies}
                  {row.lot_code ? ` · ${row.lot_code}` : ""}
                  {row.dlc_date ? ` · DLC ${date(row.dlc_date)}` : ""}
                </li>
              ))}
            </ul>
          </details>
        ) : null}
        {recall.non_conformities.length ? (
          <p className="status-warn">
            {t("register.nonConformities", { list: recall.non_conformities.map((row) => `${row.title} (${row.severity || "—"}, ${row.status})`).join("; ") })}
          </p>
        ) : null}

        <h4>{t("register.actions")}</h4>
        <div className="entry-actions no-print">
          <input placeholder={t("register.reason")} value={reason} onChange={(event) => setReason(event.target.value)} size={32} />
        </div>
        <div className="entry-actions no-print">
          {!closed ? (
            <>
              <select value={outcome} onChange={(event) => setOutcome(event.target.value)}>
                {CLOSE_OUTCOMES.map((value) => (
                  <option key={value} value={value}>
                    {t(`register.outcome.${value}`)}
                  </option>
                ))}
              </select>
              <button type="button" disabled={busy} onClick={() => void act("close", { outcome, note: reason }, "register.done.closed")}>
                {t("register.close")}
              </button>
            </>
          ) : (
            <button type="button" disabled={busy || !reason} onClick={() => void act("reopen", { reason }, "register.done.reopened")}>
              {t("register.reopen")}
            </button>
          )}
          <button type="button" disabled={busy || !reason} onClick={() => void act("block", { blocked: !lot.blocked, reason }, "register.done.block")}>
            {t(lot.blocked ? "register.unblock" : "register.block")}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void act("shellfish", { live: !lot.keep_label_until }, "register.done.shellfish")}
          >
            {t(lot.keep_label_until ? "register.notShellfish" : "register.shellfish")}
          </button>
        </div>
        <div className="entry-actions no-print">
          <input type="date" value={newDate} onChange={(event) => setNewDate(event.target.value)} aria-label={t("register.newDate")} />
          <select value={newKind} onChange={(event) => setNewKind(event.target.value)} aria-label={t("register.dateKind")}>
            <option value="">{t("register.dateKindSame")}</option>
            <option value="DLC">DLC</option>
            <option value="DDM">DDM</option>
          </select>
          <button
            type="button"
            disabled={busy || !reason}
            onClick={() => void act("date", { dlc_date: newDate || null, date_kind: newKind || null, reason }, "register.done.date")}
          >
            {t("register.correctDate")}
          </button>
        </div>
        <div className="entry-actions no-print">
          <select value={severity} onChange={(event) => setSeverity(event.target.value)} aria-label={t("register.severity")}>
            {SEVERITIES.map((value) => (
              <option key={value} value={value}>
                {t(`register.severity.${value}`)}
              </option>
            ))}
          </select>
          <button type="button" className="danger" disabled={busy || !reason} onClick={() => void act("recall", { reason, severity }, "register.done.recall")}>
            {t("register.startRecall")}
          </button>
        </div>
        <p className="muted">{t("register.actionsHelp")}</p>
      </article>
    );
  }

  return (
    <Panel id="traceability-register" t={t} title={t("register.title")} subtitle={t("register.subtitle")}>
      <div className="entry-actions no-print">
        <input placeholder={t("register.search")} value={q} onChange={(event) => setQ(event.target.value)} size={28} />
        <select value={state} onChange={(event) => setState(event.target.value)} aria-label={t("register.status")}>
          {REGISTER_STATES.map((value) => (
            <option key={value} value={value}>
              {t(`register.filter.${value || "all"}`)}
            </option>
          ))}
        </select>
        <select value={point} onChange={(event) => setPoint(event.target.value)} aria-label={t("register.point")}>
          <option value="">{t("register.allPoints")}</option>
          {sites
            .filter((site) => site.is_active)
            .map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
              </option>
            ))}
        </select>
        <label>
          {t("register.from")} <input type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
        </label>
        <label>
          {t("register.to")} <input type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
        </label>
        <button type="button" onClick={() => void downloadCsv()}>
          {t("register.csv")}
        </button>
      </div>
      {loading && !rows.length ? <p className="muted">{t("register.loading")}</p> : null}
      {!loading && !rows.length ? <p className="muted">{t("register.none")}</p> : null}
      {rows.length ? lotTable(rows) : null}
      {detail()}

      <h3>{t("register.inUseTitle")}</h3>
      <div className="entry-actions no-print">
        <input type="date" value={day} onChange={(event) => setDay(event.target.value)} aria-label={t("register.inUseDay")} />
        <button type="button" onClick={() => void loadInUse()}>
          {t("register.inUseShow")}
        </button>
      </div>
      {inUse ? inUse.length ? lotTable(inUse) : <p className="muted">{t("register.none")}</p> : <p className="muted">{t("register.inUseHelp")}</p>}
    </Panel>
  );
}
