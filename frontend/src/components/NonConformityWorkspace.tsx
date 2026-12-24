import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "../api/client";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type NcStatus = "open" | "closed" | "verified";
type NonConformity = {
  id: string;
  source: "temperature" | "cleaning" | "control" | "reception" | "manual" | "traceability";
  severity?: "" | "minor" | "major" | "critical";
  lot_codes?: string[];
  status: NcStatus;
  title: string;
  description: string;
  immediate_action: string;
  root_cause: string;
  corrective_action: string;
  verification_note: string;
  cold_point_label: string;
  opened_at: string;
  opened_by_name: string | null;
  closed_at: string | null;
  closed_by_name: string | null;
  verified_at: string | null;
  verified_by_name: string | null;
  metadata: {
    kind?: string;
    temperature_celsius?: string | null;
    min_celsius?: string | null;
    max_celsius?: string | null;
    level?: string;
    action?: string;
  };
};

type Filter = "todo" | "verified" | "all";

type Props = {
  siteId: string;
  lang: string;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

const trimNumber = (value?: string | null) => (value == null ? "" : String(Number(value)).replace(".", ","));

/**
 * Non-conformities of the site: what went wrong, what was done on the spot, then the chef closes it with
 * the corrective action and checks later that it holds. Temperatures out of limits arrive here by themselves.
 */
export default function NonConformityWorkspace({ siteId, lang, t, notifyOk, notifyFailure, notifyCaught }: Props) {
  const [filter, setFilter] = useState<Filter>("todo");
  const [rows, setRows] = useState<NonConformity[]>([]);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState<{ id: string; mode: "close" | "verify" } | null>(null);
  const [rootCause, setRootCause] = useState("");
  const [correctiveAction, setCorrectiveAction] = useState("");
  const [immediateAction, setImmediateAction] = useState("");
  const [verificationNote, setVerificationNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async (wanted: Filter = filter) => {
    if (!siteId) return;
    setLoading(true);
    try {
      const response = await apiFetch(`/haccp/non-conformities/?site=${encodeURIComponent(siteId)}&status=${wanted}`);
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        notifyFailure("nc.op.load", body);
        return;
      }
      setRows(((body as { results?: NonConformity[] } | null)?.results) ?? []);
    } catch (error) {
      notifyCaught("nc.op.load", error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(filter);
    // Reload when the site or the filter changes; `load` itself is rebuilt at every render.
  }, [siteId, filter]);

  const startEditing = (row: NonConformity, mode: "close" | "verify") => {
    setEditing({ id: row.id, mode });
    setRootCause(row.root_cause);
    setCorrectiveAction(row.corrective_action);
    setImmediateAction(row.immediate_action);
    setVerificationNote("");
  };

  const send = async (row: NonConformity, payload: Record<string, string>, opKey: string, okKey: string) => {
    setBusy(true);
    try {
      const response = await apiFetch(`/haccp/non-conformities/${row.id}/?site=${encodeURIComponent(siteId)}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        notifyFailure(opKey, body);
        return;
      }
      setEditing(null);
      notifyOk(t(okKey));
      await load();
    } catch (error) {
      notifyCaught(opKey, error);
    } finally {
      setBusy(false);
    }
  };

  const submit = (row: NonConformity) => (event: FormEvent) => {
    event.preventDefault();
    if (editing?.mode === "close") {
      const payload: Record<string, string> = { action: "close", root_cause: rootCause.trim(), corrective_action: correctiveAction.trim() };
      if (!row.immediate_action && immediateAction.trim()) payload.immediate_action = immediateAction.trim();
      void send(row, payload, "nc.op.close", "nc.closed");
    } else {
      void send(row, { action: "verify", verification_note: verificationNote.trim() }, "nc.op.verify", "nc.verified");
    }
  };

  const formatDateTime = (value: string | null) => (value ? new Date(value).toLocaleString(lang, { dateStyle: "short", timeStyle: "short" }) : "");

  const what = (row: NonConformity) => {
    if (row.metadata?.kind === "temperature_out_of_range") {
      const limits = [row.metadata.min_celsius, row.metadata.max_celsius].every((value) => value != null)
        ? t("nc.limits", { min: trimNumber(row.metadata.min_celsius), max: trimNumber(row.metadata.max_celsius) })
        : "";
      return t("nc.temperatureOut", { value: trimNumber(row.metadata.temperature_celsius), limits });
    }
    if (row.metadata?.kind === "oil_check") {
      return t("nc.oilCheck", {
        level: t(`controls.oil.level.${row.metadata.level ?? "red"}`),
        action: t(`controls.oil.actionValue.${row.metadata.action ?? "none"}`),
      });
    }
    return row.description;
  };

  if (!siteId) return <section className="panel"><p className="muted">{t("validation.selectSite")}</p></section>;

  return (
    <section className="panel nc-page">
      <div className="nc-head">
        <div>
          <h2>{t("nc.title")}</h2>
          <p className="muted">{t("nc.intro")}</p>
        </div>
        <div className="space-tabs">
          {(["todo", "verified", "all"] as Filter[]).map((key) => (
            <button
              key={key}
              type="button"
              className={filter === key ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
              onClick={() => setFilter(key)}
            >
              {t(`nc.filter.${key}`)}
            </button>
          ))}
        </div>
      </div>

      {loading ? <p className="muted">{t("action.loading")}</p> : null}
      {!loading && rows.length === 0 ? <p className="muted">{t(filter === "todo" ? "nc.emptyTodo" : "nc.empty")}</p> : null}

      <ul className="nc-list">
        {rows.map((row) => (
          <li key={row.id} className={`nc-item nc-item--${row.status}`}>
            <div className="nc-item-head">
              <span className={`nc-status nc-status--${row.status}`}>{t(`nc.status.${row.status}`)}</span>
              <strong>{row.title}</strong>
              <span className="muted">
                {t(`nc.source.${row.source}`)}
                {row.severity ? ` · ${t(`nc.severity.${row.severity}`)}` : ""} · {formatDateTime(row.opened_at)}
                {row.opened_by_name ? ` · ${row.opened_by_name}` : ""}
                {row.lot_codes?.length ? ` · ${t("nc.lots", { codes: row.lot_codes.join(", ") })}` : ""}
              </span>
            </div>
            {what(row) ? <p className="nc-what">{what(row)}</p> : null}
            <dl className="nc-steps">
              <dt>{t("nc.immediateAction")}</dt>
              <dd>{row.immediate_action || <span className="nc-missing">{t("nc.none")}</span>}</dd>
              {row.status !== "open" ? (
                <>
                  {row.root_cause ? <><dt>{t("nc.rootCause")}</dt><dd>{row.root_cause}</dd></> : null}
                  <dt>{t("nc.correctiveAction")}</dt>
                  <dd>{row.corrective_action}<small>{t("nc.by", { name: row.closed_by_name || "—", date: formatDateTime(row.closed_at) })}</small></dd>
                </>
              ) : null}
              {row.status === "verified" ? (
                <>
                  <dt>{t("nc.verification")}</dt>
                  <dd>{row.verification_note || t("nc.verifiedPlain")}<small>{t("nc.by", { name: row.verified_by_name || "—", date: formatDateTime(row.verified_at) })}</small></dd>
                </>
              ) : null}
            </dl>

            {editing?.id === row.id ? (
              <form className="nc-form" onSubmit={submit(row)}>
                {editing.mode === "close" ? (
                  <>
                    {!row.immediate_action ? (
                      <label>{t("nc.immediateAction")}<textarea value={immediateAction} onChange={(event) => setImmediateAction(event.target.value)} rows={2} /></label>
                    ) : null}
                    <label>{t("nc.rootCause")} <small className="muted">{t("nc.optional")}</small>
                      <textarea value={rootCause} onChange={(event) => setRootCause(event.target.value)} rows={2} placeholder={t("nc.rootCausePlaceholder")} />
                    </label>
                    <label>{t("nc.correctiveAction")}
                      <textarea value={correctiveAction} onChange={(event) => setCorrectiveAction(event.target.value)} rows={2} required placeholder={t("nc.correctivePlaceholder")} />
                    </label>
                  </>
                ) : (
                  <label>{t("nc.verification")} <small className="muted">{t("nc.optional")}</small>
                    <textarea value={verificationNote} onChange={(event) => setVerificationNote(event.target.value)} rows={2} placeholder={t("nc.verificationPlaceholder")} />
                  </label>
                )}
                <div className="nc-actions">
                  <button type="submit" disabled={busy}>{t(editing.mode === "close" ? "nc.closeSubmit" : "nc.verifySubmit")}</button>
                  <button type="button" className="secondary-btn" onClick={() => setEditing(null)}>{t("nc.cancel")}</button>
                </div>
              </form>
            ) : (
              <div className="nc-actions">
                {row.status === "open" ? <button type="button" disabled={busy} onClick={() => startEditing(row, "close")}>{t("nc.close")}</button> : null}
                {row.status === "closed" ? <button type="button" disabled={busy} onClick={() => startEditing(row, "verify")}>{t("nc.verify")}</button> : null}
                {row.status !== "open" ? (
                  <button type="button" className="secondary-btn" disabled={busy} onClick={() => void send(row, { action: "reopen" }, "nc.op.reopen", "nc.reopened")}>{t("nc.reopen")}</button>
                ) : null}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
