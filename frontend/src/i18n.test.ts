import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { messages, t, type Lang } from "./i18n";

const LANGS: Lang[] = ["it", "fr", "en"];

function placeholders(text: string): string[] {
  return Array.from(text.matchAll(/\{(\w+)\}/g), (m) => m[1]).sort();
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

describe("translations", () => {
  it("have the same keys in every language", () => {
    const reference = Object.keys(messages.it).sort();
    for (const lang of LANGS) {
      expect(Object.keys(messages[lang]).sort(), lang).toEqual(reference);
    }
  });

  it("have no empty text", () => {
    for (const lang of LANGS) {
      const empty = Object.entries(messages[lang]).filter(([, text]) => !text.trim()).map(([key]) => key);
      expect(empty, lang).toEqual([]);
    }
  });

  it("use the same {placeholders} in every language", () => {
    const mismatches: string[] = [];
    for (const key of Object.keys(messages.it)) {
      const expected = placeholders(messages.it[key]);
      for (const lang of LANGS) {
        if (placeholders(messages[lang][key] ?? "").join() !== expected.join()) mismatches.push(`${lang}:${key}`);
      }
    }
    expect(mismatches).toEqual([]);
  });

  it("contain every key written literally in the code", () => {
    // Keys look like "area.name": a dot is required, so t("a") from other helpers is not mistaken for one.
    const pattern = /\bt\(\s*(?:lang\s*,\s*)?["']([A-Za-z][\w-]*(?:\.[\w-]+)+)["']/g;
    const missing = new Set<string>();
    for (const file of sourceFiles(join(__dirname))) {
      for (const match of readFileSync(file, "utf8").matchAll(pattern)) {
        if (!(match[1] in messages.fr)) missing.add(match[1]);
      }
    }
    expect([...missing].sort()).toEqual([]);
  });

  it("fill placeholders and fall back to the key", () => {
    expect(t("fr", "connectors.lastMessage", { when: "hier" })).toContain("hier");
    expect(t("fr", "does.not.exist")).toBe("does.not.exist");
  });
});
