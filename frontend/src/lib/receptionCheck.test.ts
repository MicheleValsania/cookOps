import { describe, expect, it } from "vitest";

import { type CheckDelivery, exceptionCounts, isoDay, lineChoices, lotsOfLine, sortedExceptions } from "./receptionCheck";

function delivery(partial: Partial<CheckDelivery>): CheckDelivery {
  return {
    key: "delivery:1",
    delivery_id: "1",
    site_id: "s",
    received_at: null,
    supplier_name: "",
    receipt: null,
    note_documents: [],
    lines: [],
    lots: [],
    exceptions: [],
    status: "ok",
    ...partial,
  };
}

const line = (id: string, name: string, sensitive: boolean, lotIds: string[] = []) => ({
  id,
  name,
  category: "",
  sensitive,
  supplier_lot_code: "",
  dlc_date: null,
  qty_value: "1",
  qty_unit: "kg",
  lots: lotIds.map((lot_id) => ({ lot_id, how: "auto" as const, score: 60, reasons: ["lot_code"] })),
  resolution: null,
});

describe("reception check", () => {
  it("puts what risks a recall first", () => {
    const sorted = sortedExceptions([
      { kind: "lot_incomplete", lot_id: "a" },
      { kind: "doubtful", lot_id: "b", line_id: "c" },
      { kind: "missing_photo", line_id: "d" },
    ]);
    expect(sorted.map((row) => row.kind)).toEqual(["missing_photo", "doubtful", "lot_incomplete"]);
  });

  it("counts exceptions over deliveries", () => {
    const rows = [
      delivery({ exceptions: [{ kind: "missing_photo", line_id: "x" }] }),
      delivery({ exceptions: [{ kind: "missing_photo", line_id: "y" }, { kind: "note_missing" }] }),
    ];
    expect(exceptionCounts(rows)).toEqual({ missing_photo: 2, note_missing: 1 });
  });

  it("offers sensitive lines first and finds the lots of a line", () => {
    const lot = { id: "L1", internal_lot_code: "REC-1", product: "Dorade", supplier_name: "", supplier_lot_code: "", dlc_date: null,
      quantity_value: null, quantity_unit: "", status: "ACTIVE", to_check: [], reading: "done", document_ids: [], decision: null };
    const row = delivery({ lines: [line("a", "Farine", false), line("b", "Dorade", true, ["L1", "gone"])], lots: [lot] });
    expect(lineChoices(row).map((item) => item.id)).toEqual(["b", "a"]);
    expect(lotsOfLine(row, row.lines[1]).map(({ lot: found }) => found.internal_lot_code)).toEqual(["REC-1"]);
  });

  it("writes a day the French way", () => {
    expect(isoDay("2026-12-22")).toBe("22/12/2026");
    expect(isoDay(null)).toBe("");
  });
});
