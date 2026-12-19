import { FormEvent, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";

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
  t: Translate;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

/**
 * Suppliers: list and search, creation, deletion and code rules (prefixes removed from supplier codes
 * when reading documents). Their products are on the purchased products page.
 */
export function SuppliersWorkspace({
  suppliers,
  onSuppliersChanged,
  onSupplierUpdated,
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

  const filteredSuppliers = useMemo(() => {
    const q = supplierSearchText.trim().toLowerCase();
    if (!q) return suppliers;
    return suppliers.filter((supplier) => supplier.name.toLowerCase().includes(q));
  }, [suppliers, supplierSearchText]);

  const selectedSupplier = useMemo(
    () => suppliers.find((supplier) => supplier.id === selectedSupplierId) ?? null,
    [suppliers, selectedSupplierId],
  );

  // Customer numbers learned from documents (see backend supplier_memory): shown, read-only.
  const customerNumbers = useMemo(() => {
    const raw = selectedSupplier?.metadata?.customer_numbers;
    return Array.isArray(raw) ? raw.map((value) => String(value)) : [];
  }, [selectedSupplier]);

  // Names read on documents and recorded with this supplier (e.g. a brand): shown, read-only.
  const nameAliases = useMemo(() => {
    const raw = selectedSupplier?.metadata?.name_aliases;
    return Array.isArray(raw) ? raw.map((value) => String(value)) : [];
  }, [selectedSupplier]);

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
                  onClick={() => setSelectedSupplierId(supplier.id)}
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
          </div>
        </div>
        {selectedSupplier ? (
          <>
            <p className="muted">
              {customerNumbers.length
                ? t("suppliers.customerNumbers", { list: customerNumbers.join(", ") })
                : t("suppliers.customerNumbersNone")}
            </p>
            {nameAliases.length ? (
              <p className="muted">{t("suppliers.nameAliases", { list: nameAliases.join(", ") })}</p>
            ) : null}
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
          </>
        ) : (
          <p className="muted">{t("suppliers.selectSupplierHint")}</p>
        )}
      </section>
    </>
  );
}
