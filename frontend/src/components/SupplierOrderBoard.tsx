import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { Lang } from "../i18n";
import { ManualOrderLines, newManualKey, type ManualLine } from "./ManualOrderLines";
import { OrderReceiptCheck } from "./OrderReceiptCheck";

// Supplier order cards of the Comande page: the need computed by Fiches, the stock CookOps knows and the
// pack size side by side. The chef types the quantity to order; the proposal is only the need rounded up
// to whole packs. The stock is subtracted only when the organization says it records every entry and exit
// (setting `orders_subtract_stock`): otherwise service consumption is missing and the stock is too high.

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

type SavedLine = {
  source: "need" | "manual";
  supplier_product: string | null;
  product_id: string | null;
  product_name: string;
  supplier_code: string | null;
  qty_packs: string | null;
  pack_qty: string | null;
  pack_unit: string | null;
  qty_value: string | null;
  unit: string;
  need_qty: string | null;
};

type SavedOrder = {
  id: string;
  supplier_name: string;
  delivery_date: string;
  status: "draft" | "sent";
  sent_at: string | null;
  updated_at: string;
  receipt_outcome: "" | "ok" | "issue";
  receipt_note: string;
  receipt_checked_at: string | null;
  lines: SavedLine[];
};

const STOCK_SITE_STORAGE_KEY = "cookops_order_stock_site_v1";
const RECENT_ORDERS = 20;

