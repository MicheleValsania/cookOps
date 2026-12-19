import { describe, expect, it } from "vitest";
import { documentIssue, isOwnCompanyName, lineIssue, toAmount } from "./purchaseChecks";

// Invented values in the layouts of real suppliers (the repository is public).

describe("toAmount", () => {
  it("reads French and English numbers", () => {
    expect(toAmount("1 234.50")).toBe(1234.5);
    expect(toAmount("15,364")).toBe(15.364);
    expect(toAmount("1.234,75")).toBe(1234.75);
    expect(toAmount("1,234.75")).toBe(1234.75);
    expect(toAmount(12.5)).toBe(12.5);
    expect(toAmount("abc")).toBeNull();
    expect(toAmount("")).toBeNull();
  });
});

describe("lineIssue", () => {
  it("accepts quantity x price = total with supplier rounding", () => {
    expect(lineIssue({ qty_value: "10", unit_price: "3.75", line_total: "37.50" })).toBeNull();
    expect(lineIssue({ qty_value: "7,123", unit_price: "10,383", line_total: "73,96" })).toBeNull();
  });

  it("reports a line that does not add up", () => {
    expect(lineIssue({ qty_value: "1", unit_price: "12.00", line_total: "30.00" })).toEqual({
      code: "qty_price_total_mismatch",
      computed: 12,
      total: 30,
    });
  });

  it("reports a missing price, not a zero line", () => {
    expect(lineIssue({ qty_value: "2", line_total: "9" })).toEqual({ code: "unit_price_missing" });
    expect(lineIssue({ qty_value: "1", unit_price: "0", line_total: "0" })).toBeNull();
  });
});

describe("documentIssue", () => {
  const lines = [
    { qty_value: "10", unit_price: "6", line_total: "60" },
    { qty_value: "8", unit_price: "5", line_total: "40" },
  ];

  it("counts other charges in the total excluding VAT", () => {
    const payload = { total_ht: "104,50", other_charges: [{ label: "INTERFEL", amount: "0,50" }, { label: "TFP", amount: "4,00" }] };
    expect(documentIssue(payload, lines)).toBeNull();
  });

  it("reports a small missing fee on a large invoice", () => {
    expect(documentIssue({ total_ht: "1002" }, [{ qty_value: "100", unit_price: "10", line_total: "1000" }])?.code).toBe("lines_total_mismatch");
  });

  it("reports a missing line", () => {
    expect(documentIssue({ total_ht: "150" }, lines)).toEqual({ code: "lines_total_mismatch", expected: 150, computed: 100 });
  });
});

describe("isOwnCompanyName", () => {
  it("recognizes the restaurant in the bill-to block", () => {
    expect(isOwnCompanyName("EURL LE JARDIN DES ESSAIS/ LA CABANE", ["Jardin des Essais", "Bar"])).toBe(true);
    expect(isOwnCompanyName("Grossiste du Sud", ["Jardin des Essais", "Bar"])).toBe(false);
    expect(isOwnCompanyName("", ["Jardin des Essais"])).toBe(false);
  });
});
