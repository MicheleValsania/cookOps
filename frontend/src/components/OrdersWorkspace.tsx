import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { Lang } from "../i18n";
import { changeRangeEnd, changeRangeStart, listIsoDatesBetween, localIsoDate } from "../lib/dates";
import type { MenuSpace } from "../lib/menu";
import { asNumber, formatDisplayNumber } from "../lib/numbers";
import { printHtml, tableHtml } from "../lib/print";
import { SupplierOrderBoard } from "./SupplierOrderBoard";

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type ChecklistView = "supplier" | "recipe" | "sector";
type QuantityMode = "with_qty" | "ingredients_only";

type Props = {
  t: Translate;
  lang: Lang;
  siteId: string;
  siteName: string;
  sites: Array<{ id: string; name: string }>;
  /** Menu spaces of «Recettes et cartes» (all, for the sections) and the enabled ones, in order. */
  menuSpaces: MenuSpace[];
  enabledSpaces: MenuSpace[];
  /** Reloads the menu of a day before the list is computed; false when it failed. */
  reloadMenu: (siteId: string, date: string) => Promise<boolean>;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyError: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

/**
 * «Commandes»: ingredients needed by the menus of a period, by supplier, by sector or by recipe, with order
 * cards to print. Moved out of App.tsx without changing what it does; its state starts afresh each time the
 * page opens (App used to reset it when leaving the page).
 */
export function OrdersWorkspace({
  t,
  lang,
  siteId,
  siteName,
  sites,
  menuSpaces,
  enabledSpaces,
  reloadMenu,
  notifyOk,
  notifyWarn,
  notifyError,
  notifyFailure,
  notifyCaught,
}: Props) {
  const [comandaDateFrom, setComandaDateFrom] = useState(localIsoDate());
  const [comandaDateTo, setComandaDateTo] = useState(localIsoDate());
  const [ingredientsView, setIngredientsView] = useState<ChecklistView>("supplier");
  const [quantityMode, setQuantityMode] = useState<QuantityMode>("with_qty");
  const [ingredientsRows, setIngredientsRows] = useState<Array<Record<string, unknown>>>([]);
  const [ingredientWarnings, setIngredientWarnings] = useState<string[]>([]);
  const [selectedComandaSpaces, setSelectedComandaSpaces] = useState<string[]>([]);
  const [selectedComandaSections, setSelectedComandaSections] = useState<string[]>([]);
  const [recipeDerivedSections, setRecipeDerivedSections] = useState<string[]>([]);
  const [supplierSearch, setSupplierSearch] = useState("");
  const [sectorSearch, setSectorSearch] = useState("");
  const [recipeSearch, setRecipeSearch] = useState("");
  const [isChecklistLoading, setIsChecklistLoading] = useState(false);

  const availableComandaSpaces = useMemo(
    () => enabledSpaces.map((space) => ({ id: space.id, label: space.label })),
    [enabledSpaces]
  );
  const availableComandaSections = useMemo(() => {
    const found = new Set<string>();
    menuSpaces.forEach((space) => {
      space.entries.forEach((entry) => {
        const normalized = String(entry.recipe_category || entry.section || "").trim();
        if (normalized) {
          found.add(normalized);
        }
      });
    });
    recipeDerivedSections.forEach((section) => {
      const normalized = section.trim();
      if (normalized) found.add(normalized);
    });
    return Array.from(found).sort((a, b) => a.localeCompare(b));
  }, [menuSpaces, recipeDerivedSections]);


  useEffect(() => {
    if (availableComandaSpaces.length === 0) {
      setSelectedComandaSpaces([]);
      return;
    }
    setSelectedComandaSpaces((prev) => {
      const validIds = new Set(availableComandaSpaces.map((space) => space.id));
      if (prev.length === 0) {
        return availableComandaSpaces.map((space) => space.id);
      }
      const next = prev.filter((id) => validIds.has(id));
      return next.length > 0 ? next : availableComandaSpaces.map((space) => space.id);
    });
  }, [availableComandaSpaces]);

  useEffect(() => {
    if (availableComandaSections.length === 0) {
      setSelectedComandaSections([]);
      return;
    }
    setSelectedComandaSections((prev) => {
      const valid = new Set(availableComandaSections);
      if (prev.length === 0) {
        return [...availableComandaSections];
      }
      const next = prev.filter((section) => valid.has(section));
      return next.length > 0 ? next : [...availableComandaSections];
    });
  }, [availableComandaSections]);


  useEffect(() => {
    setIngredientsRows([]);
    setIngredientWarnings([]);
    setRecipeDerivedSections([]);
  }, [siteId]);

  useEffect(() => {
    if (!siteId) return;
    if (ingredientsRows.length === 0) return;
    void loadIngredientsChecklist(ingredientsView);
    // Recomputed when the view or the quantity mode changes, as before the move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ingredientsView, quantityMode]);

  async function loadIngredientsChecklist(view: ChecklistView) {
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!comandaDateFrom || !comandaDateTo) {
      notifyWarn(t("validation.selectValidDateRange"));
      return;
    }
    const dates = listIsoDatesBetween(comandaDateFrom, comandaDateTo);
    if (dates.length === 0) {
      notifyWarn(t("validation.invalidDateRange"));
      return;
    }
    if (dates.length > 62) {
      notifyWarn(t("validation.dateRangeTooWide"));
      return;
    }
    setIsChecklistLoading(true);
    try {
      const warnings: string[] = [];
      const recipeRows: Array<Record<string, unknown>> = [];
      for (const day of dates) {
        const res = await apiFetch(
          `/servizio/ingredients?site=${encodeURIComponent(siteId)}&date=${encodeURIComponent(day)}&view=recipe`
        );
        const body = await res.json();
        if (!res.ok) {
          notifyFailure("op.loadChecklist", `${day}: ${body.detail ?? JSON.stringify(body)}`);
          setIngredientsRows([]);
          setIngredientWarnings([]);
          return;
        }
        const dayWarnings: unknown[] = Array.isArray(body.warnings) ? body.warnings : [];
        dayWarnings.forEach((warning: unknown) => warnings.push(`[${day}] ${String(warning)}`));
        const rows = Array.isArray(body.rows) ? body.rows : [];
        rows.forEach((row: unknown) => {
          const recipeRow = row as Record<string, unknown>;
          recipeRows.push({ ...recipeRow, service_date: day });
        });
      }

      const derivedSections = new Set<string>();
      recipeRows.forEach((row) => {
        const baseSection = String(row.section ?? row.recipe_category ?? "").trim();
        if (baseSection) derivedSections.add(baseSection);
        const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
        ingredients.forEach((raw) => {
          const ing = raw as Record<string, unknown>;
          const srcCategory = String(ing.source_recipe_category ?? "").trim();
          if (srcCategory) derivedSections.add(srcCategory);
        });
      });
      setRecipeDerivedSections(Array.from(derivedSections).sort((a, b) => a.localeCompare(b)));

      const selectedSpacesSet = new Set(selectedComandaSpaces);
      const selectedSectionsSet = new Set(selectedComandaSections);
      const filteredRecipeRows = recipeRows.filter((row) => {
        const rowSpace = String(row.space ?? "");
        const rowSection = String(row.section ?? row.recipe_category ?? "").trim();
        const ingredientSections = new Set<string>();
        if (rowSection) ingredientSections.add(rowSection);
        const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
        ingredients.forEach((raw) => {
          const ing = raw as Record<string, unknown>;
          const srcCategory = String(ing.source_recipe_category ?? "").trim();
          if (srcCategory) ingredientSections.add(srcCategory);
        });
        const passSpace = selectedComandaSpaces.length === 0 || selectedSpacesSet.has(rowSpace);
        const passSection =
          selectedComandaSections.length === 0 ||
          (ingredientSections.size === 0
            ? selectedSectionsSet.has(t("label.noSection"))
            : Array.from(ingredientSections).some((section) => selectedSectionsSet.has(section)));
        return passSpace && passSection;
      });

      let nextRows: Array<Record<string, unknown>> = [];
      if (view === "recipe") {
        nextRows = filteredRecipeRows.map((row) => {
          const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
          if (quantityMode === "with_qty") return row;
          const dedup = new Map<string, Record<string, unknown>>();
          ingredients.forEach((raw) => {
            const ing = raw as Record<string, unknown>;
            const ingredient = String(ing.ingredient ?? "").trim();
            const supplier = String(ing.supplier ?? "").trim();
            const supplierCode = String(ing.supplier_code ?? "").trim();
            const key = `${supplier}|${supplierCode}|${ingredient}`;
            if (!dedup.has(key)) {
              dedup.set(key, {
                ingredient,
                supplier,
                supplier_code: supplierCode,
                unit: "",
                qty_total: "",
                source_type: ing.source_type ?? "direct",
                source_recipe_title: ing.source_recipe_title ?? null,
              });
            }
          });
          return { ...row, ingredients: Array.from(dedup.values()) };
        });
      } else if (view === "supplier") {
        const aggregate = new Map<string, Record<string, unknown>>();
        filteredRecipeRows.forEach((row) => {
          const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
          ingredients.forEach((raw) => {
            const ing = raw as Record<string, unknown>;
            const supplier = String(ing.supplier ?? t("label.noSupplier"));
            const supplierCode = String(ing.supplier_code ?? "").trim();
            const ingredient = String(ing.ingredient ?? "");
            const unit = String(ing.unit ?? "");
            const sourceType = String(ing.source_type ?? "direct");
            const sourceRecipeTitle = String(ing.source_recipe_title ?? "");
            const key =
              quantityMode === "with_qty"
                ? `${supplier}|${supplierCode}|${ingredient}|${unit}|${sourceType}|${sourceRecipeTitle}`
                : `${supplier}|${supplierCode}|${ingredient}|${sourceType}|${sourceRecipeTitle}`;
            if (!aggregate.has(key)) {
              aggregate.set(key, {
                supplier,
                supplier_code: supplierCode,
                ingredient,
                unit: quantityMode === "with_qty" ? unit : "",
                qty_total: 0,
                product_id: ing.product_id ?? null,
                supplier_id: ing.supplier_id ?? null,
                to_check: Boolean(ing.to_check),
                reason: ing.reason_label ?? ing.reason ?? null,
                source_type: sourceType,
                source_recipe_title: sourceRecipeTitle || null,
              });
            }
            if (quantityMode === "with_qty") {
              const current = aggregate.get(key)!;
              current.qty_total = asNumber(current.qty_total) + asNumber(ing.qty_total);
            }
          });
        });
        nextRows = Array.from(aggregate.values()).map((row) => ({
          ...row,
          qty_total: quantityMode === "with_qty" ? asNumber(row.qty_total).toFixed(3) : "",
        }));
      } else {
        const aggregate = new Map<string, Record<string, unknown>>();
        filteredRecipeRows.forEach((row) => {
          const section = String(row.section ?? row.recipe_category ?? "").trim() || t("label.noSection");
          const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
          ingredients.forEach((raw) => {
            const ing = raw as Record<string, unknown>;
            const ingredient = String(ing.ingredient ?? "");
            const supplier = String(ing.supplier ?? t("label.noSupplier"));
            const supplierCode = String(ing.supplier_code ?? "").trim();
            const nestedCategory = String(ing.source_recipe_category ?? "").trim();
            const unit = String(ing.unit ?? "");
            const sectorKey = nestedCategory || section;
            const key =
              quantityMode === "with_qty"
                ? `${sectorKey}|${ingredient}|${supplier}|${supplierCode}|${unit}`
                : `${sectorKey}|${ingredient}|${supplier}|${supplierCode}`;
            if (!aggregate.has(key)) {
              aggregate.set(key, {
                section: sectorKey,
                ingredient,
                supplier,
                supplier_code: supplierCode,
                unit: quantityMode === "with_qty" ? unit : "",
                qty_total: 0,
              });
            }
            if (quantityMode === "with_qty") {
              const current = aggregate.get(key)!;
              current.qty_total = asNumber(current.qty_total) + asNumber(ing.qty_total);
            }
          });
        });
        nextRows = Array.from(aggregate.values())
          .sort((a, b) => String(a.section ?? "").localeCompare(String(b.section ?? "")))
          .map((row) => ({
            ...row,
            qty_total: quantityMode === "with_qty" ? asNumber(row.qty_total).toFixed(3) : "",
          }));
      }

      setIngredientsRows(nextRows);
      setIngredientWarnings(warnings);
      notifyOk(t("notice.checklistUpdated"));
    } catch (err) {
      notifyCaught("op.loadChecklist", err);
    } finally {
      setIsChecklistLoading(false);
    }
  }

  async function onGenerateChecklist() {
    if (!siteId) {
      notifyWarn(t("validation.selectSiteBeforeChecklist"));
      return;
    }
    const loaded = await reloadMenu(siteId, comandaDateFrom);
    if (!loaded) {
      notifyError(t("error.menuReloadBeforeChecklist"));
      return;
    }
    await loadIngredientsChecklist(ingredientsView);
  }


  const supplierOrderGroups = useMemo(() => {
    if (ingredientsView !== "supplier") return [] as Array<{ supplier: string; rows: Array<Record<string, unknown>> }>;
    const grouped = new Map<string, Array<Record<string, unknown>>>();
    ingredientsRows.forEach((row) => {
      const supplier = String(row.supplier ?? t("label.noSupplier"));
      if (!grouped.has(supplier)) {
        grouped.set(supplier, []);
      }
      grouped.get(supplier)!.push(row);
    });
    // Items to check (no product in Fiches) come after the real suppliers.
    const isToCheck = (rows: Array<Record<string, unknown>>) => rows.length > 0 && rows.every((row) => Boolean(row.to_check));
    return Array.from(grouped.entries())
      .sort((a, b) => Number(isToCheck(a[1])) - Number(isToCheck(b[1])) || a[0].localeCompare(b[0]))
      .map(([supplier, rows]) => ({ supplier, rows }));
    // t is a new function at each render of App: as a dependency it would rebuild the groups every time and
    // make SupplierOrderBoard ask the stock again. Same dependencies as before the move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ingredientsRows, ingredientsView]);

  const sectorChecklistGroups = useMemo(() => {
    if (ingredientsView !== "sector") return [] as Array<{ section: string; rows: Array<Record<string, unknown>> }>;
    const grouped = new Map<string, Array<Record<string, unknown>>>();
    ingredientsRows.forEach((row) => {
      const section = String(row.section ?? t("label.noSection"));
      if (!grouped.has(section)) {
        grouped.set(section, []);
      }
      grouped.get(section)!.push(row);
    });
    return Array.from(grouped.entries())
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([section, rows]) => ({ section, rows }));
    // t is a new function at each render of App: as a dependency it would rebuild the groups every time and
    // make SupplierOrderBoard ask the stock again. Same dependencies as before the move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ingredientsRows, ingredientsView]);

  const recipeChecklistGroups = useMemo(() => {
    if (ingredientsView !== "recipe") return [] as Array<{ title: string; rows: Array<Record<string, unknown>> }>;
    const grouped = new Map<string, Array<Record<string, unknown>>>();
    ingredientsRows.forEach((row) => {
      const title = String(row.title ?? t("menuEditor.entryTypeRecipe"));
      if (!grouped.has(title)) {
        grouped.set(title, []);
      }
      grouped.get(title)!.push(row);
    });
    return Array.from(grouped.entries())
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([title, rows]) => ({ title, rows }));
    // t is a new function at each render of App: as a dependency it would rebuild the groups every time and
    // make SupplierOrderBoard ask the stock again. Same dependencies as before the move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ingredientsRows, ingredientsView]);

  const filteredSupplierGroups = useMemo(() => {
    const q = supplierSearch.trim().toLowerCase();
    if (!q) return supplierOrderGroups;
    return supplierOrderGroups.filter((group) => {
      if (group.supplier.toLowerCase().includes(q)) return true;
      return group.rows.some((row) => {
        const ingredient = String(row.ingredient ?? "").toLowerCase();
        const code = String(row.supplier_code ?? "").toLowerCase();
        return ingredient.includes(q) || code.includes(q);
      });
    });
  }, [supplierOrderGroups, supplierSearch]);

  const filteredSectorGroups = useMemo(() => {
    const q = sectorSearch.trim().toLowerCase();
    if (!q) return sectorChecklistGroups;
    return sectorChecklistGroups.filter((group) => {
      if (group.section.toLowerCase().includes(q)) return true;
      return group.rows.some((row) => {
        const ingredient = String(row.ingredient ?? "").toLowerCase();
        const supplier = String(row.supplier ?? "").toLowerCase();
        return ingredient.includes(q) || supplier.includes(q);
      });
    });
  }, [sectorChecklistGroups, sectorSearch]);

  const filteredRecipeGroups = useMemo(() => {
    const q = recipeSearch.trim().toLowerCase();
    if (!q) return recipeChecklistGroups;
    return recipeChecklistGroups.filter((group) => {
      if (group.title.toLowerCase().includes(q)) return true;
      return group.rows.some((row) => {
        const category = String(row.recipe_category ?? row.section ?? "").toLowerCase();
        return category.includes(q);
      });
    });
  }, [recipeChecklistGroups, recipeSearch]);

  function renderSourceBadge(row: Record<string, unknown>) {
    const sourceType = String(row.source_type ?? "direct");
    const sourceRecipeTitle = String(row.source_recipe_title ?? "").trim();
    if (sourceType !== "derived_recipe") return null;
    return (
      <span className="origin-badge" title={t("orders.derivedFromInternalPrep")}>
        {t("orders.prepShort")}: {sourceRecipeTitle || t("orders.internalPrep")}
      </span>
    );
  }

  function getProductCode(row: Record<string, unknown>): string {
    const code = row.supplier_code ?? row.supplier_sku ?? row.code;
    return String(code ?? "").trim();
  }


  function printChecklistTable(title: string, headers: string[], rows: string[][]) {
    const siteLabel = siteName || t("app.selectSite");
    const dateLabel = comandaDateFrom === comandaDateTo ? comandaDateFrom : `${comandaDateFrom} -> ${comandaDateTo}`;
    if (!printHtml(tableHtml({ title, subtitle: `${siteLabel} | ${dateLabel}`, headers, rows }))) {
      notifyError(t("error.printOpen"));
    }
  }

  function printSupplierOrderCard(group: { supplier: string; rows: Array<Record<string, unknown>> }) {
    const headers = [t("table.ingredient"), t("table.supplierCode")];
    if (quantityMode === "with_qty") {
      headers.push(t("table.qty"), t("table.unit"));
    }
    headers.push(t("table.remaining"), t("table.toOrder"));
    const rows = group.rows.map((row) => {
      const cells = [String(row.ingredient ?? "-"), getProductCode(row) || "NC"];
      if (quantityMode === "with_qty") {
        cells.push(String(row.qty_total ?? "-"), String(row.unit ?? "-"));
      }
      cells.push("_____", "_____");
      return cells;
    });
    printChecklistTable(`${t("orders.supplierOrderCard")}: ${group.supplier}`, headers, rows);
  }

  function printSectorOrderCard(group: { section: string; rows: Array<Record<string, unknown>> }) {
    const headers = [t("table.ingredient"), t("table.supplier"), t("table.supplierCode")];
    if (quantityMode === "with_qty") {
      headers.push(t("table.qty"), t("table.unit"));
    }
    headers.push(t("table.remaining"), t("table.toOrder"));
    const rows = group.rows.map((row) => {
      const cells = [String(row.ingredient ?? "-"), String(row.supplier ?? "-"), getProductCode(row) || "NC"];
      if (quantityMode === "with_qty") {
        cells.push(String(row.qty_total ?? "-"), String(row.unit ?? "-"));
      }
      cells.push("_____", "_____");
      return cells;
    });
    printChecklistTable(`${t("orders.sectorOrderCard")}: ${group.section}`, headers, rows);
  }

  function printRecipeOrderCard(group: { title: string; rows: Array<Record<string, unknown>> }) {
    const first = group.rows[0] ?? {};
    const headers = [t("table.ingredient"), t("table.supplier"), t("table.supplierCode")];
    if (quantityMode === "with_qty") {
      headers.push(t("table.qty"), t("table.unit"));
    }
    headers.push(t("table.remaining"), t("table.toOrder"));
    const rows: string[][] = [];
    group.rows.forEach((row) => {
      const ingredients = Array.isArray(row.ingredients) ? row.ingredients : [];
      ingredients.forEach((ing) => {
        const item = ing as Record<string, unknown>;
        const cells = [
          String(item.ingredient ?? "-"),
          String(item.supplier ?? "-"),
          getProductCode(item) || "NC",
        ];
        if (quantityMode === "with_qty") {
          cells.push(String(item.qty_total ?? "-"), String(item.unit ?? "-"));
        }
        cells.push("_____", "_____");
        rows.push(cells);
      });
    });
    const label = `${group.title} | ${String(first.recipe_category ?? first.section ?? t("label.noCategory"))}`;
    printChecklistTable(`${t("orders.recipeChecklist")}: ${label}`, headers, rows);
  }


  return (

            <div className="grid grid-single">
              <section className="panel">
                <h2>{t("orders.title")}</h2>
                <p className="muted">{t("orders.desc")}</p>
                <div className="grid grid-2">
                  <div>
                    <label>{t("orders.dateFrom")}</label>
                    <input type="date" value={comandaDateFrom} onChange={(e) => changeRangeStart(e.target.value, comandaDateTo, setComandaDateFrom, setComandaDateTo)} />
                  </div>
                  <div>
                    <label>{t("orders.dateTo")}</label>
                    <input type="date" value={comandaDateTo} min={comandaDateFrom || undefined} onChange={(e) => changeRangeEnd(e.target.value, comandaDateFrom, setComandaDateFrom, setComandaDateTo)} />
                  </div>
                </div>
                <div className="grid grid-2">
                  <div>
                    <label>{t("orders.includedMenus")}</label>
                    <table className="selection-table">
                      <thead>
                        <tr>
                          <th>{t("orders.include")}</th>
                          <th>{t("orders.menu")}</th>
                          <th>{t("orders.key")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {availableComandaSpaces.map((space) => (
                          <tr key={space.id}>
                            <td>
                              <input
                                type="checkbox"
                                checked={selectedComandaSpaces.includes(space.id)}
                                onChange={(e) =>
                                  setSelectedComandaSpaces((prev) =>
                                    e.target.checked ? [...new Set([...prev, space.id])] : prev.filter((id) => id !== space.id)
                                  )
                                }
                              />
                            </td>
                            <td>{space.label}</td>
                            <td>{space.id}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div>
                    <label>{t("orders.categoriesSectors")}</label>
                    {availableComandaSections.length === 0 ? (
                      <p className="muted">{t("orders.noCategory")}</p>
                    ) : (
                      <table className="selection-table">
                        <thead>
                          <tr>
                              <th>{t("orders.include")}</th>
                              <th>{t("orders.sectorCategory")}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {availableComandaSections.map((section) => (
                            <tr key={section}>
                              <td>
                                <input
                                  type="checkbox"
                                  checked={selectedComandaSections.includes(section)}
                                  onChange={(e) =>
                                    setSelectedComandaSections((prev) =>
                                      e.target.checked ? [...new Set([...prev, section])] : prev.filter((item) => item !== section)
                                    )
                                  }
                                />
                              </td>
                              <td>{section}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </div>
                <div className="checklist-mode-bar no-print">
                  <button
                    type="button"
                    className={ingredientsView === "supplier" ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
                    onClick={() => setIngredientsView("supplier")}
                  >
                    {t("orders.viewSupplier")}
                  </button>
                  <button
                    type="button"
                    className={ingredientsView === "sector" ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
                    onClick={() => setIngredientsView("sector")}
                  >
                    {t("orders.viewSector")}
                  </button>
                  <button
                    type="button"
                    className={ingredientsView === "recipe" ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
                    onClick={() => setIngredientsView("recipe")}
                  >
                    {t("orders.viewRecipe")}
                  </button>
                </div>
                <div className="checklist-mode-bar no-print">
                  <button
                    type="button"
                    className={quantityMode === "with_qty" ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
                    onClick={() => setQuantityMode("with_qty")}
                  >
                    {t("orders.qtySuggested")}
                  </button>
                  <button
                    type="button"
                    className={quantityMode === "ingredients_only" ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
                    onClick={() => setQuantityMode("ingredients_only")}
                  >
                    {t("orders.ingredientsOnly")}
                  </button>
                </div>
                <div className="entry-actions">
                  <button type="button" onClick={onGenerateChecklist} disabled={isChecklistLoading}>
                    {isChecklistLoading ? t("action.loading") : t("action.generateChecklist")}
                  </button>
                </div>
                <div className="no-print">
                  {ingredientsView === "supplier" ? (
                    <>
                      <label>{t("orders.searchSupplier")}</label>
                      <input
                        value={supplierSearch}
                        onChange={(e) => setSupplierSearch(e.target.value)}
                        placeholder={t("orders.searchSupplierPlaceholder")}
                      />
                    </>
                  ) : null}
                  {ingredientsView === "sector" ? (
                    <>
                      <label>{t("orders.searchSector")}</label>
                      <input
                        value={sectorSearch}
                        onChange={(e) => setSectorSearch(e.target.value)}
                        placeholder={t("orders.searchSectorPlaceholder")}
                      />
                    </>
                  ) : null}
                  {ingredientsView === "recipe" ? (
                    <>
                      <label>{t("orders.searchRecipe")}</label>
                      <input
                        value={recipeSearch}
                        onChange={(e) => setRecipeSearch(e.target.value)}
                        placeholder={t("orders.searchRecipePlaceholder")}
                      />
                    </>
                  ) : null}
                </div>
                {ingredientWarnings.length > 0 ? (
                  <ul className="clean-list">
                    {ingredientWarnings.map((warning) => (
                      <li key={warning} className="muted">
                        {warning}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {ingredientsRows.length === 0 ? (
                  <p className="muted">{t("orders.noResultsYet")}</p>
                ) : ingredientsView === "supplier" ? (
                  filteredSupplierGroups.length === 0 ? (
                    <p className="muted">{t("orders.noSupplierCard")}</p>
                  ) : quantityMode === "with_qty" ? (
                    <SupplierOrderBoard
                      t={t}
                      lang={lang}
                      allGroups={supplierOrderGroups}
                      groups={filteredSupplierGroups}
                      sites={sites}
                      defaultSiteId={siteId}
                      planFrom={comandaDateFrom}
                      planTo={comandaDateTo}
                      productCode={getProductCode}
                      onPrint={printChecklistTable}
                      onError={notifyWarn}
                      onDone={notifyOk}
                    />
                  ) : (
                    <div className="supplier-order-grid">
                      {filteredSupplierGroups.map((group) => (
                        <article key={group.supplier} className="panel supplier-order-card">
                          <div className="supplier-order-card__head">
                            <h4>{group.supplier}</h4>
                            <div className="supplier-order-card__actions no-print">
                              <button type="button" onClick={() => printSupplierOrderCard(group)}>{t("action.print")}</button>
                              <button type="button" onClick={() => printSupplierOrderCard(group)}>{t("action.pdf")}</button>
                            </div>
                          </div>
                          <ul className="clean-list">
                            {group.rows.map((row, idx) => (
                              <li key={`${group.supplier}-${idx}`}>
                                {String(row.ingredient ?? "-")}
                                {` · ${t("orders.productCodeLabel")}: ${getProductCode(row) || "NC"}`}
                                {" "}
                                {renderSourceBadge(row)}
                              </li>
                            ))}
                          </ul>
                        </article>
                      ))}
                    </div>
                  )
                ) : ingredientsView === "sector" ? (
                  filteredSectorGroups.length === 0 ? (
                    <p className="muted">{t("orders.noSectorCard")}</p>
                  ) : (
                    <div className="supplier-order-grid">
                      {filteredSectorGroups.map((group) => (
                        <article key={group.section} className="panel supplier-order-card">
                          <div className="supplier-order-card__head">
                            <h4>{group.section}</h4>
                            <div className="supplier-order-card__actions no-print">
                              <button type="button" onClick={() => printSectorOrderCard(group)}>{t("action.print")}</button>
                              <button type="button" onClick={() => printSectorOrderCard(group)}>{t("action.pdf")}</button>
                            </div>
                          </div>
                          <ul className="clean-list">
                            {group.rows.map((row, idx) => (
                              <li key={`${group.section}-${idx}`}>
                                {String(row.ingredient ?? "-")} ({String(row.supplier ?? "-")})
                                {` · ${t("orders.productCodeLabel")}: ${getProductCode(row) || "NC"}`}
                                {quantityMode === "with_qty"
                                  ? ` - ${formatDisplayNumber(lang, row.qty_total ?? "-")} ${String(row.unit ?? "-")}`
                                  : ""}
                              </li>
                            ))}
                          </ul>
                        </article>
                      ))}
                    </div>
                  )
                ) : filteredRecipeGroups.length === 0 ? (
                  <p className="muted">{t("orders.noRecipeCard")}</p>
                ) : (
                  <div className="supplier-order-grid">
                    {filteredRecipeGroups.map((group) => (
                      <article key={group.title} className="panel supplier-order-card">
                        <div className="supplier-order-card__head">
                          <h4>{group.title}</h4>
                          <div className="supplier-order-card__actions no-print">
                              <button type="button" onClick={() => printRecipeOrderCard(group)}>{t("action.print")}</button>
                              <button type="button" onClick={() => printRecipeOrderCard(group)}>{t("action.pdf")}</button>
                          </div>
                        </div>
                        {group.rows.map((row, rowIdx) => (
                          <div key={`${group.title}-${rowIdx}`}>
                            <p className="muted">
                              {String(row.service_date ?? "-")} | {String(row.recipe_category ?? row.section ?? t("label.noCategory"))}
                              {quantityMode === "with_qty"
                                ? ` | ${t("recipes.targetPortions")} ${formatDisplayNumber(lang, row.expected_qty ?? "0")}`
                                : ""}
                            </p>
                            <ul className="clean-list">
                              {Array.isArray(row.ingredients)
                                ? row.ingredients.map((ing, ingIdx) => {
                                    const item = ing as Record<string, unknown>;
                                    return (
                                      <li key={`${group.title}-${rowIdx}-${ingIdx}`}>
                                        {String(item.ingredient ?? "-")} ({String(item.supplier ?? "-")})
                                        {` · ${t("orders.productCodeLabel")}: ${getProductCode(item) || "NC"}`}
                                        {quantityMode === "with_qty"
                                          ? ` - ${formatDisplayNumber(lang, item.qty_total ?? "-")} ${String(item.unit ?? "-")}`
                                          : ""}
                                        {" "}
                                        {renderSourceBadge(item)}
                                      </li>
                                    );
                                  })
                                : null}
                            </ul>
                          </div>
                        ))}
                      </article>
                    ))}
                  </div>
                )}
              </section>
            </div>
  );
}
