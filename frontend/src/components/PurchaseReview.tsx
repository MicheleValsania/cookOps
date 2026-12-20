import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { documentIssue, isOwnCompanyName, lineIssue, otherCharges, type PurchaseLine } from "../lib/purchaseChecks";
import { productCategoryLabel } from "../lib/categories";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Supplier = { id: string; name: string };

const UNIT_OPTIONS = ["pc", "kg", "g", "l", "cl", "ml"] as const;
const NEW_SUPPLIER = "__new__";

type Props = {
  /** Extraction being reviewed (normalized payload). */
  payload: Record<string, unknown>;
  /** Replaces the payload; App saves it as a manual extraction before recording. */
  onChange: (next: Record<string, unknown>) => void;
  categories: readonly string[];
  /** Names of the restaurant (sites): never the supplier. */
  ownNames: string[];
  t: Translate;
  notifyFailure: (opKey: string, body?: unknown) => void;
};

export type ReviewStatus = {
  supplierMissing: boolean;
  issueCount: number;
};

/** What blocks or needs a confirmation before recording; same rules as the screen below. */
export function reviewStatus(payload: Record<string, unknown>, ownNames: string[]): ReviewStatus {
  const lines = Array.isArray(payload.lines) ? (payload.lines as PurchaseLine[]) : [];
  const supplierId = String(payload.supplier ?? "").trim();
  const supplierName = String(payload.supplier_name ?? "").trim();
  const supplierMissing = !supplierId && (!supplierName || isOwnCompanyName(supplierName, ownNames));
  const issueCount = lines.filter((line) => lineIssue(line)).length + (documentIssue(payload, lines) ? 1 : 0);
  return { supplierMissing, issueCount };
}

function money(value: number): string {
  return value.toFixed(2);
}

function text(value: unknown): string {
  return value === null || value === undefined ? "" : String(value);
}

/**
 * Review of an extracted invoice or delivery note before it is recorded: supplier, document totals and
 * every line, with what does not add up highlighted. Values are only changed by the user.
 */
