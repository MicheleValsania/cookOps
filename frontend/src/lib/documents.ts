import { getApiBase } from "../api/client";

/** Lower case, trimmed, single spaces: the key used to compare names, numbers and lots read on documents. */
export function normalizeDocumentToken(value: unknown): string {
  return String(value ?? "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

/** A document date as YYYY-MM-DD (also from DD/MM/YYYY); otherwise the normalized text. */
export function normalizeDocumentDateToken(value: unknown): string {
  const raw = String(value ?? "").trim();
  if (!raw) return "";
  const isoLike = raw.slice(0, 10);
  if (/^\d{4}-\d{2}-\d{2}$/.test(isoLike)) return isoLike;
  const slashMatch = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if (slashMatch) return `${slashMatch[3]}-${slashMatch[2]}-${slashMatch[1]}`;
  return normalizeDocumentToken(raw);
}

/** A reference with letters and digits only: "FAC-2026/12" and "fac 202612" match. */
export function normalizeReferenceToken(value: unknown): string {
  return normalizeDocumentToken(value).replace(/[^a-z0-9]/g, "");
}

/**
 * The invoice number of an extraction: its own field, or "facture …" / "invoice …" in its notes.
 * "n°", "no", "numéro" or "#" may stand before the number, and the number has at least one digit:
 * "facture n° FA2026-9" gives "FA2026-9" (it gave "n"), "facture du 12/12" gives nothing (it gave "du").
 */
export function extractInvoiceReferenceFromPayload(payload: Record<string, unknown>): string {
  const direct = String(payload.invoice_number ?? payload.invoice_reference ?? "").trim();
  if (direct) return direct;
  const notes = String(payload.notes ?? payload.note ?? "").trim();
  if (!notes) return "";
  const match = notes.match(
    /\b(?:facture|invoice)\s*(?:(?:n|no|num(?:[ée]ro)?|number)\s*[°º.]?\s*|#\s*)?[:#-]?\s*([A-Z0-9/-]*\d[A-Z0-9/-]*)/i
  );
  return match?.[1] ?? "";
}

type DocumentFileFields = {
  id: string;
  file_url?: string | null;
  file?: string | null;
  storage_path?: string | null;
};

/** Address of a document's file (it needs the session token: fetch it, do not use it as a plain link). */
export function getDocumentFileUrl(doc: DocumentFileFields | null): string {
  if (!doc) return "";
  const explicitUrl = String(doc.file_url || "").trim();
  if (explicitUrl) return explicitUrl;
  const apiBase = getApiBase();
  const directApi = `${apiBase.replace(/\/$/, "")}/integration/documents/${doc.id}/file/`;
  if (doc.id) return directApi;
  const raw = String(doc.file || doc.storage_path || "").trim();
  if (!raw) return "";
  if (raw.startsWith("http://") || raw.startsWith("https://")) return raw;
  return raw.startsWith("/") ? raw : `/${raw.replace(/^\/+/, "")}`;
}
