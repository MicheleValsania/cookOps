import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { Lang } from "../i18n";

// Supplier order cards of the Comande page: the need computed by Fiches, the stock CookOps knows and the
// pack size side by side. The chef types the quantity to order; the proposal is only the need rounded up
// to whole packs (stock is NOT subtracted: service consumption is not recorded between two inventories).
// `packs_net_of_stock` comes from the API for a future option (restaurants recording every movement).

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type Row = Record<string, unknown>;
type Group = { supplier: string; rows: Row[] };
type SiteOption = { id: string; name: string };

type ProposalLine = {
  product_id: string;
  need: { qty: string; unit: string };
  linked: boolean;
  supplier_product: { id: string; name: string; sku: string | null; supplier: string } | null;
  stock: { qty: string | null; unit: string; partial: boolean } | null;
  pack: { qty: string; unit: string | null; qty_in_need_unit: string | null } | null;
  packs_for_need: number | null;
  packs_net_of_stock: number | null;
};

type Proposal = {
  stock_site: { id: string; name: string };
  last_complete_inventory_at: string | null;
  lines: ProposalLine[];
};

const STOCK_SITE_STORAGE_KEY = "cookops_order_stock_site_v1";

function readStoredSite(): string {
  try {
    return localStorage.getItem(STOCK_SITE_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function rowKey(row: Row): string {
  return `${String(row.supplier ?? "")}|${String(row.product_id ?? row.ingredient ?? "")}|${String(row.unit ?? "")}`;
}

function needKey(productId: string, unit: string): string {
  return `${productId}|${unit.toLowerCase()}`;
}

export function SupplierOrderBoard({
  t,
  lang,
  allGroups,
  groups,
  sites,
  defaultSiteId,
  productCode,
  onPrint,
  onError,
  onCopied,
}: {
  t: Translate;
  lang: Lang;
  allGroups: Group[]; // every supplier of the generated list: one stock request, not one per search keystroke
  groups: Group[]; // the suppliers shown (search filter)
  sites: SiteOption[];
  defaultSiteId: string;
  productCode: (row: Row) => string;
  onPrint: (title: string, headers: string[], rows: string[][]) => void;
  onError: (message: string) => void;
  onCopied: () => void;
}) {
  const [stockSiteId, setStockSiteId] = useState(() => readStoredSite() || defaultSiteId);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [loading, setLoading] = useState(false);
  const [toOrder, setToOrder] = useState<Record<string, string>>({});

  const number = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }), [lang]);
  const fmt = (value: string | number | null | undefined) => {
    const parsed = Number.parseFloat(String(value ?? ""));
    return Number.isFinite(parsed) ? number.format(parsed) : "-";
  };

  const needs = useMemo(() => {
    const lines: Array<{ product_id: string; supplier_id: string; qty: string; unit: string }> = [];
    allGroups.forEach((group) =>
      group.rows.forEach((row) => {
        const productId = String(row.product_id ?? "");
        if (!productId || row.to_check) return;
        lines.push({
          product_id: productId,
          supplier_id: String(row.supplier_id ?? ""),
          qty: String(row.qty_total ?? "0"),
          unit: String(row.unit ?? ""),
        });
      })
    );
    return lines;
  }, [allGroups]);
  const needsSignature = useMemo(() => JSON.stringify(needs), [needs]);

  useEffect(() => {
    if (!sites.some((site) => site.id === stockSiteId) && sites.length > 0) {
      setStockSiteId(sites.some((site) => site.id === defaultSiteId) ? defaultSiteId : sites[0].id);
    }
  }, [sites, stockSiteId, defaultSiteId]);

  // A new list (or another stock site) means new proposals: quantities typed for the previous one are dropped.
  useEffect(() => {
    setToOrder({});
  }, [needsSignature, stockSiteId]);

  useEffect(() => {
    if (!stockSiteId || needs.length === 0) {
      setProposal(null);
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const response = await apiFetch("/servizio/order-proposal", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ stock_site: stockSiteId, lines: needs }),
        });
        if (!response.ok) {
          const detail = await readApiError(response);
          if (!cancelled) {
            setProposal(null);
            onError(t("orders.stockUnavailable", { detail }));
          }
          return;
        }
        const body = (await response.json()) as Proposal;
        if (!cancelled) setProposal(body);
      } catch (err) {
        if (!cancelled) {
          setProposal(null);
          onError(t("orders.stockUnavailable", { detail: err instanceof Error ? err.message : String(err) }));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // `needs` is represented by its signature; onError and t change identity on every render of App.
  }, [needsSignature, stockSiteId]);

  const byNeed = useMemo(() => {
    const map = new Map<string, ProposalLine>();
    proposal?.lines.forEach((line) => map.set(needKey(line.product_id, line.need.unit), line));
    return map;
  }, [proposal]);

  function lineFor(row: Row): ProposalLine | undefined {
    const productId = String(row.product_id ?? "");
    return productId ? byNeed.get(needKey(productId, String(row.unit ?? ""))) : undefined;
  }

  function orderUnit(row: Row, line: ProposalLine | undefined): string {
    return line?.packs_for_need != null ? t("orders.packsUnit") : String(row.unit ?? "");
  }

  function suggestion(row: Row, line: ProposalLine | undefined): string {
    if (row.to_check) return "";
    if (line?.packs_for_need != null) return String(line.packs_for_need);
    return fmt(String(row.qty_total ?? ""));
  }

  function orderValue(row: Row): string {
    const key = rowKey(row);
    return key in toOrder ? toOrder[key] : suggestion(row, lineFor(row));
  }

  function stockText(row: Row, line: ProposalLine | undefined): { text: string; title: string } {
    if (row.to_check || !row.product_id) return { text: "", title: "" };
    if (!line) return { text: loading ? "…" : "-", title: "" };
    if (!line.linked) return { text: "-", title: t("orders.notLinked") };
    if (!line.stock) return { text: "-", title: t("orders.noMovement") };
    if (line.stock.qty == null) return { text: "?", title: t("orders.stockOtherUnit") };
    const text = `${fmt(line.stock.qty)} ${line.stock.unit}${line.stock.partial ? " *" : ""}`;
    return { text, title: line.stock.partial ? t("orders.stockOtherUnit") : "" };
  }

  function packText(line: ProposalLine | undefined): string {
    if (!line?.pack) return "-";
    return `${fmt(line.pack.qty)} ${line.pack.unit ?? ""}`.trim();
  }

  function cells(row: Row) {
    const line = lineFor(row);
    const value = orderValue(row);
    return {
      ingredient: String(row.ingredient ?? "-"),
      code: productCode(row) || "NC",
      need: `${fmt(String(row.qty_total ?? ""))} ${String(row.unit ?? "")}`.trim(),
      stock: stockText(row, line),
      pack: packText(line),
      order: value.trim() ? `${value.trim()} ${orderUnit(row, line)}`.trim() : "",
    };
  }

  function print(group: Group) {
    const headers = [t("table.ingredient"), t("table.supplierCode"), t("table.need"), t("table.stock"), t("table.pack"), t("table.toOrder")];
    const rows = group.rows.map((row) => {
      const c = cells(row);
      return [c.ingredient, c.code, c.need, c.stock.text || "-", c.pack, c.order || "_____"];
    });
    const toCheck = group.rows.every((row) => Boolean(row.to_check));
    onPrint(toCheck ? t("orders.toCheckGroup") : `${t("orders.supplierOrderCard")}: ${group.supplier}`, headers, rows);
  }

  async function copy(group: Group) {
    const lines = group.rows
      .map((row) => cells(row))
      .filter((c) => c.order && !/^0([.,]0*)?\s/.test(c.order))
      .map((c) => `- ${c.ingredient}${c.code !== "NC" ? ` (${c.code})` : ""} : ${c.order}`);
    const text = [`${t("orders.supplierOrderCard")} — ${group.supplier}`, ...lines].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      onCopied();
    } catch {
      onError(t("orders.copyFailed"));
    }
  }

  const inventoryDate = proposal?.last_complete_inventory_at
    ? new Intl.DateTimeFormat(lang, { dateStyle: "medium" }).format(new Date(proposal.last_complete_inventory_at))
    : null;

  return (
    <>
      <div className="order-stock-bar no-print">
        <label>
          {t("orders.stockSite")}
          <select value={stockSiteId} onChange={(event) => {
            setStockSiteId(event.target.value);
            try {
              localStorage.setItem(STOCK_SITE_STORAGE_KEY, event.target.value);
            } catch {
              // Private browsing: the choice simply is not remembered.
            }
          }}>
            {sites.map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
              </option>
            ))}
          </select>
        </label>
        <p className="muted">
          {inventoryDate ? t("orders.lastInventory", { date: inventoryDate }) : t("orders.noInventory")} {t("orders.stockHint")}
        </p>
      </div>
      <div className="supplier-order-grid supplier-order-grid--wide">
        {groups.map((group) => {
          const toCheck = group.rows.length > 0 && group.rows.every((row) => Boolean(row.to_check));
          return (
          <article key={group.supplier} className="panel supplier-order-card">
            <div className="supplier-order-card__head">
              <div>
                <h4>{toCheck ? t("orders.toCheckGroup") : group.supplier}</h4>
                {toCheck ? <p className="muted">{t("orders.toCheckHint")}</p> : null}
              </div>
              <div className="supplier-order-card__actions no-print">
                {toCheck ? null : <button type="button" onClick={() => void copy(group)}>{t("orders.copyOrder")}</button>}
                <button type="button" onClick={() => print(group)}>{t("action.print")}</button>
              </div>
            </div>
            <div className="table-scroll">
              <table className="order-table">
                <thead>
                  <tr>
                    <th>{t("table.ingredient")}</th>
                    <th className="num">{t("table.need")}</th>
                    <th className="num">{t("table.stock")}</th>
                    <th className="num">{t("table.pack")}</th>
                    <th>{t("table.toOrder")}</th>
                  </tr>
                </thead>
                <tbody>
                  {group.rows.map((row) => {
                    const key = rowKey(row);
                    const line = lineFor(row);
                    const c = cells(row);
                    return (
                      <tr key={key} className={row.to_check ? "order-row--to-check" : undefined}>
                        <td>
                          {c.ingredient}
                          <span className="muted"> · {t("orders.productCodeLabel")}: {c.code}</span>
                          {row.reason ? <div className="muted">{String(row.reason)}</div> : null}
                        </td>
                        <td className="num">{c.need}</td>
                        <td className="num" title={c.stock.title || undefined}>{c.stock.text}</td>
                        <td className="num">{c.pack}</td>
                        <td>
                          {row.to_check ? null : (
                            <span className="order-qty">
                              <input
                                inputMode="decimal"
                                aria-label={`${t("table.toOrder")} ${c.ingredient}`}
                                value={orderValue(row)}
                                onChange={(event) => setToOrder((current) => ({ ...current, [key]: event.target.value }))}
                              />
                              <span className="muted">{orderUnit(row, line)}</span>
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </article>
          );
        })}
      </div>
    </>
  );
}
