import { recipeSuggestionKey, type ServiceMenu } from "../hooks/useServiceMenu";
import type { Lang } from "../i18n";
import { changeRangeEnd, changeRangeStart } from "../lib/dates";
import type { EntryScheduleMode } from "../lib/menu";
import { formatDisplayNumber } from "../lib/numbers";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

/** «Recettes et cartes»: menus of the service day and the menu editor (state in useServiceMenu). */
export function RecipesWorkspace({ menu, t, lang }: { menu: ServiceMenu; t: Translate; lang: Lang }) {
  const {
    fichesSyncStatus,
    isFichesSyncing,
    refreshFichesSnapshots,
    setRefreshFichesSnapshots,
    serviceDate,
    setServiceDate,
    setActiveMenuSpaceId,
    isMenuEditorOpen,
    setIsMenuEditorOpen,
    editingEntryId,
    entryTitle,
    setEntryTitle,
    entryKind,
    setEntryKind,
    entryExpectedQty,
    setEntryExpectedQty,
    entrySection,
    setEntrySection,
    entryValidFrom,
    setEntryValidFrom,
    entryValidTo,
    setEntryValidTo,
    entryScheduleMode,
    setEntryScheduleMode,
    entryWeekdays,
    setEntryWeekdays,
    recipeTitleSuggestions,
    recipePickerSearch,
    setRecipePickerSearch,
    selectedRecipeKeys,
    setSelectedRecipeKeys,
    sortedEnabledSpaces,
    activeMenuSpace,
    editingSpace,
    menuSuggestions,
    openMenuEditor,
    moveMenuEntry,
    deleteMenuEntry,
    onSyncFichesSnapshots,
    onSubmitMenuEntry,
  } = menu;
  return (
    <>

            <div className="grid grid-single">
              <section className="panel menu-space-panel">
                <h2>{t("recipes.menuSpaces")}</h2>
                <div className="doc-preview__head">
                  <h3>{t("recipes.title")}</h3>
                  <div className="entry-actions">
                    <button type="button" onClick={onSyncFichesSnapshots} disabled={isFichesSyncing}>
                      {isFichesSyncing ? t("suppliers.fichesSyncLoading") : t("suppliers.fichesSync")}
                    </button>
                  </div>
                </div>
                <p className="muted">{t("suppliers.fichesSyncDesc")}</p>
                <label className="option-inline">
                  <input
                    type="checkbox"
                    checked={refreshFichesSnapshots}
                    onChange={(e) => setRefreshFichesSnapshots(e.target.checked)}
                  />
                  <span>{t("suppliers.fichesSyncRefresh")}</span>
                </label>
                {fichesSyncStatus ? <p className="muted">{fichesSyncStatus}</p> : null}
                <p className="muted">{t("suppliers.fichesSyncLater")}</p>
                <div className="grid grid-2">
                  <div>
                    <label>{t("recipes.serviceDate")}</label>
                    <input type="date" value={serviceDate} onChange={(e) => setServiceDate(e.target.value)} />
                  </div>
                </div>
                <div className="space-tabs">
                  {sortedEnabledSpaces.map((space) => (
                    <button
                      key={space.id}
                      type="button"
                      className={`space-tab-btn ${activeMenuSpace?.id === space.id ? "space-tab-btn--active" : ""}`}
                      onClick={() => setActiveMenuSpaceId(space.id)}
                    >
                      {space.label}
                    </button>
                  ))}
                </div>
                {activeMenuSpace ? (
                  <div>
                    <div className="menu-space-header-row">
                      <p className="muted">{t("label.typeMenu", { type: activeMenuSpace.type.replace("_", " ") })}</p>
                      <button type="button" onClick={() => openMenuEditor(activeMenuSpace.id)}>{t("action.edit")}</button>
                    </div>
                    <ul className="menu-entry-list">
                      {activeMenuSpace.entries.map((entry, idx) => (
                        <li key={entry.id} className="menu-entry-item">
                          <div>
                            <strong>{entry.title}</strong>
                            <small>
                              {(entry.recipe_category || entry.section || t("label.noSection"))} | {entry.item_kind}
                              {entry.item_kind === "recipe"
                                ? ` | ${t("recipes.targetPortions")} ${formatDisplayNumber(lang, entry.expected_qty ?? "0")}`
                                : ""}
                              {entry.valid_from || entry.valid_to ? ` | ${entry.valid_from || "-"} -> ${entry.valid_to || "-"}` : ""}
                            </small>
                          </div>
                          <div className="entry-actions">
                            <button type="button" onClick={() => moveMenuEntry(activeMenuSpace.id, entry.id, "up")} disabled={idx === 0}>{t("action.up")}</button>
                            <button type="button" onClick={() => moveMenuEntry(activeMenuSpace.id, entry.id, "down")} disabled={idx === activeMenuSpace.entries.length - 1}>{t("action.down")}</button>
                            <button type="button" onClick={() => openMenuEditor(activeMenuSpace.id, entry)}>{t("action.replace")}</button>
                            <button type="button" className="danger-btn" onClick={() => deleteMenuEntry(activeMenuSpace.id, entry.id)}>{t("action.delete")}</button>
                          </div>
                        </li>
                      ))}
                    </ul>
                    {activeMenuSpace.entries.length === 0 ? (
                      <p className="muted">{t("recipes.noItems")}</p>
                    ) : null}
                  </div>
                ) : (
                  <p className="muted">{t("recipes.noActiveSpace")}</p>
                )}
              </section>
            </div>
      {isMenuEditorOpen && editingSpace ? (

        <div className="modal-backdrop" onClick={() => setIsMenuEditorOpen(false)}>
          <div className="modal-card modal-card--wide" onClick={(e) => e.stopPropagation()}>
            <button type="button" className="modal-close-btn" onClick={() => setIsMenuEditorOpen(false)}>
              {t("action.close")}
            </button>
            <h2>{t("menuEditor.editSpace", { space: editingSpace.label })}</h2>
            <form onSubmit={onSubmitMenuEntry}>
              <label>{t("menuEditor.entryType")}</label>
              <select value={entryKind} onChange={(e) => setEntryKind(e.target.value as "recipe" | "product")}>
                <option value="recipe">{t("menuEditor.entryTypeRecipe")}</option>
                <option value="product">{t("menuEditor.entryTypeProduct")}</option>
              </select>
              {entryKind === "recipe" ? (
                <div className="recipe-picker">
                  <label>{t("menuEditor.title")}</label>
                  <input
                    value={recipePickerSearch}
                    onChange={(e) => setRecipePickerSearch(e.target.value)}
                    placeholder={t("menuEditor.titlePlaceholder")}
                  />
                  <p className="muted">{t("menuEditor.selectedSnapshots", { count: selectedRecipeKeys.length })}</p>
                  <div className="sheet-wrap recipe-picker-table-wrap">
                    <table className="sheet-table recipe-picker-table">
                      <thead>
                        <tr>
                          <th>{t("action.select")}</th>
                          <th>{t("menuEditor.title")}</th>
                          <th>{t("menuEditor.section")}</th>
                          <th>{t("menuEditor.fichePortions")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {recipeTitleSuggestions.map((item) => {
                          const key = recipeSuggestionKey(item);
                          const checked = selectedRecipeKeys.includes(key);
                          const disabled = !String(item.fiche_product_id || "").trim();
                          return (
                            <tr key={key}>
                              <td>
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={disabled}
                                  onChange={(e) => {
                                    const currentKey = recipeSuggestionKey(item);
                                    setSelectedRecipeKeys((prev) => {
                                      if (editingEntryId) {
                                        return e.target.checked ? [currentKey] : [];
                                      }
                                      if (e.target.checked) {
                                        return [...new Set([...prev, currentKey])];
                                      }
                                      return prev.filter((x) => x !== currentKey);
                                    });
                                  }}
                                />
                              </td>
                              <td>{item.title}</td>
                              <td>{String(item.category ?? "-") || "-"}</td>
                              <td>{String(item.portions ?? "-")}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : (
                <>
                  <label>{t("menuEditor.title")}</label>
                  <input
                    list="menu-entry-suggestions"
                    value={entryTitle}
                    onChange={(e) => setEntryTitle(e.target.value)}
                    placeholder={t("menuEditor.titlePlaceholder")}
                  />
                  <datalist id="menu-entry-suggestions">
                    {menuSuggestions.map((suggestion) => (
                      <option key={suggestion.key} value={suggestion.value} />
                    ))}
                  </datalist>
                </>
              )}
              <label>{t("menuEditor.targetPortions")}</label>
              <input
                type="number"
                min="0"
                step="0.001"
                value={entryExpectedQty}
                onChange={(e) => setEntryExpectedQty(e.target.value)}
              />
              <label>{t("menuEditor.section")}</label>
              <select value={entrySection} onChange={(e) => setEntrySection(e.target.value)}>
                <option value="">{t("label.noSection")}</option>
                {entrySection && !editingSpace.sections.includes(entrySection) ? (
                  <option value={entrySection}>{entrySection}</option>
                ) : null}
                {editingSpace.sections.map((section) => (
                  <option key={section} value={section}>{section}</option>
                ))}
              </select>
              <label>{t("menuEditor.schedule")}</label>
              <select value={entryScheduleMode} onChange={(e) => setEntryScheduleMode(e.target.value as EntryScheduleMode)}>
                <option value="permanent">{t("menuEditor.schedulePermanent")}</option>
                <option value="date_specific">{t("menuEditor.scheduleDateRange")}</option>
                <option value="recurring_weekly">{t("menuEditor.scheduleWeekly")}</option>
              </select>
              {entryScheduleMode === "recurring_weekly" ? (
                <div>
                  <label>{t("menuEditor.weekdays")}</label>
                  <div className="checkline">
                    {[
                      { key: 0, label: t("weekday.mon") },
                      { key: 1, label: t("weekday.tue") },
                      { key: 2, label: t("weekday.wed") },
                      { key: 3, label: t("weekday.thu") },
                      { key: 4, label: t("weekday.fri") },
                      { key: 5, label: t("weekday.sat") },
                      { key: 6, label: t("weekday.sun") },
                    ].map((day) => (
                      <label key={day.key} className="checkline">
                        <input
                          type="checkbox"
                          checked={entryWeekdays.includes(day.key)}
                          onChange={(e) =>
                            setEntryWeekdays((prev) =>
                              e.target.checked ? [...new Set([...prev, day.key])].sort((a, b) => a - b) : prev.filter((x) => x !== day.key)
                            )
                          }
                        />
                        {day.label}
                      </label>
                    ))}
                  </div>
                </div>
              ) : null}
              <div className="grid grid-2">
                <div>
                  <label>{t("menuEditor.validFrom")}</label>
                  <input type="date" value={entryValidFrom} onChange={(e) => changeRangeStart(e.target.value, entryValidTo, setEntryValidFrom, setEntryValidTo)} />
                </div>
                <div>
                  <label>{t("menuEditor.validTo")}</label>
                  <input type="date" value={entryValidTo} min={entryValidFrom || undefined} onChange={(e) => changeRangeEnd(e.target.value, entryValidFrom, setEntryValidFrom, setEntryValidTo)} />
                </div>
              </div>
              <button type="submit">{editingEntryId ? t("menuEditor.saveReplacement") : t("menuEditor.addEntry")}</button>
            </form>
          </div>
        </div>
      ) : null}
    </>
  );
}
