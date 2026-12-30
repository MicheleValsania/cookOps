import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Step = {
  key: string;
  scope: "organization" | "site";
  done: boolean;
  skipped: boolean;
  detail: Record<string, number | boolean>;
};

type Status = { site: string; complete: boolean; steps: Step[] };

// Where each step is done (navigation keys of App).
const STEP_TARGET: Record<string, string> = {
  team: "equipe",
  kitchen_phone: "equipe",
  cold_points: "haccp",
  cleaning_plan: "haccp",
  label_profiles: "haccp",
  printer: "haccp",
  traceability_settings: "tracciabilita",
  invoice_source: "acquisti",
  product_categories: "prodotti",
};

type Props = {
  siteId: string;
  siteName: string;
  t: Translate;
  notifyError: (text: string) => void;
  onOpen: (target: string) => void;
};

/**
 * «Mise en route»: the first set-up of an organization and its site, computed by the server from the data
 * (apps/core/setup_status.py). Shown on the dashboard while a step is neither done nor «not concerned».
 * Owners and admins can mark a step not concerned (the server refuses other roles).
 */
export function SetupChecklistPanel({ siteId, siteName, t, notifyError, onOpen }: Props) {
  const [status, setStatus] = useState<Status | null>(null);
  const [saving, setSaving] = useState(false);
  const report = useRef(notifyError);
  report.current = notifyError;

  const load = useCallback(async () => {
    if (!siteId) return;
    const response = await apiFetch(`/organization/setup-status?site=${encodeURIComponent(siteId)}`);
    if (!response.ok) return; // the dashboard stays usable without the list
    setStatus((await response.json()) as Status);
  }, [siteId]);

  useEffect(() => {
    void load().catch((error) => report.current(String(error)));
  }, [load]);

  async function setSkipped(key: string, skipped: boolean) {
    if (!status) return;
    const current = status.steps.filter((step) => step.skipped).map((step) => step.key);
    const next = skipped ? [...current, key] : current.filter((item) => item !== key);
    setSaving(true);
    try {
      const response = await apiFetch("/organization/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ setup_skipped_steps: next }),
      });
      if (!response.ok) {
        notifyError(t("setup.saveFailed", { detail: await readApiError(response) }));
        return;
      }
      await load();
    } finally {
      setSaving(false);
    }
  }

  if (!status || status.complete) return null;
  const todo = status.steps.filter((step) => !step.done && !step.skipped);
  const done = status.steps.filter((step) => step.done).length;
  const skipped = status.steps.filter((step) => step.skipped);

  return (
    <article className="panel setup-checklist">
      <h2>{t("setup.title")}</h2>
      <p className="muted">
        {t("setup.intro", { site: siteName, done, total: status.steps.length })}
      </p>
      <ol className="setup-steps">
        {status.steps.map((step) => {
          if (step.skipped) return null;
          return (
            <li key={step.key} className={step.done ? "setup-step setup-step--done" : "setup-step"}>
              <span className="setup-step__mark" aria-hidden="true">
                {step.done ? "✓" : "○"}
              </span>
              <div className="setup-step__text">
                <strong>{t(`setup.step.${step.key}`)}</strong>
                {step.scope === "site" ? <span className="muted"> · {siteName}</span> : null}
                {!step.done ? <p className="muted">{t(`setup.help.${step.key}`, numbers(step.detail))}</p> : null}
              </div>
              {!step.done ? (
                <div className="entry-actions">
                  <button type="button" onClick={() => onOpen(STEP_TARGET[step.key] ?? "dashboard")}>
                    {t("setup.open")}
                  </button>
                  <button type="button" className="btn-outline" disabled={saving} onClick={() => void setSkipped(step.key, true)}>
                    {t("setup.notConcerned")}
                  </button>
                </div>
              ) : null}
            </li>
          );
        })}
      </ol>
      {skipped.length ? (
        <p className="muted">
          {t("setup.skipped")}{" "}
          {skipped.map((step) => (
            <button key={step.key} type="button" className="link-button" disabled={saving} onClick={() => void setSkipped(step.key, false)}>
              {t(`setup.step.${step.key}`)} ↺
            </button>
          ))}
        </p>
      ) : null}
      {todo.length === 0 ? null : <p className="muted">{t("setup.hideHint")}</p>}
    </article>
  );
}

function numbers(detail: Record<string, number | boolean>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [key, value] of Object.entries(detail)) {
    if (typeof value === "number") out[key] = value;
  }
  return out;
}
