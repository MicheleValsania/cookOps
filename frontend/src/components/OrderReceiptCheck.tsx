import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { Lang } from "../i18n";

// Ordered vs delivered for one saved order, against the delivery notes of the same supplier around the
// delivery day. The comparison is computed, never stored; the chef records only the conclusion (all as
// ordered, or to dispute with a note), and can copy a ready-made text for the supplier.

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

export type CheckedOrder = {
  id: string;
  status: "draft" | "sent";
  supplier_name: string;
  delivery_date: string;
  receipt_outcome: "" | "ok" | "issue";
  receipt_note: string;
  receipt_checked_at: string | null;
};

export function OrderReceiptCheck<T extends CheckedOrder>({
  t,
  lang,
  order,
  title,
  onClose,
  onError,
  onOutcomeSaved,
}: {
  t: Translate;
  lang: Lang;
  order: T;
  title: string;
  onClose: () => void;
  onError: (message: string) => void;
  onOutcomeSaved: (order: T) => void;
}) {
  const orderId = order.id;
  const [note, setNote] = useState(order.receipt_note);
  const [saving, setSaving] = useState(false);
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

  async function saveOutcome(outcome: "" | "ok" | "issue") {
    setSaving(true);
    try {
      const response = await apiFetch(`/purchase-orders/${orderId}/receipt-outcome/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ outcome, note }),
      });
      if (!response.ok) {
        onError(t("orders.outcomeFailed", { detail: await readApiError(response) }));
        return;
      }
      onOutcomeSaved((await response.json()) as T);
    } catch (err) {
      onError(t("orders.outcomeFailed", { detail: err instanceof Error ? err.message : String(err) }));
    } finally {
      setSaving(false);
    }
  }

  async function copyClaim() {
    if (!check) return;
    const problems = check.lines
      .filter((line) => line.status !== "ok")
      .map((line) => {
        const delivered = line.delivered == null ? "0" : qty(line.delivered, line);
        return `- ${line.product_name}${line.supplier_code ? ` (${line.supplier_code})` : ""} : ${t("orders.checkOrdered")} ${qty(line.ordered, line)}, ${t("orders.checkDelivered").toLowerCase()} ${delivered} — ${t(`orders.checkStatus.${line.status}`)}`;
      });
    check.not_ordered.forEach((item) =>
      problems.push(`- ${item.product_name}${item.supplier_code ? ` (${item.supplier_code})` : ""} : ${fmt(item.qty)} ${item.unit} — ${t("orders.checkNotOrdered")}`)
    );
    const notes = check.receipts.filter((r) => r.selected).map((r) => r.delivery_note).join(", ");
    const text = [t("orders.claimHeader", { order: title, notes: notes || "-" }), ...problems, note.trim()].filter(Boolean).join("\n");
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      onError(t("orders.copyFailed"));
    }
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
          {order.status === "sent" ? (
            <div className="order-outcome">
              <label>
                {t("orders.outcomeNote")}
                <textarea value={note} rows={2} maxLength={2000} onChange={(event) => setNote(event.target.value)} />
              </label>
              <div className="supplier-order-card__actions">
                <button type="button" disabled={saving} aria-pressed={order.receipt_outcome === "ok"} onClick={() => void saveOutcome("ok")}>{t("orders.outcomeMarkOk")}</button>
                <button type="button" disabled={saving} aria-pressed={order.receipt_outcome === "issue"} onClick={() => void saveOutcome("issue")}>{t("orders.outcomeMarkIssue")}</button>
                {order.receipt_outcome ? (
                  <button type="button" disabled={saving} onClick={() => void saveOutcome("")}>{t("orders.outcomeReset")}</button>
                ) : null}
                <button type="button" onClick={() => void copyClaim()}>{t("orders.copyClaim")}</button>
              </div>
              {order.receipt_outcome ? (
                <p className="muted">
                  {t(order.receipt_outcome === "ok" ? "orders.outcomeOk" : "orders.outcomeIssue")} ·{" "}
                  {order.receipt_checked_at
                    ? new Intl.DateTimeFormat(lang, { dateStyle: "short", timeStyle: "short" }).format(new Date(order.receipt_checked_at))
                    : ""}
                </p>
              ) : null}
            </div>
          ) : (
            <p className="muted">{t("orders.outcomeOnlySent")}</p>
          )}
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
