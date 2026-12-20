import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import { productCategoryLabel } from "../lib/categories";
import { downloadCsv } from "../lib/export";
import { printHtml, tableHtml } from "../lib/print";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export type ValueSession = {
  id: string;
  label: string | null;
  status: string;
  count_scope: "site" | "sector" | "point";
  started_at: string;
  closed_at: string | null;
};

type ValuationProduct = {
  supplier_product: string;
  product_name: string;
  supplier_name: string;
  category: string;
  qty_unit: string;
  counted: string;
  unit_price: string | null;
  price_date: string | null;
  price_document: string | null;
  value: string | null;
};

type Valuation = {
  valued_at: string;
  covers_whole_site: boolean;
  total_value: string;
  missing_price_count: number;
  by_category: { category: string; value: string }[];
  products: ValuationProduct[];
};

type ConsumptionRow = { category: string; opening: string; purchases: string; closing: string; consumption: string };

type Consumption =
  | { status: "no_opening_inventory"; closing_value: string }
  | {
      status: "ok";
      period: { after: string; until: string };
      opening_value: string;
      purchases_lines: string;
      purchases_other_charges: string;
      purchases_total: string;
      closing_value: string;
      consumption: string;
      by_category: ConsumptionRow[];
      invoice_count: number;
      warnings: { opening_missing_prices: number; closing_missing_prices: number; unpriced_purchase_lines: number };
    }
  | { status: "unavailable"; reason: string };

