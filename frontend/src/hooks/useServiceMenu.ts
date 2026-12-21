import { useEffect, useMemo, useState, type FormEvent } from "react";
import { apiFetch } from "../api/client";
import { localIsoDate } from "../lib/dates";
import type { EntryScheduleMode, MenuEntry, MenuSpace, MenuSpaceType } from "../lib/menu";
import { buildSiteCode } from "../lib/text";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

const MENU_SPACES_STORAGE_KEY = "cookops_menu_spaces_v1";
const MENU_SPACES_CACHE_STORAGE_KEY = "cookops_menu_spaces_cache_v1";
const MENU_ADVANCED_STORAGE_KEY = "cookops_menu_advanced_v1";

const FICHE_RECIPE_SUGGESTIONS = [
  "Focaccia Bresaola",
  "Burger Classic",
  "Pizza Margherita",
  "Insalata Caesar",
  "Tagliere Salumi",
  "Pasta Arrabbiata",
  "Tiramisu",
];

type RecipeTitleSuggestion = {
  fiche_product_id: string;
  title: string;
  portions?: string | number | null;
  category?: string | null;
};

type MenuSuggestion = {
  key: string;
  value: string;
  fiche_product_id: string | null;
};


const DEFAULT_MENU_SPACES: MenuSpace[] = [
  {
    id: "carta-principale",
    label: "Carta principale",
    enabled: true,
    order: 1,
    type: "recipes",
    schedule_mode: "permanent",
    sections: ["Antipasti", "Pizze", "Burger"],
    entries: [],
  },
  {
    id: "menu-giorno",
    label: "Menu del giorno",
    enabled: true,
    order: 2,
    type: "mixed",
    schedule_mode: "date_specific",
    sections: ["Speciali", "Fuori menu"],
    entries: [],
  },
  {
    id: "suggestioni",
    label: "Suggestioni",
    enabled: true,
    order: 3,
    type: "mixed",
    schedule_mode: "recurring_weekly",
    sections: ["Suggeriti oggi"],
    entries: [],
  },
];

function inferScheduleModeFromSpaceId(spaceId: string): EntryScheduleMode {
  if (spaceId.startsWith("carta")) return "permanent";
  if (spaceId === "suggestioni") return "recurring_weekly";
  return "date_specific";
}

function getMenuSpacesCacheContextKey(siteId: string, serviceDate: string): string {
  return `${siteId}::${serviceDate}`;
}

