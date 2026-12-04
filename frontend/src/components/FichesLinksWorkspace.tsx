import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type LinkStatus = "pending" | "linked" | "ignored";

type Candidate = {
  fiches_product_id: string;
  name: string;
  supplier_code: string | null;
  unit_price: number | null;
  unit: string | null;
  score: number;
  same_code: boolean;
};

type FichesProductOption = { id: string; name: string; unit: string | null; supplier_code: string | null };

type SupplierRow = {
  supplier_id: string;
  name: string;
  fiches_supplier_id: string | null;
  fiches_supplier_name: string | null;
  match: "linked" | "suggested" | "none";
  score: number;
  pending: number;
  fiches_products: FichesProductOption[];
};

type LinkItem = {
  supplier_product_id: string;
  supplier_id: string;
  supplier_name: string;
  name: string;
  supplier_code: string | null;
  uom: string;
  pack_qty: string | null;
  pack_unit: string | null;
  suggested_pack: { qty: string; unit: string } | null;
  invoice_lines: number;
  last_invoice_date: string | null;
  last_unit_price: string | null;
  last_unit: string | null;
  link: {
    status: LinkStatus;
    fiches_product_id?: string;
    fiches_product_name?: string | null;
    fiches_unit?: string | null;
    code_status?: string;
  };
  candidates: Candidate[];
  suggestion: Candidate | null;
};

type Overview = {
  counts: Record<LinkStatus, number>;
  fiches_suppliers: Array<{ id: string; name: string }>;
  suppliers: SupplierRow[];
  items: LinkItem[];
};

type Draft = { fichesProductId: string; packQty: string; packUnit: string };
type RowResult = { tone: "ok" | "warn" | "error"; text: string };

const PACK_UNITS = ["kg", "g", "l", "cl", "ml"];
const MEASURE_UNITS = new Set(PACK_UNITS);

function formatPrice(value: string | null, unit: string | null) {
  if (value == null) return "-";
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "-";
  return `${amount.toFixed(2)} €${unit ? ` / ${unit}` : ""}`;
}

