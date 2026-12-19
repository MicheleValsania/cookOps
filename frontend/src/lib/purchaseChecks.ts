// Arithmetic checks shown while reviewing an extracted invoice or delivery note.
// Same rules as the backend (backend/apps/integration/services/line_checks.py), recomputed here only so
// that the review updates while the lines are being corrected. The backend stays the reference: it picks
// the billed quantity at extraction time; this file never changes a value, it only reports.

export type PurchaseLine = Record<string, unknown>;

/** Reads "1 529.07", "15,364", "1.167,75" or 12.5; null when it is not a number. */
export function toAmount(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === "boolean") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  let raw = String(value).replace(/[\s\u00a0€]/g, "");
  if (!raw) return null;
  if (raw.includes(",") && raw.includes(".")) {
    raw = raw.lastIndexOf(",") > raw.lastIndexOf(".") ? raw.replace(/\./g, "").replace(",", ".") : raw.replace(/,/g, "");
  } else {
    raw = raw.replace(",", ".");
  }
  if (!/^-?\d*\.?\d+$/.test(raw)) return null;
  const number = Number(raw);
  return Number.isFinite(number) ? number : null;
}

/** A line: equal to the cent, allowing the supplier's rounding of weights and prices (2 cents or 0.2 %). */
export function amountsMatch(expected: number, actual: number): boolean {
  return Math.abs(expected - actual) <= Math.max(0.02, Math.abs(actual) * 0.002) + 1e-9;
}

/** A document: lines are already rounded, so their sum is the printed total to a few cents. */
export function totalsMatch(expected: number, actual: number): boolean {
  return Math.abs(expected - actual) <= 0.05 + 1e-9;
}

export type LineIssue =
  | { code: "qty_price_total_mismatch"; computed: number; total: number }
  | { code: "unit_price_missing" };

export function lineIssue(line: PurchaseLine): LineIssue | null {
  const qty = toAmount(line.qty_value);
  const price = toAmount(line.unit_price);
  const total = toAmount(line.line_total);
  if (price === null && total !== null && total !== 0) return { code: "unit_price_missing" };
  if (qty === null || price === null || total === null) return null;
  const computed = qty * price;
  return amountsMatch(computed, total) ? null : { code: "qty_price_total_mismatch", computed, total };
}

export type OtherCharge = { label: string; amount: number };

export function otherCharges(payload: Record<string, unknown>): OtherCharge[] {
  const raw = Array.isArray(payload.other_charges) ? payload.other_charges : [];
  return raw
    .map((item) => {
      const charge = (item ?? {}) as Record<string, unknown>;
      return { label: String(charge.label ?? "").trim(), amount: toAmount(charge.amount) };
    })
    .filter((charge): charge is OtherCharge => charge.amount !== null);
}

export type DocumentIssue = { code: "lines_total_mismatch"; expected: number; computed: number };

/** Lines + other charges (INTERFEL, TFP...) against the total excluding VAT printed on the document. */
export function documentIssue(payload: Record<string, unknown>, lines: PurchaseLine[]): DocumentIssue | null {
  const expected = toAmount(payload.total_ht);
  if (expected === null || lines.length === 0) return null;
  const totals = lines.map((line) => toAmount(line.line_total));
  if (totals.some((value) => value === null)) return null;
  const computed =
    (totals as number[]).reduce((sum, value) => sum + value, 0) +
    otherCharges(payload).reduce((sum, charge) => sum + charge.amount, 0);
  return totalsMatch(computed, expected) ? null : { code: "lines_total_mismatch", expected, computed };
}

/** True when the supplier read on the document is one of the restaurant's own names (bill-to block). */
export function isOwnCompanyName(name: unknown, ownNames: string[]): boolean {
  const normalize = (value: string) =>
    value
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^A-Za-z0-9]+/g, "")
      .toUpperCase();
  const read = normalize(String(name ?? ""));
  if (!read) return false;
  return ownNames
    .map(normalize)
    .filter((own) => own.length >= 6)
    .some((own) => read.includes(own) || own.includes(read));
}
