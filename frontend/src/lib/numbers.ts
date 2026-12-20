import type { Lang } from "../i18n";

/** Number from a value of the API ("12,5", 12.5, null…); 0 when it is not a number. */
export function asNumber(value: unknown): number {
  const n = Number(String(value ?? "0").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
}

/** Number for display in the interface language, without useless decimals. */
export function formatDisplayNumber(lang: Lang, value: unknown, maxFractionDigits = 3): string {
  const raw = String(value ?? "").trim();
  if (!raw) return "0";
  const parsed = Number.parseFloat(raw.replace(",", "."));
  if (!Number.isFinite(parsed)) return raw;
  return new Intl.NumberFormat(lang, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxFractionDigits,
  }).format(parsed);
}