async function readDetail(response: Response) {
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
  return typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`;
}

export function FichesLinksWorkspace({ t }: { t: Translate }) {
  const [view, setView] = useState<LinkStatus>("pending");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [notice, setNotice] = useState<RowResult | null>(null);

  const load = useCallback(async (status: LinkStatus) => {
    setLoading(true);
    setError("");
    try {
      const response = await apiFetch(`/integration/fiches/product-links/?status=${status}`);
      if (!response.ok) {
        setError(await readDetail(response));
        setOverview(null);
        return;
      }
      setOverview((await response.json()) as Overview);
    } catch {
      setError(t("fichesLinks.unreachable"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load(view);
  }, [load, view]);

  const suppliersById = useMemo(
    () => new Map((overview?.suppliers ?? []).map((row) => [row.supplier_id, row])),
    [overview]
  );

  const groups = useMemo(() => {
    const bySupplier = new Map<string, LinkItem[]>();
    for (const item of overview?.items ?? []) {
      const list = bySupplier.get(item.supplier_id) ?? [];
      list.push(item);
      bySupplier.set(item.supplier_id, list);
    }
    return [...bySupplier.entries()];
  }, [overview]);

  const draftFor = (item: LinkItem): Draft =>
    drafts[item.supplier_product_id] ?? {
      fichesProductId: item.suggestion?.fiches_product_id ?? "",
      packQty: item.pack_qty ? String(Number(item.pack_qty)) : item.suggested_pack?.qty ?? "",
      packUnit: item.pack_unit ?? item.suggested_pack?.unit ?? "",
    };

  const updateDraft = (item: LinkItem, patch: Partial<Draft>) =>
    setDrafts((prev) => ({ ...prev, [item.supplier_product_id]: { ...draftFor(item), ...patch } }));

  async function postAction(item: LinkItem, body: Record<string, unknown>) {
    setBusyId(item.supplier_product_id);
    try {
      const response = await apiFetch("/integration/fiches/product-links/", {
        method: "POST",
        body: JSON.stringify({ supplier_product_id: item.supplier_product_id, ...body }),
      });
      if (!response.ok) {
        setNotice({ tone: "error", text: `${item.name}: ${await readDetail(response)}` });
        return null;
      }
      return (await response.json()) as Record<string, unknown>;
    } finally {
      setBusyId("");
    }
  }

  async function onLink(item: LinkItem) {
    const draft = draftFor(item);
    if (!draft.fichesProductId) return;
    const data = await postAction(item, {
      action: "link",
      fiches_product_id: draft.fichesProductId,
      pack_qty: draft.packQty || null,
      pack_unit: draft.packUnit || null,
    });
    if (!data) return;
    const code = (data.code as { status?: string; conflicting_product_name?: string }) ?? {};
    const price = (data.price_sync as { status?: string; summary?: Record<string, number> }) ?? {};
    const parts = [t(`fichesLinks.code.${code.status ?? "failed"}`, { product: code.conflicting_product_name ?? "" })];
    const updated = price.summary?.updated ?? 0;
    const mismatch = price.summary?.unit_mismatch ?? 0;
    const alreadyApplied = (price.summary?.duplicate ?? 0) + (price.summary?.unchanged ?? 0);
    if (updated > 0) parts.push(t("fichesLinks.priceUpdated"));
    else if (mismatch > 0) parts.push(t("fichesLinks.priceUnitMismatch"));
    else if (alreadyApplied > 0) parts.push(t("fichesLinks.priceAlreadyApplied"));
    const warn = ["conflict", "already_coded", "failed"].includes(code.status ?? "") || mismatch > 0;
    setNotice({ tone: warn ? "warn" : "ok", text: `${item.name} → ${t("fichesLinks.linked")}: ${parts.join(" · ")}` });
    await load(view);
  }

  async function onSetState(item: LinkItem, action: "ignore" | "reset") {
    if (await postAction(item, { action })) await load(view);
  }

  async function onLinkSupplier(row: SupplierRow, fichesSupplierId: string) {
    const response = await apiFetch("/integration/fiches/supplier-links/", {
      method: "POST",
      body: JSON.stringify({ supplier_id: row.supplier_id, fiches_supplier_id: fichesSupplierId || null }),
    });
    if (!response.ok) {
      setError(await readDetail(response));
      return;
    }
    setDrafts({});
    await load(view);
  }

  const counts = overview?.counts ?? { pending: 0, linked: 0, ignored: 0 };

  return (
    <section className="panel fiches-links">
      <div>
        <h2 className="section-title">{t("fichesLinks.title")}</h2>
        <p className="muted">{t("fichesLinks.description")}</p>
        <div className="fiches-links-tabs">
          {(["pending", "linked", "ignored"] as LinkStatus[]).map((status) => (
            <button
              key={status}
              type="button"
              className={`btn ${view === status ? "btn-primary" : "btn-outline"}`}
              onClick={() => setView(status)}
            >
              {t(`fichesLinks.tab.${status}`, { count: counts[status] ?? 0 })}
            </button>
          ))}
          <button type="button" className="btn btn-outline" onClick={() => void load(view)} disabled={loading}>
            {t("fichesLinks.refresh")}
          </button>
        </div>
      </div>

      {error ? <div className="fiches-links-error">{error}</div> : null}
      {notice ? <div className={`fiches-links-result is-${notice.tone}`}>{notice.text}</div> : null}
      {loading && !overview ? <div className="muted">{t("fichesLinks.loading")}</div> : null}
      {overview && groups.length === 0 ? <div className="library-empty">{t(`fichesLinks.empty.${view}`)}</div> : null}

      {groups.map(([supplierId, items]) => {
        const supplier = suppliersById.get(supplierId);
        const options = supplier?.fiches_products ?? [];
        return (
          <div key={supplierId} className="fiches-links-group">
            <div className="fiches-links-supplier">
              <strong>{supplier?.name ?? items[0].supplier_name}</strong>
              <span aria-hidden="true">↔</span>
              <select
                className="input"
                value={supplier?.fiches_supplier_id ?? ""}
                onChange={(e) => supplier && void onLinkSupplier(supplier, e.target.value)}
              >
                <option value="">{t("fichesLinks.chooseSupplier")}</option>
                {(overview?.fiches_suppliers ?? []).map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
              {supplier ? (
                <span className={`fiches-links-badge is-${supplier.match}`}>{t(`fichesLinks.match.${supplier.match}`)}</span>
              ) : null}
            </div>

            <div className="fiches-links-rows">
              {items.map((item) => {
                const draft = draftFor(item);
                const chosen =
                  item.candidates.find((row) => row.fiches_product_id === draft.fichesProductId) ??
                  options.find((row) => row.id === draft.fichesProductId);
                const chosenUnit = chosen ? ("unit" in chosen ? chosen.unit : null) : null;
                const needsPack =
                  view === "pending" &&
                  !!draft.fichesProductId &&
                  item.last_unit === "pc" &&
                  !!chosenUnit &&
                  MEASURE_UNITS.has(chosenUnit);
                const busy = busyId === item.supplier_product_id;
                return (
                  <div key={item.supplier_product_id} className="fiches-links-row">
                    <div className="fiches-links-invoice">
                      <div className="fiches-links-name">{item.name}</div>
                      <div className="muted fiches-links-meta">
                        {item.supplier_code ? t("fichesLinks.codeLabel", { code: item.supplier_code }) : t("fichesLinks.noCode")}
                        {" · "}
                        {formatPrice(item.last_unit_price, item.last_unit)}
                        {item.last_invoice_date ? ` · ${new Date(item.last_invoice_date).toLocaleDateString()}` : ""}
                        {" · "}
                        {t("fichesLinks.invoiceLines", { count: item.invoice_lines })}
                      </div>
                    </div>

                    {view === "pending" ? (
                      <>
                        <div className="fiches-links-choice">
                          <select
                            className="input"
                            value={draft.fichesProductId}
                            onChange={(e) => updateDraft(item, { fichesProductId: e.target.value })}
                          >
                            <option value="">{t("fichesLinks.chooseProduct")}</option>
                            {item.candidates.length > 0 ? (
                              <optgroup label={t("fichesLinks.suggestions")}>
                                {item.candidates.map((row) => (
                                  <option key={row.fiches_product_id} value={row.fiches_product_id}>
                                    {row.name} ({Math.round(row.score * 100)}%{row.same_code ? ` · ${t("fichesLinks.sameCode")}` : ""})
                                  </option>
                                ))}
                              </optgroup>
                            ) : null}
                            {options.length > 0 ? (
                              <optgroup label={t("fichesLinks.allProducts")}>
                                {options.map((row) => (
                                  <option key={row.id} value={row.id}>
                                    {row.name}
                                  </option>
                                ))}
                              </optgroup>
                            ) : null}
                          </select>
                          {needsPack ? (
                            <div className="fiches-links-pack">
                              <span className="muted">{t("fichesLinks.packLabel")}</span>
                              <input
                                className="input"
                                type="number"
                                min={0}
                                step="0.001"
                                value={draft.packQty}
                                onChange={(e) => updateDraft(item, { packQty: e.target.value })}
                                placeholder={t("fichesLinks.packQtyPlaceholder")}
                              />
                              <select
                                className="input"
                                value={draft.packUnit}
                                onChange={(e) => updateDraft(item, { packUnit: e.target.value })}
                              >
                                <option value="">-</option>
                                {PACK_UNITS.map((unit) => (
                                  <option key={unit} value={unit}>
                                    {unit}
                                  </option>
                                ))}
                              </select>
                            </div>
                          ) : null}
                        </div>
                        <div className="fiches-links-actions">
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={busy || !draft.fichesProductId}
                            onClick={() => void onLink(item)}
                          >
                            {t("fichesLinks.link")}
                          </button>
                          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void onSetState(item, "ignore")}>
                            {t("fichesLinks.ignore")}
                          </button>
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="fiches-links-choice">
                          {view === "linked" ? (
                            <span>
                              → <strong>{item.link.fiches_product_name ?? item.link.fiches_product_id}</strong>
                              {item.link.code_status ? (
                                <span className="muted"> · {t(`fichesLinks.code.${item.link.code_status}`, { product: "" })}</span>
                              ) : null}
                            </span>
                          ) : (
                            <span className="muted">{t("fichesLinks.ignoredHint")}</span>
                          )}
                        </div>
                        <div className="fiches-links-actions">
                          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void onSetState(item, "reset")}>
                            {t(view === "linked" ? "fichesLinks.unlink" : "fichesLinks.restore")}
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </section>
  );
}
