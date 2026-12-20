import { describe, expect, it } from "vitest";
import { labelBody, labelsDocument, normalizePrint, normalizeProfile, ruleText } from "./labels";

const t = (key: string, vars?: Record<string, string | number>) =>
  key + (vars ? ` ${Object.entries(vars).map(([k, v]) => `${k}=${v}`).join(" ")}` : "");

const print = normalizePrint({
  id: "1",
  profile_id: "p",
  label_name: "Filets de dorade",
  template_type: "VACUUM",
  quantity: 3,
  status: "done",
  production_lot_code: "JDP-20260714-0001",
  origin_lot_codes: ["REC-7"],
  production_date: "2026-07-14",
  dlc_date: "2026-07-20",
  produced_at: "2026-07-14T08:30:00Z",
});
const profile = normalizeProfile({ id: "p", name: "Dorade", template_type: "VACUUM", shelf_life_value: 6, shelf_life_unit: "days", storage_hint: "0/+3 °C" });

describe("labels", () => {
  it("says the rule as the kitchen does", () => {
    expect(ruleText(profile, t)).toBe("lbl.rule.days n=6");
  });

  it("prints what was recorded: kind date, use-by, storage, production lot and origin", () => {
    const html = labelBody(print, profile, t, "fr-FR");
    expect(html).toContain("Filets de dorade");
    expect(html).toContain("lbl.print.made.VACUUM");
    expect(html).toContain("lbl.print.useBy.default when=20/07/2026");
    expect(html).toContain("0/+3 °C");
    expect(html).toContain("lot=JDP-20260714-0001");
    expect(html).toContain("lots=REC-7");
  });

  it("takeaway label shows allergens instead of lots", () => {
    const takeaway = { ...print, template_type: "TAKEAWAY" };
    const html = labelBody(takeaway, { ...profile, allergens_text: "poisson, lait" }, t, "fr-FR");
    expect(html).toContain("poisson, lait");
    expect(html).not.toContain("JDP-20260714-0001");
  });

  it("page size follows the roll", () => {
    const doc = labelsDocument(print, profile, t, "fr-FR", 2, { width_mm: 56, height_mm: 40 });
    expect(doc).toContain("size: 56mm 40mm");
    expect(doc).toContain("width: 56mm; height: 40mm");
  });

  it("one 60 x 40 mm page per copy", () => {
    const doc = labelsDocument(print, profile, t, "fr-FR");
    expect(doc).toContain("size: 60mm 40mm");
    expect(doc.split('class="label"').length - 1).toBe(3);
  });
});
