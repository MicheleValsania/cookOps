import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";

// Lines added by hand to a supplier order (cleaning products, drinks, forgotten items): a CookOps supplier
// product found by name, or free text. They are ordered in a unit (kg, pc, colis…), never computed.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export type ManualLine = {
  key: string;
  product_name: string;
  supplier_product_id: string;
  supplier_code: string;
  unit: string;
  qty: string;
};

type ProductHit = { id: string; name: string; supplier_name: string; supplier_sku: string | null; uom: string };

const UNITS = ["kg", "g", "l", "cl", "ml", "pc", "colis"];
const MAX_HITS = 20;

let nextKey = 0;
export function newManualKey(): string {
  nextKey += 1;
  return `manual-${Date.now()}-${nextKey}`;
}

function normalized(value: string): string {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

export function ManualOrderLines({
  t,
  supplierName,
  lines,
  onChange,
}: {
  t: Translate;
  supplierName: string; // products of this supplier are proposed first
  lines: ManualLine[];
  onChange: (lines: ManualLine[]) => void;
}) {
  const [name, setName] = useState("");
  const [qty, setQty] = useState("");
  const [unit, setUnit] = useState("pc");
  const [hits, setHits] = useState<ProductHit[]>([]);
  const [chosen, setChosen] = useState<ProductHit | null>(null);

  // Suggestions from the CookOps catalog (existing endpoint), after 2 characters.
  useEffect(() => {
    const query = name.trim();
    if (query.length < 2 || chosen?.name === query) {
      setHits([]);
      return undefined;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const response = await apiFetch(`/supplier-products/?active=1&q=${encodeURIComponent(query)}`);
        if (!response.ok) return;
        const body = await response.json();
        const list = Array.isArray(body) ? body : Array.isArray(body.results) ? body.results : [];
        // Same supplier first (names compared loosely: "ATS" matches "ATS Cash"); the others stay available.
        const own = normalized(supplierName);
        const isOwn = (hit: ProductHit) => {
          const other = normalized(hit.supplier_name ?? "");
          return Boolean(own && other && (other.includes(own) || own.includes(other)));
        };
        const sorted = [...list].sort((a: ProductHit, b: ProductHit) => Number(isOwn(b)) - Number(isOwn(a)));
        if (!cancelled) setHits(sorted.slice(0, MAX_HITS));
      } catch {
        // Suggestions only: free text still works.
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [name, chosen, supplierName]);

  function choose(hit: ProductHit) {
    setChosen(hit);
    setName(hit.name);
    if (UNITS.includes(hit.uom)) setUnit(hit.uom);
    setHits([]);
  }

  function add() {
    const productName = name.trim();
    if (!productName || !qty.trim()) return;
    onChange([
      ...lines,
      {
        key: newManualKey(),
        product_name: productName,
        supplier_product_id: chosen && chosen.name === productName ? chosen.id : "",
        supplier_code: chosen && chosen.name === productName ? chosen.supplier_sku ?? "" : "",
        unit,
        qty: qty.trim(),
      },
    ]);
    setName("");
    setQty("");
    setChosen(null);
  }

  function update(key: string, patch: Partial<ManualLine>) {
    onChange(lines.map((line) => (line.key === key ? { ...line, ...patch } : line)));
  }

  return (
    <div className="manual-lines no-print">
      {lines.length > 0 ? (
        <table className="order-table">
          <tbody>
            {lines.map((line) => (
              <tr key={line.key} className="order-row--manual">
                <td>
                  {line.product_name}
                  {line.supplier_code ? <span className="muted"> · {t("orders.productCodeLabel")}: {line.supplier_code}</span> : null}
                  <span className="order-badge order-badge--manual">{t("orders.manualLine")}</span>
                </td>
                <td>
                  <span className="order-qty">
                    <input
                      inputMode="decimal"
                      aria-label={`${t("table.toOrder")} ${line.product_name}`}
                      value={line.qty}
                      onChange={(event) => update(line.key, { qty: event.target.value })}
                    />
                    <select value={line.unit} onChange={(event) => update(line.key, { unit: event.target.value })}>
                      {(UNITS.includes(line.unit) ? UNITS : [line.unit, ...UNITS]).map((option) => (
                        <option key={option} value={option}>{option}</option>
                      ))}
                    </select>
                    <button type="button" onClick={() => onChange(lines.filter((item) => item.key !== line.key))}>
                      {t("orders.removeLine")}
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <div className="manual-lines__add">
        <span className="manual-lines__search">
          <input
            value={name}
            placeholder={t("orders.addProductPlaceholder")}
            aria-label={t("orders.addProduct")}
            onChange={(event) => {
              setName(event.target.value);
              if (chosen && event.target.value !== chosen.name) setChosen(null);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") add();
            }}
          />
          {hits.length > 0 ? (
            <ul className="manual-lines__hits" role="listbox">
              {hits.map((hit) => (
                <li key={hit.id}>
                  <button type="button" onClick={() => choose(hit)}>
                    {hit.name}
                    <span className="muted"> · {hit.supplier_name}{hit.supplier_sku ? ` · ${hit.supplier_sku}` : ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </span>
        <input
          className="manual-lines__qty"
          inputMode="decimal"
          value={qty}
          placeholder={t("table.qty")}
          aria-label={t("table.qty")}
          onChange={(event) => setQty(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") add();
          }}
        />
        <select value={unit} onChange={(event) => setUnit(event.target.value)} aria-label={t("table.unit")}>
          {UNITS.map((option) => (
            <option key={option} value={option}>{option}</option>
          ))}
        </select>
        <button type="button" onClick={add} disabled={!name.trim() || !qty.trim()}>
          {t("orders.addProduct")}
        </button>
      </div>
    </div>
  );
}
