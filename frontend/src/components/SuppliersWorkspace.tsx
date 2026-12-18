import { FormEvent, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { PRODUCT_CATEGORY_OPTIONS } from "../lib/categories";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export type SupplierItem = {
  id: string;
  name: string;
  vat_number: string | null;
  metadata?: Record<string, unknown> | null;
};

type Props = {
  /** Suppliers of the organization, loaded by App (also used by the purchases pages). */
  suppliers: SupplierItem[];
  /** Reload the list (after a creation, or the "refresh" button). */
  onSuppliersChanged: () => Promise<void>;
  /** One supplier changed (code rules saved). */
  onSupplierUpdated: (supplier: SupplierItem) => void;
  /** A product was created: product suggestions elsewhere are reloaded. */
  onProductCreated: () => void;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

/**
 * Suppliers: list and search, creation, code rules (prefixes removed from supplier codes when reading
 * documents) and the supplier's products with their category.
 */
export function SuppliersWorkspace({
  suppliers,
  onSuppliersChanged,
  onSupplierUpdated,
  onProductCreated,
  t,
  notifyOk,
  notifyWarn,
  notifyFailure,
  notifyCaught,
}: Props) {
  const [newSupplierName, setNewSupplierName] = useState("");
  const [supplierSearchText, setSupplierSearchText] = useState("");
  const [selectedSupplierId, setSelectedSupplierId] = useState("");
  const [supplierRulePrefixesInput, setSupplierRulePrefixesInput] = useState("");
  const [supplierRuleExampleInput, setSupplierRuleExampleInput] = useState("P 35302");
  const [newSupplierProductSupplierId, setNewSupplierProductSupplierId] = useState("");
  const [newSupplierProductName, setNewSupplierProductName] = useState("");
  const [newSupplierProductSku, setNewSupplierProductSku] = useState("");
  const [newSupplierProductUom, setNewSupplierProductUom] = useState("kg");
  const [newSupplierProductPackQty, setNewSupplierProductPackQty] = useState("");
  const [newSupplierProductCategory, setNewSupplierProductCategory] = useState("");
  const [supplierProducts, setSupplierProducts] = useState<Array<Record<string, unknown>>>([]);
  const [isSupplierProductsLoading, setIsSupplierProductsLoading] = useState(false);
  const [supplierProductCategoryDrafts, setSupplierProductCategoryDrafts] = useState<Record<string, string>>({});
  const [savingSupplierProductId, setSavingSupplierProductId] = useState("");

  useEffect(() => {
    void loadSupplierProductsForSupplier(newSupplierProductSupplierId);
    // Reload when another supplier is chosen; the loader reads the current state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [newSupplierProductSupplierId]);

  async function onCreateSupplier(e: FormEvent) {
    e.preventDefault();
    if (!newSupplierName.trim()) return;

    const res = await apiFetch("/suppliers/", {
      method: "POST",
      body: JSON.stringify({ name: newSupplierName.trim(), metadata: { source: "front-office" } }),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.createSupplier", body);
      return;
    }
    setNewSupplierName("");
    notifyOk(t("notice.supplierCreated", { name: body.name }));
    await onSuppliersChanged();
  }

  const [isDeletingSupplier, setIsDeletingSupplier] = useState(false);

  async function onDeleteSupplier() {
    if (!selectedSupplier) return;
    const supplier = selectedSupplier;
    if (!window.confirm(t("suppliers.deleteConfirm", { name: supplier.name }))) return;
    setIsDeletingSupplier(true);
    try {
      const res = await apiFetch(`/suppliers/${encodeURIComponent(supplier.id)}/`, { method: "DELETE" });
      const body = await res.json().catch(() => ({}));
      if (res.status === 409 && body?.code === "supplier_in_use") {
        notifyWarn(
          t("suppliers.deleteInUse", {
            name: supplier.name,
            invoices: Number(body.invoices ?? 0),
            receipts: Number(body.goods_receipts ?? 0),
          }),
        );
        return;
      }
      if (!res.ok) {
        notifyFailure("op.deleteSupplier", body);
        return;
      }
      setSelectedSupplierId("");
      if (newSupplierProductSupplierId === supplier.id) setNewSupplierProductSupplierId("");
      notifyOk(t("suppliers.deleted", { name: supplier.name, products: Number(body.deleted_products ?? 0) }));
      await onSuppliersChanged();
    } catch (err) {
      notifyCaught("op.deleteSupplier", err);
    } finally {
      setIsDeletingSupplier(false);
    }
  }

  async function onSaveSupplierRules(e: FormEvent) {
    e.preventDefault();
    if (!selectedSupplier) {
      notifyWarn(t("suppliers.selectSupplierNotice"));
      return;
    }
    const existingMetadata = selectedSupplier.metadata && typeof selectedSupplier.metadata === "object"
      ? selectedSupplier.metadata
      : {};
    const existingRules = existingMetadata.integration_rules && typeof existingMetadata.integration_rules === "object"
      ? existingMetadata.integration_rules as Record<string, unknown>
      : {};
    const nextRules: Record<string, unknown> = { ...existingRules };
    if (normalizedSupplierRulePrefixes.length) {
      nextRules.strip_supplier_code_prefixes = normalizedSupplierRulePrefixes;
    } else {
      delete nextRules.strip_supplier_code_prefixes;
    }
    const nextMetadata: Record<string, unknown> = { ...existingMetadata };
    if (Object.keys(nextRules).length) {
      nextMetadata.integration_rules = nextRules;
    } else {
      delete nextMetadata.integration_rules;
    }
    const res = await apiFetch(`/suppliers/${encodeURIComponent(selectedSupplier.id)}/`, {
      method: "PATCH",
      body: JSON.stringify({ metadata: nextMetadata }),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.saveSupplierRules", body);
      return;
    }
    onSupplierUpdated(body as SupplierItem);
    notifyOk(t("suppliers.rulesSaved", { name: selectedSupplier.name }));
  }

  async function onCreateSupplierProduct(e: FormEvent) {
    e.preventDefault();
    const supplierId = newSupplierProductSupplierId.trim();
    const name = newSupplierProductName.trim();
    if (!supplierId) {
      notifyWarn(t("suppliers.selectSupplierNotice"));
      return;
    }
    if (!name) {
      notifyWarn(t("suppliers.enterProductName"));
      return;
    }
    const payload: Record<string, unknown> = {
      name,
      supplier_sku: newSupplierProductSku.trim() || null,
      uom: newSupplierProductUom,
      pack_qty: newSupplierProductPackQty.trim() || null,
      category: newSupplierProductCategory.trim() || null,
    };
    const res = await apiFetch(`/suppliers/${encodeURIComponent(supplierId)}/products/`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.createSupplierProduct", body);
      return;
    }
    notifyOk(t("suppliers.productCreated"));
    setNewSupplierProductName("");
    setNewSupplierProductSku("");
    setNewSupplierProductUom("kg");
    setNewSupplierProductPackQty("");
    setNewSupplierProductCategory("");
    onProductCreated();
    await loadSupplierProductsForSupplier(supplierId);
  }

  async function loadSupplierProductsForSupplier(supplierId: string) {
    if (!supplierId) {
      setSupplierProducts([]);
      setSupplierProductCategoryDrafts({});
      return;
    }
    setIsSupplierProductsLoading(true);
    try {
      const res = await apiFetch(`/suppliers/${encodeURIComponent(supplierId)}/products/`);
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.loadSupplierProducts", body);
        return;
      }
      const items = Array.isArray(body) ? body : [];
      setSupplierProducts(items);
      setSupplierProductCategoryDrafts(
        items.reduce<Record<string, string>>((acc, item) => {
          const id = String((item as Record<string, unknown>).id ?? "").trim();
          if (id) {
            acc[id] = String((item as Record<string, unknown>).category ?? "").trim();
          }
          return acc;
        }, {})
      );
    } catch (err) {
      notifyCaught("op.loadSupplierProducts", err);
    } finally {
      setIsSupplierProductsLoading(false);
    }
  }

  async function onSaveSupplierProductCategory(supplierId: string, productId: string, nextCategoryOverride?: string | null) {
    const nextCategory = (nextCategoryOverride !== undefined
      ? String(nextCategoryOverride ?? "").trim()
      : String(supplierProductCategoryDrafts[productId] ?? "").trim()) || null;
    setSavingSupplierProductId(productId);
    try {
      const res = await apiFetch(`/suppliers/${encodeURIComponent(supplierId)}/products/${encodeURIComponent(productId)}/`, {
        method: "PATCH",
        body: JSON.stringify({ category: nextCategory }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveProductCategory", body);
        return;
      }
      setSupplierProducts((prev) =>
        prev.map((item) =>
          String(item.id ?? "") === productId
            ? {
                ...item,
                category: body.category ?? null,
              }
            : item
        )
      );
      setSupplierProductCategoryDrafts((prev) => ({
        ...prev,
        [productId]: String(body.category ?? "").trim(),
      }));
      notifyOk(t("msg.productCategorySaved"));
    } catch (err) {
      notifyCaught("op.saveProductCategory", err);
    } finally {
      setSavingSupplierProductId("");
    }
  }

  function onSupplierProductCategoryDraftChange(supplierId: string, productId: string, value: string) {
    setSupplierProductCategoryDrafts((prev) => ({
      ...prev,
      [productId]: value,
    }));
    if (!supplierId.trim() || !productId.trim()) return;
    void onSaveSupplierProductCategory(supplierId, productId, value);
  }

  const filteredSuppliers = useMemo(() => {
    const q = supplierSearchText.trim().toLowerCase();
    if (!q) return suppliers;
    return suppliers.filter((supplier) => supplier.name.toLowerCase().includes(q));
  }, [suppliers, supplierSearchText]);

  const selectedSupplier = useMemo(
    () => suppliers.find((supplier) => supplier.id === selectedSupplierId) ?? null,
    [suppliers, selectedSupplierId],
  );

  const normalizedSupplierRulePrefixes = useMemo(
    () =>
      supplierRulePrefixesInput
        .split(",")
        .map((value) => value.trim())
        .filter(Boolean),
    [supplierRulePrefixesInput],
  );

  const normalizedSupplierRuleExample = useMemo(() => {
    let value = supplierRuleExampleInput.trim();
    for (const prefix of normalizedSupplierRulePrefixes) {
      if (value.toUpperCase().startsWith(prefix.toUpperCase())) {
        value = value.slice(prefix.length).trimStart();
      }
    }
    return value || "-";
  }, [normalizedSupplierRulePrefixes, supplierRuleExampleInput]);

  useEffect(() => {
    const metadata = selectedSupplier?.metadata;
    const integrationRules = metadata && typeof metadata === "object"
      ? (metadata.integration_rules as Record<string, unknown> | undefined)
      : undefined;
    const prefixes = Array.isArray(integrationRules?.strip_supplier_code_prefixes)
      ? integrationRules.strip_supplier_code_prefixes
          .map((value) => String(value ?? "").trim())
          .filter(Boolean)
      : [];
    setSupplierRulePrefixesInput(prefixes.join(", "));
  }, [selectedSupplier]);

  return (
    <>
      <section className="panel">
        <div className="library-header">
          <div>
            <h2 className="section-title">{t("suppliers.sectionTitle")}</h2>
            <p className="muted">{t("suppliers.sectionDesc")}</p>
          </div>
          <div className="library-actions">
            <input
              className="input"
              value={supplierSearchText}
              onChange={(e) => setSupplierSearchText(e.target.value)}
              placeholder={t("suppliers.searchPlaceholder")}
            />
            <button type="button" className="btn btn-outline" onClick={() => void onSuppliersChanged()}>
              {t("suppliers.refreshList")}
            </button>
          </div>
        </div>
        <form className="supplier-add supplier-add--simple" onSubmit={onCreateSupplier}>
          <input
            className="input"
            value={newSupplierName}
            onChange={(e) => setNewSupplierName(e.target.value)}
            placeholder={t("suppliers.namePlaceholder")}
          />
          <button type="submit" className="btn btn-primary">
            {t("suppliers.addSupplier")}
          </button>
        </form>
        <div className="supplier-list">
          {filteredSuppliers.length === 0 ? (
            <div className="library-empty">{t("suppliers.empty")}</div>
          ) : (
            filteredSuppliers.map((supplier) => (
              <div key={supplier.id} className="supplier-card">
                <button
                  className="supplier-card-content"
                  type="button"
                  onClick={() => {
                    setSelectedSupplierId(supplier.id);
                    setNewSupplierProductSupplierId(supplier.id);
                  }}
                >
                  <div className="supplier-title">{supplier.name}</div>
                  <div className="supplier-meta">
                    {supplier.vat_number
                      ? t("suppliers.vatValue", { value: supplier.vat_number })
                      : t("suppliers.vatMissing")}
                  </div>
                </button>
              </div>
            ))
          )}
        </div>
      </section>
      <section className="panel">
        <div className="library-header">
          <div>
            <h2 className="section-title">
              {selectedSupplierId ? t("suppliers.detailTitle") : t("suppliers.selectSupplierTitle")}
            </h2>
            <p className="muted">
              {selectedSupplierId ? t("suppliers.detailDesc") : t("suppliers.selectSupplierDesc")}
            </p>
          </div>
          <div className="library-actions">
            {selectedSupplierId ? (
              <button type="button" className="danger-btn" onClick={() => void onDeleteSupplier()} disabled={isDeletingSupplier}>
                {isDeletingSupplier ? t("action.loading") : t("suppliers.delete")}
              </button>
            ) : null}
            <button type="button" className="btn btn-outline" disabled>
              {t("suppliers.syncPreview")}
            </button>
          </div>
        </div>
        {selectedSupplierId ? (
          <>
            <section className="panel" style={{ marginBottom: 16 }}>
              <h3 className="section-title">{t("suppliers.rulesTitle")}</h3>
              <p className="muted">{t("suppliers.rulesDesc")}</p>
              <form onSubmit={onSaveSupplierRules}>
                <label>{t("suppliers.ruleStripPrefixes")}</label>
                <input
                  value={supplierRulePrefixesInput}
                  onChange={(e) => setSupplierRulePrefixesInput(e.target.value)}
                  placeholder={t("suppliers.ruleStripPrefixesPlaceholder")}
                />
                <div className="muted" style={{ marginTop: 6 }}>
                  {t("suppliers.ruleStripPrefixesHelp")}
                </div>
                <label style={{ marginTop: 12 }}>{t("suppliers.ruleExample")}</label>
                <input
                  value={supplierRuleExampleInput}
                  onChange={(e) => setSupplierRuleExampleInput(e.target.value)}
                  placeholder="P 35302"
                />
                <div className="muted" style={{ marginTop: 6 }}>
                  {t("suppliers.rulePreview", {
                    input: supplierRuleExampleInput.trim() || "-",
                    output: normalizedSupplierRuleExample,
                  })}
                </div>
                <button type="submit">{t("suppliers.rulesSave")}</button>
              </form>
            </section>
            <form onSubmit={onCreateSupplierProduct}>
              <label>{t("suppliers.productFormSupplier")}</label>
              <select value={newSupplierProductSupplierId} onChange={(e) => setNewSupplierProductSupplierId(e.target.value)}>
                <option value="">{t("suppliers.selectSupplierOption")}</option>
                {suppliers.map((supplier) => (
                  <option key={supplier.id} value={supplier.id}>
                    {supplier.name}
                  </option>
                ))}
              </select>
              <label>{t("suppliers.productFormName")}</label>
              <input value={newSupplierProductName} onChange={(e) => setNewSupplierProductName(e.target.value)} />
              <label>{t("suppliers.productFormSku")}</label>
              <input value={newSupplierProductSku} onChange={(e) => setNewSupplierProductSku(e.target.value)} />
              <label>{t("suppliers.productFormUom")}</label>
              <select value={newSupplierProductUom} onChange={(e) => setNewSupplierProductUom(e.target.value)}>
                <option value="kg">kg</option>
                <option value="g">g</option>
                <option value="l">l</option>
                <option value="ml">ml</option>
                <option value="cl">cl</option>
                <option value="pc">pc</option>
              </select>
              <label>{t("suppliers.productFormPackQty")}</label>
              <input value={newSupplierProductPackQty} onChange={(e) => setNewSupplierProductPackQty(e.target.value)} placeholder={t("suppliers.productFormPackQtyPlaceholder")} />
              <label>{t("suppliers.productFormCategory")}</label>
              <input value={newSupplierProductCategory} onChange={(e) => setNewSupplierProductCategory(e.target.value)} />
              <button type="submit">{t("suppliers.productFormCreate")}</button>
            </form>
            <div className="sheet-wrap">
              <table className="sheet-table">
                <thead>
                  <tr>
                    <th>{t("suppliers.tableProduct")}</th>
                    <th>{t("suppliers.tableSku")}</th>
                    <th>{t("suppliers.tableUom")}</th>
                    <th>{t("suppliers.tableCategory")}</th>
                    <th>{t("suppliers.tableActive")}</th>
                  </tr>
                </thead>
                <tbody>
                  {isSupplierProductsLoading ? (
                    <tr>
                      <td colSpan={5}>{t("suppliers.loadingProducts")}</td>
                    </tr>
                  ) : supplierProducts.length === 0 ? (
                    <tr>
                      <td colSpan={5}>{t("suppliers.emptyProducts")}</td>
                    </tr>
                  ) : (
                    supplierProducts.map((item, idx) => (
                      <tr key={`sp-${idx}`}>
                        <td>{String(item.name ?? "-")}</td>
                        <td>{String(item.supplier_sku ?? "-")}</td>
                        <td>{String(item.uom ?? "-")}</td>
                        <td>
                          <div className="supplier-product-category-edit">
                            <select
                              value={supplierProductCategoryDrafts[String(item.id ?? "")] ?? String(item.category ?? "")}
                              disabled={savingSupplierProductId === String(item.id ?? "")}
                              onChange={(e) =>
                                onSupplierProductCategoryDraftChange(
                                  newSupplierProductSupplierId,
                                  String(item.id ?? ""),
                                  e.target.value,
                                )
                              }
                            >
                              {PRODUCT_CATEGORY_OPTIONS.map((value) => (
                                <option key={value || "empty"} value={value}>
                                  {value || "-"}
                                </option>
                              ))}
                            </select>
                            {savingSupplierProductId === String(item.id ?? "") ? <span className="muted">...</span> : null}
                          </div>
                        </td>
                        <td>{String(item.active ?? "-")}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="muted">{t("suppliers.selectSupplierHint")}</p>
        )}
      </section>
    </>
  );
}
