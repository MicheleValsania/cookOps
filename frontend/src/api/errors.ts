// Turn an API error body into a sentence a person can read.
// CookOps errors look like { code, detail, field_errors }; validation errors carry the useful part in
// field_errors ({ name: ["This field is required."], lines: [{ qty_value: ["..."] }] }).

type Json = unknown;

function flattenFieldErrors(value: Json, path: string, out: string[]): void {
  if (value == null) return;
  if (typeof value === "string") {
    out.push(path ? `${path}: ${value}` : value);
    return;
  }
  if (Array.isArray(value)) {
    const strings = value.filter((item) => typeof item === "string") as string[];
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
  if (typeof body === "string") return body.trim() || (status ? `HTTP ${status}` : "");
  if (body && typeof body === "object" && !Array.isArray(body)) {
    const record = body as Record<string, Json>;
    const fieldMessages: string[] = [];
    flattenFieldErrors(record.field_errors, "", fieldMessages);
    if (fieldMessages.length) return fieldMessages.join(" · ");
    for (const key of ["detail", "message", "error"]) {
      const value = record[key];
      if (typeof value === "string" && value.trim()) return value.trim();
    }
    // Plain DRF validation body without the CookOps envelope.
    flattenFieldErrors(record, "", fieldMessages);
    if (fieldMessages.length) return fieldMessages.join(" · ");
  }
  return status ? `HTTP ${status}` : "";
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
