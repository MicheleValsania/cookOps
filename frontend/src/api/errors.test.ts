import { describe, expect, it } from "vitest";

import { describeApiError } from "./errors";

describe("describeApiError", () => {
  it("replaces Django REST framework's English sentences", () => {
    expect(describeApiError({ detail: "No IntegrationDocument matches the given query." })).toMatch(/introuvable|non trovato|not found/);
    expect(describeApiError({ detail: "You do not have permission to perform this action." })).not.toMatch(/permission to perform/);
  });

  it("translates field messages and keeps the field name", () => {
    const text = describeApiError({ field_errors: { name: ["This field is required."] } });
    expect(text.startsWith("name: ")).toBe(true);
    expect(text).not.toContain("This field is required");
  });

  it("keeps CookOps' own sentences", () => {
    expect(describeApiError({ detail: "Le PDF est illisible." })).toBe("Le PDF est illisible.");
  });

  it("says something useful from the status alone", () => {
    expect(describeApiError(null, 502)).not.toBe("HTTP 502");
    expect(describeApiError(null, 418)).toBe("HTTP 418");
  });
});
