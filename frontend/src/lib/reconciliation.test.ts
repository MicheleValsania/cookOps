import { describe, expect, it } from "vitest";
import { extractInvoiceReferenceFromPayload, normalizeDocumentDateToken, normalizeReferenceToken } from "./documents";
import {
  findBestInvoiceLineMatch,
  mergeReconciliationOverviews,
  normalizeHaccpReconciliationOverview,
  parseTraceabilityReconciliationHash,
  type HaccpReconciliationRow,
} from "./reconciliation";

const row: HaccpReconciliationRow = {
  event_id: "e1",
  event_type: "movement",
  happened_at: "2026-12-18T10:00:00Z",
  product_label: "Saumon",
  qty_value: "2",
  qty_unit: "kg",
  reconcile_status: "missing",
  lot: { supplier_lot_code: "L42" },
  goods_receipts: [],
  invoices: [],
  matches: [],
  alerts: [],
};

describe("document references", () => {
  it("compares invoice numbers on letters and digits only", () => {
    expect(normalizeReferenceToken(" FAC-2026/12 ")).toBe(normalizeReferenceToken("fac 202612"));
  });

  it("reads the invoice number from its field or from the notes", () => {
    expect(extractInvoiceReferenceFromPayload({ invoice_number: "F-1" })).toBe("F-1");
    expect(extractInvoiceReferenceFromPayload({ notes: "voir facture: FA2026-9" })).toBe("FA2026-9");
    expect(extractInvoiceReferenceFromPayload({ notes: "voir facture FA2026-9" })).toBe("FA2026-9");
  });

  it("reads the number after n°, no, numéro or #", () => {
    expect(extractInvoiceReferenceFromPayload({ notes: "Livré avec facture n° FA2026-9" })).toBe("FA2026-9");
    expect(extractInvoiceReferenceFromPayload({ notes: "Facture N°FA-100" })).toBe("FA-100");
    expect(extractInvoiceReferenceFromPayload({ notes: "facture n° : 4512" })).toBe("4512");
    expect(extractInvoiceReferenceFromPayload({ notes: "facture no. 4512" })).toBe("4512");
    expect(extractInvoiceReferenceFromPayload({ notes: "facture numéro 4512" })).toBe("4512");
    expect(extractInvoiceReferenceFromPayload({ notes: "invoice #INV-22" })).toBe("INV-22");
    expect(extractInvoiceReferenceFromPayload({ notes: "invoice number 77" })).toBe("77");
  });

  it("does not take a word for a number", () => {
    expect(extractInvoiceReferenceFromPayload({ notes: "facture du 12/12/2026" })).toBe("");
    expect(extractInvoiceReferenceFromPayload({ notes: "facture nord" })).toBe("");
    expect(extractInvoiceReferenceFromPayload({ notes: "facture à venir, voir facture n° 88" })).toBe("88");
    expect(extractInvoiceReferenceFromPayload({})).toBe("");
  });

  it("writes document dates as YYYY-MM-DD", () => {
    expect(normalizeDocumentDateToken("18/12/2026")).toBe("2026-12-18");
    expect(normalizeDocumentDateToken("2026-12-18T09:00:00Z")).toBe("2026-12-18");
  });
});

describe("reconciliation", () => {
  it("prefers the invoice line with the same lot", () => {
    const best = findBestInvoiceLineMatch(
      [
        { raw_product_name: "Saumon entier", qty_value: "5", qty_unit: "kg" },
        { raw_product_name: "Pavé", supplier_lot_code: "l42", qty_value: "2", qty_unit: "kg" },
      ],
      row
    );
    expect(best.lineLabel).toBe("Pavé");
    expect(best.score).toBe(7);
    expect(best.qtyValue).toBe(2);
  });

  it("names the site of each row and merges sites from the most recent row", () => {
    const a = normalizeHaccpReconciliationOverview(
      { summary: { missing_events: 1 }, results: [{ event_id: "a", happened_at: "2026-12-01" }] },
      { siteId: "s1", siteName: "Jardin" }
    );
    const b = normalizeHaccpReconciliationOverview(
      { summary: { missing_events: 2 }, results: [{ event_id: "b", happened_at: "2026-12-10" }, { id: "" }] },
      { siteId: "s2", siteName: "Plage" }
    );
    expect(a.results[0]).toMatchObject({ site_id: "s1", site_name: "Jardin", reconcile_status: "missing" });
    const merged = mergeReconciliationOverviews([a, b]);
    expect(merged.summary.missing_events).toBe(3);
    expect(merged.results.map((item) => item.event_id)).toEqual(["b", "a"]);
  });

  it("reads the page address", () => {
    expect(parseTraceabilityReconciliationHash("")).toEqual({ active: false, siteId: "" });
    expect(parseTraceabilityReconciliationHash("#traceability-reconciliation")).toEqual({ active: true, siteId: "" });
    expect(parseTraceabilityReconciliationHash("#traceability-reconciliation?site=abc")).toEqual({ active: true, siteId: "abc" });
  });
});
