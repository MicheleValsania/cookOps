/** Product categories of purchased goods (same list as the backend: claude_extractor.PURCHASING_PRODUCT_CATEGORIES). */
export const PRODUCT_CATEGORY_OPTIONS = ["", "epicerie", "viande", "poissons", "legumes", "bof", "glaces", "surgeles", "boissons", "entretien", "emballages"] as const;

/** Translated name of a product category; an unknown value is shown as it is, an empty one as "". */
export function productCategoryLabel(t: (key: string) => string, value: string | null | undefined): string {
  const slug = String(value ?? "").trim();
  if (!slug) return "";
  const key = `productCategory.${slug}`;
  const label = t(key);
  return label === key ? slug : label;
}
