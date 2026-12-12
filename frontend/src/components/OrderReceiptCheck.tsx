import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { Lang } from "../i18n";

// Ordered vs delivered for one saved order, against the delivery notes of the same supplier around the
// delivery day. Read-only: the chef reads the differences and decides what to do with the supplier.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Status = "ok" | "short" | "over" | "missing" | "unit_mismatch";

type CheckLine = {
  product_name: string;
  supplier_code: string | null;
  in_packs: boolean;
  ordered: string;
  unit: string;
  delivered: string | null;
  delivered_other_units: string[];
  difference: string | null;
  status: Status;
};

type CheckReceipt = { id: string; delivery_note: string; received_at: string; site: string; lines: number; selected: boolean };

type Check = {
  supplier_linked: boolean;
  receipts: CheckReceipt[];
  lines: CheckLine[];
  not_ordered: Array<{ product_name: string; supplier_code: string | null; qty: string; unit: string; delivery_note: string }>;
  counts: Record<Status | "not_ordered", number>;
};

const STATUSES: Status[] = ["short", "missing", "over", "unit_mismatch", "ok"];

export function OrderReceiptCheck({
  t,
  lang,
  orderId,
  title,
  onClose,
  onError,
}: {
  t: Translate;
  lang: Lang;
  orderId: string;
  title: string;
  onClose: () => void;
  onError: (message: string) => void;
}) {
  const [check, setCheck] = useState<Check | null>(null);
  const [selected, setSelected] = useState<string[] | null>(null); // null = every candidate note
  const [loading, setLoading] = useState(false);

  const number = useMemo(() => new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }), [lang]);
  const fmt = (value: string | null) => (value == null ? "-" : number.format(Number.parseFloat(value)));

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const query = selected ? `?receipts=${selected.map(encodeURIComponent).join(",")}` : "";
        const response = await apiFetch(`/purchase-orders/${orderId}/receipt-check/${query}`);
        if (!response.ok) {
          const detail = await readApiError(response);
          if (!cancelled) onError(t("orders.checkFailed", { detail }));
          return;
        }
        const body = (await response.json()) as Check;
        if (!cancelled) setCheck(body);
      } catch (err) {
        if (!cancelled) onError(t("orders.checkFailed", { detail: err instanceof Error ? err.message : String(err) }));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // onError and t change identity on every render of App.
  }, [orderId, selected]);

  function toggle(receiptId: string) {
    const current = selected ?? (check?.receipts.filter((r) => r.selected).map((r) => r.id) ?? []);
    const next = current.includes(receiptId) ? current.filter((id) => id !== receiptId) : [...current, receiptId];
    setSelected(next.length > 0 ? next : null);
  }

  const qty = (value: string | null, line: CheckLine) =>
    value == null ? "-" : `${fmt(value)} ${line.in_packs ? t("orders.packsUnit") : line.unit}`;
  const sortedLines = check
    ? [...check.lines].sort((a, b) => STATUSES.indexOf(a.status) - STATUSES.indexOf(b.status))
    : [];

  return (
    <section className="panel order-check">
      <div className="supplier-order-card__head">
        <h4>{t("orders.checkTitle", { order: title })}</h4>
        <div className="supplier-order-card__actions">
          <button type="button" onClick={onClose}>{t("orders.closeCheck")}</button>
        </div>
      </div>
      {loading && !check ? <p className="muted">{t("action.loading")}</p> : null}
      {check && !check.supplier_linked ? <p className="muted">{t("orders.checkSupplierNotLinked")}</p> : null}
      {check && check.supplier_linked && check.receipts.length === 0 ? <p className="muted">{t("orders.checkNoReceipt")}</p> : null}
      {check && check.receipts.length > 0 ? (
        <div className="order-check__receipts">
          {check.receipts.map((receipt) => (
            <label key={receipt.id} className="order-check__receipt">
              <input type="checkbox" checked={receipt.selected} onChange={() => toggle(receipt.id)} />
              {t("orders.checkReceipt", {
                note: receipt.delivery_note,
                date: new Intl.DateTimeFormat(lang, { dateStyle: "short" }).format(new Date(receipt.received_at)),
                site: receipt.site,
                lines: receipt.lines,
              })}
            </label>
          ))}
        </div>
      ) : null}
      {check ? (
        <>
          <p className="order-status">
            {STATUSES.filter((status) => check.counts[status] > 0).map((status) => (
              <span key={status} className={`order-badge order-check--${status}`}>
                {t(`orders.checkStatus.${status}`)}: {check.counts[status]}
              </span>
            ))}
            {check.counts.not_ordered > 0 ? (
              <span className="order-badge order-check--over">{t("orders.checkNotOrdered")}: {check.counts.not_ordered}</span>
            ) : null}
          </p>
          <div className="table-scroll">
            <table className="order-table">
              <thead>
                <tr>
                  <th>{t("table.ingredient")}</th>
                  <th className="num">{t("orders.checkOrdered")}</th>
                  <th className="num">{t("orders.checkDelivered")}</th>
                  <th className="num">{t("orders.checkDifference")}</th>
                  <th>{t("orders.status")}</th>
                </tr>
              </thead>
              <tbody>
                {sortedLines.map((line, index) => (
                  <tr key={`${line.product_name}-${index}`} className={`order-check-row--${line.status}`}>
                    <td>
                      {line.product_name}
                      {line.supplier_code ? <span className="muted"> · {line.supplier_code}</span> : null}
                    </td>
                    <td className="num">{qty(line.ordered, line)}</td>
                    <td className="num">
                      {qty(line.delivered, line)}
                      {line.delivered_other_units.length > 0 ? (
                        <div className="muted">+ {line.delivered_other_units.join(", ")}</div>
                      ) : null}
                    </td>
                    <td className="num">{line.difference == null ? "-" : `${Number.parseFloat(line.difference) > 0 ? "+" : ""}${qty(line.difference, line)}`}</td>
                    <td>{t(`orders.checkStatus.${line.status}`)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {check.not_ordered.length > 0 ? (
            <>
              <p className="muted">{t("orders.checkNotOrderedHint")}</p>
              <ul className="clean-list">
                {check.not_ordered.map((item, index) => (
                  <li key={`${item.product_name}-${index}`}>
                    {item.product_name}
                    {item.supplier_code ? ` · ${item.supplier_code}` : ""} — {fmt(item.qty)} {item.unit} ({item.delivery_note})
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