export function PurchaseReview({ payload, onChange, categories, ownNames, t, notifyFailure }: Props) {
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const lines = useMemo(() => (Array.isArray(payload.lines) ? (payload.lines as PurchaseLine[]) : []), [payload]);
  const docIssue = useMemo(() => documentIssue(payload, lines), [payload, lines]);
  const charges = useMemo(() => otherCharges(payload), [payload]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await apiFetch("/suppliers/");
        const body = await res.json();
        if (!res.ok) {
          notifyFailure("op.loadSuppliers", body);
          return;
        }
        if (!cancelled && Array.isArray(body)) {
          setSuppliers((body as Supplier[]).slice().sort((a, b) => a.name.localeCompare(b.name)));
        }
      } catch (err) {
        if (!cancelled) notifyFailure("op.loadSuppliers", String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
    // Loaded once per review screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const supplierId = text(payload.supplier).trim();
  const supplierName = text(payload.supplier_name).trim();
  const readIsBuyer = !supplierId && isOwnCompanyName(supplierName, ownNames);
  const sameName = (a: string, b: string) => a.localeCompare(b, "fr", { sensitivity: "base" }) === 0;
  // Without an id, a supplier with the same name is the one the backend will use.
  const knownSupplier =
    suppliers.find((supplier) => supplier.id === supplierId) ??
    (!supplierId && supplierName ? suppliers.find((supplier) => sameName(supplier.name.trim(), supplierName)) : undefined);
  const [typingNew, setTypingNew] = useState(false);
  const selectValue = knownSupplier ? knownSupplier.id : typingNew || (supplierName && !readIsBuyer) ? NEW_SUPPLIER : "";

  function setField(field: string, value: unknown) {
    onChange({ ...payload, [field]: value });
  }

  function setLineField(index: number, field: string, value: string) {
    onChange({ ...payload, lines: lines.map((line, i) => (i === index ? { ...line, [field]: value } : line)) });
  }

  // Fees and taxes billed outside the article lines (INTERFEL, TFP, admin fees, packaging): editable,
  // because the extraction can take a cost paid by the supplier ("à notre charge") or miss a small fee.
  const rawCharges = Array.isArray(payload.other_charges) ? (payload.other_charges as Array<Record<string, unknown>>) : [];

  function setCharge(index: number, field: "label" | "amount", value: string) {
    onChange({ ...payload, other_charges: rawCharges.map((charge, i) => (i === index ? { ...charge, [field]: value } : charge)) });
  }

  function addCharge() {
    onChange({ ...payload, other_charges: [...rawCharges, { label: "", amount: "" }] });
  }

  function removeCharge(index: number) {
    onChange({ ...payload, other_charges: rawCharges.filter((_, i) => i !== index) });
  }

  // Costs paid by the supplier ("à notre charge", franco, offert): set aside by the extraction, shown, not counted.
  const excludedCharges = Array.isArray(payload.excluded_charges)
    ? (payload.excluded_charges as Array<Record<string, unknown>>)
    : [];

  function restoreCharge(index: number) {
    onChange({
      ...payload,
      other_charges: [...rawCharges, excludedCharges[index]],
      excluded_charges: excludedCharges.filter((_, i) => i !== index),
    });
  }

  function chooseSupplier(value: string) {
    if (value === NEW_SUPPLIER) {
      setTypingNew(true);
      onChange({ ...payload, supplier: null, supplier_name: readIsBuyer ? "" : supplierName });
      return;
    }
    setTypingNew(false);
    const supplier = suppliers.find((item) => item.id === value);
    // The id is what the backend uses; the name is kept for the documents list.
    onChange({ ...payload, supplier: supplier ? supplier.id : null, supplier_name: supplier ? supplier.name : "", supplier_source: null });
  }

  const header: Array<[string, unknown]> = [
    ["purchases.documentNumber", payload.document_number ?? payload.invoice_number ?? payload.delivery_note_number],
    ["purchases.documentDate", payload.document_date ?? payload.invoice_date],
    ["purchases.receivedAt", payload.received_at],
    ["purchases.totalNet", payload.total_ht],
    ["purchases.vat", payload.vat_amount ?? payload.vat],
    ["purchases.total", payload.total_amount ?? payload.total],
    ["purchases.dueDate", payload.due_date],
  ];

  return (
    <div className="purchase-check">
      <div className="purchase-check__supplier">
        <label>
          <span>{t("purchases.supplier")}</span>
          <select value={selectValue} onChange={(e) => chooseSupplier(e.target.value)}>
            <option value="">{t("purchases.supplierPick")}</option>
            {suppliers.map((supplier) => (
              <option key={supplier.id} value={supplier.id}>
                {supplier.name}
              </option>
            ))}
            <option value={NEW_SUPPLIER}>{t("purchases.supplierNew")}</option>
          </select>
        </label>
        {selectValue === NEW_SUPPLIER ? (
          <label>
            <span>{t("purchases.supplierNewName")}</span>
            <input value={supplierName} onChange={(e) => setField("supplier_name", e.target.value)} />
          </label>
        ) : null}
        {text(payload.supplier_source) === "customer_number" && supplierId ? (
          <p className="purchase-check__ok">{t("purchases.supplierFromCustomerNumber", { number: text(payload.customer_number) })}</p>
        ) : null}
        {text(payload.supplier_source) === "name_alias" && supplierId ? (
          <p className="purchase-check__ok">{t("purchases.supplierFromNameAlias", { name: text(payload.supplier_name_read) })}</p>
        ) : null}
        {readIsBuyer ? (
          <p className="purchase-check__warn">{t("purchases.supplierIsBuyer", { name: supplierName })}</p>
        ) : !supplierId && !supplierName ? (
          <p className="purchase-check__warn">{t("purchases.supplierMissing")}</p>
        ) : null}
      </div>

      <div className="doc-preview__grid">
        {header.map(([key, value]) => (
          <div key={key}>
            <span>{t(key)}</span>
            <b>{text(value) || "-"}</b>
          </div>
        ))}
      </div>

      <div className="purchase-check__charges">
        <span className="purchase-check__charges-title">{t("purchases.otherChargesTitle")}</span>
        {rawCharges.map((charge, index) => (
          <div key={`charge-${index}`} className="purchase-check__charge">
            <input
              className="table-input"
              value={text(charge.label)}
              placeholder={t("purchases.chargeLabel")}
              onChange={(e) => setCharge(index, "label", e.target.value)}
            />
            <input
              className="table-input purchase-check__num"
              inputMode="decimal"
              value={text(charge.amount)}
              placeholder="0.00"
              onChange={(e) => setCharge(index, "amount", e.target.value)}
            />
            <button type="button" className="link-btn" onClick={() => removeCharge(index)}>
              {t("purchases.chargeRemove")}
            </button>
          </div>
        ))}
        {excludedCharges.map((charge, index) => (
          <div key={`excluded-${index}`} className="purchase-check__charge">
            <small className="muted">
              {t("purchases.chargeExcluded", { label: text(charge.label), amount: text(charge.amount) })}
            </small>
            <button type="button" className="link-btn" onClick={() => restoreCharge(index)}>
              {t("purchases.chargeRestore")}
            </button>
          </div>
        ))}
        <button type="button" className="link-btn" onClick={addCharge}>
          {t("purchases.chargeAdd")}
        </button>
        {charges.length === 0 && rawCharges.length === 0 ? <small className="muted">{t("purchases.otherChargesHint")}</small> : null}
      </div>
      {docIssue ? (
        <p className="purchase-check__warn">
          {t("purchases.check.docMismatch", { computed: money(docIssue.computed), expected: money(docIssue.expected) })}
        </p>
      ) : lines.length && payload.total_ht ? (
        <p className="purchase-check__ok">{t("purchases.check.docOk")}</p>
      ) : null}

      {lines.length === 0 ? (
        <p className="muted">{t("purchases.noLines")}</p>
      ) : (
        <div className="purchase-check__lines">
          <table>
            <thead>
              <tr>
                <th>{t("table.supplierCode")}</th>
                <th className="purchase-check__name">{t("table.ingredient")}</th>
                <th>{t("suppliers.tableCategory")}</th>
                <th>{t("table.qty")}</th>
                <th>{t("table.unit")}</th>
                <th>{t("purchases.unitPrice")}</th>
                <th>{t("purchases.lineTotal")}</th>
                <th>{t("purchases.vat")}</th>
                <th>{t("report.lotFilter")}</th>
                <th>{t("purchases.dlcDlm")}</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line, idx) => {
                const issue = lineIssue(line);
                const source = text(line.billed_quantity_source);
                return (
                  <tr key={`line-${idx}`} className={issue ? "purchase-check__row--warn" : undefined}>
                    <td>
                      <input className="table-input purchase-check__code" value={text(line.supplier_code)} onChange={(e) => setLineField(idx, "supplier_code", e.target.value)} />
                    </td>
                    <td className="purchase-check__name">
                      <textarea
                        className="table-input"
                        rows={1}
                        value={text(line.raw_product_name ?? line.description ?? line.name)}
                        onChange={(e) => setLineField(idx, "raw_product_name", e.target.value)}
                      />
                      {issue ? (
                        <small className="purchase-check__warn">
                          {issue.code === "unit_price_missing"
                            ? t("purchases.check.priceMissing")
                            : t("purchases.check.lineMismatch", { computed: money(issue.computed), total: money(issue.total) })}
                        </small>
                      ) : null}
                    </td>
                    <td>
                      <select className="table-input" value={text(line.product_category)} onChange={(e) => setLineField(idx, "product_category", e.target.value)}>
                        {categories.map((value) => (
                          <option key={value || "empty"} value={value}>
                            {productCategoryLabel(t, value) || "-"}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input className="table-input purchase-check__num" inputMode="decimal" value={text(line.qty_value)} onChange={(e) => setLineField(idx, "qty_value", e.target.value)} />
                      {source ? <small className="muted">{t(`purchases.billedFrom.${source}`)}</small> : null}
                    </td>
                    <td>
                      <select className="table-input purchase-check__unit" value={text(line.qty_unit) || "pc"} onChange={(e) => setLineField(idx, "qty_unit", e.target.value)}>
                        {UNIT_OPTIONS.map((unit) => (
                          <option key={unit} value={unit}>
                            {unit}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input className="table-input purchase-check__num" inputMode="decimal" value={text(line.unit_price)} onChange={(e) => setLineField(idx, "unit_price", e.target.value)} />
                    </td>
                    <td>
                      <input className="table-input purchase-check__num" inputMode="decimal" value={text(line.line_total)} onChange={(e) => setLineField(idx, "line_total", e.target.value)} />
                    </td>
                    <td title={line.vat_code ? t("ocr.vatCodeHint") : undefined}>
                      {line.vat_rate ? text(line.vat_rate) : line.vat_code ? `${t("ocr.vatCode")} ${text(line.vat_code)}` : "-"}
                    </td>
                    <td>{text(line.supplier_lot_code ?? line.lot) || "-"}</td>
                    <td>{text(line.dlc_date ?? line.expiry_date) || "-"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