const euro = (value: string | null | undefined) =>
  value == null || value === "" ? "-" : `${Number(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
const day = (value: string | null) => (value ? new Date(value.length === 10 ? `${value}T12:00:00` : value).toLocaleDateString() : "-");
const quantity = (value: string) => Number(value).toLocaleString(undefined, { maximumFractionDigits: 3 });

/**
 * Value of a closed inventory (last purchase price) and consumption since the previous one.
 * All figures come from the backend (apps/inventory/valuation.py); this view only shows and exports them.
 */
export function InventoryValueView({ sessions, siteName, t }: { sessions: ValueSession[]; siteName: string; t: Translate }) {
  const closed = useMemo(
    () =>
      sessions
        .filter((session) => session.status === "closed" && session.count_scope !== "point")
        .sort((a, b) => (b.closed_at ?? "").localeCompare(a.closed_at ?? "")),
    [sessions],
  );
  const [sessionId, setSessionId] = useState("");
  const [valuation, setValuation] = useState<Valuation | null>(null);
  const [consumption, setConsumption] = useState<Consumption | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [onlyMissing, setOnlyMissing] = useState(false);

  useEffect(() => {
    if (!closed.some((session) => session.id === sessionId)) setSessionId(closed[0]?.id ?? "");
  }, [closed, sessionId]);

  const categoryName = useCallback((category: string) => productCategoryLabel(t, category) || t("invValue.uncategorized"), [t]);
  const sessionName = useCallback(
    (session: ValueSession) => session.label || t("inv2.defaultLabel", { date: day(session.started_at) }),
    [t],
  );

  useEffect(() => {
    if (!sessionId) {
      setValuation(null);
      setConsumption(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError("");
    void (async () => {
      try {
        const [valuationResponse, consumptionResponse] = await Promise.all([
          apiFetch(`/inventory/sessions/${sessionId}/valuation/`),
          apiFetch(`/inventory/sessions/${sessionId}/consumption/`),
        ]);
        if (cancelled) return;
        if (!valuationResponse.ok) {
          setError(await readApiError(valuationResponse));
          setValuation(null);
          setConsumption(null);
          return;
        }
        setValuation((await valuationResponse.json()) as Valuation);
        if (consumptionResponse.ok) {
          setConsumption((await consumptionResponse.json()) as Consumption);
        } else {
          setConsumption({ status: "unavailable", reason: await readApiError(consumptionResponse) });
        }
      } catch (caught) {
        if (!cancelled) setError(caught instanceof Error ? caught.message : String(caught));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  const selected = closed.find((session) => session.id === sessionId) ?? null;
  const products = useMemo(() => {
    const rows = valuation?.products ?? [];
    return (onlyMissing ? rows.filter((row) => row.value === null && Number(row.counted) !== 0) : rows)
      .slice()
      .sort((a, b) => categoryName(a.category).localeCompare(categoryName(b.category)) || a.product_name.localeCompare(b.product_name));
  }, [valuation, onlyMissing, categoryName]);

  const productHeaders = [
    t("invValue.product"),
    t("invValue.supplier"),
    t("invValue.category"),
    t("invValue.counted"),
    t("invValue.unitPrice"),
    t("invValue.priceDate"),
    t("invValue.value"),
  ];
  const productRows = (rows: ValuationProduct[]) =>
    rows.map((row) => [
      row.product_name,
      row.supplier_name,
      categoryName(row.category),
      `${quantity(row.counted)} ${row.qty_unit}`,
      row.unit_price ? `${Number(row.unit_price).toLocaleString(undefined, { maximumFractionDigits: 4 })} €` : t("invValue.noPrice"),
      day(row.price_date),
      euro(row.value),
    ]);
  const consumptionHeaders = [t("invValue.category"), t("invValue.opening"), t("invValue.purchases"), t("invValue.closing"), t("invValue.consumption")];
  const consumptionRows =
    consumption?.status === "ok"
      ? [
          ...consumption.by_category.map((row) => [
            categoryName(row.category),
            euro(row.opening),
            euro(row.purchases),
            euro(row.closing),
            euro(row.consumption),
          ]),
          ...(Number(consumption.purchases_other_charges) !== 0
            ? [[t("invValue.otherCharges"), "", euro(consumption.purchases_other_charges), "", euro(consumption.purchases_other_charges)]]
            : []),
          [t("invValue.total"), euro(consumption.opening_value), euro(consumption.purchases_total), euro(consumption.closing_value), euro(consumption.consumption)],
        ]
      : [];

  const fileStem = selected ? `inventaire-${(selected.closed_at ?? selected.started_at).slice(0, 10)}` : "inventaire";
  const subtitle = selected && valuation ? `${siteName} | ${sessionName(selected)} | ${t("invValue.valuedAt", { date: day(valuation.valued_at) })}` : siteName;

  const printAll = () => {
    if (!valuation) return;
    const parts = [tableHtml({ title: t("invValue.stockValue"), subtitle, headers: productHeaders, rows: productRows(valuation.products) })];
    if (consumptionRows.length) {
      parts.unshift(tableHtml({ title: t("invValue.consumptionTitle"), subtitle, headers: consumptionHeaders, rows: consumptionRows }));
    }
    // One document: the body of each table, one after the other.
    const bodies = parts.map((html) => html.slice(html.indexOf("<body>") + 6, html.lastIndexOf("</body>")));
    const head = parts[0].slice(0, parts[0].indexOf("<body>") + 6);
    printHtml(`${head}${bodies.join('<div style="page-break-after:always"></div>')}</body></html>`);
  };

  if (closed.length === 0) {
    return <p className="muted">{t("invValue.noClosed")}</p>;
  }

  return (
    <div className="inv-value">
      <p className="muted">{t("invValue.help")}</p>
      <div className="inv-value-bar">
        <label className="inv-label">
          {t("invValue.inventory")}
          <select value={sessionId} onChange={(event) => setSessionId(event.target.value)}>
            {closed.map((session) => (
              <option key={session.id} value={session.id}>
                {sessionName(session)} · {day(session.closed_at)}
              </option>
            ))}
          </select>
        </label>
        <div className="inv-actions">
          <button type="button" className="btn btn-outline inv-small" disabled={!valuation} onClick={printAll}>
            {t("invValue.print")}
          </button>
          <button
            type="button"
            className="btn btn-outline inv-small"
            disabled={!valuation}
            onClick={() => valuation && downloadCsv(`${fileStem}-valeur.csv`, productHeaders, productRows(valuation.products))}
          >
            {t("invValue.exportStock")}
          </button>
          <button
            type="button"
            className="btn btn-outline inv-small"
            disabled={consumptionRows.length === 0}
            onClick={() => downloadCsv(`${fileStem}-consommation.csv`, consumptionHeaders, consumptionRows)}
          >
            {t("invValue.exportConsumption")}
          </button>
        </div>
      </div>

      {error ? <div className="inv-notice is-error">{error}</div> : null}
      {loading ? <p className="muted">{t("invValue.loading")}</p> : null}

      {valuation && !loading ? (
        <>
          <div className="inv-value-cards">
            <div className="inv-value-card">
              <span className="muted">{t("invValue.stockValue")}</span>
              <strong>{euro(valuation.total_value)}</strong>
              <span className="muted">{t("invValue.valuedAt", { date: day(valuation.valued_at) })}</span>
            </div>
            {consumption?.status === "ok" ? (
              <>
                <div className="inv-value-card">
                  <span className="muted">{t("invValue.purchases")}</span>
                  <strong>{euro(consumption.purchases_total)}</strong>
                  <span className="muted">{t("invValue.invoiceCount", { count: consumption.invoice_count })}</span>
                </div>
                <div className="inv-value-card is-main">
                  <span className="muted">{t("invValue.consumption")}</span>
                  <strong>{euro(consumption.consumption)}</strong>
                  <span className="muted">{t("invValue.period", { from: day(consumption.period.after), to: day(consumption.period.until) })}</span>
                </div>
              </>
            ) : null}
          </div>

          {valuation.missing_price_count > 0 ? (
            <div className="inv-notice is-warn">{t("invValue.missingPrices", { count: valuation.missing_price_count })}</div>
          ) : null}

          <h3 className="inv-value-title">{t("invValue.consumptionTitle")}</h3>
          {consumption?.status === "no_opening_inventory" ? <p className="muted">{t("invValue.firstInventory")}</p> : null}
          {consumption?.status === "unavailable" ? (
            <p className="muted">
              {valuation.covers_whole_site ? consumption.reason : t("invValue.notWholeSite")}
            </p>
          ) : null}
          {consumption?.status === "ok" ? (
            <>
              {consumption.warnings.opening_missing_prices + consumption.warnings.unpriced_purchase_lines > 0 ? (
                <div className="inv-notice is-warn">
                  {t("invValue.consumptionWarnings", {
                    opening: consumption.warnings.opening_missing_prices,
                    lines: consumption.warnings.unpriced_purchase_lines,
                  })}
                </div>
              ) : null}
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      {consumptionHeaders.map((header, index) => (
                        <th key={header} className={index ? "num" : undefined}>
                          {header}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {consumptionRows.map((row, rowIndex) => (
                      <tr key={rowIndex} className={rowIndex === consumptionRows.length - 1 ? "inv-value-total" : undefined}>
                        {row.map((cell, index) => (
                          <td key={index} className={index ? "num" : undefined}>
                            {cell}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted">{t("invValue.formula")}</p>
            </>
          ) : null}

          <div className="inv-value-bar">
            <h3 className="inv-value-title">{t("invValue.productsTitle")}</h3>
            <label className="inv-value-check">
              <input type="checkbox" checked={onlyMissing} onChange={(event) => setOnlyMissing(event.target.checked)} />
              {t("invValue.onlyMissing")}
            </label>
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  {productHeaders.map((header, index) => (
                    <th key={header} className={index >= 3 ? "num" : undefined}>
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {products.length === 0 ? (
                  <tr>
                    <td colSpan={productHeaders.length} className="muted">
                      {t("invValue.noProducts")}
                    </td>
                  </tr>
                ) : null}
                {productRows(products).map((row, rowIndex) => (
                  <tr key={products[rowIndex].supplier_product + products[rowIndex].qty_unit} className={products[rowIndex].value === null ? "inv-value-missing" : undefined}>
                    {row.map((cell, index) => (
                      <td key={index} className={index >= 3 ? "num" : undefined} title={index === 5 ? products[rowIndex].price_document ?? undefined : undefined}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  );
}