function readMenuSpacesCache(): Record<string, MenuSpace[]> {
  const raw = localStorage.getItem(MENU_SPACES_CACHE_STORAGE_KEY);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as Record<string, MenuSpace[]>;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function writeMenuSpacesCache(cache: Record<string, MenuSpace[]>) {
  localStorage.setItem(MENU_SPACES_CACHE_STORAGE_KEY, JSON.stringify(cache));
}

function normalizeWeekdays(rawValue: unknown): number[] {
  if (!Array.isArray(rawValue)) return [];
  const normalized = new Set<number>();
  rawValue.forEach((item) => {
    const parsed = Number(item);
    if (!Number.isInteger(parsed)) return;
    if (parsed >= 0 && parsed <= 6) normalized.add(parsed);
    if (parsed >= 1 && parsed <= 7) normalized.add(parsed - 1);
  });
  return Array.from(normalized).sort((a, b) => a - b);
}


export function recipeSuggestionKey(item: RecipeTitleSuggestion): string {
  const fiche = String(item.fiche_product_id || "").trim();
  if (fiche) return `fiche:${fiche}`;
  return `title:${String(item.title || "").trim().toLowerCase()}`;
}

type Params = {
  siteId: string;
  /** Current page: the menu of the day is loaded when «Recettes et cartes» opens. */
  nav: string;
  t: Translate;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyError: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
  caughtText: (opKey: string, error: unknown) => string;
};

/**
 * Menu spaces of «Recettes et cartes» (cartes, buffets, sections, entries of a service day), the menu editor
 * and the Fiches snapshot sync. Moved out of App.tsx as it was: App also reads it (dashboard count, «Commandes»,
 * menu settings), so the state lives in this hook and the page is drawn by RecipesWorkspace.
 */
export function useServiceMenu({
  siteId,
  nav,
  t,
  notifyOk,
  notifyWarn,
  notifyError,
  notifyFailure,
  notifyCaught,
  caughtText,
}: Params) {
  const [fichesSyncStatus, setFichesSyncStatus] = useState("");
  const [isFichesSyncing, setIsFichesSyncing] = useState(false);
  const [refreshFichesSnapshots, setRefreshFichesSnapshots] = useState(true);

  const [serviceDate, setServiceDate] = useState(localIsoDate());
  const [menuSpaces, setMenuSpaces] = useState<MenuSpace[]>(DEFAULT_MENU_SPACES);
  const [activeMenuSpaceId, setActiveMenuSpaceId] = useState(DEFAULT_MENU_SPACES[0].id);
  const [isMenuEditorOpen, setIsMenuEditorOpen] = useState(false);
  const [isMenuAdvancedMode, setIsMenuAdvancedMode] = useState(false);
  const [editingSpaceId, setEditingSpaceId] = useState(DEFAULT_MENU_SPACES[0].id);
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [entryTitle, setEntryTitle] = useState("");
  const [entryFicheProductId, setEntryFicheProductId] = useState<string | null>(null);
  const [entryKind, setEntryKind] = useState<"recipe" | "product">("recipe");
  const [entryExpectedQty, setEntryExpectedQty] = useState("0");
  const [entrySection, setEntrySection] = useState("");
  const [entryValidFrom, setEntryValidFrom] = useState("");
  const [entryValidTo, setEntryValidTo] = useState("");
  const [entryScheduleMode, setEntryScheduleMode] = useState<EntryScheduleMode>("permanent");
  const [entryWeekdays, setEntryWeekdays] = useState<number[]>([]);
  const [newSpaceLabel, setNewSpaceLabel] = useState("");
  const [newSpaceType, setNewSpaceType] = useState<MenuSpaceType>("recipes");
  const [newSectionName, setNewSectionName] = useState("");
  const [recipeTitleSuggestions, setRecipeTitleSuggestions] = useState<RecipeTitleSuggestion[]>(
    FICHE_RECIPE_SUGGESTIONS.map((title) => ({ fiche_product_id: "", title }))
  );
  const [recipePickerSearch, setRecipePickerSearch] = useState("");
  const [selectedRecipeKeys, setSelectedRecipeKeys] = useState<string[]>([]);
  const [supplierProductSuggestions, setSupplierProductSuggestions] = useState<string[]>([]);

  useEffect(() => {
    const storedSpaces = localStorage.getItem(MENU_SPACES_STORAGE_KEY);
    if (storedSpaces) {
      try {
        const parsed = JSON.parse(storedSpaces) as MenuSpace[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          const structureOnly = parsed.map((space) => ({
            ...space,
            schedule_mode: space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id),
            entries: [],
          }));
          setMenuSpaces(structureOnly);
          const firstEnabled = structureOnly
            .filter((space) => space.enabled)
            .sort((a, b) => a.order - b.order)[0];
          if (firstEnabled) {
            setActiveMenuSpaceId(firstEnabled.id);
            setEditingSpaceId(firstEnabled.id);
          }
        }
      } catch {
        setMenuSpaces(DEFAULT_MENU_SPACES);
      }
    }
    const storedAdvanced = localStorage.getItem(MENU_ADVANCED_STORAGE_KEY);
    if (storedAdvanced === "1") {
      setIsMenuAdvancedMode(true);
    }
  }, []);

  useEffect(() => {
    const structureOnly = menuSpaces.map((space) => ({ ...space, entries: [] }));
    localStorage.setItem(MENU_SPACES_STORAGE_KEY, JSON.stringify(structureOnly));
  }, [menuSpaces]);

  useEffect(() => {
    if (!siteId || !serviceDate) return;
    const cache = readMenuSpacesCache();
    cache[getMenuSpacesCacheContextKey(siteId, serviceDate)] = menuSpaces;
    writeMenuSpacesCache(cache);
  }, [menuSpaces, siteId, serviceDate]);

  useEffect(() => {
    localStorage.setItem(MENU_ADVANCED_STORAGE_KEY, isMenuAdvancedMode ? "1" : "0");
  }, [isMenuAdvancedMode]);

  useEffect(() => {
    if (!isMenuEditorOpen) return;
    if (entryKind === "product") return;
    const search = recipePickerSearch.trim();
    void loadRecipeTitleSuggestions(search);
  }, [isMenuEditorOpen, entryKind, recipePickerSearch]);

  useEffect(() => {
    if (!isMenuEditorOpen) return;
    const currentEditingSpace =
      menuSpaces.find((space) => space.id === editingSpaceId) ??
      menuSpaces.find((space) => space.id === activeMenuSpaceId) ??
      null;
    if (entryKind !== "product" && currentEditingSpace?.type === "recipes") return;
    const search = entryTitle.trim();
    void loadSupplierProductSuggestions(search);
  }, [isMenuEditorOpen, entryKind, entryTitle, menuSpaces, editingSpaceId, activeMenuSpaceId]);

  useEffect(() => {
    if (!isMenuEditorOpen || entryKind !== "recipe") return;
    if (selectedRecipeKeys.length === 0) {
      if (!editingEntryId) {
        setEntryTitle("");
      }
      setEntryFicheProductId(null);
      return;
    }
    const selectedSet = new Set(selectedRecipeKeys);
    const match = recipeTitleSuggestions.find((item) => selectedSet.has(recipeSuggestionKey(item)));
    if (match) {
      setEntryTitle(match.title ?? "");
      setEntryFicheProductId(match.fiche_product_id || null);
      if (!editingEntryId) {
        const portions = Number.parseFloat(String(match.portions ?? ""));
        const current = Number.parseFloat(entryExpectedQty);
        if (Number.isFinite(portions) && portions > 0 && (!Number.isFinite(current) || current <= 0)) {
          setEntryExpectedQty(portions.toString());
        }
        const category = String(match.category ?? "").trim();
        if (category && !entrySection.trim()) {
          setEntrySection(category);
        }
      }
    }
  }, [isMenuEditorOpen, entryKind, selectedRecipeKeys, recipeTitleSuggestions, editingEntryId, entryExpectedQty, entrySection]);

  useEffect(() => {
    if (entryKind === "product") {
      setEntryFicheProductId(null);
    }
  }, [entryKind]);

  useEffect(() => {
    if (nav !== "ricette") return;
    if (!siteId || !serviceDate) return;
    void loadServiceMenuEntries(siteId, serviceDate);
  }, [nav, siteId, serviceDate]);


  const sortedEnabledSpaces = useMemo(
    () => menuSpaces.filter((space) => space.enabled).sort((a, b) => a.order - b.order),
    [menuSpaces]
  );
  const activeMenuSpace = useMemo(
    () => menuSpaces.find((space) => space.id === activeMenuSpaceId) ?? sortedEnabledSpaces[0] ?? null,
    [menuSpaces, activeMenuSpaceId, sortedEnabledSpaces]
  );

  const editingSpace = useMemo(
    () => menuSpaces.find((space) => space.id === editingSpaceId) ?? activeMenuSpace,
    [menuSpaces, editingSpaceId, activeMenuSpace]
  );

  const menuSuggestions = useMemo<MenuSuggestion[]>(() => {
    const recipeSuggestions: MenuSuggestion[] = recipeTitleSuggestions.map((item) => ({
      key: `${item.fiche_product_id || "snap"}:${item.title}`,
      value: item.title,
      fiche_product_id: item.fiche_product_id || null,
    }));
    const productSuggestions: MenuSuggestion[] = supplierProductSuggestions.map((title) => ({
      key: `product:${title}`,
      value: title,
      fiche_product_id: null,
    }));
    if (!editingSpace) return recipeSuggestions;
    if (editingSpace.type === "recipes") return recipeSuggestions;
    if (editingSpace.type === "supplier_products") return productSuggestions;
    return [...recipeSuggestions, ...productSuggestions];
  }, [editingSpace, recipeTitleSuggestions, supplierProductSuggestions]);

  async function loadRecipeTitleSuggestions(search = "") {
    try {
      const limit = search ? 200 : 1000;
      const query = search ? `?q=${encodeURIComponent(search)}&limit=${limit}` : `?limit=${limit}`;
      const res = await apiFetch(`/integration/fiches/recipe-titles/${query}`);
      const body = await res.json();
      if (!res.ok) {
        setRecipeTitleSuggestions(FICHE_RECIPE_SUGGESTIONS.map((title) => ({ fiche_product_id: "", title })));
        return;
      }
      const titles = ((body.results ?? []) as Array<RecipeTitleSuggestion>)
        .map((item) => ({
          fiche_product_id: item.fiche_product_id ?? "",
          title: item.title?.trim() ?? "",
          portions: item.portions ?? null,
          category: item.category?.toString().trim() ?? "",
        }))
        .filter((item) => item.title.length > 0);
      setRecipeTitleSuggestions(
        titles.length > 0 ? titles : FICHE_RECIPE_SUGGESTIONS.map((title) => ({ fiche_product_id: "", title }))
      );
    } catch {
      setRecipeTitleSuggestions(FICHE_RECIPE_SUGGESTIONS.map((title) => ({ fiche_product_id: "", title })));
    }
  }

  async function loadSupplierProductSuggestions(search = "") {
    try {
      const query = search ? `?active=1&q=${encodeURIComponent(search)}` : "?active=1";
      const res = await apiFetch(`/supplier-products/${query}`);
      const body = await res.json();
      if (!res.ok) {
        setSupplierProductSuggestions([]);
        return;
      }
      const names = ((body ?? []) as Array<{ name?: string }>).map((item) => item.name?.trim() ?? "").filter(Boolean);
      setSupplierProductSuggestions([...new Set(names)]);
    } catch {
      setSupplierProductSuggestions([]);
    }
  }

  async function loadServiceMenuEntries(
    targetSiteId: string,
    targetServiceDate: string,
    withNotice = false,
    applyToState = true
  ) {
    if (!targetSiteId || !targetServiceDate) {
      if (withNotice) {
        notifyWarn(t("validation.selectSiteBeforeChecklist"));
      }
      return false;
    }
    try {
      const res = await apiFetch(
        `/servizio/menu-entries/sync?site=${encodeURIComponent(targetSiteId)}&date=${encodeURIComponent(targetServiceDate)}`
      );
      const body = await res.json();
      if (!res.ok) {
        const cached = readMenuSpacesCache()[getMenuSpacesCacheContextKey(targetSiteId, targetServiceDate)];
        if (Array.isArray(cached) && cached.length > 0) {
          if (applyToState) {
            setMenuSpaces(cached);
            ensureActiveSpaceStillValid(cached);
          }
          notifyWarn(t("notice.menuLoadedFromCache", { date: targetServiceDate }));
          return true;
        }
        if (withNotice) {
          notifyFailure("op.loadMenu", body);
        }
        return false;
      }
      const baseSpaces = (menuSpaces.length > 0 ? menuSpaces : DEFAULT_MENU_SPACES).map((space) => ({
        ...space,
        schedule_mode: space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id),
        entries: [],
      }));
      const spaceMap = new Map<string, MenuSpace>(baseSpaces.map((space) => [space.id, space]));
      const entries = (body.entries ?? []) as Array<{
        id: string;
        space_key: string;
        section?: string | null;
        title: string;
        fiche_product_id?: string | null;
        expected_qty?: string;
        sort_order?: number;
        metadata?: Record<string, unknown>;
      }>;
      entries
        .sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0))
        .forEach((item) => {
          const key = item.space_key;
          if (!spaceMap.has(key)) {
            const generated: MenuSpace = {
              id: key,
              label: key.replace(/[-_]/g, " ").replace(/\b\w/g, (char) => char.toUpperCase()),
              enabled: true,
              order: spaceMap.size + 1,
              type: "mixed",
              schedule_mode: inferScheduleModeFromSpaceId(key),
              sections: [],
              entries: [],
            };
            spaceMap.set(key, generated);
          }
          const space = spaceMap.get(key)!;
          const meta = item.metadata ?? {};
          const itemKind = meta.item_kind === "product" ? "product" : "recipe";
          const validFrom = typeof meta.valid_from === "string" ? meta.valid_from : "";
          const validTo = typeof meta.valid_to === "string" ? meta.valid_to : "";
          const recipeCategory = typeof meta.recipe_category === "string" ? meta.recipe_category : "";
          const scheduleModeRaw = String(meta.schedule_mode ?? "").trim().toLowerCase();
          const scheduleMode: EntryScheduleMode =
            scheduleModeRaw === "date_specific" || scheduleModeRaw === "recurring_weekly" || scheduleModeRaw === "permanent"
              ? (scheduleModeRaw as EntryScheduleMode)
              : (space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id));
          const weekdays = normalizeWeekdays(meta.weekdays);
          space.entries.push({
            id: item.id,
            title: item.title,
            item_kind: itemKind,
            section: item.section ?? "",
            recipe_category: recipeCategory,
            fiche_product_id: item.fiche_product_id ?? null,
            expected_qty: item.expected_qty ?? "0",
            valid_from: validFrom,
            valid_to: validTo,
            schedule_mode: scheduleMode,
            weekdays,
          });
        });
      const nextSpaces = Array.from(spaceMap.values()).sort((a, b) => a.order - b.order);
      if (applyToState) {
        setMenuSpaces(nextSpaces);
        ensureActiveSpaceStillValid(nextSpaces);
      }
      const cache = readMenuSpacesCache();
      cache[getMenuSpacesCacheContextKey(targetSiteId, targetServiceDate)] = nextSpaces;
      writeMenuSpacesCache(cache);
      return true;
    } catch (err) {
      const cached = readMenuSpacesCache()[getMenuSpacesCacheContextKey(targetSiteId, targetServiceDate)];
      if (Array.isArray(cached) && cached.length > 0) {
        if (applyToState) {
          setMenuSpaces(cached);
          ensureActiveSpaceStillValid(cached);
        }
        notifyWarn(t("notice.menuLoadedFromCache", { date: targetServiceDate }));
        return true;
      }
      if (withNotice) {
        notifyCaught("op.loadMenu", err);
      }
      return false;
    }
  }

  function ensureActiveSpaceStillValid(nextSpaces: MenuSpace[]) {
    const nextEnabled = nextSpaces.filter((space) => space.enabled).sort((a, b) => a.order - b.order);
    if (nextEnabled.length === 0) {
      setActiveMenuSpaceId("");
      return;
    }
    const stillExists = nextEnabled.some((space) => space.id === activeMenuSpaceId);
    if (!stillExists) {
      setActiveMenuSpaceId(nextEnabled[0].id);
    }
  }

  function openMenuEditor(spaceId: string, entry?: MenuEntry) {
    const space = menuSpaces.find((item) => item.id === spaceId);
    if (!space) return;
    setEditingSpaceId(space.id);
    setEntryTitle(entry?.title ?? "");
    setEntryFicheProductId(entry?.fiche_product_id ?? null);
    setEntryKind(entry?.item_kind ?? (space.type === "supplier_products" ? "product" : "recipe"));
    setEntryExpectedQty(entry?.expected_qty ?? "0");
    setEntrySection(entry?.section ?? entry?.recipe_category ?? "");
    setEntryValidFrom(entry?.valid_from ?? "");
    setEntryValidTo(entry?.valid_to ?? "");
    setEntryScheduleMode(entry?.schedule_mode ?? space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id));
    setEntryWeekdays(entry?.weekdays ?? []);
    setEditingEntryId(entry?.id ?? null);
    setRecipePickerSearch(entry?.title ?? "");
    if (entry?.item_kind === "recipe" && entry?.title) {
      const selectedKey = entry.fiche_product_id
        ? `fiche:${String(entry.fiche_product_id).trim()}`
        : `title:${entry.title.trim().toLowerCase()}`;
      setSelectedRecipeKeys([selectedKey]);
    } else {
      setSelectedRecipeKeys([]);
    }
    setIsMenuEditorOpen(true);
  }

  function moveMenuEntry(spaceId: string, entryId: string, direction: "up" | "down") {
    setMenuSpaces((prev) =>
      {
        const next = prev.map((space) => {
          if (space.id !== spaceId) return space;
          const index = space.entries.findIndex((entry) => entry.id === entryId);
          if (index < 0) return space;
          const targetIndex = direction === "up" ? index - 1 : index + 1;
          if (targetIndex < 0 || targetIndex >= space.entries.length) return space;
          const nextEntries = [...space.entries];
          const [current] = nextEntries.splice(index, 1);
          nextEntries.splice(targetIndex, 0, current);
          return { ...space, entries: nextEntries };
        });
        void syncServiceMenuEntries(next, false);
        return next;
      }
    );
  }

  function deleteMenuEntry(spaceId: string, entryId: string) {
    setMenuSpaces((prev) =>
      {
        const next = prev.map((space) =>
          space.id === spaceId ? { ...space, entries: space.entries.filter((entry) => entry.id !== entryId) } : space
        );
        void syncServiceMenuEntries(next, false);
        return next;
      }
    );
  }

  function addMenuSpace() {
    const label = newSpaceLabel.trim();
    if (!label) {
      notifyWarn(t("validation.spaceNameRequired"));
      return;
    }
    const id = buildSiteCode(label).toLowerCase();
    if (!id) {
      notifyWarn(t("validation.spaceNameInvalid"));
      return;
    }
    if (menuSpaces.some((space) => space.id === id)) {
      notifyWarn(t("validation.spaceExists"));
      return;
    }
    const nextSpace: MenuSpace = {
      id,
      label,
      enabled: true,
      order: menuSpaces.length + 1,
      type: newSpaceType,
      schedule_mode: newSpaceType === "recipes" ? "permanent" : "date_specific",
      sections: [],
      entries: [],
    };
    const nextSpaces = [...menuSpaces, nextSpace];
    setMenuSpaces(nextSpaces);
    void syncServiceMenuEntries(nextSpaces, false);
    setNewSpaceLabel("");
    setNewSpaceType("recipes");
    setActiveMenuSpaceId(nextSpace.id);
    setEditingSpaceId(nextSpace.id);
    notifyOk(t("notice.spaceCreated", { label }));
  }

  function updateMenuSpace(spaceId: string, patch: Partial<MenuSpace>) {
    const nextSpaces = menuSpaces.map((space) => (space.id === spaceId ? { ...space, ...patch } : space));
    setMenuSpaces(nextSpaces);
    ensureActiveSpaceStillValid(nextSpaces);
    void syncServiceMenuEntries(nextSpaces, false);
  }

  function removeMenuSpace(spaceId: string) {
    const nextSpaces = menuSpaces.filter((space) => space.id !== spaceId);
    if (nextSpaces.length === 0) {
      notifyWarn(t("validation.keepAtLeastOneSpace"));
      return;
    }
    setMenuSpaces(nextSpaces);
    ensureActiveSpaceStillValid(nextSpaces);
    void syncServiceMenuEntries(nextSpaces, false);
  }

  function addMenuSection() {
    const section = newSectionName.trim();
    if (!section || !editingSpace) return;
    if (editingSpace.sections.includes(section)) {
      notifyWarn(t("validation.sectionExists"));
      return;
    }
    setMenuSpaces((prev) =>
      {
        const next = prev.map((space) =>
          space.id === editingSpace.id ? { ...space, sections: [...space.sections, section] } : space
        );
        void syncServiceMenuEntries(next, false);
        return next;
      }
    );
    setNewSectionName("");
  }


  async function onSyncFichesSnapshots() {
    if (isFichesSyncing) return;
    setIsFichesSyncing(true);
    setFichesSyncStatus(t("suppliers.fichesSyncRunning"));
    try {
      const idempotencyKey = `fiches-auto-${new Date().toISOString()}`;
      const res = await apiFetch("/integration/fiches/snapshots/import/", {
        method: "POST",
        body: JSON.stringify({
          query: "",
          limit: 5000,
          idempotency_key: idempotencyKey,
          refresh_existing: refreshFichesSnapshots,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        const detail = body.detail ?? JSON.stringify(body);
        notifyFailure("op.syncFiches", detail);
        setFichesSyncStatus(t("suppliers.fichesSyncError", { detail }));
        return;
      }
      const statusMessage = t("notice.fichesSynced", {
        read: body.total_read ?? 0,
        created: body.created ?? 0,
        refreshed: body.refreshed ?? 0,
        unchanged: body.skipped_existing ?? 0,
        inactive: body.deactivated ?? 0,
      });
      notifyOk(statusMessage);
      setFichesSyncStatus(statusMessage);
      await loadRecipeTitleSuggestions("");
    } catch (err) {
      const msg = caughtText("op.syncFiches", err);
      notifyError(msg);
      setFichesSyncStatus(msg);
    } finally {
      setIsFichesSyncing(false);
    }
  }


  function onSubmitMenuEntry(e: FormEvent) {
    e.preventDefault();
    const qtyValue = Number.parseFloat(entryExpectedQty);
    if (!editingSpace) {
      notifyWarn(t("validation.entryTitleRequired"));
      return;
    }
    if (entryKind === "product" && !entryTitle.trim()) {
      notifyWarn(t("validation.entryTitleRequired"));
      return;
    }
    if (!Number.isFinite(qtyValue) || qtyValue <= 0) {
      notifyWarn(t("validation.targetPortionsGtZero"));
      return;
    }
    if (entryScheduleMode === "recurring_weekly" && entryWeekdays.length === 0) {
      notifyWarn(t("validation.weeklyNeedsDay"));
      return;
    }
    const selectedSet = new Set(selectedRecipeKeys);
    const selectedRecipes =
      entryKind === "recipe"
        ? recipeTitleSuggestions
            .filter((item) => selectedSet.has(recipeSuggestionKey(item)))
            .filter((item) => String(item.title || "").trim().length > 0)
        : [];

    if (entryKind === "recipe" && selectedRecipes.length === 0 && !entryTitle.trim()) {
      notifyWarn(t("validation.entryTitleRequired"));
      return;
    }

    const fallbackTitle = entryTitle.trim();
    const selectedOrFallback =
      entryKind === "recipe" && selectedRecipes.length === 0
        ? [
            {
              fiche_product_id: entryFicheProductId ?? "",
              title: fallbackTitle,
              portions: null,
              category: entrySection.trim(),
            } as RecipeTitleSuggestion,
          ]
        : selectedRecipes;

    const entriesToApply: MenuEntry[] =
      entryKind === "recipe"
        ? selectedOrFallback.map((item) => {
            const inferredCategory = String(item.category ?? "").trim();
            return {
              id: editingEntryId && selectedOrFallback.length === 1 ? editingEntryId : crypto.randomUUID(),
              title: String(item.title || "").trim(),
              item_kind: "recipe",
              fiche_product_id: String(item.fiche_product_id || "").trim() || null,
              expected_qty: qtyValue.toFixed(3),
              section: entrySection.trim(),
              recipe_category: inferredCategory || entrySection.trim(),
              valid_from: entryValidFrom,
              valid_to: entryValidTo,
              schedule_mode: entryScheduleMode,
              weekdays: [...entryWeekdays].sort((a, b) => a - b),
            };
          })
        : [
            {
              id: editingEntryId ?? crypto.randomUUID(),
              title: fallbackTitle,
              item_kind: "product",
              fiche_product_id: null,
              expected_qty: qtyValue.toFixed(3),
              section: entrySection.trim(),
              recipe_category: "",
              valid_from: entryValidFrom,
              valid_to: entryValidTo,
              schedule_mode: entryScheduleMode,
              weekdays: [...entryWeekdays].sort((a, b) => a - b),
            },
          ];

    setMenuSpaces((prev) => {
      const next = prev.map((space) => {
        if (space.id !== editingSpace.id) return space;
        if (editingEntryId && entriesToApply.length === 1) {
          return {
            ...space,
            entries: space.entries.map((entry) => (entry.id === editingEntryId ? entriesToApply[0] : entry)),
          };
        }
        return { ...space, entries: [...space.entries, ...entriesToApply] };
      });
      void syncServiceMenuEntries(next, false);
      return next;
    });
    setIsMenuEditorOpen(false);
    setEditingEntryId(null);
    setEntryTitle("");
    setEntryFicheProductId(null);
    setEntryExpectedQty("0");
    setEntrySection("");
    setEntryValidFrom("");
    setEntryValidTo("");
    setEntryScheduleMode(editingSpace.schedule_mode ?? inferScheduleModeFromSpaceId(editingSpace.id));
    setEntryWeekdays([]);
    setRecipePickerSearch("");
    setSelectedRecipeKeys([]);
    notifyOk(editingEntryId ? t("notice.entryUpdated") : t("notice.entryAdded"));
  }

  async function syncServiceMenuEntries(spacesToSync: MenuSpace[] = menuSpaces, withNotice = true) {
    if (!siteId) {
      if (withNotice) {
        notifyWarn(t("validation.selectSiteBeforeChecklist"));
      }
      return false;
    }
    const entries = spacesToSync
      .filter((space) => space.enabled)
      .sort((a, b) => a.order - b.order)
      .flatMap((space) =>
        space.entries.map((entry, index) => ({
          space_key: space.id,
          section: entry.section || "",
          title: entry.title,
          fiche_product_id: entry.item_kind === "recipe" ? entry.fiche_product_id ?? null : null,
          expected_qty: entry.expected_qty || "0",
          sort_order: index,
          is_active: true,
          metadata: {
            item_kind: entry.item_kind,
            valid_from: entry.valid_from || null,
            valid_to: entry.valid_to || null,
            recipe_category: entry.recipe_category || entry.section || null,
            schedule_mode: entry.schedule_mode ?? space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id),
            weekdays:
              (entry.schedule_mode ?? space.schedule_mode ?? inferScheduleModeFromSpaceId(space.id)) === "recurring_weekly"
                ? normalizeWeekdays(entry.weekdays)
                : [],
            source: "frontend",
          },
        }))
      );

    const dedupedMap = new Map<string, (typeof entries)[number]>();
    entries.forEach((item) => {
      const metadata =
        item.metadata && typeof item.metadata === "object" && !Array.isArray(item.metadata)
          ? (item.metadata as Record<string, unknown>)
          : {};
      const scheduleMode = String(metadata.schedule_mode ?? "").trim().toLowerCase();
      const validFrom = String(metadata.valid_from ?? "").trim();
      const validTo = String(metadata.valid_to ?? "").trim();
      const weekdays = Array.isArray(metadata.weekdays)
        ? [...new Set(metadata.weekdays.map((value) => Number(value)).filter((value) => Number.isInteger(value)))].sort(
            (a, b) => a - b
          )
        : [];
      const signature = [
        String(item.space_key || "").trim().toLowerCase(),
        String(item.section || "").trim().toLowerCase(),
        String(item.title || "").trim().toLowerCase(),
        String(item.fiche_product_id || "").trim().toLowerCase(),
        scheduleMode,
        validFrom,
        validTo,
        weekdays.join(","),
      ].join("|");
      dedupedMap.set(signature, item);
    });
    const entriesPayload = Array.from(dedupedMap.values());

    const res = await apiFetch("/servizio/menu-entries/sync", {
      method: "POST",
      body: JSON.stringify({
        site_id: siteId,
        service_date: serviceDate,
        entries: entriesPayload,
      }),
    });
    const body = await res.json();
    if (!res.ok) {
      if (withNotice) {
        notifyFailure("op.saveMenu", body);
      }
      return false;
    }
    if (withNotice) {
      notifyOk(t("notice.menuSaved"));
    }
    return true;
  }

  const vociCartaTotali = useMemo(
    () => menuSpaces.reduce((acc, space) => acc + space.entries.length, 0),
    [menuSpaces]
  );


  return {
    fichesSyncStatus,
    setFichesSyncStatus,
    isFichesSyncing,
    setIsFichesSyncing,
    refreshFichesSnapshots,
    setRefreshFichesSnapshots,
    serviceDate,
    setServiceDate,
    menuSpaces,
    setMenuSpaces,
    activeMenuSpaceId,
    setActiveMenuSpaceId,
    isMenuEditorOpen,
    setIsMenuEditorOpen,
    isMenuAdvancedMode,
    setIsMenuAdvancedMode,
    editingSpaceId,
    setEditingSpaceId,
    editingEntryId,
    setEditingEntryId,
    entryTitle,
    setEntryTitle,
    entryFicheProductId,
    setEntryFicheProductId,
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
    newSpaceLabel,
    setNewSpaceLabel,
    newSpaceType,
    setNewSpaceType,
    newSectionName,
    setNewSectionName,
    recipeTitleSuggestions,
    setRecipeTitleSuggestions,
    recipePickerSearch,
    setRecipePickerSearch,
    selectedRecipeKeys,
    setSelectedRecipeKeys,
    supplierProductSuggestions,
    setSupplierProductSuggestions,
    sortedEnabledSpaces,
    activeMenuSpace,
    editingSpace,
    menuSuggestions,
    loadRecipeTitleSuggestions,
    loadSupplierProductSuggestions,
    loadServiceMenuEntries,
    ensureActiveSpaceStillValid,
    openMenuEditor,
    moveMenuEntry,
    deleteMenuEntry,
    addMenuSpace,
    updateMenuSpace,
    removeMenuSpace,
    addMenuSection,
    onSyncFichesSnapshots,
    onSubmitMenuEntry,
    syncServiceMenuEntries,
    vociCartaTotali,
  };
}

export type ServiceMenu = ReturnType<typeof useServiceMenu>;
