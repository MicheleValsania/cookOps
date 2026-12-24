import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import { PRODUCT_CATEGORY_OPTIONS, productCategoryLabel } from "../lib/categories";
import { Panel } from "./Panel";
import { SiteSupplyTable, type SupplyMap } from "./SiteSupplyPanel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type SiteRow = { id: string; name: string; code: string; is_active: boolean };

type Settings = {
  traceability_sensitive_categories: string[];
  traceability_supply: SupplyMap;
  traceability_freeze_limits: { core_temp_max_c: number | null; max_cycle_minutes: number | null };
  traceability_retention: { months_after_date: number; months_without_date: number };
  traceability_live_shellfish_keywords: string[];
};

type Props = {
  sites: SiteRow[];
  t: Translate;
  notifyError: (text: string) => void;
  notifyOk: (text: string) => void;
  onSaved?: () => void; // other panels that read these settings (reception check) reload
};

const numberOrNull = (value: string) => (value.trim() === "" ? null : Number(value.replace(",", ".")));

/**
 * Traceability settings of the organization, in one place: the choices of the food safety plan (PMS) that
 * the server applies (apps/core/org_settings.py). Owners and admins change them; the server refuses others.
 */
export function TraceabilitySettingsPanel({ sites, t, notifyError, notifyOk, onSaved }: Props) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [saving, setSaving] = useState("");
  const [freeze, setFreeze] = useState({ temp: "", minutes: "" });
  const [retention, setRetention] = useState({ after: "", without: "" });
  const [keywords, setKeywords] = useState("");
  const report = useRef({ notifyError });
  report.current = { notifyError };

  const show = useCallback((body: Settings) => {
    setSettings(body);
    setFreeze({
      temp: body.traceability_freeze_limits.core_temp_max_c?.toString() ?? "",
      minutes: body.traceability_freeze_limits.max_cycle_minutes?.toString() ?? "",
    });
    setRetention({
      after: String(body.traceability_retention.months_after_date),
      without: String(body.traceability_retention.months_without_date),
    });
    setKeywords(body.traceability_live_shellfish_keywords.join(", "));
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const response = await apiFetch("/organization/settings");
      if (!response.ok || cancelled) return;
      show((await response.json()) as Settings);
    })().catch((error) => report.current.notifyError(String(error)));
    return () => {
      cancelled = true;
    };
  }, [show]);

  async function save(key: string, changes: Partial<Settings>, quiet = false) {
    setSaving(key);
    try {
      const response = await apiFetch("/organization/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
      });
      if (!response.ok) {
        notifyError(t("traceSettings.saveFailed", { detail: await readApiError(response) }));
        return;
      }
      show((await response.json()) as Settings);
      if (!quiet) notifyOk(t("traceSettings.saved"));
      onSaved?.();
    } finally {
      setSaving("");
    }
  }

  if (!settings) return null;
  const categories = settings.traceability_sensitive_categories;

  function saveFreeze() {
    const temp = numberOrNull(freeze.temp);
    const minutes = numberOrNull(freeze.minutes);
    if ((temp !== null && (Number.isNaN(temp) || temp < -40 || temp > 0)) || (minutes !== null && (!Number.isInteger(minutes) || minutes <= 0))) {
      notifyError(t("traceSettings.freezeInvalid"));
      return;
    }
    void save("freeze", { traceability_freeze_limits: { core_temp_max_c: temp, max_cycle_minutes: minutes } });
  }

  function saveRetention() {
    const after = Number(retention.after);
    const without = Number(retention.without);
    if (![after, without].every((value) => Number.isInteger(value) && value >= 1 && value <= 240)) {
      notifyError(t("traceSettings.retentionInvalid"));
      return;
    }
    void save("retention", { traceability_retention: { months_after_date: after, months_without_date: without } });
  }

  function saveKeywords() {
    const list = [...new Set(keywords.split(",").map((item) => item.trim().toLowerCase()).filter(Boolean))];
    void save("keywords", { traceability_live_shellfish_keywords: list });
  }

  return (
    <Panel id="traceability-settings" t={t} title={t("traceSettings.title")} subtitle={t("traceSettings.subtitle")} defaultFolded>
      <h3>{t("traceSettings.categoriesTitle")}</h3>
      <div className="check-group">
        {PRODUCT_CATEGORY_OPTIONS.filter(Boolean).map((slug) => (
          <label key={slug} className="checkline">
            <input
              type="checkbox"
              disabled={saving === "categories"}
              checked={categories.includes(slug)}
              onChange={(event) =>
                void save(
                  "categories",
                  { traceability_sensitive_categories: event.target.checked ? [...categories, slug] : categories.filter((item) => item !== slug) },
                  true,
                )
              }
            />{" "}
            {productCategoryLabel(t, slug)}
          </label>
        ))}
      </div>
      <p className="muted">{t("receptionCheck.categoriesHelp")}</p>
      <p className="muted">{t("traceSettings.categoriesUncategorized")}</p>

      <h3>{t("traceSettings.freezeTitle")}</h3>
      <div className="entry-actions">
        <label>
          {t("traceSettings.freezeTemp")}{" "}
          <input inputMode="decimal" style={{ width: "6rem" }} value={freeze.temp} onChange={(event) => setFreeze({ ...freeze, temp: event.target.value })} />
        </label>
        <label>
          {t("traceSettings.freezeMinutes")}{" "}
          <input inputMode="numeric" style={{ width: "6rem" }} value={freeze.minutes} onChange={(event) => setFreeze({ ...freeze, minutes: event.target.value })} />
        </label>
        <button type="button" disabled={saving === "freeze"} onClick={saveFreeze}>
          {t("controls.save")}
        </button>
      </div>
      <p className="muted">{t("traceSettings.freezeHelp")}</p>

      <h3>{t("traceSettings.retentionTitle")}</h3>
      <div className="entry-actions">
        <label>
          {t("traceSettings.retentionAfter")}{" "}
          <input inputMode="numeric" style={{ width: "6rem" }} value={retention.after} onChange={(event) => setRetention({ ...retention, after: event.target.value })} />
        </label>
        <label>
          {t("traceSettings.retentionWithout")}{" "}
          <input inputMode="numeric" style={{ width: "6rem" }} value={retention.without} onChange={(event) => setRetention({ ...retention, without: event.target.value })} />
        </label>
        <button type="button" disabled={saving === "retention"} onClick={saveRetention}>
          {t("controls.save")}
        </button>
      </div>
      <p className="muted">{t("traceSettings.retentionHelp")}</p>

      <h3>{t("traceSettings.shellfishTitle")}</h3>
      <div className="entry-actions">
        <input value={keywords} onChange={(event) => setKeywords(event.target.value)} />
        <button type="button" disabled={saving === "keywords"} onClick={saveKeywords}>
          {t("controls.save")}
        </button>
      </div>
      <p className="muted">{t("traceSettings.shellfishHelp")}</p>

      <SiteSupplyTable
        sites={sites}
        supply={settings.traceability_supply}
        saving={saving === "supply"}
        onChange={(next) => void save("supply", { traceability_supply: next }, true)}
        t={t}
      />
    </Panel>
  );
}
