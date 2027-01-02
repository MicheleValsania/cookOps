// Types and small helpers of the lot register (CookOps › Traçabilité), see backend apps/traccia/lot_register.py.

export type SiteRef = { id: string; code: string; name: string };

export type RegisterLot = {
  id: string;
  internal_lot_code: string;
  site: SiteRef;
  status: string;
  received_date: string | null;
  dlc_date: string | null;
  date_kind: "DLC" | "DDM";
  blocked: boolean;
  closure: { outcome: string; at: string; by: string; note: string } | null;
  to_check: string[];
  corrections: number;
  source: string;
  observed: {
    supplier_name: string;
    supplier_lot_code: string;
    health_mark: string;
    origin_country: string;
    fao_area: string;
    product_on_label: string;
    quantity: string;
  };
  deduced: { product: string; category: string; points: number | null };
  origin_lot_codes: string[];
  document_ids: string[];
  keep_label_until: string | null;
  keep_record_until: string;
};

export type RecallPoint = { site: SiteRef; observed: boolean; from: string | null; until: string | null; lots: string[] };

export type Preparation = {
  id: string;
  site: string;
  label_name: string;
  template_type: string;
  produced_at: string;
  dlc_date: string | null;
  copies: number;
  lot_code: string;
  from_lot: string;
};

export type Recall = {
  lot: RegisterLot;
  upstream: RegisterLot[];
  derived: RegisterLot[];
  derived_complete?: boolean; // false: more derived lots than the server follows (complete by hand)
  points: RecallPoint[];
  preparations: Preparation[];
  non_conformities: { id: string; title: string; status: string; severity: string; opened_at: string }[];
};

export const REGISTER_STATES = ["", "open", "closed", "blocked", "to_check", "keep_label"] as const;
export const CLOSE_OUTCOMES = ["consumed", "discarded", "returned"] as const;
export const SEVERITIES = ["minor", "major", "critical"] as const;

/** Product name to show: the one deduced (catalogue) if any, else what the label says. */
export function productName(lot: RegisterLot): string {
  return lot.deduced.product || lot.observed.product_on_label || lot.deduced.category || "";
}

/** One status word for the table: blocked wins, then finished, then to check, else open. */
export function lotState(lot: RegisterLot): "blocked" | "closed" | "to_check" | "open" | "draft" {
  if (lot.blocked || lot.status === "BLOCKED") return "blocked";
  if (lot.status === "DRAFT") return "draft";
  if (["CONSUMED", "DISCARDED", "RETURNED", "TRANSFORMED"].includes(lot.status)) return "closed";
  if (lot.to_check.length) return "to_check";
  return "open";
}

export function registerQuery(params: Record<string, string>): string {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value) query.set(key, value);
  });
  return query.toString();
}
