// Generic kinds of cleaning product, used on each step of a cleaning procedure ("avec quoi" in the PND).
// Kept in step with backend apps/integration/services/cleaning_steps.py (PRODUCT_TYPES).
// A kind is not a brand: the commercial product a site uses for each kind is chosen separately.

export const PRODUCT_TYPES = [
  "hand_soap",
  "detergent",
  "degreaser",
  "hot_degreaser",
  "disinfectant",
  "detergent_disinfectant",
  "floor_cleaner",
  "floor_disinfectant",
  "descaler",
  "manual_dishwashing",
  "dishwasher_detergent",
  "rinse_aid",
  "oven_wash_tablets",
  "oven_rinse_tablets",
  "other",
] as const;

export type ProductType = (typeof PRODUCT_TYPES)[number];
export type CleaningStep = { text: string; product_type: ProductType | null };

// The API always answers with step objects; old data or a guide entry may still be plain text.
export function toStep(raw: unknown): CleaningStep {
  if (typeof raw === "string") return { text: raw, product_type: null };
  const row = (raw || {}) as { text?: unknown; product_type?: unknown };
  const type = String(row.product_type || "");
  return {
    text: String(row.text || ""),
    product_type: (PRODUCT_TYPES as readonly string[]).includes(type) ? (type as ProductType) : null,
  };
}

export function toSteps(raw: unknown): CleaningStep[] {
  return Array.isArray(raw) ? raw.map(toStep) : [];
}

// Steps worth saving: an empty row is dropped.
export function cleanSteps(steps: CleaningStep[]): CleaningStep[] {
  return steps
    .map((step) => ({ text: step.text.trim(), product_type: step.product_type }))
    .filter((step) => step.text || step.product_type);
}

// The site's commercial product for a kind, with what the chef copied from its sheets.
export type SiteProduct = {
  product: string;
  dilution: string;
  contact_time: string;
  technical_sheet_url: string;
  safety_sheet_url: string;
};

export const PRODUCT_FIELDS = ["product", "dilution", "contact_time", "technical_sheet_url", "safety_sheet_url"] as const;
export const EMPTY_PRODUCT: SiteProduct = { product: "", dilution: "", contact_time: "", technical_sheet_url: "", safety_sheet_url: "" };

// Links are shown only when they are web links (the server refuses anything else).
export function isWebLink(value?: string) {
  return /^https?:\/\//i.test(value || "");
}
