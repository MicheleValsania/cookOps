import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { Panel } from "./Panel";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type FreezeInfo = {
  cycle_start: string;
  cycle_end?: string;
  core_temp_c?: string;
  minutes?: number;
  status: "open" | "ok" | "out_of_limits";
  problems?: string[];
};

type ThawInfo = { start: string; mode: string; frozen_lots: string[]; limit_date: string | null };

type Row = {
  id: string;
  template_type: "FREEZE" | "THAW";
  label_name: string;
  produced_at: string;
  dlc_date: string | null;
  copies: number;
  lot_code: string;
  origin_lot_codes: string[];
  freeze: FreezeInfo | null;
  thaw: ThawInfo | null;
};

type Register = { limits: { core_temp_max_c: number | null; max_cycle_minutes: number | null }; results: Row[] };

type Props = { siteId: string; locale: string; t: Translate; notifyError: (text: string) => void };

/** Register of freezing cycles (blast chiller) and thawing, from the FREEZE / THAW labels. */
export function FreezeRegisterPanel({ siteId, locale, t, notifyError }: Props) {
  const [data, setData] = useState<Register | null>(null);
  const [temperatures, setTemperatures] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const report = useRef({ t, notifyError });
  report.current = { t, notifyError };

  const load = useCallback(async () => {
    if (!siteId) return;
    const response = await apiFetch(`/haccp/freeze-cycles/?site=${encodeURIComponent(siteId)}`);
    if (!response.ok) {
      report.current.notifyError(report.current.t("freeze.loadFailed", { detail: response.statusText }));
      return;
    }
    setData((await response.json()) as Register);
  }, [siteId]);

  useEffect(() => {
    void load().catch((error) => report.current.notifyError(String(error)));
  }, [load]);

  async function endCycle(row: Row) {
    setBusy(row.id);
    try {
      const response = await apiFetch(`/haccp/freeze-cycles/${row.id}/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site: siteId, core_temp_c: temperatures[row.id] ?? "" }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        notifyError(t("freeze.saveFailed", { detail: String(body?.detail ?? response.statusText) }));
        return;
      }
      await load();
    } finally {
      setBusy("");
    }
  }

  const time = (value?: string | null) =>
    value ? new Date(value).toLocaleString(locale, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";

  function cycleCell(row: Row) {
    if (row.thaw) {
      return [t(`freeze.mode.${row.thaw.mode || "unknown"}`), row.thaw.limit_date && t("freeze.limit", { date: row.thaw.limit_date })]
        .filter(Boolean)
        .join(" · ");
    }
    const cycle = row.freeze;
    if (!cycle) return "";
    if (cycle.status === "open") {
      return (
        <span className="entry-actions">
          <input
            aria-label={t("freeze.coreTemp")}
            placeholder="-18"
            inputMode="decimal"
            size={5}
            value={temperatures[row.id] ?? ""}
            onChange={(event) => setTemperatures({ ...temperatures, [row.id]: event.target.value })}
          />{" "}
          °C{" "}
          <button type="button" disabled={busy === row.id || !temperatures[row.id]} onClick={() => void endCycle(row)}>
            {t("freeze.end")}
          </button>
        </span>
      );
    }
    const text = t("freeze.ended", { end: time(cycle.cycle_end), temp: cycle.core_temp_c ?? "", minutes: cycle.minutes ?? 0 });
    return <span className={cycle.status === "ok" ? "status-ok" : "status-warn"}>{cycle.status === "ok" ? text : `${text} — ${t("freeze.outOfLimits")}`}</span>;
  }

  const rows = data?.results ?? [];
  return (
    <Panel id="traceability-freeze" t={t} title={t("freeze.title")} subtitle={data ? t("freeze.limits", { temp: data.limits.core_temp_max_c ?? "—", minutes: data.limits.max_cycle_minutes ?? "—" }) : undefined} defaultFolded>
      {!rows.length ? <p className="muted">{t("freeze.none")}</p> : null}
      {rows.length ? (
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("freeze.when")}</th>
              <th>{t("freeze.product")}</th>
              <th>{t("freeze.lot")}</th>
              <th>{t("freeze.origins")}</th>
              <th>{t("freeze.cycle")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  {time(row.produced_at)} · {t(row.template_type === "FREEZE" ? "freeze.kind.freeze" : "freeze.kind.thaw")}
                </td>
                <td>{row.label_name}</td>
                <td>{row.lot_code}</td>
                <td>{(row.thaw?.frozen_lots ?? row.origin_lot_codes).join(", ")}</td>
                <td>{cycleCell(row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </Panel>
  );
}
