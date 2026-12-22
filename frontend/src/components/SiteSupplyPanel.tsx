import { useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { Panel } from "./Panel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type SiteRow = { id: string; name: string; code: string; is_active: boolean };

type Props = {
  sites: SiteRow[];
  t: Translate;
  notifyError: (text: string) => void;
};

type SupplyMap = Record<string, string[]>;

/**
 * Multisite: which sites supply each point of sale (reception site, a kitchen preparing for the others).
 * A point then sees their lots in Traccia and names them on its labels. A single restaurant leaves it empty.
 */
export function SiteSupplyPanel({ sites, t, notifyError }: Props) {
  const [supply, setSupply] = useState<SupplyMap>({});
  const [saving, setSaving] = useState(false);
  const report = useRef({ t, notifyError });
  report.current = { t, notifyError };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const response = await apiFetch("/organization/settings");
      if (!response.ok || cancelled) return;
      const body = await response.json();
      setSupply((body?.traceability_supply as SupplyMap) ?? {});
    })().catch((error) => report.current.notifyError(String(error)));
    return () => {
      cancelled = true;
    };
  }, []);

  async function toggle(pointId: string, sourceId: string, on: boolean) {
    const current = supply[pointId] ?? [];
    const next: SupplyMap = { ...supply, [pointId]: on ? [...current, sourceId] : current.filter((id) => id !== sourceId) };
    setSaving(true);
    try {
      const response = await apiFetch("/organization/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ traceability_supply: next }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        notifyError(t("supply.saveFailed", { detail: String(body?.detail ?? response.statusText) }));
        return;
      }
      setSupply((body?.traceability_supply as SupplyMap) ?? next);
    } finally {
      setSaving(false);
    }
  }

  const active = sites.filter((site) => site.is_active);
  if (active.length < 2) return null;

  return (
    <Panel id="traceability-supply" t={t} title={t("supply.title")} subtitle={t("supply.subtitle")} defaultFolded>
      <table className="data-table">
        <thead>
          <tr>
            <th>{t("supply.point")}</th>
            <th>{t("supply.suppliedBy")}</th>
          </tr>
        </thead>
        <tbody>
          {active.map((point) => (
            <tr key={point.id}>
              <td>{point.name}</td>
              <td>
                {active
                  .filter((source) => source.id !== point.id)
                  .map((source) => (
                    <label key={source.id} style={{ marginRight: "1rem" }}>
                      <input
                        type="checkbox"
                        disabled={saving}
                        checked={(supply[point.id] ?? []).includes(source.id)}
                        onChange={(event) => void toggle(point.id, source.id, event.target.checked)}
                      />{" "}
                      {source.name}
                    </label>
                  ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">{t("supply.help")}</p>
    </Panel>
  );
}
