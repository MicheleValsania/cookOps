import { describe, expect, it } from "vitest";

import { lotState, productName, registerQuery, type RegisterLot } from "./lotRegister";

const base: RegisterLot = {
  id: "1",
  internal_lot_code: "C-1",
  site: { id: "s", code: "C", name: "Central" },
  status: "ACTIVE",
  received_date: "2026-12-20",
  dlc_date: "2026-12-26",
  date_kind: "DLC",
  blocked: false,
  closure: null,
  to_check: [],
  corrections: 0,
  source: "label_photo",
  observed: { supplier_name: "", supplier_lot_code: "", health_mark: "", origin_country: "", fao_area: "", product_on_label: "Dorade", quantity: "" },
  deduced: { product: "", category: "poissons", points: 0 },
  origin_lot_codes: [],
  document_ids: [],
  keep_label_until: null,
  keep_record_until: "2027-06-26",
};

describe("lot register", () => {
  it("shows the catalogue product first, else the label", () => {
    expect(productName(base)).toBe("Dorade");
    expect(productName({ ...base, deduced: { ...base.deduced, product: "Dorade royale" } })).toBe("Dorade royale");
  });

  it("gives one state, blocked first", () => {
    expect(lotState(base)).toBe("open");
    expect(lotState({ ...base, to_check: ["dlc_date"] })).toBe("to_check");
    expect(lotState({ ...base, status: "CONSUMED" })).toBe("closed");
    expect(lotState({ ...base, status: "RETURNED" })).toBe("closed");
    expect(lotState({ ...base, status: "BLOCKED" })).toBe("blocked");
    expect(lotState({ ...base, status: "CONSUMED", blocked: true })).toBe("blocked");
  });

  it("leaves empty filters out of the query", () => {
    expect(registerQuery({ site: "s", q: "", state: "open" })).toBe("site=s&state=open");
  });
});
