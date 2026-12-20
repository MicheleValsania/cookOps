import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { Notice } from "../notice";
import { escapeHtml } from "../lib/text";
import { InventoryValueView } from "./InventoryValueView";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Sector = { id: string; name: string; sort_order: number; is_active: boolean };
type StockPoint = { id: string; sector: string; name: string; sort_order: number; is_active: boolean };
type SessionStatus = "draft" | "in_progress" | "closed" | "cancelled";
type Session = {
  id: string;
  label: string | null;
  status: SessionStatus;
  sector: string | null;
  sector_name: string | null;
  count_scope: "site" | "sector" | "point";
  started_at: string;
  closed_at: string | null;
};
type CountLine = {
  id: string;
  stock_point: string | null;
  supplier_product: string;
  supplier_product_name: string;
  supplier_code: string | null;
  supplier_name: string;
  qty_value: string;
  qty_unit: string;
};
type Product = {
  supplier_product: string;
  product_name: string;
  supplier_code: string | null;
  supplier_name: string;
  qty_unit: string;
  expected?: string;
  previous_qty?: string;
};
type Suggestions = {
  previous_session: { id: string; label: string | null; closed_at: string } | null;
  by_point: Record<string, Product[]>;
  unplaced: Product[];
};
type SummaryRow = {
  supplier_product: string;
  product_name: string;
  supplier_code: string | null;
  qty_unit: string;
  counted: string;
  expected: string;
  delta: string;
};
type Summary = { adjusts_stock: boolean; product_count: number; difference_count: number; products: SummaryRow[] };
type SaveState = "saving" | "saved" | "error";

const NO_POINT = "";
const lineKey = (point: string | null, product: string, unit: string) => `${point ?? NO_POINT}|${product}|${unit}`;
const toNumber = (value: string) => Number(String(value).replace(",", ".").trim());
const formatQty = (value: string | number) => {
  const number = typeof value === "number" ? value : Number(value);
  return Number.isFinite(number) ? String(Number(number.toFixed(3))) : String(value);
};
const formatDate = (value: string | null) => (value ? new Date(value).toLocaleDateString() : "-");
const normalizeName = (value: string) =>
  value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

function editDistance(a: string, b: string): number {
  const row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i += 1) {
    let previous = row[0];
    row[0] = i;
    for (let j = 1; j <= b.length; j += 1) {
      const current = row[j];
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, previous + (a[i - 1] === b[j - 1] ? 0 : 1));
      previous = current;
    }
  }
  return row[b.length];
}

