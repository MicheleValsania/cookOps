import { FormEvent, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { errorMessage, isNetworkError, readApiError } from "../api/errors";
import type { NoticeTone } from "../notice";

// Automatic sources of purchase documents (a mailbox today; accounting platforms later).
// Documents they bring appear in the list of Acquisti, ready for review like an upload.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type SkippedMessage = { uid: number; from: string; subject: string; reason: string };

type ConnectorResult = {
  created?: number;
  duplicates?: number;
  read_structured?: number;
  read_ai?: number;
  read_failed?: number;
  not_read?: number;
  skipped_messages?: SkippedMessage[];
  errors?: { filename: string; detail: string }[];
  has_more?: boolean;
};

type EmailConfig = {
  host: string;
  port: number;
  username: string;
  folder: string;
  allowed_senders: string[];
  max_file_mb: number;
  start_date: string;
  ai_for_pdf: boolean;
};

type Connector = {
  id: string;
  site: string;
  site_name: string;
  kind: "email_imap";
  name: string;
  enabled: boolean;
  document_type: string;
  config: EmailConfig;
  secret_env: string;
  secret_configured: boolean;
  last_run_at: string | null;
  last_status: "never" | "running" | "ok" | "partial" | "error";
  last_result: ConnectorResult;
  last_error: string;
};

type SiteOption = { id: string; name: string };

type FormState = {
  name: string;
  site: string;
  host: string;
  port: string;
  username: string;
  folder: string;
  allowedSenders: string;
  secretEnv: string;
  aiForPdf: boolean;
  startDate: string;
};

const SECRET_PREFIX = "COOKOPS_CONNECTOR_SECRET_";

const STATUS_CHIP: Record<Connector["last_status"], string> = {
  never: "report-neutral",
  running: "report-pending_review",
  ok: "report-ok",
  partial: "report-pending_review",
  error: "report-alert",
};

function emptyForm(siteId: string): FormState {
  return {
    name: "",
    site: siteId,
    host: "",
    port: "993",
    username: "",
    folder: "INBOX",
    allowedSenders: "",
    secretEnv: `${SECRET_PREFIX}MAIL`,
    aiForPdf: true,
    startDate: "",
  };
}

function formFromConnector(connector: Connector): FormState {
  return {
    name: connector.name,
    site: connector.site,
    host: connector.config.host,
    port: String(connector.config.port ?? 993),
    username: connector.config.username,
    folder: connector.config.folder || "INBOX",
    allowedSenders: (connector.config.allowed_senders ?? []).join(", "),
    secretEnv: connector.secret_env,
    aiForPdf: connector.config.ai_for_pdf !== false,
    startDate: connector.config.start_date ?? "",
  };
}

export function InvoiceConnectorsPanel({
  t,
  sites,
  siteId,
  notify,
  onDocumentsArrived,
}: {
  t: Translate;
  sites: SiteOption[];
  siteId: string;
  notify: (tone: NoticeTone, text: string) => void;
  onDocumentsArrived: () => void;
}) {
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [saving, setSaving] = useState(false);
  const [openDetailsId, setOpenDetailsId] = useState<string | null>(null);

  // The parent recreates notify and t at every render: read them through refs so loading runs once.
  const notifyRef = useRef(notify);
  notifyRef.current = notify;
  const tRef = useRef(t);
  tRef.current = t;

  function failure(opKey: string, error: unknown) {
    const tr = tRef.current;
    const text = isNetworkError(error)
      ? tr("notice.opNetwork", { op: tr(opKey) })
      : tr("notice.opUnexpected", { op: tr(opKey), detail: errorMessage(error) });
    notifyRef.current("error", text);
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await apiFetch("/integration/connectors/");
        if (cancelled) return;
        if (!res.ok) {
          const tr = tRef.current;
          notifyRef.current("error", tr("notice.opFailed", { op: tr("connectors.opLoad"), detail: await readApiError(res) }).trim());
          return;
        }
        const rows = (await res.json()) as Connector[];
        if (!cancelled) setConnectors(rows);
      } catch (error) {
        if (!cancelled) failure("connectors.opLoad", error);
      } finally {
        if (!cancelled) setLoaded(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  function summary(result: ConnectorResult): string {
    const parts = [t("connectors.resultNew", { count: result.created ?? 0 })];
    if (result.duplicates) parts.push(t("connectors.resultDuplicates", { count: result.duplicates }));
    if (result.read_structured) parts.push(t("connectors.resultStructured", { count: result.read_structured }));
    if (result.read_ai) parts.push(t("connectors.resultAi", { count: result.read_ai }));
    if (result.not_read) parts.push(t("connectors.resultNotRead", { count: result.not_read }));
    if (result.read_failed) parts.push(t("connectors.resultFailed", { count: result.read_failed }));
    if (result.skipped_messages?.length) parts.push(t("connectors.resultSkipped", { count: result.skipped_messages.length }));
    return parts.join(" · ");
  }

  async function onRun(connector: Connector) {
    setBusyId(connector.id);
    try {
      const res = await apiFetch(`/integration/connectors/${connector.id}/run/`, { method: "POST", body: "{}" });
      if (!res.ok) {
        notify("error", t("notice.opFailed", { op: t("connectors.opRun"), detail: await readApiError(res) }).trim());
        return;
      }
      const updated = (await res.json()) as Connector;
      setConnectors((rows) => rows.map((row) => (row.id === updated.id ? updated : row)));
      if (updated.last_status === "error") {
        notify("error", t("notice.opFailed", { op: t("connectors.opRun"), detail: updated.last_error }).trim());
        return;
      }
      const result = updated.last_result ?? {};
      const more = result.has_more ? ` ${t("connectors.hasMore")}` : "";
      notify(updated.last_status === "ok" ? "ok" : "warn", `${updated.name}: ${summary(result)}.${more}`);
      if ((result.created ?? 0) > 0) onDocumentsArrived();
    } catch (error) {
      failure("connectors.opRun", error);
    } finally {
      setBusyId(null);
    }
  }

  async function onToggle(connector: Connector) {
    setBusyId(connector.id);
    try {
      const res = await apiFetch(`/integration/connectors/${connector.id}/`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !connector.enabled }),
      });
      if (!res.ok) {
        notify("error", t("notice.opFailed", { op: t("connectors.opSave"), detail: await readApiError(res) }).trim());
        return;
      }
      const updated = (await res.json()) as Connector;
      setConnectors((rows) => rows.map((row) => (row.id === updated.id ? updated : row)));
    } catch (error) {
      failure("connectors.opSave", error);
    } finally {
      setBusyId(null);
    }
  }

  async function onDelete(connector: Connector) {
    if (!window.confirm(t("connectors.confirmDelete", { name: connector.name }))) return;
    setBusyId(connector.id);
    try {
      const res = await apiFetch(`/integration/connectors/${connector.id}/`, { method: "DELETE" });
      if (!res.ok) {
        notify("error", t("notice.opFailed", { op: t("connectors.opDelete"), detail: await readApiError(res) }).trim());
        return;
      }
      setConnectors((rows) => rows.filter((row) => row.id !== connector.id));
      notify("ok", t("connectors.deleted", { name: connector.name }));
    } catch (error) {
      failure("connectors.opDelete", error);
    } finally {
      setBusyId(null);
    }
  }

  function startCreate() {
    setEditingId(null);
    setForm(emptyForm(siteId || sites[0]?.id || ""));
  }

  function startEdit(connector: Connector) {
    setEditingId(connector.id);
    setForm(formFromConnector(connector));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setSaving(true);
    const payload = {
      name: form.name.trim(),
      site: form.site,
      kind: "email_imap",
      secret_env: form.secretEnv.trim().toUpperCase(),
      config: {
        host: form.host.trim(),
        port: Number(form.port) || 993,
        username: form.username.trim(),
        folder: form.folder.trim() || "INBOX",
        allowed_senders: form.allowedSenders,
        ai_for_pdf: form.aiForPdf,
        start_date: form.startDate,
      },
    };
    try {
      const res = await apiFetch(editingId ? `/integration/connectors/${editingId}/` : "/integration/connectors/", {
        method: editingId ? "PATCH" : "POST",
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        notify("error", t("notice.opFailed", { op: t("connectors.opSave"), detail: await readApiError(res) }).trim());
        return;
      }
      const saved = (await res.json()) as Connector;
      setConnectors((rows) =>
        editingId ? rows.map((row) => (row.id === saved.id ? saved : row)) : [...rows, saved].sort((a, b) => a.name.localeCompare(b.name)),
      );
      setForm(null);
      setEditingId(null);
      notify(saved.secret_configured ? "ok" : "warn", saved.secret_configured ? t("connectors.saved") : t("connectors.savedNoSecret", { env: saved.secret_env }));
    } catch (error) {
      failure("connectors.opSave", error);
    } finally {
      setSaving(false);
    }
  }

  const update = (patch: Partial<FormState>) => setForm((current) => (current ? { ...current, ...patch } : current));

  return (
    <section className="panel connectors-panel">
      <div className="library-header">
        <div>
          <h2 className="section-title">{t("connectors.title")}</h2>
          <p className="muted">{t("connectors.desc")}</p>
        </div>
        {!form && (
          <button type="button" onClick={startCreate}>
            {t("connectors.addEmail")}
          </button>
        )}
      </div>

      {loaded && connectors.length === 0 && !form && <p className="muted">{t("connectors.empty")}</p>}

      <div className="connectors-list">
        {connectors.map((connector) => {
          const result = connector.last_result ?? {};
          const skipped = result.skipped_messages ?? [];
          const fileErrors = result.errors ?? [];
          return (
            <article key={connector.id} className={`connector-card${connector.enabled ? "" : " is-disabled"}`}>
              <div className="connector-head">
                <div>
                  <strong>{connector.name}</strong>
                  <div className="muted connector-meta">
                    {t("connectors.kindEmail")} · {connector.config.username} @ {connector.config.host}
                    {connector.config.folder && connector.config.folder !== "INBOX" ? ` · ${connector.config.folder}` : ""} ·{" "}
                    {connector.site_name}
                  </div>
                </div>
                <div className="connector-chips">
                  {!connector.enabled && <span className="status-chip status-chip--report-neutral">{t("connectors.disabled")}</span>}
                  {!connector.secret_configured && (
                    <span className="status-chip status-chip--report-alert" title={connector.secret_env}>
                      {t("connectors.noSecret")}
                    </span>
                  )}
                  <span className={`status-chip status-chip--${STATUS_CHIP[connector.last_status]}`}>
                    {t(`connectors.status.${connector.last_status}`)}
                  </span>
                </div>
              </div>

              {connector.last_run_at && (
                <p className="connector-result">
                  <span className="muted">
                    {t("connectors.lastRun", { when: new Date(connector.last_run_at).toLocaleString() })}
                  </span>{" "}
                  {connector.last_status !== "error" && summary(result)}
                </p>
              )}
              {connector.last_error && <p className="connector-error">{connector.last_error}</p>}

              {(skipped.length > 0 || fileErrors.length > 0) && (
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => setOpenDetailsId(openDetailsId === connector.id ? null : connector.id)}
                >
                  {openDetailsId === connector.id ? t("connectors.hideDetails") : t("connectors.showDetails")}
                </button>
              )}
              {openDetailsId === connector.id && (
                <ul className="connector-details">
                  {fileErrors.map((row, index) => (
                    <li key={`e-${index}`} className="connector-error">
                      {row.filename}: {row.detail}
                    </li>
                  ))}
                  {skipped.map((row) => (
                    <li key={`s-${row.uid}`}>
                      {t(`connectors.reason.${row.reason}`)} — {row.from} · {row.subject || "—"}
                    </li>
                  ))}
                </ul>
              )}

              <div className="connector-actions">
                <button
                  type="button"
                  onClick={() => void onRun(connector)}
                  disabled={!connector.enabled || busyId === connector.id || connector.last_status === "running"}
                >
                  {busyId === connector.id ? t("connectors.running") : t("connectors.runNow")}
                </button>
                <button type="button" className="secondary-btn" onClick={() => startEdit(connector)} disabled={busyId === connector.id}>
                  {t("connectors.edit")}
                </button>
                <button type="button" className="secondary-btn" onClick={() => void onToggle(connector)} disabled={busyId === connector.id}>
                  {connector.enabled ? t("connectors.disable") : t("connectors.enable")}
                </button>
                <button type="button" className="danger-btn" onClick={() => void onDelete(connector)} disabled={busyId === connector.id}>
                  {t("connectors.delete")}
                </button>
              </div>
            </article>
          );
        })}
      </div>

      {form && (
        <form className="connector-form" onSubmit={onSubmit}>
          <h3>{editingId ? t("connectors.editTitle") : t("connectors.addEmail")}</h3>
          <div className="connector-form-grid">
            <label>
              {t("connectors.fieldName")}
              <input value={form.name} onChange={(e) => update({ name: e.target.value })} placeholder={t("connectors.fieldNameHint")} required />
            </label>
            <label>
              {t("connectors.fieldSite")}
              <select value={form.site} onChange={(e) => update({ site: e.target.value })} required>
                {sites.map((site) => (
                  <option key={site.id} value={site.id}>
                    {site.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("connectors.fieldHost")}
              <input value={form.host} onChange={(e) => update({ host: e.target.value })} placeholder="imap.gmail.com" required />
            </label>
            <label>
              {t("connectors.fieldPort")}
              <input value={form.port} onChange={(e) => update({ port: e.target.value })} inputMode="numeric" />
            </label>
            <label>
              {t("connectors.fieldUser")}
              <input value={form.username} onChange={(e) => update({ username: e.target.value })} placeholder="fatture@…" required />
            </label>
            <label>
              {t("connectors.fieldFolder")}
              <input value={form.folder} onChange={(e) => update({ folder: e.target.value })} />
            </label>
            <label className="connector-form-wide">
              {t("connectors.fieldSenders")}
              <input
                value={form.allowedSenders}
                onChange={(e) => update({ allowedSenders: e.target.value })}
                placeholder="metro.fr, compta@tournels.com"
              />
              <span className="muted">{t("connectors.fieldSendersHint")}</span>
            </label>
            <label className="connector-form-wide">
              {t("connectors.fieldSecret")}
              <input value={form.secretEnv} onChange={(e) => update({ secretEnv: e.target.value })} required />
              <span className="muted">{t("connectors.fieldSecretHint", { prefix: SECRET_PREFIX })}</span>
            </label>
            <label>
              {t("connectors.fieldStart")}
              <input type="date" value={form.startDate} onChange={(e) => update({ startDate: e.target.value })} />
              <span className="muted">{t("connectors.fieldStartHint")}</span>
            </label>
            <label className="checkline">
              <input type="checkbox" checked={form.aiForPdf} onChange={(e) => update({ aiForPdf: e.target.checked })} />
              {t("connectors.fieldAi")}
            </label>
          </div>
          <div className="connector-actions">
            <button type="submit" disabled={saving}>
              {saving ? t("connectors.saving") : t("connectors.save")}
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => {
                setForm(null);
                setEditingId(null);
              }}
              disabled={saving}
            >
              {t("connectors.cancel")}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
