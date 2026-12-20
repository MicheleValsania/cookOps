import { escapeHtml } from "./text";

/** Kitchen label kinds (backend traccia.LabelTemplateType). */
export const LABEL_KINDS = [
  "PREPARATION",
  "VACUUM",
  "FREEZE",
  "THAW",
  "OPENING",
  "TAKEAWAY",
  "RAW_MATERIAL",
  "TRANSFORMATION",
] as const;
export type LabelKind = (typeof LABEL_KINDS)[number];
export type ShelfLifeUnit = "hours" | "days" | "months";

export type LabelProfile = {
  id: string;
  name: string;
  category: string;
  template_type: LabelKind;
  shelf_life_value: number;
  shelf_life_unit: ShelfLifeUnit;
  packaging: string;
  storage_hint: string;
  allergens_text: string;
  creates_production_lot: boolean;
  supplier_product: string | null;
  fiche_product: string | null;
  is_active: boolean;
};

/** One recorded print (a "label session" for the CookOps API). */
export type LabelPrint = {
  id: string;
  profile_id: string;
  profile_name: string;
  label_name: string;
  template_type: string;
  quantity: number;
  status: "planned" | "done" | "cancelled";
  source_lot_code: string;
  production_lot_code: string;
  origin_lot_codes: string[];
  production_date: string;
  dlc_date: string;
  produced_at: string | null;
  dlc_at: string | null;
  planned_schedule_id: string | null;
  created_at: string;
};

type Translate = (key: string, vars?: Record<string, string | number>) => string;

function text(value: unknown): string {
  return value === null || value === undefined ? "" : String(value);
}

export function normalizeProfile(row: Record<string, unknown>): LabelProfile {
  const kind = text(row.template_type) as LabelKind;
  return {
    id: text(row.id),
    name: text(row.name),
    category: text(row.category),
    template_type: LABEL_KINDS.includes(kind) ? kind : "PREPARATION",
    shelf_life_value: Number(row.shelf_life_value ?? 1) || 1,
    shelf_life_unit: (["hours", "days", "months"].includes(text(row.shelf_life_unit)) ? text(row.shelf_life_unit) : "days") as ShelfLifeUnit,
    packaging: text(row.packaging),
    storage_hint: text(row.storage_hint),
    allergens_text: text(row.allergens_text),
    creates_production_lot: Boolean(row.creates_production_lot),
    supplier_product: row.supplier_product ? text(row.supplier_product) : null,
    fiche_product: row.fiche_product ? text(row.fiche_product) : null,
    is_active: row.is_active !== false,
  };
}

export function normalizePrint(row: Record<string, unknown>): LabelPrint {
  const status = text(row.status);
  return {
    id: text(row.id),
    profile_id: text(row.profile_id),
    profile_name: text(row.profile_name),
    label_name: text(row.label_name) || text(row.profile_name),
    template_type: text(row.template_type),
    quantity: Number(row.quantity ?? 1) || 1,
    status: (["planned", "done", "cancelled"].includes(status) ? status : "done") as LabelPrint["status"],
    source_lot_code: text(row.source_lot_code),
    production_lot_code: text(row.production_lot_code),
    origin_lot_codes: Array.isArray(row.origin_lot_codes) ? row.origin_lot_codes.map(text) : [],
    production_date: text(row.production_date),
    dlc_date: text(row.dlc_date),
    produced_at: row.produced_at ? text(row.produced_at) : null,
    dlc_at: row.dlc_at ? text(row.dlc_at) : null,
    planned_schedule_id: row.planned_schedule_id ? text(row.planned_schedule_id) : null,
    created_at: text(row.created_at),
  };
}

/** "J+3", "4 h", "3 mois": the use-by rule as the kitchen says it. */
export function ruleText(profile: Pick<LabelProfile, "shelf_life_value" | "shelf_life_unit">, t: Translate): string {
  return t(`lbl.rule.${profile.shelf_life_unit}`, { n: profile.shelf_life_value });
}

const DATE_FORMAT: Intl.DateTimeFormatOptions = { day: "2-digit", month: "2-digit", year: "numeric" };
const TIME_FORMAT: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };

export function formatDay(isoDate: string, locale: string): string {
  if (!isoDate) return "";
  const [y, m, d] = isoDate.slice(0, 10).split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1).toLocaleDateString(locale, DATE_FORMAT);
}

export function formatMoment(iso: string, locale: string): string {
  if (!iso) return "";
  const moment = new Date(iso);
  return `${moment.toLocaleDateString(locale, DATE_FORMAT)} ${moment.toLocaleTimeString(locale, TIME_FORMAT)}`;
}

