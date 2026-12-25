import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { PRODUCT_CATEGORY_OPTIONS, productCategoryLabel } from "../lib/categories";
import type { SupplierItem } from "./SuppliersWorkspace";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type ProductItem = {
  id: string;
  supplier: string;
  supplier_name?: string;
  name: string;
  supplier_sku: string | null;
  uom: string;
  category: string | null;
  active: boolean;
  traceability_flag: boolean;
};

type Props = {
  suppliers: SupplierItem[];
  /** A product was created: product suggestions elsewhere are reloaded. */
  onProductCreated: () => void;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

/** Filter value for products without a category (not a category name). */
const NO_CATEGORY = "__none__";
const UOM_OPTIONS = ["kg", "g", "l", "ml", "cl", "pc"];

/**
 * Purchased products of all suppliers: search by name or code, filter by supplier, category edit and
 * manual creation. No prices here: purchase prices live on the invoice lines and are sent to Fiches.
 */
export function ProductsWorkspace({ suppliers, onProductCreated, t, notifyOk, notifyWarn, notifyFailure, notifyCaught }: Props) {
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [supplierFilter, setSupplierFilter] = useState("");
  const [search, setSearch] = useState("");
  const [savingId, setSavingId] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkCategory, setBulkCategory] = useState("");
  const [bulkSaving, setBulkSaving] = useState(false);
  const [draft, setDraft] = useState({ supplier: "", name: "", sku: "", uom: "kg", packQty: "", category: "" });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/supplier-products/");
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.loadSupplierProducts", body);
        return;
      }
      setProducts(Array.isArray(body) ? (body as ProductItem[]) : []);
    } catch (err) {
      notifyCaught("op.loadSupplierProducts", err);
    } finally {
      setLoading(false);
    }
  }, [notifyFailure, notifyCaught]);

  useEffect(() => {
    void load();
    // Loaded once when the page opens; "refresh" reloads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return products.filter(
      (item) =>
        (!supplierFilter || item.supplier === supplierFilter) &&
        (!categoryFilter || (categoryFilter === NO_CATEGORY ? !item.category : item.category === categoryFilter)) &&
        (!q || item.name.toLowerCase().includes(q) || String(item.supplier_sku ?? "").toLowerCase().includes(q)),
    );
  }, [products, supplierFilter, categoryFilter, search]);
  const uncategorized = products.filter((item) => !item.category).length;
  const allVisibleSelected = visible.length > 0 && visible.every((item) => selected.has(item.id));

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleVisible() {
    setSelected((prev) => {
      const next = new Set(prev);
      for (const item of visible) {
        if (allVisibleSelected) next.delete(item.id);
        else next.add(item.id);
      }
      return next;
    });
  }

  /** One category for every selected product, in one request. */
  async function applyBulkCategory() {
    const ids = [...selected];
    if (!ids.length) return;
    setBulkSaving(true);
    try {
      const res = await apiFetch("/supplier-products/bulk-category/", {
        method: "POST",
        body: JSON.stringify({ ids, category: bulkCategory || null }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveProductCategory", body);
        return;
      }
      const chosen = new Set(ids);
      setProducts((prev) => prev.map((row) => (chosen.has(row.id) ? { ...row, category: bulkCategory || null } : row)));
      setSelected(new Set());
      notifyOk(t("products.bulkSaved", { count: Number(body.updated ?? ids.length) }));
    } catch (err) {
      notifyCaught("op.saveProductCategory", err);
    } finally {
      setBulkSaving(false);
    }
  }

  const categoryOptions = (emptyLabel: string) =>
    PRODUCT_CATEGORY_OPTIONS.map((value) => (
      <option key={value || "empty"} value={value}>
        {value ? productCategoryLabel(t, value) : emptyLabel}
      </option>
    ));

  async function saveProduct(item: ProductItem, changes: Partial<ProductItem>, opKey: string, okKey: string) {
    setSavingId(item.id);
    try {
      const res = await apiFetch(
        `/suppliers/${encodeURIComponent(item.supplier)}/products/${encodeURIComponent(item.id)}/`,
        { method: "PATCH", body: JSON.stringify(changes) },
      );
      const body = await res.json();
      if (!res.ok) {
        notifyFailure(opKey, body);
        return;
      }
      setProducts((prev) =>
        prev.map((row) =>
          row.id === item.id ? { ...row, category: body.category ?? null, traceability_flag: Boolean(body.traceability_flag) } : row,
        ),
      );
      notifyOk(t(okKey));
    } catch (err) {
      notifyCaught(opKey, err);
    } finally {
      setSavingId("");
    }
  }

  const saveCategory = (item: ProductItem, value: string) =>
    saveProduct(item, { category: value.trim() || null }, "op.saveProductCategory", "msg.productCategorySaved");

  // A product traced one by one (e.g. frozen fish while frozen fries are not): label photo at reception.
  const saveTraceability = (item: ProductItem, value: boolean) =>
    saveProduct(item, { traceability_flag: value }, "op.saveProductTraceability", "msg.productTraceabilitySaved");

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    const supplierId = draft.supplier || supplierFilter;
    if (!supplierId) {
      notifyWarn(t("suppliers.selectSupplierNotice"));
      return;
    }
    if (!draft.name.trim()) {
      notifyWarn(t("suppliers.enterProductName"));
      return;
    }
    try {
      const res = await apiFetch(`/suppliers/${encodeURIComponent(supplierId)}/products/`, {
        method: "POST",
        body: JSON.stringify({
          name: draft.name.trim(),
          supplier_sku: draft.sku.trim() || null,
          uom: draft.uom,
          pack_qty: draft.packQty.trim() || null,
          category: draft.category || null,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.createSupplierProduct", body);
        return;
      }
      notifyOk(t("suppliers.productCreated"));
      setDraft((prev) => ({ ...prev, name: "", sku: "", uom: "kg", packQty: "", category: "" }));
      onProductCreated();
      await load();
    } catch (err) {
      notifyCaught("op.createSupplierProduct", err);
    }
  }

  return (
    <section className="panel">
      <div className="library-header">
        <div>
          <h2 className="section-title">{t("products.title")}</h2>
          <p className="muted">{t("products.desc")}</p>
        </div>
        <div className="library-actions">
          <select value={supplierFilter} onChange={(e) => setSupplierFilter(e.target.value)}>
            <option value="">{t("products.allSuppliers")}</option>
            {suppliers.map((supplier) => (
              <option key={supplier.id} value={supplier.id}>
                {supplier.name}
              </option>
            ))}
          </select>
          <select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
            <option value="">{t("products.allCategories")}</option>
            <option value={NO_CATEGORY}>{t("products.noCategory", { count: uncategorized })}</option>
            {PRODUCT_CATEGORY_OPTIONS.filter(Boolean).map((value) => (
              <option key={value} value={value}>
                {productCategoryLabel(t, value)}
              </option>
            ))}
          </select>
          <input
            className="input"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("products.searchPlaceholder")}
          />
          <button type="button" className="btn btn-outline" onClick={() => void load()}>
            {t("suppliers.refreshList")}
          </button>
          <button type="button" className="btn btn-outline" onClick={() => setShowCreate((value) => !value)}>
            {t(showCreate ? "products.closeCreate" : "products.openCreate")}
          </button>
        </div>
      </div>

      {showCreate ? (
        <form className="products-create" onSubmit={onCreate}>
          <label>
            {t("suppliers.productFormSupplier")}
            <select
              value={draft.supplier || supplierFilter}
              onChange={(e) => setDraft((prev) => ({ ...prev, supplier: e.target.value }))}
            >
              <option value="">{t("suppliers.selectSupplierOption")}</option>
              {suppliers.map((supplier) => (
                <option key={supplier.id} value={supplier.id}>
                  {supplier.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("suppliers.productFormName")}
            <input value={draft.name} onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value }))} />
          </label>
          <label>
            {t("suppliers.productFormSku")}
            <input value={draft.sku} onChange={(e) => setDraft((prev) => ({ ...prev, sku: e.target.value }))} />
          </label>
          <label>
            {t("suppliers.productFormUom")}
            <select value={draft.uom} onChange={(e) => setDraft((prev) => ({ ...prev, uom: e.target.value }))}>
              {UOM_OPTIONS.map((uom) => (
                <option key={uom} value={uom}>
                  {uom}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("suppliers.productFormPackQty")}
            <input
              value={draft.packQty}
              onChange={(e) => setDraft((prev) => ({ ...prev, packQty: e.target.value }))}
              placeholder={t("suppliers.productFormPackQtyPlaceholder")}
            />
          </label>
          <label>
            {t("suppliers.productFormCategory")}
            <select value={draft.category} onChange={(e) => setDraft((prev) => ({ ...prev, category: e.target.value }))}>
              {categoryOptions("-")}
            </select>
          </label>
          <button type="submit">{t("suppliers.productFormCreate")}</button>
        </form>
      ) : null}

      <p className="muted">
        {t("products.count", { shown: visible.length, total: products.length })}
        {uncategorized ? ` · ${t("products.uncategorizedHint", { count: uncategorized })}` : ""}
      </p>
      {selected.size ? (
        <div className="products-bulk">
          <strong>{t("products.selected", { count: selected.size })}</strong>
          <select value={bulkCategory} onChange={(e) => setBulkCategory(e.target.value)} aria-label={t("suppliers.tableCategory")}>
            {categoryOptions(t("products.bulkNone"))}
          </select>
          <button type="button" className="btn btn-primary" disabled={bulkSaving} onClick={() => void applyBulkCategory()}>
            {bulkSaving ? "..." : t("products.bulkApply")}
          </button>
          <button type="button" className="btn btn-outline" onClick={() => setSelected(new Set())}>
            {t("products.bulkClear")}
          </button>
        </div>
      ) : null}
      <div className="sheet-wrap">
        <table className="sheet-table table-cards">
          <thead>
            <tr>
              <th className="products-check">
                <input type="checkbox" checked={allVisibleSelected} onChange={toggleVisible} aria-label={t("products.selectVisible")} />
              </th>
              <th>{t("products.colSupplier")}</th>
              <th>{t("suppliers.tableSku")}</th>
              <th>{t("suppliers.tableProduct")}</th>
              <th>{t("suppliers.tableUom")}</th>
              <th>{t("suppliers.tableCategory")}</th>
              <th title={t("products.traceabilityHelp")}>{t("products.colTraceability")}</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={7}>{t("suppliers.loadingProducts")}</td>
              </tr>
            ) : visible.length === 0 ? (
              <tr>
                <td colSpan={7}>{t("suppliers.emptyProducts")}</td>
              </tr>
            ) : (
              visible.map((item) => (
                <tr key={item.id} className={item.active ? undefined : "muted"}>
                  <td className="products-check card-select">
                    <input type="checkbox" checked={selected.has(item.id)} onChange={() => toggle(item.id)} aria-label={item.name} />
                  </td>
                  <td data-label={t("products.colSupplier")}>{item.supplier_name ?? "-"}</td>
                  <td data-label={t("suppliers.tableSku")}>{item.supplier_sku || "-"}</td>
                  <td className="card-title">{item.name}</td>
                  <td data-label={t("suppliers.tableUom")}>{item.uom || "-"}</td>
                  <td data-label={t("suppliers.tableCategory")}>
                    <div className="supplier-product-category-edit">
                      <select
                        value={item.category ?? ""}
                        disabled={savingId === item.id}
                        onChange={(e) => void saveCategory(item, e.target.value)}
                      >
                        {categoryOptions("-")}
                      </select>
                      {savingId === item.id ? <span className="muted">...</span> : null}
                    </div>
                  </td>
                  <td className="products-check" data-label={t("products.colTraceability")}>
                    <input
                      type="checkbox"
                      checked={item.traceability_flag}
                      disabled={savingId === item.id}
                      onChange={(e) => void saveTraceability(item, e.target.checked)}
                      aria-label={t("products.colTraceability")}
                    />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
