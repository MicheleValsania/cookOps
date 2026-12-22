// Reception check (backend: apps/traccia/reception_check.py): for each delivery, the sensitive lines of the
// delivery note against the lots photographed at reception. Only the exceptions need someone.

export type CheckLotLink = { lot_id: string; how: "auto" | "doubtful" | "confirmed"; score: number | null; reasons: string[] };

export type CheckLine = {
  id: string;
  name: string;
  category: string;
  sensitive: boolean;
  supplier_lot_code: string;
  dlc_date: string | null;
  qty_value: string;
  qty_unit: string;
  lots: CheckLotLink[];
  resolution: { reason: string; note?: string; by?: string; at?: string; auto?: boolean } | null;
};

export type CheckLot = {
  id: string;
  internal_lot_code: string;
  product: string;
  supplier_name: string;
  supplier_lot_code: string;
  dlc_date: string | null;
  quantity_value: string | null;
  quantity_unit: string;
  status: string;
  to_check: string[];
  reading: string;
  document_ids: string[];
  decision: { action: string; line_id?: string; by?: string; at?: string } | null;
};

export type CheckException =
  | { kind: "missing_photo"; line_id: string }
  | { kind: "photo_without_line"; lot_id: string }
  | { kind: "doubtful"; lot_id: string; line_id: string }
  | { kind: "lot_incomplete"; lot_id: string }
  | { kind: "note_missing" }
  | { kind: "note_not_recorded" };

export type CheckDelivery = {
  key: string;
  delivery_id: string;
  site_id: string;
  received_at: string | null;
  supplier_name: string;
  receipt: { id: string; delivery_note_number: string; invoices: { id: string; invoice_number: string; invoice_date: string }[] } | null;
  note_documents: { id: string; status: string; filename: string }[];
  lines: CheckLine[];
  lots: CheckLot[];
  exceptions: CheckException[];
  status: "ok" | "to_review";
};

export type CheckResponse = {
  site_id: string;
  date_from: string;
  date_to: string;
  sensitive_categories: string[];
  deliveries: CheckDelivery[];
};

export const LINE_REASONS = ["not_sensitive", "non_conformity", "photo_elsewhere", "other"] as const;

/** Order of the exceptions on screen: what risks a recall first. */
const EXCEPTION_ORDER: Record<CheckException["kind"], number> = {
  missing_photo: 0,
  note_missing: 1,
  photo_without_line: 2,
  doubtful: 3,
  lot_incomplete: 4,
  note_not_recorded: 5,
};

export function sortedExceptions(exceptions: CheckException[]): CheckException[] {
  return [...exceptions].sort((a, b) => EXCEPTION_ORDER[a.kind] - EXCEPTION_ORDER[b.kind]);
}

/** Counts per kind over all deliveries, for the summary line. */
export function exceptionCounts(deliveries: CheckDelivery[]): Partial<Record<CheckException["kind"], number>> {
  const counts: Partial<Record<CheckException["kind"], number>> = {};
  for (const delivery of deliveries) {
    for (const exception of delivery.exceptions) counts[exception.kind] = (counts[exception.kind] ?? 0) + 1;
  }
  return counts;
}

/** Lines a lot can be linked to by hand: sensitive ones first, then the others. */
export function lineChoices(delivery: CheckDelivery): CheckLine[] {
  return [...delivery.lines].sort((a, b) => Number(b.sensitive) - Number(a.sensitive) || a.name.localeCompare(b.name));
}

export function lotsOfLine(delivery: CheckDelivery, line: CheckLine): { link: CheckLotLink; lot: CheckLot }[] {
  const byId = new Map(delivery.lots.map((lot) => [lot.id, lot]));
  return line.lots.flatMap((link) => {
    const lot = byId.get(link.lot_id);
    return lot ? [{ link, lot }] : [];
  });
}

export function isoDay(value: string | null | undefined): string {
  if (!value) return "";
  const [y, m, d] = value.slice(0, 10).split("-");
  return d && m && y ? `${d}/${m}/${y}` : value;
}