function tomorrowIso(): string {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function parseQty(value: string): number | null {
  const cleaned = value.replace(/\s/g, "").replace(",", ".");
  if (!cleaned) return 0;
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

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

function savedLineKey(supplier: string, productId: string | null, name: string, unit: string): string {
  return `${supplier}|${productId || name}|${unit}`;
}

export function SupplierOrderBoard({
  t,
  lang,
  allGroups,
  groups,
  sites,
  defaultSiteId,
  planFrom,
  planTo,
  productCode,
  onPrint,
  onError,
  onDone,
}: {
  t: Translate;
  lang: Lang;
  allGroups: Group[]; // every supplier of the generated list: one stock request, not one per search keystroke
  groups: Group[]; // the suppliers shown (search filter)
  sites: SiteOption[];
  defaultSiteId: string; // the site of the menu: orders belong to it
  planFrom: string;
  planTo: string;
  productCode: (row: Row) => string;
  onPrint: (title: string, headers: string[], rows: string[][]) => void;
  onError: (message: string) => void;
  onDone: (message: string) => void;
}) {
  const [stockSiteId, setStockSiteId] = useState(() => readStoredSite() || defaultSiteId);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [loading, setLoading] = useState(false);
  const [toOrder, setToOrder] = useState<Record<string, string>>({});
  const [deliveryDate, setDeliveryDate] = useState(tomorrowIso);
  const [dayOrders, setDayOrders] = useState<SavedOrder[]>([]);
  const [recentOrders, setRecentOrders] = useState<SavedOrder[]>([]);
  const [ordersTick, setOrdersTick] = useState(0);
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [busySupplier, setBusySupplier] = useState("");
  const [checkOrder, setCheckOrder] = useState<SavedOrder | null>(null);
  const [manualLines, setManualLines] = useState<Record<string, ManualLine[]>>({});
  const [subtractStock, setSubtractStock] = useState(false);

  const number = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }), [lang]);
  // Values put in the inputs: no thousands separator, so that they can be read back.
  const plain = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3, useGrouping: false }), [lang]);
  const fmtInput = (value: string | number | null | undefined) => {
    const parsed = Number.parseFloat(String(value ?? ""));
    return Number.isFinite(parsed) ? plain.format(parsed) : "";
  };
  const dateText = (iso: string | null, withTime = false) =>
    iso
      ? new Intl.DateTimeFormat(lang, withTime ? { dateStyle: "short", timeStyle: "short" } : { dateStyle: "medium" }).format(
          new Date(iso.length === 10 ? `${iso}T12:00:00` : iso)
        )
      : "";
  const fmt = (value: string | number | null | undefined) => {
    const parsed = Number.parseFloat(String(value ?? ""));
    return Number.isFinite(parsed) ? number.format(parsed) : "-";
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const response = await apiFetch("/organization/settings");
        if (!response.ok) return;
        const body = await response.json();
        if (!cancelled) setSubtractStock(Boolean(body.orders_subtract_stock));
      } catch {
        // Default (do not subtract) is the safe one.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function changeSubtractStock(value: boolean) {
    try {
      const response = await apiFetch("/organization/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ orders_subtract_stock: value }),
      });
      if (!response.ok) {
        onError(t("orders.settingFailed", { detail: await readApiError(response) }));
        return;
      }
      setSubtractStock(value);
      setToOrder({});
    } catch (err) {
      onError(t("orders.settingFailed", { detail: err instanceof Error ? err.message : String(err) }));
    }
  }

  function markDirty(supplier: string) {
    setDirty((current) => new Set(current).add(supplier));
  }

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

  // A new list, another stock site or another delivery day: quantities typed and not saved are dropped.
  useEffect(() => {
    setToOrder({});
    setDirty(new Set());
  }, [needsSignature, stockSiteId, deliveryDate]);

  // Orders saved for this site: those of the delivery day (drafts reopen in the cards) and the last ones.
  useEffect(() => {
    if (!defaultSiteId) return undefined;
    let cancelled = false;
    (async () => {
      try {
        const site = encodeURIComponent(defaultSiteId);
        const [day, recent] = await Promise.all([
          deliveryDate ? apiFetch(`/purchase-orders/?site=${site}&delivery_date=${encodeURIComponent(deliveryDate)}`) : null,
          apiFetch(`/purchase-orders/?site=${site}&limit=${RECENT_ORDERS}`),
        ]);
        for (const response of [day, recent]) {
          if (response && !response.ok) {
            const detail = await readApiError(response);
            if (!cancelled) onError(t("orders.ordersUnavailable", { detail }));
            return;
          }
        }
        const dayBody = day ? await day.json() : { results: [] };
        const recentBody = await recent.json();
        if (!cancelled) {
          setDayOrders(Array.isArray(dayBody.results) ? dayBody.results : []);
          setRecentOrders(Array.isArray(recentBody.results) ? recentBody.results : []);
        }
      } catch (err) {
        if (!cancelled) onError(t("orders.ordersUnavailable", { detail: err instanceof Error ? err.message : String(err) }));
      }
    })();
    return () => {
      cancelled = true;
    };
    // onError and t change identity on every render of App.
  }, [defaultSiteId, deliveryDate, ordersTick]);

  const draftBySupplier = useMemo(() => {
    const map = new Map<string, SavedOrder>();
    dayOrders.filter((order) => order.status === "draft").forEach((order) => map.set(order.supplier_name, order));
    return map;
  }, [dayOrders]);

  const sentBySupplier = useMemo(() => {
    const map = new Map<string, SavedOrder[]>();
    dayOrders
      .filter((order) => order.status === "sent")
      .forEach((order) => map.set(order.supplier_name, [...(map.get(order.supplier_name) ?? []), order]));
    return map;
  }, [dayOrders]);

  const savedLines = useMemo(() => {
    const map = new Map<string, SavedLine>();
    draftBySupplier.forEach((order, supplier) =>
      order.lines
        .filter((line) => line.source !== "manual")
        .forEach((line) => map.set(savedLineKey(supplier, line.product_id, line.product_name, line.unit), line))
    );
    return map;
  }, [draftBySupplier]);

  // Lines added by hand come back from the draft, unless the chef is editing that supplier.
  useEffect(() => {
    setManualLines((current) => {
      const next: Record<string, ManualLine[]> = {};
      new Set([...Object.keys(current), ...draftBySupplier.keys()]).forEach((supplier) => {
        if (dirty.has(supplier)) {
          next[supplier] = current[supplier] ?? [];
          return;
        }
        next[supplier] = (draftBySupplier.get(supplier)?.lines ?? [])
          .filter((line) => line.source === "manual")
          .map((line) => ({
            key: newManualKey(),
            product_name: line.product_name,
            supplier_product_id: line.supplier_product ?? "",
            supplier_code: line.supplier_code ?? "",
            unit: line.unit,
            qty: fmtInput(line.qty_value),
          }));
      });
      return next;
    });
    // Rebuilt when the saved drafts change; `dirty` is read, not watched.
  }, [draftBySupplier]);

  function savedLineFor(row: Row): SavedLine | undefined {
    return savedLines.get(
      savedLineKey(String(row.supplier ?? ""), String(row.product_id ?? "") || null, String(row.ingredient ?? ""), String(row.unit ?? ""))
    );
  }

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
    return orderedInPacks(row, line) ? t("orders.packsUnit") : String(row.unit ?? "");
  }

  function suggestion(row: Row, line: ProposalLine | undefined): string {
    if (row.to_check) return "";
    if (subtractStock && line?.stock?.qty != null && !line.stock.partial) {
      if (line.packs_net_of_stock != null) return String(line.packs_net_of_stock);
      const net = Number.parseFloat(String(row.qty_total ?? "0")) - Number.parseFloat(line.stock.qty);
      return fmtInput(Math.max(0, net));
    }
    if (line?.packs_for_need != null) return String(line.packs_for_need);
    return fmtInput(String(row.qty_total ?? ""));
  }

  // Typed (not saved yet) > saved in the draft > proposal.
  function orderValue(row: Row): string {
    const key = rowKey(row);
    if (key in toOrder) return toOrder[key];
    const saved = savedLineFor(row);
    if (saved) return fmtInput(saved.qty_packs ?? saved.qty_value);
    return suggestion(row, lineFor(row));
  }

  function orderedInPacks(row: Row, line: ProposalLine | undefined): boolean {
    const saved = savedLineFor(row);
    if (saved && !(rowKey(row) in toOrder)) return saved.qty_packs != null;
    return line?.packs_for_need != null;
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
    (manualLines[group.supplier] ?? []).forEach((line) =>
      rows.push([line.product_name, line.supplier_code || "NC", "-", "-", "-", `${line.qty} ${line.unit}`.trim()])
    );
    const toCheck = group.rows.every((row) => Boolean(row.to_check));
    onPrint(
      toCheck
        ? t("orders.toCheckGroup")
        : `${t("orders.supplierOrderCard")}: ${group.supplier} — ${t("orders.deliveryLabel", { date: dateText(deliveryDate) })}`,
      headers,
      rows
    );
  }

  function savedOrderText(line: SavedLine): string {
    if (line.qty_packs != null) {
      return `${fmt(line.qty_packs)} ${t("orders.packsUnit")} (${fmt(line.pack_qty)} ${line.pack_unit ?? ""})`.trim();
    }
    return `${fmt(line.qty_value)} ${line.unit}`.trim();
  }

  function orderedLines(order: SavedOrder): SavedLine[] {
    return order.lines.filter((line) => Number.parseFloat(line.qty_packs ?? line.qty_value ?? "0") > 0);
  }

  function printSaved(order: SavedOrder) {
    const headers = [t("table.ingredient"), t("table.supplierCode"), t("table.need"), t("table.toOrder")];
    const rows = orderedLines(order).map((line) => [
      line.product_name,
      line.supplier_code || "NC",
      line.need_qty != null ? `${fmt(line.need_qty)} ${line.unit}` : "-",
      savedOrderText(line),
    ]);
    onPrint(`${t("orders.supplierOrderCard")}: ${order.supplier_name} — ${t("orders.deliveryLabel", { date: dateText(order.delivery_date) })}`, headers, rows);
  }

  async function copyText(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      onDone(t("orders.orderCopied"));
    } catch {
      onError(t("orders.copyFailed"));
    }
  }

  function copySaved(order: SavedOrder) {
    const lines = orderedLines(order).map(
      (line) => `- ${line.product_name}${line.supplier_code ? ` (${line.supplier_code})` : ""} : ${savedOrderText(line)}`
    );
    void copyText(
      [`${t("orders.supplierOrderCard")} — ${order.supplier_name} — ${t("orders.deliveryLabel", { date: dateText(order.delivery_date) })}`, ...lines].join("\n")
    );
  }

  function forgetTyped(group: Group) {
    setToOrder((current) => {
      const next = { ...current };
      group.rows.forEach((row) => delete next[rowKey(row)]);
      return next;
    });
    setDirty((current) => {
      const next = new Set(current);
      next.delete(group.supplier);
      return next;
    });
  }

  async function saveDraft(group: Group) {
    const lines: Array<Record<string, string>> = [];
    for (const row of group.rows) {
      if (row.to_check) continue;
      const line = lineFor(row);
      const qty = parseQty(orderValue(row));
      if (qty == null) {
        onError(t("orders.invalidQty", { product: String(row.ingredient ?? "") }));
        return;
      }
      const code = productCode(row);
      lines.push({
        product_id: String(row.product_id ?? ""),
        product_name: String(row.ingredient ?? ""),
        supplier_code: code && code !== "NC" ? code : "",
        unit: String(row.unit ?? ""),
        need_qty: String(row.qty_total ?? ""),
        order_qty: String(qty),
        order_in: orderedInPacks(row, line) ? "packs" : "unit",
      });
    }
    for (const manual of manualLines[group.supplier] ?? []) {
      const qty = parseQty(manual.qty);
      if (qty == null) {
        onError(t("orders.invalidQty", { product: manual.product_name }));
        return;
      }
      lines.push({
        source: "manual",
        product_id: "",
        product_name: manual.product_name,
        supplier_product_id: manual.supplier_product_id,
        supplier_code: manual.supplier_code,
        unit: manual.unit,
        need_qty: "",
        order_qty: String(qty),
        order_in: "unit",
      });
    }
    setBusySupplier(group.supplier);
    try {
      const response = await apiFetch("/purchase-orders/drafts/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          site: defaultSiteId,
          stock_site: stockSiteId,
          supplier_name: group.supplier,
          fiches_supplier_id: String(group.rows.find((row) => row.supplier_id)?.supplier_id ?? ""),
          delivery_date: deliveryDate,
          plan_date_from: planFrom,
          plan_date_to: planTo,
          lines,
        }),
      });
      if (!response.ok) {
        onError(t("orders.saveFailed", { detail: await readApiError(response) }));
        return;
      }
      forgetTyped(group);
      setOrdersTick((tick) => tick + 1);
      onDone(t("orders.draftSaved", { supplier: group.supplier }));
    } catch (err) {
      onError(t("orders.saveFailed", { detail: err instanceof Error ? err.message : String(err) }));
    } finally {
      setBusySupplier("");
    }
  }

  async function orderAction(group: Group, order: SavedOrder, action: "send" | "delete") {
    setBusySupplier(group.supplier);
    try {
      const response =
        action === "send"
          ? await apiFetch(`/purchase-orders/${order.id}/mark-sent/`, { method: "POST" })
          : await apiFetch(`/purchase-orders/${order.id}/`, { method: "DELETE" });
      if (!response.ok) {
        onError(t("orders.saveFailed", { detail: await readApiError(response) }));
        return;
      }
      forgetTyped(group);
      setOrdersTick((tick) => tick + 1);
      onDone(t(action === "send" ? "orders.orderMarkedSent" : "orders.draftDeleted", { supplier: group.supplier }));
    } catch (err) {
      onError(t("orders.saveFailed", { detail: err instanceof Error ? err.message : String(err) }));
    } finally {
      setBusySupplier("");
    }
  }

  function needChanged(group: Group, draft: SavedOrder): boolean {
    return group.rows.some((row) => {
      const saved = savedLineFor(row);
      if (!saved) return !row.to_check && draft.lines.length > 0;
      return Math.abs(Number.parseFloat(saved.need_qty ?? "0") - Number.parseFloat(String(row.qty_total ?? "0"))) > 0.0005;
    });
  }

  function copy(group: Group) {
    const lines = group.rows
      .filter((row) => !row.to_check && (parseQty(orderValue(row)) ?? 0) > 0)
      .map((row) => cells(row))
      .map((c) => `- ${c.ingredient}${c.code !== "NC" ? ` (${c.code})` : ""} : ${c.order}`);
    (manualLines[group.supplier] ?? [])
      .filter((line) => (parseQty(line.qty) ?? 0) > 0)
      .forEach((line) => lines.push(`- ${line.product_name}${line.supplier_code ? ` (${line.supplier_code})` : ""} : ${line.qty} ${line.unit}`));
    void copyText(
      [`${t("orders.supplierOrderCard")} — ${group.supplier} — ${t("orders.deliveryLabel", { date: dateText(deliveryDate) })}`, ...lines].join("\n")
    );
  }

  const inventoryDate = proposal?.last_complete_inventory_at
    ? new Intl.DateTimeFormat(lang, { dateStyle: "medium" }).format(new Date(proposal.last_complete_inventory_at))
    : null;

  return (
    <>
      <div className="order-stock-bar no-print">
        <label>
          {t("orders.deliveryDate")}
          <input type="date" value={deliveryDate} onChange={(event) => setDeliveryDate(event.target.value)} />
        </label>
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
          {inventoryDate ? t("orders.lastInventory", { date: inventoryDate }) : t("orders.noInventory")}{" "}
          {subtractStock ? t("orders.stockHintSubtract") : t("orders.stockHint")}
        </p>
        <label className="order-setting">
          <input type="checkbox" checked={subtractStock} onChange={(event) => void changeSubtractStock(event.target.checked)} />
          <span>
            {t("orders.subtractStock")}
            <small className="muted"> {t("orders.subtractStockHint")}</small>
          </span>
        </label>
      </div>
      <div className="supplier-order-grid supplier-order-grid--wide">
        {groups.map((group) => {
          const toCheck = group.rows.length > 0 && group.rows.every((row) => Boolean(row.to_check));
          const draft = draftBySupplier.get(group.supplier);
          const sent = sentBySupplier.get(group.supplier) ?? [];
          const isDirty = dirty.has(group.supplier);
          const busy = busySupplier === group.supplier;
          return (
          <article key={group.supplier} className="panel supplier-order-card">
            <div className="supplier-order-card__head">
              <div>
                <h4>{toCheck ? t("orders.toCheckGroup") : group.supplier}</h4>
                {toCheck ? <p className="muted">{t("orders.toCheckHint")}</p> : null}
                {!toCheck ? (
                  <p className="order-status muted">
                    {sent.map((order) => (
                      <span key={order.id} className="order-badge order-badge--sent">
                        {t("orders.sentAt", { date: dateText(order.sent_at, true) })}
                      </span>
                    ))}
                    {draft ? (
                      <span className="order-badge">{t("orders.draftSavedAt", { date: dateText(draft.updated_at, true) })}</span>
                    ) : null}
                    {isDirty ? <span className="order-badge order-badge--warn">{t("orders.unsaved")}</span> : null}
                    {draft && !isDirty && needChanged(group, draft) ? <span>{t("orders.needChanged")}</span> : null}
                    {sent.length > 0 && !draft ? <span>{t("orders.supplementaryHint")}</span> : null}
                  </p>
                ) : null}
              </div>
              <div className="supplier-order-card__actions no-print">
                {toCheck ? null : (
                  <>
                    <button type="button" disabled={busy} onClick={() => void saveDraft(group)}>{t("orders.saveDraft")}</button>
                    {draft ? (
                      <button
                        type="button"
                        disabled={busy || isDirty}
                        title={isDirty ? t("orders.saveBeforeSending") : undefined}
                        onClick={() => void orderAction(group, draft, "send")}
                      >
                        {t("orders.markSent")}
                      </button>
                    ) : null}
                    {draft ? (
                      <button type="button" disabled={busy} onClick={() => void orderAction(group, draft, "delete")}>
                        {t("orders.deleteDraft")}
                      </button>
                    ) : null}
                    <button type="button" onClick={() => copy(group)}>{t("orders.copyOrder")}</button>
                  </>
                )}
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
                                onChange={(event) => {
                                  const value = event.target.value;
                                  setToOrder((current) => ({ ...current, [key]: value }));
                                  markDirty(group.supplier);
                                }}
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
            {toCheck ? null : (
              <ManualOrderLines
                t={t}
                supplierName={group.supplier}
                lines={manualLines[group.supplier] ?? []}
                onChange={(next) => {
                  setManualLines((current) => ({ ...current, [group.supplier]: next }));
                  markDirty(group.supplier);
                }}
              />
            )}
          </article>
          );
        })}
      </div>
      <section className="panel order-history no-print">
        <h4>{t("orders.savedOrders")}</h4>
        {recentOrders.length === 0 ? (
          <p className="muted">{t("orders.noSavedOrders")}</p>
        ) : (
          <div className="table-scroll">
            <table className="order-table">
              <thead>
                <tr>
                  <th>{t("orders.deliveryDate")}</th>
                  <th>{t("table.supplier")}</th>
                  <th>{t("orders.status")}</th>
                  <th className="num">{t("orders.linesCount")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {recentOrders.map((order) => (
                  <tr key={order.id}>
                    <td>{dateText(order.delivery_date)}</td>
                    <td>{order.supplier_name}</td>
                    <td>
                      {order.status === "sent"
                        ? t("orders.sentAt", { date: dateText(order.sent_at, true) })
                        : t("orders.draftSavedAt", { date: dateText(order.updated_at, true) })}
                      {order.receipt_outcome ? (
                        <span className={`order-badge order-check--${order.receipt_outcome === "ok" ? "ok" : "short"}`} title={order.receipt_note || undefined}>
                          {t(order.receipt_outcome === "ok" ? "orders.outcomeOk" : "orders.outcomeIssue")}
                        </span>
                      ) : null}
                    </td>
                    <td className="num">{orderedLines(order).length}</td>
                    <td>
                      <span className="order-history__actions">
                        <button type="button" onClick={() => setCheckOrder(order)}>{t("orders.checkReceiptButton")}</button>
                        <button type="button" onClick={() => setDeliveryDate(order.delivery_date)}>{t("orders.openDay")}</button>
                        <button type="button" onClick={() => copySaved(order)}>{t("orders.copyOrder")}</button>
                        <button type="button" onClick={() => printSaved(order)}>{t("action.print")}</button>
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {checkOrder ? (
        <OrderReceiptCheck
          key={checkOrder.id}
          t={t}
          lang={lang}
          order={checkOrder}
          onOutcomeSaved={(saved) => {
            setCheckOrder(saved);
            setOrdersTick((tick) => tick + 1);
          }}
          title={`${checkOrder.supplier_name} — ${t("orders.deliveryLabel", { date: dateText(checkOrder.delivery_date) })}`}
          onClose={() => setCheckOrder(null)}
          onError={onError}
        />
      ) : null}
    </>
  );
}