/** Text of the date the label starts from, by kind: made / frozen / thawed / opened on... */
function madeLine(print: LabelPrint, t: Translate, locale: string): string {
  const when = print.produced_at ? formatMoment(print.produced_at, locale) : formatDay(print.production_date, locale);
  const kind = print.template_type || "PREPARATION";
  const key = ["FREEZE", "THAW", "OPENING", "VACUUM"].includes(kind) ? `lbl.print.made.${kind}` : "lbl.print.made.default";
  return t(key, { when });
}

function dlcLine(print: LabelPrint, t: Translate, locale: string): string {
  const when = print.dlc_at ? formatMoment(print.dlc_at, locale) : formatDay(print.dlc_date, locale);
  return t(print.template_type === "FREEZE" ? "lbl.print.useBy.FREEZE" : "lbl.print.useBy.default", { when });
}

/** Size of the labels on the site's roll (set in CookOps: 60 x 40, 56 x 40...). */
export type LabelFormat = { width_mm: number; height_mm: number };
export const DEFAULT_LABEL_FORMAT: LabelFormat = { width_mm: 60, height_mm: 40 };

const labelCss = (format: LabelFormat) => `
  @page { size: ${format.width_mm}mm ${format.height_mm}mm; margin: 0; }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; font-family: Arial, Helvetica, sans-serif; color: #000; }
  .label { width: ${format.width_mm}mm; height: ${format.height_mm}mm; padding: 2mm 2.5mm; overflow: hidden; display: flex; flex-direction: column; gap: 0.6mm; page-break-after: always; }
  .label:last-child { page-break-after: auto; }
  .name { font-size: 12pt; font-weight: 700; line-height: 1.1; max-height: 2.3em; overflow: hidden; }
  .line { font-size: 8.5pt; line-height: 1.2; }
  .dlc { font-size: 10.5pt; font-weight: 700; }
  .allergens { font-size: 8pt; line-height: 1.15; }
  .allergens strong { text-transform: uppercase; }
  .small { font-size: 7pt; color: #000; margin-top: auto; }
`;

/** One label as HTML, from what was recorded: the printout matches the register. */
export function labelBody(print: LabelPrint, profile: LabelProfile | undefined, t: Translate, locale: string): string {
  const lines: string[] = [`<div class="name">${escapeHtml(print.label_name)}</div>`];
  const takeaway = print.template_type === "TAKEAWAY";
  if (takeaway) {
    const allergens = (profile?.allergens_text || "").trim();
    lines.push(
      `<div class="allergens">${escapeHtml(t("lbl.print.allergens"))} <strong>${escapeHtml(allergens || t("lbl.print.noAllergens"))}</strong></div>`,
    );
  } else {
    lines.push(`<div class="line">${escapeHtml(madeLine(print, t, locale))}</div>`);
  }
  lines.push(`<div class="dlc">${escapeHtml(dlcLine(print, t, locale))}</div>`);
  if (profile?.storage_hint) lines.push(`<div class="line">${escapeHtml(profile.storage_hint)}</div>`);
  const lot = print.production_lot_code || print.source_lot_code;
  if (lot && !takeaway) lines.push(`<div class="line">${escapeHtml(t("lbl.print.lot", { lot }))}</div>`);
  if (print.origin_lot_codes.length && !takeaway) {
    lines.push(`<div class="small">${escapeHtml(t("lbl.print.origin", { lots: print.origin_lot_codes.join(", ") }))}</div>`);
  }
  return `<div class="label">${lines.join("")}</div>`;
}

/** Printable document: ``copies`` identical labels, one page per label of the roll's size. */
export function labelsDocument(
  print: LabelPrint,
  profile: LabelProfile | undefined,
  t: Translate,
  locale: string,
  copies?: number,
  format: LabelFormat = DEFAULT_LABEL_FORMAT,
): string {
  const body = labelBody(print, profile, t, locale);
  const count = Math.max(1, Math.min(200, copies ?? print.quantity));
  return `<!doctype html><html><head><meta charset="utf-8"/><title>${escapeHtml(print.label_name)}</title><style>${labelCss(format)}</style></head><body>${body.repeat(count)}</body></html>`;
}

/** Same label for an on-screen preview (one copy). */
export function labelPreviewDocument(
  print: LabelPrint,
  profile: LabelProfile | undefined,
  t: Translate,
  locale: string,
  format: LabelFormat = DEFAULT_LABEL_FORMAT,
): string {
  return labelsDocument(print, profile, t, locale, 1, format).replace(
    "</style>",
    "body { background: #f1f5f9; padding: 4px; zoom: 1.5; } .label { background: #fff; border: 1px dashed #94a3b8; }</style>",
  );
}