export function InventoriesWorkspace({ siteId, siteName, t }: { siteId: string; siteName: string; t: Translate }) {
  const [tab, setTab] = useState<"sessions" | "value" | "structure">("sessions");
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [points, setPoints] = useState<StockPoint[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [openSessionId, setOpenSessionId] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);

  const loadStructure = useCallback(async () => {
    if (!siteId) return;
    const [sectorRes, pointRes] = await Promise.all([
      apiFetch(`/inventory/sectors/?site=${encodeURIComponent(siteId)}`),
      apiFetch(`/inventory/stock-points/?site=${encodeURIComponent(siteId)}`),
    ]);
    if (sectorRes.ok) setSectors((await sectorRes.json()) as Sector[]);
    if (pointRes.ok) setPoints((await pointRes.json()) as StockPoint[]);
  }, [siteId]);

  const loadSessions = useCallback(async () => {
    if (!siteId) return;
    const response = await apiFetch(`/inventory/sessions/?site=${encodeURIComponent(siteId)}`);
    if (response.ok) setSessions((await response.json()) as Session[]);
  }, [siteId]);

  useEffect(() => {
    setOpenSessionId("");
    setNotice(null);
    void loadStructure();
    void loadSessions();
  }, [loadStructure, loadSessions]);

  async function createSession() {
    setBusy(true);
    try {
      const response = await apiFetch("/inventory/sessions/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          count_scope: "site",
          source_app: "cookops_web",
          label: t("inv2.defaultLabel", { date: new Date().toLocaleDateString() }),
        }),
      });
      if (!response.ok) {
        setNotice({ tone: "error", text: await readApiError(response) });
        return;
      }
      const created = (await response.json()) as Session;
      await loadSessions();
      setOpenSessionId(created.id);
    } finally {
      setBusy(false);
    }
  }

  async function deleteSession(session: Session) {
    const message = session.status === "closed" ? t("inv2.confirmDeleteClosed") : t("inv2.confirmDelete");
    if (!window.confirm(`${session.label || formatDate(session.started_at)}\n\n${message}`)) return;
    const response = await apiFetch(`/inventory/sessions/${session.id}/`, { method: "DELETE" });
    if (!response.ok) {
      setNotice({ tone: "error", text: await readApiError(response) });
      return;
    }
    if (openSessionId === session.id) setOpenSessionId("");
    await loadSessions();
  }

  if (!siteId) {
    return (
      <section className="panel inv">
        <p className="muted">{t("app.selectSite")}</p>
      </section>
    );
  }

  const openSession = sessions.find((item) => item.id === openSessionId) ?? null;

  return (
    <section className="panel inv">
      <div className="inv-head">
        <h2 className="section-title">{t("inv2.title")}</h2>
        <div className="inv-tabs" role="tablist">
          <button type="button" className={`btn ${tab === "sessions" ? "btn-primary" : "btn-outline"}`} onClick={() => setTab("sessions")}>
            {t("inv2.tabSessions")}
          </button>
          <button type="button" className={`btn ${tab === "value" ? "btn-primary" : "btn-outline"}`} onClick={() => setTab("value")}>
            {t("inv2.tabValue")}
          </button>
          <button type="button" className={`btn ${tab === "structure" ? "btn-primary" : "btn-outline"}`} onClick={() => setTab("structure")}>
            {t("inv2.tabStructure")}
          </button>
        </div>
      </div>
      {notice ? <div className={`inv-notice is-${notice.tone}`}>{notice.text}</div> : null}

      {tab === "value" ? (
        <InventoryValueView sessions={sessions} siteName={siteName} t={t} />
      ) : tab === "structure" ? (
        <StructureView siteId={siteId} sectors={sectors} points={points} reload={loadStructure} setNotice={setNotice} t={t} />
      ) : openSession ? (
        <CountView
          key={openSession.id}
          siteId={siteId}
          session={openSession}
          siteName={siteName}
          sectors={sectors}
          points={points}
          onBack={() => {
            setOpenSessionId("");
            void loadSessions();
          }}
          onChanged={loadSessions}
          setNotice={setNotice}
          t={t}
        />
      ) : (
        <>
          <p className="muted">{t("inv2.sessionsHelp")}</p>
          <button type="button" className="btn btn-primary inv-primary" onClick={() => void createSession()} disabled={busy || points.length === 0}>
            {t("inv2.newInventory")}
          </button>
          {points.length === 0 ? <p className="muted">{t("inv2.needStructure")}</p> : null}
          <div className="inv-session-list">
            {sessions.length === 0 ? <p className="muted">{t("inv2.noSessions")}</p> : null}
            {sessions.map((session) => (
              <div key={session.id} className="inv-session-row">
                <button type="button" className="inv-session-open" onClick={() => setOpenSessionId(session.id)}>
                  <strong>{session.label || t("inv2.defaultLabel", { date: formatDate(session.started_at) })}</strong>
                  <span className="muted">
                    {formatDate(session.started_at)}
                    {session.sector_name ? ` · ${t("inv2.partial", { zone: session.sector_name })}` : ""}
                  </span>
                </button>
                <span className={`inv-badge is-${session.status}`}>{t(`inventories.status.${session.status}`)}</span>
                <button type="button" className="btn btn-outline inv-small" onClick={() => void deleteSession(session)}>
                  {t("action.delete")}
                </button>
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

type CountViewProps = {
  siteId: string;
  session: Session;
  siteName: string;
  sectors: Sector[];
  points: StockPoint[];
  onBack: () => void;
  onChanged: () => Promise<void>;
  setNotice: (notice: Notice) => void;
  t: Translate;
};

function CountView({ siteId, session, siteName, sectors, points, onBack, onChanged, setNotice, t }: CountViewProps) {
  const editable = session.status !== "closed" && session.status !== "cancelled";
  const [lines, setLines] = useState<Record<string, CountLine>>({});
  const [suggestions, setSuggestions] = useState<Suggestions | null>(null);
  const [added, setAdded] = useState<Record<string, Product[]>>({});
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saveStates, setSaveStates] = useState<Record<string, SaveState>>({});
  const [zone, setZone] = useState(session.sector ?? "");
  const [label, setLabel] = useState(session.label ?? "");
  const [search, setSearch] = useState("");
  const [searchPoint, setSearchPoint] = useState("");
  const [results, setResults] = useState<Product[]>([]);
  const [review, setReview] = useState<Summary | null>(null);
  const [closing, setClosing] = useState(false);
  const [loading, setLoading] = useState(true);
  const searchTimer = useRef<number | undefined>(undefined);

  const activeSectors = useMemo(() => sectors.filter((sector) => sector.is_active), [sectors]);
  const activePoints = useMemo(() => points.filter((point) => point.is_active), [points]);
  const visiblePoints = useMemo(
    () => activePoints.filter((point) => !zone || point.sector === zone),
    [activePoints, zone]
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [detailRes, suggestionRes] = await Promise.all([
        apiFetch(`/inventory/sessions/${session.id}/`),
        apiFetch(`/inventory/sessions/${session.id}/suggestions/`),
      ]);
      if (detailRes.ok) {
        const detail = (await detailRes.json()) as { lines: CountLine[] };
        const next: Record<string, CountLine> = {};
        for (const line of detail.lines) next[lineKey(line.stock_point, line.supplier_product, line.qty_unit)] = line;
        setLines(next);
      }
      if (suggestionRes.ok) setSuggestions((await suggestionRes.json()) as Suggestions);
      if (session.status === "closed") {
        const summaryRes = await apiFetch(`/inventory/sessions/${session.id}/summary/`);
        if (summaryRes.ok) setReview((await summaryRes.json()) as Summary);
      }
    } finally {
      setLoading(false);
    }
  }, [session.id, session.status]);

  useEffect(() => {
    void load();
  }, [load]);

  /** Rows shown in one stock point: last inventory's products, products added by hand, lines already counted. */
  const rowsFor = useCallback(
    (pointId: string | null): Product[] => {
      const rows = new Map<string, Product>();
      const point = pointId ?? NO_POINT;
      const source = pointId ? suggestions?.by_point[pointId] ?? [] : suggestions?.unplaced ?? [];
      for (const product of [...source, ...(added[point] ?? [])]) {
        rows.set(`${product.supplier_product}|${product.qty_unit}`, product);
      }
      for (const line of Object.values(lines)) {
        if ((line.stock_point ?? NO_POINT) !== point) continue;
        const id = `${line.supplier_product}|${line.qty_unit}`;
        if (!rows.has(id)) {
          rows.set(id, {
            supplier_product: line.supplier_product,
            product_name: line.supplier_product_name,
            supplier_code: line.supplier_code,
            supplier_name: line.supplier_name,
            qty_unit: line.qty_unit,
          });
        }
      }
      if (!pointId) {
        // A product counted somewhere is no longer "to place".
        const counted = new Set(Object.values(lines).filter((line) => line.stock_point).map((line) => `${line.supplier_product}|${line.qty_unit}`));
        for (const id of [...rows.keys()]) {
          const hasOwnLine = Object.values(lines).some((line) => !line.stock_point && `${line.supplier_product}|${line.qty_unit}` === id);
          if (counted.has(id) && !hasOwnLine) rows.delete(id);
        }
      }
      return [...rows.values()];
    },
    [suggestions, added, lines]
  );

  const unplacedRows = rowsFor(null);
  const progress = useMemo(() => {
    let total = 0;
    let done = 0;
    const scope = [...visiblePoints.map((point) => point.id), ...(zone ? [] : [null])];
    for (const pointId of scope) {
      for (const product of rowsFor(pointId)) {
        total += 1;
        if (lines[lineKey(pointId, product.supplier_product, product.qty_unit)]) done += 1;
      }
    }
    return { total, done };
  }, [visiblePoints, zone, rowsFor, lines]);

  async function saveLine(pointId: string | null, product: Product) {
    const key = lineKey(pointId, product.supplier_product, product.qty_unit);
    const raw = drafts[key];
    if (raw === undefined) return;
    const existing = lines[key];
    const trimmed = raw.trim();
    if (trimmed === "") {
      if (!existing) return;
      setSaveStates((prev) => ({ ...prev, [key]: "saving" }));
      const response = await apiFetch(`/inventory/sessions/${session.id}/lines/${existing.id}/`, { method: "DELETE" });
      if (!response.ok) {
        setSaveStates((prev) => ({ ...prev, [key]: "error" }));
        setNotice({ tone: "error", text: `${product.product_name}: ${await readApiError(response)}` });
        return;
      }
      setLines((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setSaveStates((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      return;
    }
    const qty = toNumber(trimmed);
    if (!Number.isFinite(qty) || qty < 0) {
      setSaveStates((prev) => ({ ...prev, [key]: "error" }));
      setNotice({ tone: "error", text: t("inv2.invalidQty", { product: product.product_name }) });
      return;
    }
    if (existing && toNumber(existing.qty_value) === qty) {
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      return;
    }
    setSaveStates((prev) => ({ ...prev, [key]: "saving" }));
    const response = await apiFetch(`/inventory/sessions/${session.id}/lines/bulk-upsert/`, {
      method: "POST",
      body: JSON.stringify({
        lines: [{ stock_point: pointId, supplier_product: product.supplier_product, qty_value: qty.toFixed(3), qty_unit: product.qty_unit }],
      }),
    });
    if (!response.ok) {
      setSaveStates((prev) => ({ ...prev, [key]: "error" }));
      setNotice({ tone: "error", text: `${product.product_name}: ${await readApiError(response)}` });
      return;
    }
    const body = (await response.json()) as { lines: CountLine[] };
    const saved = body.lines[0];
    setLines((prev) => ({ ...prev, [key]: saved }));
    setDrafts((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
    setSaveStates((prev) => ({ ...prev, [key]: "saved" }));
    if (session.status === "draft") void onChanged();
  }

  function onSearchChange(value: string) {
    setSearch(value);
    window.clearTimeout(searchTimer.current);
    if (value.trim().length < 2) {
      setResults([]);
      return;
    }
    searchTimer.current = window.setTimeout(async () => {
      const response = await apiFetch(
        `/inventory/products/?site=${encodeURIComponent(siteId)}&q=${encodeURIComponent(value.trim())}`
      );
      if (!response.ok) return;
      const body = (await response.json()) as {
        results: Array<{ supplier_product_id: string; product_name: string; supplier_code: string | null; supplier_name: string; qty_unit: string; current_stock: string }>;
      };
      setResults(
        body.results.slice(0, 20).map((item) => ({
          supplier_product: item.supplier_product_id,
          product_name: item.product_name,
          supplier_code: item.supplier_code,
          supplier_name: item.supplier_name,
          qty_unit: String(item.qty_unit || "").toLowerCase(),
          expected: item.current_stock,
        }))
      );
    }, 300);
  }

  function addProduct(product: Product) {
    const point = searchPoint || NO_POINT;
    setAdded((prev) => {
      const current = prev[point] ?? [];
      if (current.some((item) => item.supplier_product === product.supplier_product && item.qty_unit === product.qty_unit)) return prev;
      return { ...prev, [point]: [...current, product] };
    });
    setSearch("");
    setResults([]);
    window.setTimeout(() => {
      document.getElementById(`inv-qty-${lineKey(searchPoint || null, product.supplier_product, product.qty_unit)}`)?.focus();
    }, 50);
  }

  async function saveLabel() {
    if ((session.label ?? "") === label.trim()) return;
    const response = await apiFetch(`/inventory/sessions/${session.id}/`, { method: "PATCH", body: JSON.stringify({ label: label.trim() }) });
    if (!response.ok) setNotice({ tone: "error", text: await readApiError(response) });
    else void onChanged();
  }

  async function openReview() {
    const pending = Object.keys(drafts).length;
    if (pending > 0) {
      setNotice({ tone: "warn", text: t("inv2.unsavedRows", { count: pending }) });
      return;
    }
    const response = await apiFetch(`/inventory/sessions/${session.id}/summary/`);
    if (!response.ok) {
      setNotice({ tone: "error", text: await readApiError(response) });
      return;
    }
    setReview((await response.json()) as Summary);
  }

  async function confirmClose() {
    setClosing(true);
    try {
      const response = await apiFetch(`/inventory/sessions/${session.id}/close/`, { method: "POST", body: "{}" });
      if (!response.ok) {
        setNotice({ tone: "error", text: await readApiError(response) });
        return;
      }
      const body = (await response.json()) as { created_adjustments: number; adjusts_stock: boolean };
      setNotice({
        tone: "ok",
        text: body.adjusts_stock ? t("inv2.closedAdjusted", { count: body.created_adjustments }) : t("inv2.closedPartial"),
      });
      onBack();
    } finally {
      setClosing(false);
    }
  }

  const uncountedSuggested = useMemo(() => {
    if (!suggestions) return 0;
    const counted = new Set(Object.values(lines).map((line) => `${line.supplier_product}|${line.qty_unit}`));
    const suggested = new Set<string>();
    for (const list of [...Object.values(suggestions.by_point), suggestions.unplaced]) {
      for (const item of list) suggested.add(`${item.supplier_product}|${item.qty_unit}`);
    }
    return [...suggested].filter((id) => !counted.has(id)).length;
  }, [suggestions, lines]);

  function printSheet() {
    const sections = [...visiblePoints.map((point) => ({ id: point.id as string | null, name: point.name })), ...(zone ? [] : [{ id: null, name: t("inv2.unplaced") }])]
      .map(({ id, name }) => {
        const rows = rowsFor(id);
        if (rows.length === 0) return "";
        const body = rows
          .map((product) => {
            const line = lines[lineKey(id, product.supplier_product, product.qty_unit)];
            return `<tr><td>${escapeHtml(product.supplier_code || "")}</td><td>${escapeHtml(product.product_name)}</td><td>${escapeHtml(product.qty_unit)}</td><td class="qty">${line ? escapeHtml(formatQty(line.qty_value)) : ""}</td></tr>`;
          })
          .join("");
        return `<h2>${escapeHtml(name)}</h2><table><thead><tr><th>${escapeHtml(t("table.code"))}</th><th>${escapeHtml(t("table.product"))}</th><th>${escapeHtml(t("table.unit"))}</th><th>${escapeHtml(t("inventories.counted"))}</th></tr></thead><tbody>${body}</tbody></table>`;
      })
      .join("");
    const win = window.open("", "_blank");
    if (!win) return;
    win.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${escapeHtml(label)}</title><style>
      body{font-family:Arial,sans-serif;font-size:12px;color:#111}h1{font-size:18px;margin:0}h2{font-size:14px;margin:18px 0 6px;page-break-after:avoid}
      table{width:100%;border-collapse:collapse}th,td{border:1px solid #999;padding:5px 6px;text-align:left}th{background:#eef5df}.qty{width:90px}
      </style></head><body><h1>${escapeHtml(label)}</h1><p>${escapeHtml(siteName)} · ${escapeHtml(new Date().toLocaleString())}</p>${sections}</body></html>`);
    win.document.close();
    win.focus();
    win.print();
  }

  function exportXls() {
    if (!review && session.status !== "closed") {
      void (async () => {
        const response = await apiFetch(`/inventory/sessions/${session.id}/summary/`);
        if (response.ok) downloadSummary((await response.json()) as Summary);
      })();
      return;
    }
    if (review) downloadSummary(review);
  }

  function downloadSummary(summary: Summary) {
    const head = [t("table.code"), t("table.product"), t("table.unit"), t("inventories.theoretical"), t("inventories.counted"), t("inventories.delta")]
      .map((cell) => `<th>${escapeHtml(cell)}</th>`)
      .join("");
    const body = summary.products
      .map((row) =>
        [row.supplier_code || "", row.product_name, row.qty_unit, formatQty(row.expected), formatQty(row.counted), formatQty(row.delta)]
          .map((cell) => `<td>${escapeHtml(String(cell))}</td>`)
          .join("")
      )
      .map((cells) => `<tr>${cells}</tr>`)
      .join("");
    const html = `<html><head><meta charset="utf-8"></head><body><h1>${escapeHtml(label)}</h1><p>${escapeHtml(siteName)}</p><table border="1"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></body></html>`;
    const url = URL.createObjectURL(new Blob(["﻿", html], { type: "application/vnd.ms-excel;charset=utf-8;" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${(label || "inventario").replace(/[^\w.-]+/g, "_")}.xls`;
    link.click();
    URL.revokeObjectURL(url);
  }

  function renderRows(pointId: string | null, rows: Product[]) {
    return rows.map((product) => {
      const key = lineKey(pointId, product.supplier_product, product.qty_unit);
      const line = lines[key];
      const value = drafts[key] ?? (line ? formatQty(line.qty_value) : "");
      const state = drafts[key] !== undefined ? undefined : saveStates[key];
      return (
        <div key={key} className={`inv-row${line ? " is-counted" : ""}`}>
          <div className="inv-row-name">
            <div className="inv-row-title">{product.product_name}</div>
            <div className="muted inv-row-meta">
              {[product.supplier_code, product.supplier_name].filter(Boolean).join(" · ")}
              {product.previous_qty ? ` · ${t("inv2.lastTime", { qty: formatQty(product.previous_qty), unit: product.qty_unit })}` : ""}
            </div>
          </div>
          <div className="inv-row-qty">
            <input
              id={`inv-qty-${key}`}
              className="input"
              inputMode="decimal"
              value={value}
              disabled={!editable}
              placeholder="–"
              onChange={(e) => setDrafts((prev) => ({ ...prev, [key]: e.target.value }))}
              onBlur={() => void saveLine(pointId, product)}
              onKeyDown={(e) => {
                if (e.key === "Enter") (e.target as HTMLInputElement).blur();
              }}
            />
            <span className="inv-unit">{product.qty_unit}</span>
            <span className={`inv-state is-${state ?? (line ? "saved" : "empty")}`} aria-label={state ?? ""}>
              {state === "saving" ? "…" : state === "error" ? "!" : line ? "✓" : ""}
            </span>
          </div>
        </div>
      );
    });
  }

  if (loading) return <p className="muted">{t("action.loading")}</p>;

  if (review) {
    const differences = review.products
      .filter((row) => toNumber(row.delta) !== 0)
      .sort((a, b) => Math.abs(toNumber(b.delta)) - Math.abs(toNumber(a.delta)));
    const closed = session.status === "closed";
    return (
      <div className="inv-review">
        <button type="button" className="btn btn-outline inv-small" onClick={() => (closed ? onBack() : setReview(null))}>
          ← {closed ? t("inv2.backToList") : t("inv2.backToCount")}
        </button>
        <h3>{label}</h3>
        {!review.adjusts_stock ? <div className="inv-notice is-warn">{t("inv2.partialWarning")}</div> : null}
        <p>
          {t("inv2.reviewCounts", { products: review.product_count, diffs: review.difference_count })}
          {!closed && uncountedSuggested > 0 ? ` ${t("inv2.reviewUncounted", { count: uncountedSuggested })}` : ""}
        </p>
        {differences.length > 0 ? (
          <div className="sheet-wrap">
            <table className="sheet-table">
              <thead>
                <tr>
                  <th>{t("table.product")}</th>
                  <th>{t("inventories.theoretical")}</th>
                  <th>{t("inventories.counted")}</th>
                  <th>{t("inventories.delta")}</th>
                </tr>
              </thead>
              <tbody>
                {differences.map((row) => (
                  <tr key={`${row.supplier_product}|${row.qty_unit}`}>
                    <td>
                      {row.product_name}
                      {row.supplier_code ? <span className="muted"> · {row.supplier_code}</span> : null}
                    </td>
                    <td>{formatQty(row.expected)} {row.qty_unit}</td>
                    <td>{formatQty(row.counted)} {row.qty_unit}</td>
                    <td className={toNumber(row.delta) < 0 ? "inv-negative" : "inv-positive"}>
                      {toNumber(row.delta) > 0 ? "+" : ""}
                      {formatQty(row.delta)} {row.qty_unit}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        <div className="inv-actions">
          <button type="button" className="btn btn-outline" onClick={exportXls}>
            {t("inventories.exportXls")}
          </button>
          {!closed ? (
            <button type="button" className="btn btn-primary inv-primary" onClick={() => void confirmClose()} disabled={closing}>
              {review.adjusts_stock ? t("inv2.confirmCloseAdjust") : t("inv2.confirmClosePartial")}
            </button>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="inv-count">
      <div className="inv-count-head">
        <button type="button" className="btn btn-outline inv-small" onClick={onBack}>
          ← {t("inv2.backToList")}
        </button>
        <input className="input inv-label" value={label} onChange={(e) => setLabel(e.target.value)} onBlur={() => void saveLabel()} disabled={!editable} />
        <span className="inv-progress">{t("inv2.progress", { done: progress.done, total: progress.total })}</span>
      </div>
      {suggestions?.previous_session ? (
        <p className="muted">{t("inv2.basedOn", { label: suggestions.previous_session.label || "", date: formatDate(suggestions.previous_session.closed_at) })}</p>
      ) : (
        <p className="muted">{t("inv2.firstInventory")}</p>
      )}
      {session.sector ? <div className="inv-notice is-warn">{t("inv2.partialWarning")}</div> : null}

      {!session.sector ? (
        <div className="inv-zones">
          <button type="button" className={`btn ${zone === "" ? "btn-primary" : "btn-outline"} inv-small`} onClick={() => setZone("")}>
            {t("inv2.allZones")}
          </button>
          {activeSectors.map((sector) => (
            <button key={sector.id} type="button" className={`btn ${zone === sector.id ? "btn-primary" : "btn-outline"} inv-small`} onClick={() => setZone(sector.id)}>
              {sector.name}
            </button>
          ))}
        </div>
      ) : null}

      {editable ? (
        <div className="inv-add">
          <select className="input" value={searchPoint} onChange={(e) => setSearchPoint(e.target.value)}>
            <option value="">{t("inv2.addWhere")}</option>
            {visiblePoints.map((point) => (
              <option key={point.id} value={point.id}>
                {point.name}
              </option>
            ))}
          </select>
          <div className="inv-search">
            <input className="input" value={search} onChange={(e) => onSearchChange(e.target.value)} placeholder={t("inv2.addProduct")} />
            {results.length > 0 ? (
              <div className="inv-results">
                {results.map((product) => (
                  <button key={`${product.supplier_product}|${product.qty_unit}`} type="button" onClick={() => addProduct(product)}>
                    <strong>{product.product_name}</strong>
                    <span className="muted">
                      {[product.supplier_code, product.supplier_name, product.qty_unit].filter(Boolean).join(" · ")}
                    </span>
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {visiblePoints.map((point) => {
        const rows = rowsFor(point.id);
        const done = rows.filter((product) => lines[lineKey(point.id, product.supplier_product, product.qty_unit)]).length;
        return (
          <div key={point.id} className="inv-point">
            <div className="inv-point-head">
              <strong>{point.name}</strong>
              <span className="muted">
                {sectors.find((sector) => sector.id === point.sector)?.name} · {done}/{rows.length}
              </span>
            </div>
            {rows.length === 0 ? <p className="muted inv-empty">{t("inv2.pointEmpty")}</p> : renderRows(point.id, rows)}
          </div>
        );
      })}

      {!zone && unplacedRows.length > 0 ? (
        <div className="inv-point is-unplaced">
          <div className="inv-point-head">
            <strong>{t("inv2.unplaced")}</strong>
            <span className="muted">{t("inv2.unplacedHelp")}</span>
          </div>
          {renderRows(null, unplacedRows)}
        </div>
      ) : null}

      <div className="inv-actions">
        <button type="button" className="btn btn-outline" onClick={printSheet}>
          {t("inv2.printSheet")}
        </button>
        <button type="button" className="btn btn-outline" onClick={exportXls}>
          {t("inventories.exportXls")}
        </button>
        {editable ? (
          <button type="button" className="btn btn-primary inv-primary" onClick={() => void openReview()}>
            {t("inv2.reviewAndClose")}
          </button>
        ) : null}
      </div>
    </div>
  );
}

type StructureProps = {
  siteId: string;
  sectors: Sector[];
  points: StockPoint[];
  reload: () => Promise<void>;
  setNotice: (notice: Notice) => void;
  t: Translate;
};

function StructureView({ siteId, sectors, points, reload, setNotice, t }: StructureProps) {
  const [newSector, setNewSector] = useState("");
  const [newPoint, setNewPoint] = useState<Record<string, string>>({});
  const [names, setNames] = useState<Record<string, string>>({});

  const duplicates = useMemo(() => {
    const pairs: Array<{ keep: StockPoint; drop: StockPoint }> = [];
    const active = points.filter((point) => point.is_active);
    for (let i = 0; i < active.length; i += 1) {
      for (let j = i + 1; j < active.length; j += 1) {
        const a = normalizeName(active[i].name);
        const b = normalizeName(active[j].name);
        if (a && b && (a === b || (Math.min(a.length, b.length) >= 5 && editDistance(a, b) <= 1))) {
          pairs.push({ keep: active[i], drop: active[j] });
        }
      }
    }
    return pairs;
  }, [points]);

  async function send(url: string, method: string, body: Record<string, unknown>) {
    const response = await apiFetch(url, { method, body: JSON.stringify(body) });
    if (!response.ok) {
      setNotice({ tone: "error", text: await readApiError(response) });
      return false;
    }
    await reload();
    return true;
  }

  // Delete a zone (with its stock points) or a point: only while no inventory counted in it.
  async function remove(kind: "sectors" | "stock-points", id: string, name: string) {
    const confirmKey = kind === "sectors" ? "inv2.confirmDeleteZone" : "inv2.confirmDeletePoint";
    if (!window.confirm(t(confirmKey, { name }))) return;
    const response = await apiFetch(`/inventory/${kind}/${id}/`, { method: "DELETE" });
    if (response.status === 409) {
      setNotice({ tone: "error", text: t(kind === "sectors" ? "inv2.deleteZoneInUse" : "inv2.deletePointInUse", { name }) });
      return;
    }
    if (!response.ok) {
      setNotice({ tone: "error", text: await readApiError(response) });
      return;
    }
    setNotice({ tone: "ok", text: t("inv2.deleted", { name }) });
    await reload();
  }

  async function merge(drop: StockPoint, keep: StockPoint) {
    if (!window.confirm(t("inv2.confirmMerge", { from: drop.name, into: keep.name }))) return;
    if (await send(`/inventory/stock-points/${drop.id}/merge/`, "POST", { into: keep.id })) {
      setNotice({ tone: "ok", text: t("inv2.merged", { from: drop.name, into: keep.name }) });
    }
  }

  async function rename(kind: "sectors" | "stock-points", id: string, current: string) {
    const next = (names[id] ?? current).trim();
    if (!next || next === current) return;
    await send(`/inventory/${kind}/${id}/`, "PATCH", { name: next });
  }

  return (
    <div className="inv-structure">
      <p className="muted">{t("inv2.structureHelp")}</p>
      {duplicates.length > 0 ? (
        <div className="inv-notice is-warn">
          <strong>{t("inv2.duplicatesTitle")}</strong>
          {duplicates.map(({ keep, drop }) => (
            <div key={`${keep.id}-${drop.id}`} className="inv-duplicate">
              <span>
                “{drop.name}” ↔ “{keep.name}”
              </span>
              <button type="button" className="btn btn-outline inv-small" onClick={() => void merge(drop, keep)}>
                {t("inv2.mergeInto", { name: keep.name })}
              </button>
              <button type="button" className="btn btn-outline inv-small" onClick={() => void merge(keep, drop)}>
                {t("inv2.mergeInto", { name: drop.name })}
              </button>
            </div>
          ))}
        </div>
      ) : null}

      {sectors.map((sector) => {
        const sectorPoints = points.filter((point) => point.sector === sector.id);
        return (
          <div key={sector.id} className={`inv-point${sector.is_active ? "" : " is-inactive"}`}>
            <div className="inv-structure-row">
              <input
                className="input inv-zone-name"
                value={names[sector.id] ?? sector.name}
                onChange={(e) => setNames((prev) => ({ ...prev, [sector.id]: e.target.value }))}
                onBlur={() => void rename("sectors", sector.id, sector.name)}
              />
              <button type="button" className="btn btn-outline inv-small" onClick={() => void send(`/inventory/sectors/${sector.id}/`, "PATCH", { is_active: !sector.is_active })}>
                {sector.is_active ? t("inv2.deactivate") : t("inv2.activate")}
              </button>
              <button type="button" className="btn btn-outline inv-small" onClick={() => void remove("sectors", sector.id, sector.name)}>
                {t("inv2.delete")}
              </button>
            </div>
            {sectorPoints.map((point) => (
              <div key={point.id} className={`inv-structure-row is-point${point.is_active ? "" : " is-inactive"}`}>
                <input
                  className="input"
                  value={names[point.id] ?? point.name}
                  onChange={(e) => setNames((prev) => ({ ...prev, [point.id]: e.target.value }))}
                  onBlur={() => void rename("stock-points", point.id, point.name)}
                />
                <select
                  className="input"
                  value={point.sector}
                  onChange={(e) => void send(`/inventory/stock-points/${point.id}/`, "PATCH", { sector: e.target.value })}
                  aria-label={t("inv2.zone")}
                >
                  {sectors.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
                <select
                  className="input"
                  value=""
                  onChange={(e) => {
                    const target = points.find((item) => item.id === e.target.value);
                    if (target) void merge(point, target);
                  }}
                  aria-label={t("inv2.mergeWith")}
                >
                  <option value="">{t("inv2.mergeWith")}</option>
                  {points
                    .filter((item) => item.id !== point.id)
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                </select>
                <button type="button" className="btn btn-outline inv-small" onClick={() => void send(`/inventory/stock-points/${point.id}/`, "PATCH", { is_active: !point.is_active })}>
                  {point.is_active ? t("inv2.deactivate") : t("inv2.activate")}
                </button>
                <button type="button" className="btn btn-outline inv-small" onClick={() => void remove("stock-points", point.id, point.name)}>
                  {t("inv2.delete")}
                </button>
              </div>
            ))}
            <form
              className="inv-structure-row is-point"
              onSubmit={(e) => {
                e.preventDefault();
                const name = (newPoint[sector.id] ?? "").trim();
                if (!name) return;
                void send("/inventory/stock-points/", "POST", { site: siteId, sector: sector.id, name }).then((ok) => {
                  if (ok) setNewPoint((prev) => ({ ...prev, [sector.id]: "" }));
                });
              }}
            >
              <input
                className="input"
                value={newPoint[sector.id] ?? ""}
                onChange={(e) => setNewPoint((prev) => ({ ...prev, [sector.id]: e.target.value }))}
                placeholder={t("inv2.newPoint")}
              />
              <button type="submit" className="btn btn-outline inv-small">
                {t("inv2.add")}
              </button>
            </form>
          </div>
        );
      })}

      <form
        className="inv-structure-row"
        onSubmit={(e) => {
          e.preventDefault();
          const name = newSector.trim();
          if (!name) return;
          void send("/inventory/sectors/", "POST", { site: siteId, name }).then((ok) => {
            if (ok) setNewSector("");
          });
        }}
      >
        <input className="input" value={newSector} onChange={(e) => setNewSector(e.target.value)} placeholder={t("inv2.newZone")} />
        <button type="submit" className="btn btn-primary inv-small">
          {t("inv2.addZone")}
        </button>
      </form>
    </div>
  );
}
