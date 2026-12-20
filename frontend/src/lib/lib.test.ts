import { describe, expect, it } from "vitest";
import { filterStockRows, stockTotal, type StockSummaryItem } from "../components/StockWorkspace";
import { localIsoDate } from "./dates";
import { productCategoryLabel } from "./categories";
import { tableHtml } from "./print";
import { escapeHtml, normalizeSearchText } from "./text";

describe("text", () => {
  it("normalizes search text without accents and case", () => {
    expect(normalizeSearchText("  Crème Fraîche ")).toBe("creme fraiche");
    expect(normalizeSearchText(null)).toBe("");
    expect(normalizeSearchText(12)).toBe("12");
  });

  it("escapes HTML", () => {
    expect(escapeHtml(`<b>"Tom" & 'Jerry'</b>`)).toBe("&lt;b&gt;&quot;Tom&quot; &amp; &#39;Jerry&#39;&lt;/b&gt;");
  });
});

describe("dates", () => {
  it("gives the local day, not the UTC one", () => {
    // 18 December 2026 at 00:30 local time: toISOString may still say the 17th, localIsoDate must not.
    expect(localIsoDate(new Date(2026, 11, 18, 0, 30))).toBe("2026-12-18");
    expect(localIsoDate(new Date(2027, 0, 5, 23, 59))).toBe("2027-01-05");
  });
});

describe("print", () => {
  it("builds an escaped table", () => {
    const html = tableHtml({ title: "Stock <test>", subtitle: "Jardin | 2026-12-18", headers: ["A", "B"], rows: [["1", "<x>"]] });
    expect(html).toContain("<h1>Stock &lt;test&gt;</h1>");
    expect(html).toContain("<p>Jardin | 2026-12-18</p>");
    expect(html).toContain("<th>A</th><th>B</th>");
    expect(html).toContain("<td>1</td><td>&lt;x&gt;</td>");
  });
});

describe("stock search", () => {
  const row = (overrides: Partial<StockSummaryItem>): StockSummaryItem => ({
    product_key: "k",
    product_label: "",
    qty_unit: "kg",
    total_in: "0",
    total_out: "0",
    current_stock: "0",
    ...overrides,
  });
  const rows = [
    row({ product_key: "a", product_label: "Crème fraîche", supplier_name: "Metro" }),
    row({ product_key: "b", product_label: "Tomates", product_category: "Légumes", qty_unit: "pc" }),
  ];

  it("keeps every row without search", () => {
    expect(filterStockRows(rows, "  ")).toHaveLength(2);
  });

  it("finds by label, supplier or category, ignoring accents", () => {
    expect(filterStockRows(rows, "creme").map((r) => r.product_key)).toEqual(["a"]);
    expect(filterStockRows(rows, "METRO").map((r) => r.product_key)).toEqual(["a"]);
    expect(filterStockRows(rows, "legumes").map((r) => r.product_key)).toEqual(["b"]);
    expect(filterStockRows(rows, "poisson")).toEqual([]);
  });

  it("adds up the values and leaves out rows without a price", () => {
    const priced = (value: string | null): StockSummaryItem => ({ ...rows[0], stock_value: value });
    expect(stockTotal([priced("45.00"), priced("12.50"), priced(null)])).toBeCloseTo(57.5);
  });
});

describe("csv", () => {
  it("quotes every cell and doubles quotes, with ; separators", async () => {
    const { csvText } = await import("./export");
    expect(csvText(["A", "B"], [["1", 'say "hi"']])).toBe('"A";"B"\n"1";"say ""hi"""');
  });
});

describe("date ranges", () => {
  it("moves the other end when the range would be reversed", async () => {
    const { changeRangeEnd, changeRangeStart } = await import("./dates");
    let start = "2026-12-10";
    let end = "2026-12-12";
    const setStart = (v: string) => (start = v);
    const setEnd = (v: string) => (end = v);
    changeRangeStart("2026-12-15", end, setStart, setEnd);
    expect([start, end]).toEqual(["2026-12-15", "2026-12-15"]);
    changeRangeEnd("2026-12-01", start, setStart, setEnd);
    expect([start, end]).toEqual(["2026-12-01", "2026-12-01"]);
  });
});

describe("product categories", () => {
  const t = (key: string) => (key === "productCategory.viande" ? "Viande" : key);
  it("translates known categories and keeps unknown or empty ones", () => {
    expect(productCategoryLabel(t, "viande")).toBe("Viande");
    expect(productCategoryLabel(t, "traiteur")).toBe("traiteur");
    expect(productCategoryLabel(t, null)).toBe("");
  });
});
