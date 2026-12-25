import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { localIsoDate } from "../lib/dates";
import { printHtml, tableHtml } from "../lib/print";
import { normalizeSearchText } from "../lib/text";
import { Panel } from "./Panel";
import { productCategoryLabel } from "../lib/categories";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export type StockSummaryItem = {
  product_key: string;
  product_label: string;
  product_name?: string | null;
  supplier_code?: string | null;
  supplier_name?: string | null;
  product_category?: string | null;
  qty_unit: string;
  total_in: string;
  total_out: string;
  in_from_docs?: string;
  in_from_invoice_fallback?: string;
  out_from_inventory?: string;
  out_other?: string;
  current_stock: string;
  /** Last purchase price on or before today (invoice or delivery note), per unit of `qty_unit`. */
  last_unit_price?: string | null;
  price_date?: string | null;
  price_document?: string | null;
  stock_value?: string | null;
  last_movement_at?: string | null;
};

type Props = {
  siteId: string;
  siteName: string;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyError: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

/** Rows whose label, code, unit, name, supplier or category contain the search (accents and case ignored). */
export function filterStockRows(rows: StockSummaryItem[], search: string): StockSummaryItem[] {
  const q = normalizeSearchText(search);
  if (!q) return rows;
  return rows.filter((row) =>
    [row.product_label, row.product_key, row.qty_unit, row.product_name, row.supplier_name, row.product_category].some(
      (value) => normalizeSearchText(value).includes(q),
    ),
  );
}

function movementTime(row: StockSummaryItem): string {
  return String(row.last_movement_at ?? "-").replace("T", " ").slice(0, 19);
}

/** One table row, in the column order of `headers()`, for the screen and the PDF. */
function stockCells(row: StockSummaryItem, categoryLabel: (value: string | null | undefined) => string = (value) => String(value ?? "")): string[] {
  return [
    String(row.product_label ?? "-"),
    String(row.supplier_code || "-"),
    String(row.product_name || "-"),
    String(row.supplier_name || "-"),
    categoryLabel(row.product_category) || "-",
    String(row.qty_unit ?? "-"),
    String(row.in_from_docs ?? "0.000"),
    String(row.in_from_invoice_fallback ?? "0.000"),
    String(row.out_from_inventory ?? "0.000"),
    String(row.out_other ?? "0.000"),
    String(row.total_in ?? "0.000"),
    String(row.total_out ?? "0.000"),
    String(row.current_stock ?? "0.000"),
    String(row.last_unit_price ?? "-"),
    row.price_date ? `${row.price_date}${row.price_document ? ` (${row.price_document})` : ""}` : "-",
    String(row.stock_value ?? "-"),
    movementTime(row),
  ];
}

/** On a phone a row is a card: the product as title, then supplier, stock, unit, last price and value; the
 * other columns (movements by source, dates) stay on the full table (PC, «Pleine page», PDF). */
const STOCK_CARD_CELLS: Record<number, string> = { 1: "card-hide", 2: "card-title", 4: "card-hide", 6: "card-hide", 7: "card-hide", 8: "card-hide", 9: "card-hide", 10: "card-hide", 11: "card-hide", 14: "card-hide", 16: "card-hide" };

/** Sum of the row values; rows without a price are left out (and counted apart on screen). */
export function stockTotal(rows: StockSummaryItem[]): number {
  return rows.reduce((sum, row) => sum + (row.stock_value != null ? Number(row.stock_value) : 0), 0);
}

const INVENTORY_SHEET_CSS = `
  @page { size: A4 landscape; margin: 10mm; }
  body { font-family: Arial, sans-serif; padding: 0; color: #111827; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  p { margin: 0 0 8px; color: #475569; font-size: 11px; }
  table { width: 100%; border-collapse: collapse; table-layout: fixed; }
  th, td { border: 1px solid #cbd5e1; padding: 4px 6px; font-size: 10px; text-align: left; vertical-align: middle; line-height: 1.15; }
  th { background: #eef5df; }
  th:nth-child(1), td:nth-child(1) { width: 10%; }
  th:nth-child(2), td:nth-child(2) { width: 38%; }
  th:nth-child(3), td:nth-child(3) { width: 6%; text-align: center; }
  th:nth-child(4), td:nth-child(4) { width: 10%; text-align: right; }
  th:nth-child(5), td:nth-child(5) { width: 10%; text-align: right; }
  th:nth-child(6), td:nth-child(6) { width: 13%; }
  th:nth-child(7), td:nth-child(7) { width: 13%; }
  td:nth-child(6), td:nth-child(7) { height: 18px; }
`;

/**
 * Stock of the site: what came in (documents, invoices without delivery note) and went out (inventories,
 * other), current quantity and value. Read only, plus "rebuild from purchasing" and two prints.
 */
export function StockWorkspace({ siteId, siteName, t, notifyOk, notifyError, notifyFailure, notifyCaught }: Props) {
  const [rows, setRows] = useState<StockSummaryItem[]>([]);
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isRebuilding, setIsRebuilding] = useState(false);

  const filteredRows = useMemo(() => filterStockRows(rows, search), [rows, search]);

  async function load() {
    if (!siteId) return;
    setIsLoading(true);
    try {
      const res = await apiFetch(`/inventory/stock-summary/?site=${encodeURIComponent(siteId)}`);
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.loadStock", body);
        return;
      }
      setRows(Array.isArray(body?.results) ? (body.results as StockSummaryItem[]) : []);
    } catch (err) {
      notifyCaught("op.loadStock", err);
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    setRows([]);
    void load();
    // Reload when the site changes; `load` reads the current site.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  async function rebuild() {
    if (!siteId) return;
    setIsRebuilding(true);
    try {
      const res = await apiFetch("/inventory/rebuild-from-purchasing/", {
        method: "POST",
        body: JSON.stringify({ site: siteId }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.rebuildStock", body);
        return;
      }
      notifyOk(
        t("msg.stockRebuilt", {
          receipts: Number(body.created_goods_receipts ?? 0),
          fallbacks: Number(body.created_invoice_fallbacks ?? 0),
        }),
      );
      await load();
    } catch (err) {
      notifyCaught("op.rebuildStock", err);
    } finally {
      setIsRebuilding(false);
    }
  }

  function headers() {
    return [
      t("stock.col.label"),
      t("table.supplierCode"),
      t("stock.col.itemName"),
      t("table.supplier"),
      t("suppliers.productFormCategory"),
      t("table.unit"),
      t("stock.col.inDocs"),
      t("stock.col.inInvoiceFallback"),
      t("stock.col.outInventory"),
      t("stock.col.outOther"),
      t("stock.col.totalIn"),
      t("stock.col.totalOut"),
      t("stock.col.current"),
      t("stock.col.lastPrice"),
      t("stock.col.priceDate"),
      t("stock.col.value"),
      t("stock.col.lastMovement"),
    ];
  }

  const categoryLabel = (value: string | null | undefined) => productCategoryLabel(t, value);
  const labels = headers();
  const filterSuffix = search.trim() ? t("stock.filterSuffix", { filter: search.trim() }) : "";
  const subtitle = `${siteName || t("app.selectSite")} | ${localIsoDate()}`;

  function print(html: string) {
    if (!printHtml(html)) notifyError(t("error.printOpen"));
  }

  function printStock() {
    print(tableHtml({ title: `${t("stock.pdfTitle")}${filterSuffix}`, subtitle, headers: headers(), rows: filteredRows.map((row) => stockCells(row, categoryLabel)) }));
  }

  function printInventorySheet() {
    print(
      tableHtml({
        title: `${t("stock.inventorySheetTitle")}${filterSuffix}`,
        subtitle,
        headers: [
          t("stock.sheet.productCode"),
          t("suppliers.productFormName"),
          t("table.unit"),
          t("stock.sheet.unitCost"),
          t("stock.sheet.theoretical"),
          t("stock.sheet.counted"),
          t("stock.sheet.variance"),
        ],
        rows: filteredRows.map((row) => [
          String(row.supplier_code ?? row.product_label ?? "-"),
          String(row.product_name ?? row.product_label ?? "-"),
          String(row.qty_unit ?? "-"),
          String(row.last_unit_price ?? "-"),
          String(row.current_stock ?? "0.000"),
          "",
          "",
        ]),
        css: INVENTORY_SHEET_CSS,
      }),
    );
  }

  return (
    <Panel
      id="stock.stock-resultats-entrees-sorties"
      t={t}
      title={t("stock.title")}
      actions={
        <>
          <button type="button" onClick={printStock} disabled={!filteredRows.length}>
            {t("action.pdf")}
          </button>
          <button type="button" onClick={printInventorySheet} disabled={!filteredRows.length}>
            {t("stock.inventoryPdf")}
          </button>
          <button type="button" onClick={rebuild} disabled={!siteId || isRebuilding}>
            {isRebuilding ? t("purchases.processing") : t("stock.rebuild")}
          </button>
          <button type="button" onClick={load} disabled={!siteId || isLoading}>
            {isLoading ? t("purchases.processing") : t("suppliers.refreshList")}
          </button>
        </>
      }
    >
      <div className="sheet-toolbar">
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("stock.searchPlaceholder")} />
      </div>
      {filteredRows.length > 0 ? (
        <p className="muted">
          {t("stock.totalValue", {
            value: stockTotal(filteredRows).toFixed(2),
            missing: filteredRows.filter((row) => row.stock_value == null && Number(row.current_stock) !== 0).length,
          })}
        </p>
      ) : null}
      {filteredRows.length === 0 ? (
        <p className="muted">{t("stock.empty")}</p>
      ) : (
        <div className="sheet-wrap">
          <table className="sheet-table table-cards">
            <thead>
              <tr>
                {headers().map((label) => (
                  <th key={label}>{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredRows.map((row) => (
                <tr key={`${row.product_key}-${row.qty_unit}`}>
                  {stockCells(row, categoryLabel).map((cell, index) => (
                    <td key={index} data-label={labels[index]} className={STOCK_CARD_CELLS[index]}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
