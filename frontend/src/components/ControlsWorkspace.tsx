import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "../api/client";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type ControlPoint = { id: string; kind: "oil"; name: string; is_active: boolean };
type ControlRecord = {
  id: string;
  control_point: string | null;
  control_point_label: string;
  starts_at: string;
  completed_by_name: string | null;
  result: { level?: "green" | "orange" | "red"; action?: "none" | "filtered" | "changed" };
  outcome: "ok" | "warning" | "nonconform" | "";
};

type Props = {
  siteId: string;
  lang: string;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

const HISTORY_DAYS = 30;

function isoDay(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/**
 * Checks made in the kitchen that are not cold-point temperatures. First: frying oil (one check a day per
 * fryer on the phone). Here the chef manages the fryers and reads the register; checks are made on the phone.
 */
export default function ControlsWorkspace({ siteId, lang, t, notifyOk, notifyFailure, notifyCaught }: Props) {
  const [points, setPoints] = useState<ControlPoint[]>([]);
  const [records, setRecords] = useState<ControlRecord[]>([]);
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const call = async (opKey: string, path: string, init?: RequestInit) => {
    try {
      const response = await apiFetch(path, init);
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        notifyFailure(opKey, body);
        return null;
      }
      return body;
    } catch (error) {
      notifyCaught(opKey, error);
      return null;
    }
  };

  const load = async () => {
    if (!siteId) return;
    const site = encodeURIComponent(siteId);
    const to = new Date();
    const from = new Date();
    from.setDate(to.getDate() - HISTORY_DAYS);
    const [pointBody, recordBody] = await Promise.all([
      call("controls.op.load", `/haccp/control-points/?site=${site}&kind=oil`),
      call("controls.op.load", `/haccp/controls/?site=${site}&kind=oil&from=${isoDay(from)}&to=${isoDay(to)}`),
    ]);
    if (pointBody) setPoints((pointBody as { results: ControlPoint[] }).results ?? []);
    if (recordBody) setRecords((recordBody as { results: ControlRecord[] }).results ?? []);
  };

  useEffect(() => {
    void load();
    // Reload when the site changes; `load` is rebuilt at every render.
  }, [siteId]); // eslint-disable-line react-hooks/exhaustive-deps

  const addFryer = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    const body = await call("controls.op.add", "/haccp/control-points/", {
      method: "POST",
      body: JSON.stringify({ site: siteId, kind: "oil", name: newName.trim() }),
    });
    setBusy(false);
    if (!body) return;
    setNewName("");
    notifyOk(t("controls.saved"));
    await load();
  };

  const update = async (point: ControlPoint, change: Partial<Pick<ControlPoint, "name" | "is_active">>, confirmKey?: string) => {
    if (confirmKey && !window.confirm(t(confirmKey, { name: point.name }))) return;
    setBusy(true);
    const body = await call("controls.op.update", `/haccp/control-points/${point.id}/?site=${encodeURIComponent(siteId)}`, {
      method: "PATCH",
      body: JSON.stringify(change),
    });
    setBusy(false);
    if (!body) return;
    setRenaming(null);
    notifyOk(t("controls.saved"));
    await load();
  };

  const today = isoDay(new Date());
  const checkedToday = new Set(records.filter((row) => isoDay(new Date(row.starts_at)) === today).map((row) => row.control_point));
  const formatDateTime = (value: string) => new Date(value).toLocaleString(lang, { dateStyle: "short", timeStyle: "short" });

  if (!siteId) return <section className="panel"><p className="muted">{t("validation.selectSite")}</p></section>;

  return (
    <section className="panel controls-page">
      <h2>{t("controls.oil.title")}</h2>
      <p className="muted">{t("controls.oil.intro")}</p>

      <div className="controls-fryers">
        {points.map((point) => (
          <div key={point.id} className="controls-fryer">
            {renaming?.id === point.id ? (
              <form className="controls-inline" onSubmit={(event) => { event.preventDefault(); void update(point, { name: renaming.name.trim() }); }}>
                <input value={renaming.name} onChange={(event) => setRenaming({ id: point.id, name: event.target.value })} required aria-label={t("controls.oil.name")} />
                <button type="submit" disabled={busy}>{t("controls.save")}</button>
                <button type="button" className="secondary-btn" onClick={() => setRenaming(null)}>{t("controls.cancel")}</button>
              </form>
            ) : (
              <>
                <strong>{point.name}</strong>
                <span className={checkedToday.has(point.id) ? "controls-today controls-today--done" : "controls-today"}>
                  {checkedToday.has(point.id) ? t("controls.oil.doneToday") : t("controls.oil.todoToday")}
                </span>
                <button type="button" className="secondary-btn" disabled={busy} onClick={() => setRenaming({ id: point.id, name: point.name })}>{t("controls.rename")}</button>
                <button type="button" className="secondary-btn" disabled={busy} onClick={() => void update(point, { is_active: false }, "controls.oil.confirmRemove")}>{t("controls.remove")}</button>
              </>
            )}
          </div>
        ))}
        {!points.length ? <p className="muted">{t("controls.oil.none")}</p> : null}
        <form className="controls-inline" onSubmit={addFryer}>
          <input value={newName} onChange={(event) => setNewName(event.target.value)} placeholder={t("controls.oil.placeholder")} required aria-label={t("controls.oil.name")} />
          <button type="submit" disabled={busy}>{t("controls.oil.add")}</button>
        </form>
      </div>

      <h3>{t("controls.oil.register", { days: HISTORY_DAYS })}</h3>
      {records.length ? (
        <div className="team-table-wrap">
          <table className="team-table">
            <thead>
              <tr><th>{t("controls.when")}</th><th>{t("controls.oil.name")}</th><th>{t("controls.oil.light")}</th><th>{t("controls.oil.action")}</th><th>{t("controls.by")}</th><th>{t("controls.outcome")}</th></tr>
            </thead>
            <tbody>
              {records.map((row) => (
                <tr key={row.id}>
                  <td>{formatDateTime(row.starts_at)}</td>
                  <td>{row.control_point_label}</td>
                  <td><span className={`controls-light controls-light--${row.result.level ?? "green"}`}>{t(`controls.oil.level.${row.result.level ?? "green"}`)}</span></td>
                  <td>{t(`controls.oil.actionValue.${row.result.action ?? "none"}`)}</td>
                  <td>{row.completed_by_name || "—"}</td>
                  <td>{row.outcome ? t(`controls.outcomeValue.${row.outcome}`) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">{t("controls.oil.noRecords")}</p>}
    </section>
  );
}
