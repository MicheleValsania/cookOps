// Turn an API error body into a sentence a person can read.
// CookOps errors look like { code, detail, field_errors }; validation errors carry the useful part in
// field_errors ({ name: ["This field is required."], lines: [{ qty_value: ["..."] }] }).

import { getInitialLang, t, type Lang } from "../i18n";

type Json = unknown;

// Django REST framework answers some errors with its own English sentences. They reach the screen as they are
// («No IntegrationDocument matches the given query.»), so they are replaced by a sentence that says what to do.
const DEFAULT_SENTENCES: Array<[RegExp, string]> = [
  [/^No \w+ matches the given query\.?$/i, "apiError.notFound"],
  [/^Not found\.?$/i, "apiError.notFound"],
  [/^You do not have permission to perform this action\.?$/i, "apiError.forbidden"],
  [/^Authentication credentials were not provided\.?$/i, "apiError.session"],
  [/^(Given token not valid|Invalid token|Token is invalid or expired|Signature has expired)/i, "apiError.session"],
  [/^Request was throttled/i, "apiError.throttled"],
  [/^This field is required\.?$/i, "apiError.required"],
  [/^This field may not be (blank|null)\.?$/i, "apiError.required"],
  [/^A valid (number|integer) is required\.?$/i, "apiError.number"],
  [/^(Date has wrong format|Enter a valid date)/i, "apiError.date"],
  [/^The submitted data was not a file/i, "apiError.file"],
  [/^Unsupported media type/i, "apiError.file"],
];

// The interface language (stored by App); French where there is no browser storage (tests).
function lang(): Lang {
  try {
    return getInitialLang();
  } catch {
    return "fr";
  }
}

function readable(message: string): string {
  const text = message.trim();
  const match = DEFAULT_SENTENCES.find(([pattern]) => pattern.test(text));
  return match ? t(lang(), match[1]) : text;
}

// Without a sentence from the server, the HTTP status still tells what happened.
function statusSentence(status?: number): string {
  if (!status) return "";
  if (status === 401) return t(lang(), "apiError.session");
  if (status === 403) return t(lang(), "apiError.forbidden");
  if (status === 404) return t(lang(), "apiError.notFound");
  if (status === 413) return t(lang(), "apiError.tooLarge");
  if (status === 429) return t(lang(), "apiError.throttled");
  if (status >= 500) return t(lang(), "apiError.server");
  return `HTTP ${status}`;
}

function flattenFieldErrors(value: Json, path: string, out: string[]): void {
  if (value == null) return;
  if (typeof value === "string") {
    out.push(path ? `${path}: ${readable(value)}` : readable(value));
    return;
  }
  if (Array.isArray(value)) {
    const strings = (value.filter((item) => typeof item === "string") as string[]).map(readable);
    if (strings.length === value.length) {
      if (strings.length) out.push(path ? `${path}: ${strings.join(" ")}` : strings.join(" "));
      return;
    }
    value.forEach((item, index) => flattenFieldErrors(item, path ? `${path} ${index + 1}` : String(index + 1), out));
    return;
  }
  if (typeof value === "object") {
    Object.entries(value as Record<string, Json>).forEach(([key, item]) => {
      const label = key === "non_field_errors" ? path : path ? `${path}.${key}` : key;
      flattenFieldErrors(item, label, out);
    });
  }
}

export function describeApiError(body: Json, status?: number): string {
  if (typeof body === "string") return readable(body) || statusSentence(status);
  if (body && typeof body === "object" && !Array.isArray(body)) {
    const record = body as Record<string, Json>;
    const fieldMessages: string[] = [];
    flattenFieldErrors(record.field_errors, "", fieldMessages);
    if (fieldMessages.length) return fieldMessages.join(" · ");
    for (const key of ["detail", "message", "error"]) {
      const value = record[key];
      if (typeof value === "string" && value.trim()) return readable(value);
    }
    // Plain DRF validation body without the CookOps envelope.
    flattenFieldErrors(record, "", fieldMessages);
    if (fieldMessages.length) return fieldMessages.join(" · ");
  }
  return statusSentence(status);
}

export async function readApiError(response: Response): Promise<string> {
  const text = await response.text().catch(() => "");
  let body: Json = text;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON (e.g. a proxy error page): do not show raw HTML.
    body = null;
  }
  return describeApiError(body, response.status);
}

// fetch() rejects with a TypeError only when the request could not be sent or answered
// (offline, DNS, CORS, server down). Any other error happened in our own code.
export function isNetworkError(error: unknown): boolean {
  return error instanceof TypeError && /fetch|network|load failed/i.test(error.message);
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error ?? "");
}
