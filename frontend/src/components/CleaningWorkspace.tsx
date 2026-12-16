import { Fragment, useEffect, useMemo, useState, type FormEvent } from "react";
import { apiFetch } from "../api/client";
import { Panel } from "./Panel";
import { CleaningStepsEditor, CleaningStepsList, productLabel } from "./CleaningStepsEditor";
import { CADENCES, CleaningFicheEditor, CleaningFicheView, sameSteps, type FicheDraft, type FicheScope } from "./CleaningFicheEditor";
import { EMPTY_PRODUCT, PRODUCT_FIELDS, PRODUCT_TYPES, cleanSteps, isWebLink, toSteps, type CleaningStep, type SiteProduct } from "../data/cleaningProducts";
import { CleaningSetupWizard } from "./CleaningSetupWizard";
import { CleaningPndView } from "./CleaningPndView";
import { SUGGESTED_ELEMENTS, nameKey } from "../data/cleaningGuide";

// Cleaning (PND) for one site, in four tabs:
// - Today: what is due, by frequency, what was done and how (Traccia or office), office validation by zone;
// - Plan: one row per element and zone, with frequency and time; saving a plan updates Traccia's tasks;
// - Elements: what is cleaned, where, with which procedure; common kitchen equipment can be added in one go;
// - Library: categories and procedures, shared by the organisation's sites.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type CleaningRoutine = {
  id: string;
  category: string;
  procedure?: string | null;
  cadence: string;
  due_time: string;
  executed_by?: string;
  checked_by?: string;
  source_note?: string;
  sort_order?: number;
  is_active?: boolean;
};
type CleaningCategory = { id: string; name: string; description?: string | null; is_active?: boolean; routines?: CleaningRoutine[] };
type CleaningProcedure = { id: string; category?: string | null; name: string; steps?: CleaningStep[]; notes?: string | null; is_active?: boolean };
type CleaningElementArea = { id?: string; sector_id: string; sector_name: string; sort_order?: number };
type CleaningElement = { id: string; site: string; name: string; category?: string | null; procedure?: string | null; areas: CleaningElementArea[] };
type CleaningPlan = {
  id: string;
  site: string;
  element: string;
  routine?: string | null;
  procedure?: string | null;
  time_overridden?: boolean;
  sector_id?: string | null;
  sector_name?: string | null;
  cadence: string;
  due_time: string;
  start_date: string;
  is_active?: boolean;
};

type ProtocolSummary = { created?: number; updated?: number; disabled?: number; plans?: number; elements?: number; sites?: number };

export type CleaningSector = { id: string; name: string };
export type CleaningScheduleItem = {
  id: string;
  task_type: string;
  title: string;
  area?: string | null;
  sector?: string | null;
  sector_label?: string | null;
  starts_at: string;
  status: "planned" | "done" | "skipped" | "cancelled";
  completed_at?: string | null;
  // Who validated it in Traccia (from the session on Traccia's server).
  completed_by_name?: string | null;
  metadata?: Record<string, unknown> | null;
};

type Props = {
  siteId: string;
  siteName: string;
  lang: string;
  t: Translate;
  sectors: CleaningSector[];
  schedules: CleaningScheduleItem[];
  onSchedulesChanged: () => void | Promise<void>;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

type TabKey = "today" | "plan" | "elements" | "categories" | "procedures";




const VALIDATOR_STORAGE_KEY = "cookops_cleaning_validator_v1";

function readValidatorName(): string {
  try {
    return localStorage.getItem(VALIDATOR_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

function rememberValidatorName(name: string) {
  try {
    localStorage.setItem(VALIDATOR_STORAGE_KEY, name);
  } catch {
    // Private browsing: the name is simply not remembered.
  }
}

function todayIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function sameLocalDay(a: Date, b: Date) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

function timeText(value: string | null | undefined) {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "-";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function dateTimeText(value: string | null | undefined) {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function zoneOf(item: CleaningScheduleItem) {
  return item.sector_label || item.area || "-";
}

function zoneKeyOf(item: CleaningScheduleItem) {
  return String(item.sector || item.area || "");
}

function cadenceOf(item: CleaningScheduleItem) {
  return String(item.metadata?.cleaning_cadence || "");
}

function officeValidationOf(item: CleaningScheduleItem): Record<string, unknown> | null {
  const value = item.metadata?.office_validation;
  return value && typeof value === "object" ? (value as Record<string, unknown>) : null;
}

async function readBody(res: Response) {
  return res.json().catch(() => null);
}

export function CleaningWorkspace({
  siteId,
  siteName,
  lang,
  t,
  sectors,
  schedules,
  onSchedulesChanged,
  notifyOk,
  notifyWarn,
  notifyFailure,
  notifyCaught,
}: Props) {
  const [tab, setTab] = useState<TabKey>("today");
  // Plan tab: the PND document (default) or the management of individual plans.
  const [planView, setPlanView] = useState<"pnd" | "manage">("pnd");
  const [categories, setCategories] = useState<CleaningCategory[]>([]);
  const [procedures, setProcedures] = useState<CleaningProcedure[]>([]);
  const [elements, setElements] = useState<CleaningElement[]>([]);
  const [plans, setPlans] = useState<CleaningPlan[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // Today
  const [showUpcoming, setShowUpcoming] = useState(false);
  const [validationZone, setValidationZone] = useState("");
  const [validatorName, setValidatorName] = useState(readValidatorName);
  const [validationNote, setValidationNote] = useState("");

  // Plan form
  const [isPlanFormOpen, setIsPlanFormOpen] = useState(false);
  const [editingPlanId, setEditingPlanId] = useState("");
  const [planElementId, setPlanElementId] = useState("");
  const [planCadence, setPlanCadence] = useState("daily");
  const [planZoneIds, setPlanZoneIds] = useState<string[]>([]);
  const [planStartDate, setPlanStartDate] = useState(todayIso);
  const [planDueTime, setPlanDueTime] = useState("22:00");

  // Element form (new or edit) and suggestions
  const [editingElementId, setEditingElementId] = useState("");
  // The row (zone group + element) where the edit form opens, next to the button that was clicked.
  const [editingRowKey, setEditingRowKey] = useState("");
  const [elementName, setElementName] = useState("");
  const [elementCategory, setElementCategory] = useState("");
  const [elementProcedure, setElementProcedure] = useState("");
  const [elementZoneIds, setElementZoneIds] = useState<string[]>([]);
  // Names waiting to be added (create mode): from the suggestions or typed freely.
  const [pendingNames, setPendingNames] = useState<string[]>([]);
  const [searchIndex, setSearchIndex] = useState(-1);
  const [elementQuantity, setElementQuantity] = useState(1);
  const [isSearchOpen, setIsSearchOpen] = useState(false);

  // Cleaning sheet ("fiche") being written in a category card: a new one (routine null) or an existing one.
  const [ficheTarget, setFicheTarget] = useState<{ categoryId: string; routine: CleaningRoutine | null } | null>(null);
  // The site's product for each kind of product, with what the chef copied from its sheets.
  const [productRows, setProductRows] = useState<Record<string, SiteProduct>>({});
  const [productDrafts, setProductDrafts] = useState<Record<string, SiteProduct>>({});
  const siteProducts = useMemo(
    () => Object.fromEntries(Object.entries(productRows).map(([type, row]) => [type, row.product])),
    [productRows],
  );
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  // Category card: picking equipment to attach to the category.
  const [pickerCategoryId, setPickerCategoryId] = useState("");
  const [pickerSelection, setPickerSelection] = useState<string[]>([]);
  const [pickerOnlyFree, setPickerOnlyFree] = useState(true);
  const [onlyUncategorized, setOnlyUncategorized] = useState(false);

  // Library forms
  const [editingCategoryId, setEditingCategoryId] = useState("");
  const [categoryName, setCategoryName] = useState("");
  const [categoryDescription, setCategoryDescription] = useState("");
  const [editingProcedureId, setEditingProcedureId] = useState("");
  const [procedureName, setProcedureName] = useState("");
  const [procedureCategory, setProcedureCategory] = useState("");
  const [procedureSteps, setProcedureSteps] = useState<CleaningStep[]>([]);
  const [procedureNotes, setProcedureNotes] = useState("");

  async function loadAll() {
    if (!siteId) return;
    setIsLoading(true);
    try {
      const [categoriesRes, proceduresRes, elementsRes, plansRes] = await Promise.all([
        apiFetch("/haccp/cleaning/categories/"),
        apiFetch("/haccp/cleaning/procedures/"),
        apiFetch(`/haccp/cleaning/elements/?site=${encodeURIComponent(siteId)}`),
        apiFetch(`/haccp/cleaning/plans/?site=${encodeURIComponent(siteId)}`),
      ]);
      const [categoriesBody, proceduresBody, elementsBody, plansBody] = await Promise.all([
        readBody(categoriesRes),
        readBody(proceduresRes),
        readBody(elementsRes),
        readBody(plansRes),
      ]);
      const failedIndex = [categoriesRes, proceduresRes, elementsRes, plansRes].findIndex((res) => !res.ok);
      if (failedIndex >= 0) {
        notifyFailure("op.loadCleaning", [categoriesBody, proceduresBody, elementsBody, plansBody][failedIndex]);
      }
      if (categoriesRes.ok) setCategories(Array.isArray(categoriesBody) ? categoriesBody : []);
      if (proceduresRes.ok) setProcedures(Array.isArray(proceduresBody) ? proceduresBody : []);
      if (elementsRes.ok) setElements(Array.isArray(elementsBody) ? elementsBody : []);
      if (plansRes.ok) setPlans(Array.isArray(plansBody) ? plansBody : []);
      // The site's commercial products are a convenience: the page works without them.
      const productsRes = await apiFetch(`/haccp/cleaning/sites/${encodeURIComponent(siteId)}/product-habits/?detail=1`).catch(() => null);
      if (productsRes?.ok) applyProductRows(await readBody(productsRes));
    } catch (err) {
      notifyCaught("op.loadCleaning", err);
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    setCategories([]);
    setProcedures([]);
    setElements([]);
    setPlans([]);
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  const categoryName_ = (id?: string | null) => categories.find((item) => item.id === id)?.name || "";
  const procedureOf = (id?: string | null) => procedures.find((item) => item.id === id) || null;
  const elementOf = (id: string) => elements.find((item) => item.id === id) || null;
  const sectorName = (id: string) => sectors.find((item) => item.id === id)?.name || "";

  // Traccia keeps the result of saving a plan; tell the person when Traccia could not be updated.
  function reportScheduleSync(body: unknown) {
    const errors = (body as { schedules?: { errors?: unknown[] } } | null)?.schedules?.errors;
    if (Array.isArray(errors) && errors.length) {
      notifyWarn(t("cleaning.tracciaNotUpdated"));
    }
  }

  // ----- Today -----
  const now = new Date();
  const endOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59);
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const cleaningSchedules = schedules.filter((item) => item.task_type === "cleaning");
  const due = cleaningSchedules
    .filter((item) => item.status === "planned")
    .filter((item) => {
      const startsAt = new Date(item.starts_at);
      if (Number.isNaN(startsAt.getTime())) return false;
      return showUpcoming || startsAt <= endOfToday;
    })
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const dueByCadence = CADENCES.map((cadence) => ({ cadence, items: due.filter((item) => cadenceOf(item) === cadence) }))
    .concat([{ cadence: "", items: due.filter((item) => !CADENCES.includes(cadenceOf(item))) }])
    .filter((group) => group.items.length > 0);
  // Only tasks already due can be validated: a task planned for tonight cannot be "done" this afternoon.
  const validatable = due.filter((item) => new Date(item.starts_at) <= now);
  const validationZones = Array.from(
    validatable.reduce((acc, item) => acc.set(zoneKeyOf(item), zoneOf(item)), new Map<string, string>()),
  );
  const doneToday = cleaningSchedules
    .filter((item) => item.status === "done" && item.completed_at && sameLocalDay(new Date(item.completed_at), now))
    .sort((a, b) => String(b.completed_at).localeCompare(String(a.completed_at)));
  const afterUsePlans = plans.filter((plan) => plan.cadence === "after_use" && plan.is_active !== false);

  async function onValidateZone(e: FormEvent) {
    e.preventDefault();
    const ids = validatable.filter((item) => zoneKeyOf(item) === validationZone).map((item) => item.id);
    const name = validatorName.trim();
    const note = validationNote.trim();
    if (!ids.length || !name || !note) {
      notifyWarn(t("cleaning.office.missingFields"));
      return;
    }
    setIsSaving(true);
    try {
      const res = await apiFetch("/haccp/cleaning/schedules/complete/", {
        method: "POST",
        body: JSON.stringify({ site: siteId, schedule_ids: ids, validated_by: name, note }),
      });
      const body = await readBody(res);
      if (!res.ok) {
        notifyFailure("op.completeCleaning", body);
        return;
      }
      rememberValidatorName(name);
      const errors = Array.isArray(body?.errors) ? body.errors.length : 0;
      if (errors) notifyWarn(t("cleaning.office.partial", { done: Number(body?.completed ?? 0), failed: errors }));
      else notifyOk(t("cleaning.office.done", { count: Number(body?.completed ?? ids.length) }));
      setValidationNote("");
      setValidationZone("");
      await onSchedulesChanged();
    } catch (err) {
      notifyCaught("op.completeCleaning", err);
    } finally {
      setIsSaving(false);
    }
  }

  // ----- Plan -----
  const sortedPlans = useMemo(
    () =>
      [...plans].sort(
        (a, b) =>
          String(a.sector_name || "").localeCompare(String(b.sector_name || "")) ||
          String(elementOf(a.element)?.name || "").localeCompare(String(elementOf(b.element)?.name || "")),
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [plans, elements],
  );

  function resetPlanForm() {
    setEditingPlanId("");
    setPlanElementId("");
    setPlanCadence("daily");
    setPlanZoneIds([]);
    setPlanStartDate(todayIso());
    setPlanDueTime("22:00");
  }

  function openNewPlan() {
    resetPlanForm();
    setIsPlanFormOpen(true);
  }

  const editingProtocolPlan = plans.find((plan) => plan.id === editingPlanId && plan.routine) || null;

  function openEditPlan(plan: CleaningPlan) {
    setEditingPlanId(plan.id);
    setPlanElementId(plan.element);
    setPlanCadence(plan.cadence);
    setPlanZoneIds(plan.sector_id ? [String(plan.sector_id)] : []);
    setPlanStartDate(plan.start_date || todayIso());
    setPlanDueTime((plan.due_time || "22:00").slice(0, 5));
    setIsPlanFormOpen(true);
  }

  function onPlanElementChange(elementId: string) {
    setPlanElementId(elementId);
    // New plans start from the zones where the element is; the person can still change them.
    if (!editingPlanId) {
      setPlanZoneIds((elementOf(elementId)?.areas || []).map((area) => area.sector_id));
    }
  }

  async function onSavePlan(e: FormEvent) {
    e.preventDefault();
    const element = elementOf(planElementId);
    if (!siteId || !element) return;
    if (!planZoneIds.length && planCadence !== "after_use") {
      notifyWarn(t("validation.selectArea"));
      return;
    }
    setIsSaving(true);
    try {
      const zoneIds = planZoneIds.length ? planZoneIds : [""];
      const payloadFor = (zoneId: string) => ({
        element: element.id,
        sector_id: zoneId || null,
        sector_name: zoneId ? sectorName(zoneId) : null,
        cadence: planCadence,
        due_time: planDueTime,
        start_date: planStartDate,
        timezone: "Europe/Paris",
        is_active: true,
      });
      if (editingPlanId) {
        // A plan is one element in one zone: editing never multiplies or merges plans.
        // A plan from the category protocol only keeps its own time; the rest belongs to the category.
        const editing = plans.find((plan) => plan.id === editingPlanId);
        const res = await apiFetch(`/haccp/cleaning/plans/${editingPlanId}/`, {
          method: "PATCH",
          body: JSON.stringify(editing?.routine ? { due_time: planDueTime } : payloadFor(zoneIds[0])),
        });
        const body = await readBody(res);
        if (!res.ok) {
          notifyFailure("op.saveCleaningPlan", body);
          return;
        }
        reportScheduleSync(body);
      } else {
        let skipped = 0;
        for (const zoneId of zoneIds) {
          const exists = plans.some(
            (plan) => plan.element === element.id && plan.cadence === planCadence && String(plan.sector_id || "") === zoneId,
          );
          if (exists) {
            skipped += 1;
            continue;
          }
          const res = await apiFetch("/haccp/cleaning/plans/", {
            method: "POST",
            body: JSON.stringify({ site: siteId, ...payloadFor(zoneId) }),
          });
          const body = await readBody(res);
          if (!res.ok) {
            notifyFailure("op.saveCleaningPlan", body);
            return;
          }
          reportScheduleSync(body);
        }
        if (skipped) notifyWarn(t("cleaning.planAlreadyExists"));
      }
      resetPlanForm();
      setIsPlanFormOpen(false);
      await loadAll();
      await onSchedulesChanged();
    } catch (err) {
      notifyCaught("op.saveCleaningPlan", err);
    } finally {
      setIsSaving(false);
    }
  }

  async function onTogglePlan(plan: CleaningPlan) {
    setIsSaving(true);
    try {
      const res = await apiFetch(`/haccp/cleaning/plans/${plan.id}/`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: plan.is_active === false }),
      });
      const body = await readBody(res);
      if (!res.ok) {
        notifyFailure("op.toggleCleaningPlan", body);
        return;
      }
      reportScheduleSync(body);
      await loadAll();
      await onSchedulesChanged();
    } catch (err) {
      notifyCaught("op.toggleCleaningPlan", err);
    } finally {
      setIsSaving(false);
    }
  }

  async function onDeletePlan(plan: CleaningPlan) {
    if (!window.confirm(t("cleaning.confirmDeletePlan"))) return;
    await deleteAndReload(`/haccp/cleaning/plans/${plan.id}/`, "op.deleteCleaningPlan", true);
  }

  async function deleteAndReload(path: string, opKey: string, schedulesChange: boolean) {
    setIsSaving(true);
    try {
      const res = await apiFetch(path, { method: "DELETE" });
      if (!res.ok) {
        notifyFailure(opKey, await readBody(res));
        return;
      }
      await loadAll();
      if (schedulesChange) await onSchedulesChanged();
    } catch (err) {
      notifyCaught(opKey, err);
    } finally {
      setIsSaving(false);
    }
  }

  // ----- Elements -----
  // An element is one physical thing in one zone: the same name can exist in several zones, and
  // several units in one zone are numbered ("Cella frigorifera 1", "Cella frigorifera 2").
  const baseName = (name: string) => name.trim().replace(/\s+\d+$/, "");
  const zonesWith = (name: string) =>
    Array.from(
      new Set(
        elements
          .filter((item) => nameKey(baseName(item.name)) === nameKey(name))
          .flatMap((item) => (item.areas.length ? item.areas.map((area) => area.sector_name) : [t("cleaning.noZone")])),
      ),
    );
  const suggestionNames = SUGGESTED_ELEMENTS.map((key) => t(`cleaning.suggest.${key}`));
  const ownNames = Array.from(
    new Map(
      elements
        .map((item) => baseName(item.name))
        .filter((name) => !suggestionNames.some((suggestion) => nameKey(suggestion) === nameKey(name)))
        .map((name) => [nameKey(name), name] as const),
    ).values(),
  );
  const isPending = (name: string) => pendingNames.some((item) => nameKey(item) === nameKey(name));
  // What the search field proposes: common equipment not yet chosen, plus the site's own elements
  // (shown as already there, so the person sees why a name is not offered again).
  const query = nameKey(elementName);
  const searchMatches = query
    ? [
        ...suggestionNames,
        ...ownNames,
      ]
        .filter((name) => !isPending(name) && nameKey(name).includes(query))
        .slice(0, 8)
        .map((name) => ({ name, zones: zonesWith(name) }))
    : [];
  // The typed name counts too, so pressing "Add" without Enter still adds it.
  function withName(list: string[], name: string) {
    const typed = name.trim();
    // "cappa" typed by hand becomes the suggestion "Cappa": same element, same spelling.
    const clean = suggestionNames.find((item) => nameKey(item) === nameKey(typed)) ?? typed;
    return clean && !list.some((item) => nameKey(item) === nameKey(clean)) ? [...list, clean] : list;
  }
  function addPending(name: string) {
    setPendingNames((current) => withName(current, name));
    setElementName("");
    setSearchIndex(-1);
  }
  function togglePending(name: string) {
    setPendingNames((current) =>
      current.some((item) => nameKey(item) === nameKey(name))
        ? current.filter((item) => nameKey(item) !== nameKey(name))
        : [...current, name],
    );
  }
  const plansCount = (elementId: string) => plans.filter((plan) => plan.element === elementId).length;

  // Elements by zone, in the order of the zones; an element in two zones appears under both.
  const elementsByZone = (() => {
    const byName = (a: CleaningElement, b: CleaningElement) => a.name.localeCompare(b.name);
    const groups = sectors
      .map((sector) => ({
        key: sector.id,
        label: sector.name,
        items: elements.filter((element) => element.areas.some((area) => area.sector_id === sector.id)).sort(byName),
      }))
      .filter((group) => group.items.length > 0);
    const known = new Set(sectors.map((sector) => sector.id));
    const elsewhere = elements.filter((element) => !element.areas.some((area) => known.has(area.sector_id))).sort(byName);
    return elsewhere.length ? [...groups, { key: "none", label: t("cleaning.noZone"), items: elsewhere }] : groups;
  })();
  const uncategorizedCount = elements.filter((element) => !element.category).length;
  const visibleByZone = onlyUncategorized
    ? elementsByZone
        .map((group) => ({ ...group, items: group.items.filter((element) => !element.category) }))
        .filter((group) => group.items.length > 0)
    : elementsByZone;
  const plansByZone = sortedPlans.reduce<Array<{ label: string; items: CleaningPlan[] }>>((acc, plan) => {
    const label = plan.sector_name || t("cleaning.noZone");
    const last = acc[acc.length - 1];
    if (last && last.label === label) last.items.push(plan);
    else acc.push({ label, items: [plan] });
    return acc;
  }, []);

  function zonesPayload(zoneIds: string[]) {
    return zoneIds
      .map((zoneId, index) => ({ sector_id: zoneId, sector_name: sectorName(zoneId), sort_order: index }))
      .filter((area) => area.sector_name);
  }

  function resetElementForm() {
    setEditingElementId("");
    setEditingRowKey("");
    setElementName("");
    setElementCategory("");
    setElementProcedure("");
    setElementZoneIds([]);
    setPendingNames([]);
    setElementQuantity(1);
  }

  function openEditElement(element: CleaningElement, rowKey: string) {
    setEditingElementId(element.id);
    setEditingRowKey(rowKey);
    setElementName(element.name);
    setElementCategory(element.category || "");
    setElementProcedure(element.procedure || "");
    setElementZoneIds(element.areas.map((area) => area.sector_id));
    setPendingNames([]);
    setElementQuantity(1);
  }

  async function onSaveElements(e: FormEvent) {
    e.preventDefault();
    if (!siteId) return;
    const names = editingElementId
      ? [elementName.trim()]
      : withName(pendingNames, elementName);
    if (!names.length || !names[0]) {
      notifyWarn(t("cleaning.elementNameRequired"));
      return;
    }
    setIsSaving(true);
    try {
      const shared = {
        category: elementCategory || null,
        procedure: elementProcedure || null,
        is_active: true,
        areas: zonesPayload(elementZoneIds),
      };
      if (editingElementId) {
        const res = await apiFetch(`/haccp/cleaning/elements/${editingElementId}/`, {
          method: "PATCH",
          body: JSON.stringify({ name: names[0], ...shared }),
        });
        const body = await readBody(res);
        if (!res.ok) {
          notifyFailure("op.saveCleaningElement", body);
          return;
        }
        protocolNotice(body?.protocol);
        if (body?.protocol?.plans) await onSchedulesChanged();
      } else {
        // One element per zone and per unit; a name already in that zone is not created twice.
        const zoneIds = elementZoneIds.length ? elementZoneIds : [""];
        const quantity = Math.max(1, Math.min(20, Math.floor(elementQuantity) || 1));
        const toCreate: Array<{ name: string; zoneId: string }> = [];
        let createdPlans = 0;
        const already: string[] = [];
        for (const zoneId of zoneIds) {
          const taken = new Set(
            elements
              .filter((item) => (zoneId ? item.areas.some((area) => area.sector_id === zoneId) : item.areas.length === 0))
              .map((item) => nameKey(item.name)),
          );
          const zoneLabel = zoneId ? sectorName(zoneId) : t("cleaning.noZone");
          for (const base of names) {
            // One more unit where numbered ones exist: it gets the next number, not the plain name.
            const numbered = Array.from(taken).some((key) => key.startsWith(`${nameKey(base)} `) && /\d+$/.test(key));
            if (quantity === 1 && !numbered) {
              if (taken.has(nameKey(base))) already.push(`${base} (${zoneLabel})`);
              else toCreate.push({ name: base, zoneId });
              continue;
            }
            // Numbered units: continue after the ones already there ("2" if the plain name exists).
            let number = taken.has(nameKey(base)) ? 2 : 1;
            for (let made = 0; made < quantity; number += 1) {
              const candidate = `${base} ${number}`;
              if (taken.has(nameKey(candidate))) continue;
              toCreate.push({ name: candidate, zoneId });
              made += 1;
            }
          }
        }
        for (const item of toCreate) {
          const res = await apiFetch("/haccp/cleaning/elements/", {
            method: "POST",
            body: JSON.stringify({ site: siteId, name: item.name, ...shared, areas: zonesPayload(item.zoneId ? [item.zoneId] : []) }),
          });
          if (res.ok) {
            const body = await readBody(res.clone());
            createdPlans += Number(body?.protocol?.created || 0);
          }
          if (!res.ok) {
            notifyFailure("op.saveCleaningElement", await readBody(res));
            await loadAll();
            return;
          }
        }
        if (already.length) notifyWarn(t("cleaning.elementExists", { count: toCreate.length, names: already.join(", ") }));
        else notifyOk(t("cleaning.elementsAdded", { count: toCreate.length, plans: createdPlans }));
        if (createdPlans) await onSchedulesChanged();
      }
      resetElementForm();
      await loadAll();
    } catch (err) {
      notifyCaught("op.saveCleaningElement", err);
    } finally {
      setIsSaving(false);
    }
  }

  // "Daily: Poignées · Weekly 15:00: Nettoyage complet" — what an element of this category will get.
  function protocolText(categoryId: string | null | undefined) {
    const category = categories.find((item) => item.id === categoryId);
    const routines = (category?.routines || []).filter((routine) => routine.is_active !== false);
    return routines
      .map((routine) => {
        const when = routine.cadence === "after_use" ? t(`cleaning.cadence.${routine.cadence}`) : `${t(`cleaning.cadence.${routine.cadence}`)} ${routine.due_time.slice(0, 5)}`;
        return `${when}: ${procedureOf(routine.procedure)?.name || "-"}`;
      })
      .join(" · ");
  }

  function protocolNotice(summary: ProtocolSummary | undefined) {
    if (summary && (summary.created || summary.updated || summary.disabled)) {
      notifyOk(t("cleaning.protocolApplied", { created: summary.created || 0, updated: summary.updated || 0, disabled: summary.disabled || 0 }));
    }
  }

  // One more unit of the same thing, in the same zones and category: "Cella frigorifera 4".
  async function onAddUnit(element: CleaningElement) {
    const base = baseName(element.name);
    const zoneIds = element.areas.map((area) => area.sector_id);
    const siblings = new Set(
      elements
        .filter((item) => (zoneIds.length ? item.areas.some((area) => zoneIds.includes(area.sector_id)) : item.areas.length === 0))
        .map((item) => nameKey(item.name)),
    );
    let number = 2;
    while (siblings.has(nameKey(`${base} ${number}`))) number += 1;
    setIsSaving(true);
    try {
      const res = await apiFetch("/haccp/cleaning/elements/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          name: `${base} ${number}`,
          category: element.category || null,
          procedure: element.procedure || null,
          is_active: true,
          areas: zonesPayload(zoneIds),
        }),
      });
      const body = await readBody(res);
      if (!res.ok) {
        notifyFailure("op.saveCleaningElement", body);
        return;
      }
      notifyOk(t("cleaning.unitAdded", { name: `${base} ${number}`, plans: Number(body?.protocol?.created || 0) }));
      await loadAll();
      if (body?.protocol?.plans) await onSchedulesChanged();
    } catch (err) {
      notifyCaught("op.saveCleaningElement", err);
    } finally {
      setIsSaving(false);
    }
  }

  async function onDeleteElement(element: CleaningElement) {
    const count = plansCount(element.id);
    const message = count ? t("cleaning.confirmDeleteElementPlans", { count }) : t("cleaning.confirmDeleteElement");
    if (!window.confirm(message)) return;
    await deleteAndReload(`/haccp/cleaning/elements/${element.id}/`, "op.deleteCleaningElement", count > 0);
  }

  // Attach equipment to a category (or detach it with null): its plans follow the category's protocol.
  async function setEquipmentCategory(ids: string[], categoryId: string | null) {
    setIsSaving(true);
    const total = { created: 0, updated: 0, disabled: 0 };
    let changed = 0;
    try {
      for (const id of ids) {
        const res = await apiFetch(`/haccp/cleaning/elements/${id}/`, {
          method: "PATCH",
          body: JSON.stringify({ category: categoryId }),
        });
        const body = await readBody(res);
        if (!res.ok) {
          notifyFailure("op.saveCleaningElement", body);
          break;
        }
        changed += 1;
        total.created += Number(body?.protocol?.created || 0);
        total.updated += Number(body?.protocol?.updated || 0);
        total.disabled += Number(body?.protocol?.disabled || 0);
      }
      if (changed) {
        notifyOk(
          categoryId
            ? t("cleaning.equipmentLinked", { count: changed, plans: total.created })
            : t("cleaning.equipmentUnlinked", { count: changed, plans: total.disabled }),
        );
        await loadAll();
        if (total.created || total.updated || total.disabled) await onSchedulesChanged();
      }
    } catch (err) {
      notifyCaught("op.saveCleaningElement", err);
    } finally {
      setIsSaving(false);
    }
  }

  function openPicker(categoryId: string) {
    setPickerCategoryId(categoryId);
    setPickerSelection([]);
    setPickerOnlyFree(true);
  }

  async function onLinkPicked(category: CleaningCategory) {
    const picked = elements.filter((element) => pickerSelection.includes(element.id));
    const moved = picked.filter((element) => element.category && element.category !== category.id);
    if (
      moved.length &&
      !window.confirm(
        t("cleaning.confirmMoveEquipment", {
          category: category.name,
          names: moved.map((element) => `${element.name} (${categoryName_(element.category)})`).join(", "),
        }),
      )
    ) {
      return;
    }
    await setEquipmentCategory(picked.map((element) => element.id), category.id);
    setPickerCategoryId("");
    setPickerSelection([]);
  }

  async function onUnlinkEquipment(element: CleaningElement) {
    const count = plans.filter((plan) => plan.element === element.id && plan.routine && plan.is_active).length;
    if (!window.confirm(t("cleaning.confirmUnlinkEquipment", { name: element.name, count }))) return;
    await setEquipmentCategory([element.id], null);
  }

  // ----- Library -----
  // The sheet as the editor shows it: from an existing routine and its procedure, or a new one that
  // starts from the roles already used in the category.
  function ficheDraftOf(categoryId: string, routine: CleaningRoutine | null): FicheDraft {
    const proc = routine ? procedureOf(routine.procedure) : null;
    const sibling = categories.find((item) => item.id === categoryId)?.routines?.find((item) => item.executed_by || item.checked_by);
    return {
      key: routine?.id || "new",
      procedureId: proc?.id || null,
      name: proc?.name || "",
      cadence: routine?.cadence || "daily",
      time: (routine?.due_time || "22:00").slice(0, 5),
      steps: toSteps(proc?.steps),
      executed_by: routine ? routine.executed_by || "" : sibling?.executed_by || "",
      checked_by: routine ? routine.checked_by || "" : sibling?.checked_by || "",
      source_note: routine?.source_note || "",
    };
  }

  // Other categories whose sheets use this procedure: changing its steps there changes them too.
  function categoriesUsing(procedureId: string | null, exceptRoutineId?: string) {
    if (!procedureId) return [];
    return categories
      .filter((cat) => (cat.routines || []).some((routine) => routine.procedure === procedureId && routine.id !== exceptRoutineId))
      .map((cat) => cat.name);
  }

  function previewText(summary: ProtocolSummary) {
    return t("cleaning.previewChanges", {
      created: summary.created || 0,
      updated: summary.updated || 0,
      disabled: summary.disabled || 0,
      elements: summary.elements || 0,
    });
  }

  // Changing a protocol changes plans: first ask the server what would change, then confirm.
  // Save a sheet: first its procedure (reused, changed for every category, or copied for this one),
  // then the routine. The plans it changes are shown before anything is written.
  async function onSaveFiche(categoryId: string, routine: CleaningRoutine | null, draft: FicheDraft, scope: FicheScope) {
    const source = procedureOf(draft.procedureId);
    const unchanged = Boolean(source) && source!.name === draft.name && sameSteps(toSteps(source!.steps), draft.steps);
    const shared = categoriesUsing(draft.procedureId, routine?.id).length > 0;
    const path = routine ? `/haccp/cleaning/routines/${routine.id}/` : "/haccp/cleaning/routines/";
    const method = routine ? "PATCH" : "POST";
    const routineFields = {
      category: categoryId,
      cadence: draft.cadence,
      due_time: draft.time || "22:00",
      executed_by: draft.executed_by.trim(),
      checked_by: draft.checked_by.trim(),
      // Frequency changed by the chef: no longer the guide's value.
      source_note: draft.source_note,
      is_active: true,
    };
    setIsSaving(true);
    try {
      {
        // The preview counts plans: the procedure does not change them, so the current one is used.
        const previewProcedure = routine ? routine.procedure || null : unchanged ? draft.procedureId : null;
        const previewRes = await apiFetch(`${path}?dry_run=1`, { method, body: JSON.stringify({ ...routineFields, procedure: previewProcedure }) });
        const previewBody = await readBody(previewRes);
        if (!previewRes.ok) {
          notifyFailure("op.saveCleaningRoutine", previewBody);
          return;
        }
        const summary: ProtocolSummary = previewBody?.preview || {};
        if (summary.plans && !window.confirm(previewText(summary))) return;
      }
      let procedureId = draft.procedureId;
      if (!procedureId || !unchanged) {
        // A procedure used only by this sheet, or one the chef chose to change everywhere, is edited;
        // otherwise a new one is created so the other categories keep theirs.
        const editInPlace = Boolean(routine && source && routine.procedure === source.id && (!shared || scope === "all"));
        const res = await apiFetch(editInPlace ? `/haccp/cleaning/procedures/${source!.id}/` : "/haccp/cleaning/procedures/", {
          method: editInPlace ? "PATCH" : "POST",
          body: JSON.stringify({ name: draft.name, steps: cleanSteps(draft.steps), is_active: true }),
        });
        const body = await readBody(res);
        if (!res.ok) {
          notifyFailure("op.saveCleaningProcedure", body);
          return;
        }
        procedureId = body.id;
      }
      const res = await apiFetch(path, { method, body: JSON.stringify({ ...routineFields, procedure: procedureId }) });
      const body = await readBody(res);
      if (!res.ok) {
        notifyFailure("op.saveCleaningRoutine", body);
        await loadAll();
        return;
      }
      protocolNotice(body?.protocol);
      setFicheTarget(null);
      await loadAll();
      if (body?.protocol?.plans) await onSchedulesChanged();
    } catch (err) {
      notifyCaught("op.saveCleaningRoutine", err);
    } finally {
      setIsSaving(false);
    }
  }

  function applyProductRows(body: unknown) {
    const rows = Object.fromEntries(
      (Array.isArray(body) ? (body as Array<SiteProduct & { usage: string }>) : []).map(({ usage, ...row }) => [usage, { ...EMPTY_PRODUCT, ...row }]),
    );
    setProductRows(rows);
    setProductDrafts(rows);
  }

  // Only the rows that changed are sent; an emptied product removes the row.
  async function onSaveSiteProducts() {
    const rows = Object.entries(productDrafts)
      .map(([usage, row]) => ({
        usage,
        product: row.product.trim(),
        dilution: row.dilution.trim(),
        contact_time: row.contact_time.trim(),
        technical_sheet_url: row.technical_sheet_url.trim(),
        safety_sheet_url: row.safety_sheet_url.trim(),
      }))
      .filter((row) => {
        const saved = productRows[row.usage];
        if (!saved) return Boolean(row.product);
        return PRODUCT_FIELDS.some((field) => row[field] !== saved[field]);
      });
    if (!rows.length) return;
    setIsSaving(true);
    try {
      const res = await apiFetch(`/haccp/cleaning/sites/${encodeURIComponent(siteId)}/product-habits/`, {
        method: "PATCH",
        body: JSON.stringify(rows),
      });
      const body = await readBody(res);
      if (!res.ok) {
        notifyFailure("op.saveSiteProducts", body);
        return;
      }
      const detailRes = await apiFetch(`/haccp/cleaning/sites/${encodeURIComponent(siteId)}/product-habits/?detail=1`);
      if (detailRes.ok) applyProductRows(await readBody(detailRes));
      notifyOk(t("cleaning.siteProducts.saved"));
    } catch (err) {
      notifyCaught("op.saveSiteProducts", err);
    } finally {
      setIsSaving(false);
    }
  }

  async function onDeleteRoutine(routine: CleaningRoutine) {
    await deleteWithPreview(`/haccp/cleaning/routines/${routine.id}/`, "cleaning.confirmDeleteRoutine");
  }

  async function onDeleteCategory(category: CleaningCategory) {
    await deleteWithPreview(`/haccp/cleaning/categories/${category.id}/`, "cleaning.confirmDeleteCategory");
  }

  async function deleteWithPreview(path: string, confirmKey: string) {
    setIsSaving(true);
    try {
      const previewRes = await apiFetch(`${path}?dry_run=1`, { method: "DELETE" });
      const previewBody = await readBody(previewRes);
      if (!previewRes.ok) {
        notifyFailure("op.saveCleaningRoutine", previewBody);
        return;
      }
      const disabledPlans = Number(previewBody?.preview?.disabled || 0);
      if (!window.confirm(t(confirmKey, { plans: disabledPlans }))) return;
    } catch (err) {
      notifyCaught("op.saveCleaningRoutine", err);
      return;
    } finally {
      setIsSaving(false);
    }
    await deleteAndReload(path, "op.saveCleaningRoutine", true);
  }

  function resetCategoryForm() {
    setEditingCategoryId("");
    setCategoryName("");
    setCategoryDescription("");
  }

  function resetProcedureForm() {
    setEditingProcedureId("");
    setProcedureName("");
    setProcedureCategory("");
    setProcedureSteps([]);
    setProcedureNotes("");
  }

  async function onSaveCategory(e: FormEvent) {
    e.preventDefault();
    const name = categoryName.trim();
    if (!name) return;
    setIsSaving(true);
    try {
      const res = await apiFetch(
        editingCategoryId ? `/haccp/cleaning/categories/${editingCategoryId}/` : "/haccp/cleaning/categories/",
        {
          method: editingCategoryId ? "PATCH" : "POST",
          body: JSON.stringify({ name, description: categoryDescription.trim() || null, is_active: true }),
        },
      );
      if (!res.ok) {
        notifyFailure("op.saveCleaningCategory", await readBody(res));
        return;
      }
      resetCategoryForm();
      await loadAll();
    } catch (err) {
      notifyCaught("op.saveCleaningCategory", err);
    } finally {
      setIsSaving(false);
    }
  }

  async function onSaveProcedure(e: FormEvent) {
    e.preventDefault();
    const name = procedureName.trim();
    if (!name) return;
    const steps = cleanSteps(procedureSteps);
    setIsSaving(true);
    try {
      const res = await apiFetch(
        editingProcedureId ? `/haccp/cleaning/procedures/${editingProcedureId}/` : "/haccp/cleaning/procedures/",
        {
          method: editingProcedureId ? "PATCH" : "POST",
          body: JSON.stringify({
            name,
            category: procedureCategory || null,
            steps,
            notes: procedureNotes.trim() || null,
            is_active: true,
          }),
        },
      );
      if (!res.ok) {
        notifyFailure("op.saveCleaningProcedure", await readBody(res));
        return;
      }
      resetProcedureForm();
      await loadAll();
    } catch (err) {
      notifyCaught("op.saveCleaningProcedure", err);
    } finally {
      setIsSaving(false);
    }
  }

  const disabled = isSaving || isLoading;

  function zoneCheckboxes(selected: string[], onChange: (next: string[]) => void) {
    if (!sectors.length) return <p className="muted">{t("cleaning.noZones")}</p>;
    return (
      <div className="inline-options">
        {sectors.map((sector) => {
          const checked = selected.includes(sector.id);
          return (
            <label key={sector.id} className="inline-check">
              <input
                type="checkbox"
                checked={checked}
                onChange={() => onChange(checked ? selected.filter((id) => id !== sector.id) : [...selected, sector.id])}
              />
              {sector.name}
            </label>
          );
        })}
      </div>
    );
  }

  const tabs: Array<{ key: TabKey; label: string }> = [
    { key: "today", label: t("report.today") },
    { key: "plan", label: t("cleaning.tab.plan") },
    { key: "elements", label: t("cleaning.elementsTitle") },
    { key: "categories", label: t("cleaning.tab.categories") },
    { key: "procedures", label: t("cleaning.tab.procedures") },
  ];

  const hasProtocol = categories.some((cat) => (cat.routines || []).length > 0);

  if (isWizardOpen) {
    return (
      <div className="cleaning-workspace">
        <CleaningSetupWizard
          key={siteId}
          t={t}
          lang={lang}
          siteId={siteId}
          sectors={sectors}
          categories={categories}
          procedures={procedures}
          elements={elements}
          onChanged={async () => {
            await loadAll();
            await onSchedulesChanged();
          }}
          onClose={(goTo) => {
            setIsWizardOpen(false);
            if (goTo) setTab(goTo);
          }}
          notifyOk={notifyOk}
          notifyWarn={notifyWarn}
          notifyFailure={notifyFailure}
          notifyCaught={notifyCaught}
        />
      </div>
    );
  }

  return (
    <div className="cleaning-workspace">
      {!hasProtocol || elements.length === 0 ? (
        <div className="cleaning-selection cleaning-setup-banner">
          <span>{t("cleaning.wizard.banner")}</span>
          <button type="button" onClick={() => setIsWizardOpen(true)}>{t("cleaning.wizard.open")}</button>
        </div>
      ) : null}
      <div className="space-tabs no-print">
        {tabs.map((item) => (
          <button
            key={item.key}
            type="button"
            className={tab === item.key ? "space-tab-btn space-tab-btn--compact space-tab-btn--active" : "space-tab-btn space-tab-btn--compact"}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
        {hasProtocol && elements.length > 0 ? (
          <button type="button" className="space-tab-btn space-tab-btn--compact cleaning-guide-btn" onClick={() => setIsWizardOpen(true)}>
            {t("cleaning.wizard.open")}
          </button>
        ) : null}
      </div>

      {tab === "today" ? (
        <div className="grid">
          <Panel
            id="cleaning.today.due"
            t={t}
            title={t("cleaning.today.dueTitle")}
            actions={
              <label className="inline-check">
                <input type="checkbox" checked={showUpcoming} onChange={(e) => setShowUpcoming(e.target.checked)} />
                {t("cleaning.showFuture")}
              </label>
            }
          >
            {dueByCadence.length === 0 ? (
              <p className="muted">{t("cleaning.noPending")}</p>
            ) : (
              dueByCadence.map((group) => (
                <div key={group.cadence || "other"} className="cleaning-group">
                  <h4>
                    {group.cadence ? t(`cleaning.cadence.${group.cadence}`) : t("haccp.labelCategory.other")}{" "}
                    <span className="muted">({group.items.length})</span>
                  </h4>
                  <table>
                    <thead>
                      <tr>
                        <th>{t("cleaning.planElement")}</th>
                        <th>{t("inv2.zone")}</th>
                        <th>{t("cleaning.col.due")}</th>
                        <th>{t("report.statusFilter")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {group.items.map((item) => {
                        const startsAt = new Date(item.starts_at);
                        const late = startsAt < startOfToday;
                        return (
                          <tr key={item.id} className={late ? "report-row--alert" : undefined}>
                            <td>{item.title}</td>
                            <td>{zoneOf(item)}</td>
                            <td>{sameLocalDay(startsAt, now) ? timeText(item.starts_at) : dateTimeText(item.starts_at)}</td>
                            <td>{late ? t("cleaning.state.late") : startsAt > endOfToday ? t("cleaning.state.upcoming") : t("cleaning.state.toDo")}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ))
            )}
          </Panel>

          <Panel id="cleaning.today.done" t={t} title={t("cleaning.today.doneTitle")}>
            {doneToday.length === 0 ? (
              <p className="muted">{t("cleaning.today.noneDone")}</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>{t("cleaning.planElement")}</th>
                    <th>{t("inv2.zone")}</th>
                    <th>{t("cleaning.col.doneAt")}</th>
                    <th>{t("cleaning.col.how")}</th>
                  </tr>
                </thead>
                <tbody>
                  {doneToday.map((item) => {
                    const office = officeValidationOf(item);
                    return (
                      <tr key={item.id}>
                        <td>{item.title}</td>
                        <td>{zoneOf(item)}</td>
                        <td>{timeText(item.completed_at)}</td>
                        <td>
                          {office ? (
                            <>
                              <span className="status-chip status-chip--report-pending_review">{t("cleaning.how.office")}</span>{" "}
                              {String(office.validated_by || "")} · {String(office.note || "")}
                            </>
                          ) : (
                            <>
                              <span className="status-chip status-chip--report-validated">{t("cleaning.how.traccia")}</span>
                              {item.completed_by_name ? ` ${item.completed_by_name}` : null}
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Panel>

          <Panel id="cleaning.today.office" t={t} title={t("cleaning.office.title")} defaultFolded canExpand={false}>
            <p className="muted">{t("cleaning.office.explain")}</p>
            {validationZones.length === 0 ? (
              <p className="muted">{t("cleaning.noPending")}</p>
            ) : (
              <form onSubmit={(e) => void onValidateZone(e)}>
                <label>{t("inv2.zone")}</label>
                <select value={validationZone} onChange={(e) => setValidationZone(e.target.value)}>
                  <option value="">{t("action.select")}</option>
                  {validationZones.map(([key, label]) => (
                    <option key={key} value={key}>
                      {label} ({validatable.filter((item) => zoneKeyOf(item) === key).length})
                    </option>
                  ))}
                </select>
                <label>{t("cleaning.office.by")}</label>
                <input value={validatorName} onChange={(e) => setValidatorName(e.target.value)} maxLength={120} />
                <label>{t("purchases.col.reason")}</label>
                <input
                  value={validationNote}
                  onChange={(e) => setValidationNote(e.target.value)}
                  maxLength={500}
                  placeholder={t("cleaning.office.notePlaceholder")}
                />
                <button type="submit" disabled={disabled || !validationZone || !validatorName.trim() || !validationNote.trim()}>
                  {t("cleaning.office.submit")}
                </button>
              </form>
            )}
          </Panel>

          <Panel id="cleaning.today.afterUse" t={t} title={t("cleaning.afterUseTitle")} defaultFolded>
            {afterUsePlans.length === 0 ? (
              <p className="muted">{t("cleaning.noAfterUse")}</p>
            ) : (
              <ul className="clean-list">
                {afterUsePlans.map((plan) => (
                  <li key={plan.id}>
                    {elementOf(plan.element)?.name || "-"} · {plan.sector_name || "-"}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      ) : null}

      {tab === "plan" ? (
        <div className="grid grid-single">
          <div className="space-tabs no-print">
            <button type="button" className={planView === "pnd" ? "space-tab-btn space-tab-btn--compact space-tab-btn--active" : "space-tab-btn space-tab-btn--compact"} onClick={() => setPlanView("pnd")}>
              {t("cleaning.pnd.viewDocument")}
            </button>
            <button type="button" className={planView === "manage" ? "space-tab-btn space-tab-btn--compact space-tab-btn--active" : "space-tab-btn space-tab-btn--compact"} onClick={() => setPlanView("manage")}>
              {t("cleaning.pnd.viewManage")}
            </button>
          </div>
          {planView === "pnd" ? (
            <Panel id="cleaning.pnd" t={t} title={t("cleaning.pnd.title")}>
              <CleaningPndView
                t={t}
                lang={lang}
                siteName={siteName}
                plans={plans}
                elements={elements}
                categories={categories}
                procedures={procedures}
                siteProducts={productRows}
                noZoneLabel={t("cleaning.noZone")}
              />
            </Panel>
          ) : null}
          {planView === "manage" && isPlanFormOpen ? (
            <Panel
              id="cleaning.plan.form"
              t={t}
              title={editingPlanId ? t("cleaning.updatePlan") : t("cleaning.newPlan")}
              canExpand={false}
              canFold={false}
            >
              {elements.length === 0 ? (
                <p className="muted">{t("cleaning.plan.needElements")}</p>
              ) : (
                <form onSubmit={(e) => void onSavePlan(e)} className="cleaning-form">
                  {editingProtocolPlan ? (
                    <p className="cleaning-selection">
                      {t("cleaning.plan.fromCategoryEdit", { category: categoryName_(elementOf(editingProtocolPlan.element)?.category) || "-" })}
                    </p>
                  ) : null}
                  <label>{t("cleaning.planElement")}</label>
                  <select value={planElementId} onChange={(e) => onPlanElementChange(e.target.value)} required disabled={Boolean(editingProtocolPlan)}>
                    <option value="">{t("cleaning.selectElement")}</option>
                    {elements.map((element) => (
                      <option key={element.id} value={element.id}>{element.name}</option>
                    ))}
                  </select>
                  <label>{t("cleaning.cadence")}</label>
                  <select value={planCadence} onChange={(e) => setPlanCadence(e.target.value)} disabled={Boolean(editingProtocolPlan)}>
                    {CADENCES.map((cadence) => (
                      <option key={cadence} value={cadence}>{t(`cleaning.cadence.${cadence}`)}</option>
                    ))}
                  </select>
                  <label>{editingPlanId ? t("inv2.zone") : t("cleaning.planAreas")}</label>
                  {editingPlanId ? (
                    <select value={planZoneIds[0] || ""} onChange={(e) => setPlanZoneIds(e.target.value ? [e.target.value] : [])} disabled={Boolean(editingProtocolPlan)}>
                      <option value="">{t("cleaning.noneOption")}</option>
                      {sectors.map((sector) => (
                        <option key={sector.id} value={sector.id}>{sector.name}</option>
                      ))}
                    </select>
                  ) : (
                    zoneCheckboxes(planZoneIds, setPlanZoneIds)
                  )}
                  <label>{t("cleaning.planStartDate")}</label>
                  <input type="date" value={planStartDate} onChange={(e) => setPlanStartDate(e.target.value)} disabled={Boolean(editingProtocolPlan)} />
                  {planCadence !== "after_use" ? (
                    <>
                      <label>{t("cleaning.planDueTime")}</label>
                      <input type="time" value={planDueTime} onChange={(e) => setPlanDueTime(e.target.value)} />
                    </>
                  ) : null}
                  <div className="entry-actions">
                    <button type="submit" disabled={disabled || !planElementId}>
                      {editingPlanId ? t("cleaning.updatePlan") : t("cleaning.createPlan")}
                    </button>
                    <button type="button" onClick={() => { resetPlanForm(); setIsPlanFormOpen(false); }}>
                      {t("connectors.cancel")}
                    </button>
                  </div>
                </form>
              )}
            </Panel>
          ) : null}

          {planView === "manage" ? (
          <Panel
            id="cleaning.plan.table"
            t={t}
            title={t("cleaning.plan.title")}
            actions={
              !isPlanFormOpen ? (
                <button type="button" onClick={openNewPlan} disabled={disabled} title={t("cleaning.singlePlanHint")}>{t("cleaning.singlePlan")}</button>
              ) : null
            }
          >
            <p className="muted">{t("cleaning.plan.explain")}</p>
            {sortedPlans.length === 0 ? (
              <p className="muted">{t("cleaning.noPlans")}</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>{t("inv2.zone")}</th>
                    <th>{t("cleaning.planElement")}</th>
                    <th>{t("cleaning.cadence")}</th>
                    <th>{t("cleaning.planDueTime")}</th>
                    <th>{t("cleaning.planStartDate")}</th>
                    <th>{t("cleaning.elementProcedure")}</th>
                    <th>{t("cleaning.col.source")}</th>
                    <th>{t("report.statusFilter")}</th>
                    <th>{t("common.action")}</th>
                  </tr>
                </thead>
                {plansByZone.map((group) => (
                <tbody key={group.label}>
                  <tr className="cleaning-zone-row">
                    <th colSpan={9}>{group.label} <span className="muted">({group.items.length})</span></th>
                  </tr>
                  {group.items.map((plan) => {
                    const element = elementOf(plan.element);
                    return (
                      <tr key={plan.id} className={plan.is_active === false ? "cleaning-row--inactive" : undefined}>
                        <td>{plan.sector_name || "-"}</td>
                        <td>{element?.name || "-"}</td>
                        <td>{t(`cleaning.cadence.${plan.cadence}`)}</td>
                        <td>
                          {plan.cadence === "after_use" ? "-" : (plan.due_time || "").slice(0, 5)}
                          {plan.time_overridden ? <span className="muted"> · {t("cleaning.ownTime")}</span> : null}
                        </td>
                        <td>{plan.start_date}</td>
                        <td>{procedureOf(plan.procedure || element?.procedure)?.name || "-"}</td>
                        <td>{plan.routine ? categoryName_(element?.category) || t("cleaning.source.category") : t("cleaning.source.single")}</td>
                        <td>{plan.is_active === false ? t("cleaning.planInactive") : t("cleaning.planActive")}</td>
                        <td>
                          <div className="entry-actions">
                            <button type="button" onClick={() => openEditPlan(plan)} disabled={disabled}>{t("action.edit")}</button>
                            <button type="button" onClick={() => void onTogglePlan(plan)} disabled={disabled}>
                              {plan.is_active === false ? t("cleaning.activatePlan") : t("cleaning.deactivatePlan")}
                            </button>
                            {!plan.routine ? (
                              <button type="button" className="danger-btn" onClick={() => void onDeletePlan(plan)} disabled={disabled}>
                                {t("action.delete")}
                              </button>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                ))}
              </table>
            )}
          </Panel>
          ) : null}
        </div>
      ) : null}

      {tab === "elements" ? (
        <div className="grid grid-single">
          <Panel
            id="cleaning.elements.form"
            t={t}
            title={t("cleaning.addElements")}
            canExpand={false}
          >
            {editingElementId ? (
              <p className="muted">{t("cleaning.editingInList")}</p>
            ) : (
            <form onSubmit={(e) => void onSaveElements(e)} className="cleaning-form">
                <>
                  <label>{t("cleaning.elementSearch")}</label>
                  <p className="muted cleaning-hint">{t("cleaning.elementSearchHint")}</p>
                  <div className="cleaning-add-row">
                    <div className="cleaning-search">
                      <input
                        value={elementName}
                        maxLength={200}
                        autoComplete="off"
                        role="combobox"
                        aria-expanded={isSearchOpen && searchMatches.length > 0}
                        aria-controls="cleaning-search-list"
                        onChange={(e) => {
                          setElementName(e.target.value);
                          setSearchIndex(-1);
                          setIsSearchOpen(true);
                        }}
                        onFocus={() => setIsSearchOpen(true)}
                        onBlur={() => window.setTimeout(() => setIsSearchOpen(false), 150)}
                        onKeyDown={(e) => {
                          const choosable = searchMatches;
                          if (e.key === "ArrowDown") {
                            e.preventDefault();
                            setSearchIndex((index) => Math.min(index + 1, choosable.length - 1));
                          } else if (e.key === "ArrowUp") {
                            e.preventDefault();
                            setSearchIndex((index) => Math.max(index - 1, -1));
                          } else if (e.key === "Escape") {
                            setIsSearchOpen(false);
                          } else if (e.key === "Enter") {
                            e.preventDefault();
                            addPending(searchIndex >= 0 && choosable[searchIndex] ? choosable[searchIndex].name : elementName);
                          }
                        }}
                      />
                      {isSearchOpen && searchMatches.length > 0 ? (
                        <ul className="cleaning-search__list" id="cleaning-search-list" role="listbox">
                          {searchMatches.map((item, index) => (
                            <li
                              key={item.name}
                              role="option"
                              aria-selected={index === searchIndex}
                              className={index === searchIndex ? "cleaning-search__item cleaning-search__item--active" : "cleaning-search__item"}
                              onMouseDown={(e) => {
                                e.preventDefault();
                                addPending(item.name);
                              }}
                            >
                              {item.name}
                              {item.zones.length ? (
                                <span className="muted"> · {t("cleaning.alreadyIn", { zones: item.zones.join(", ") })}</span>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                    <button type="button" onClick={() => addPending(elementName)} disabled={!elementName.trim()}>
                      {t("cleaning.addToList")}
                    </button>
                  </div>
                  {pendingNames.length > 0 ? (
                    <div className="cleaning-selection">
                      <strong>{t("cleaning.toAdd")}</strong>
                      <div className="cleaning-chips">
                        {pendingNames.map((name) => (
                          <button
                            key={name}
                            type="button"
                            className="cleaning-chip cleaning-chip--on"
                            onClick={() => togglePending(name)}
                            aria-label={t("cleaning.removeFromList", { name })}
                          >
                            {name} ×
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : null}
                  {suggestionNames.length > 0 ? (
                    <details className="cleaning-frequent">
                      <summary>{t("cleaning.suggestions")} ({suggestionNames.length})</summary>
                      <p className="muted">{t("cleaning.suggestionsHint")}</p>
                      <div className="cleaning-chips">
                        {suggestionNames.map((name) => {
                          const on = isPending(name);
                          return (
                            <button
                              key={name}
                              type="button"
                              className={on ? "cleaning-chip cleaning-chip--on" : "cleaning-chip"}
                              aria-pressed={on}
                              onClick={() => togglePending(name)}
                            >
                              {on ? "✓ " : ""}{name}
                            </button>
                          );
                        })}
                      </div>
                    </details>
                  ) : null}
                </>
              <label>{t("cleaning.elementZones")}</label>
              {zoneCheckboxes(elementZoneIds, setElementZoneIds)}
              <>
                  <label>{t("cleaning.quantity")}</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={elementQuantity}
                    onChange={(e) => setElementQuantity(Number(e.target.value) || 1)}
                    className="cleaning-quantity"
                  />
                  <p className="muted cleaning-hint">{t("cleaning.quantityHint")}</p>
              </>
              <label>{t("cleaning.elementCategory")}</label>
              <select value={elementCategory} onChange={(e) => setElementCategory(e.target.value)}>
                <option value="">{t("cleaning.noneOption")}</option>
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.id}>{cat.name}</option>
                ))}
              </select>
              {protocolText(elementCategory) ? (
                <p className="cleaning-selection">{t("cleaning.protocolWillApply", { protocol: protocolText(elementCategory) })}</p>
              ) : (
                <p className="muted cleaning-hint">{t("cleaning.categoryHint")}</p>
              )}
              <label>{t("cleaning.singleProcedure")}</label>
              <select value={elementProcedure} onChange={(e) => setElementProcedure(e.target.value)}>
                <option value="">{t("cleaning.noneOption")}</option>
                {procedures.map((proc) => (
                  <option key={proc.id} value={proc.id}>{proc.name}</option>
                ))}
              </select>
              <div className="entry-actions">
                <button type="submit" disabled={disabled || (!elementName.trim() && pendingNames.length === 0)}>
                  {t("cleaning.addCount", {
                        count:
                          withName(pendingNames, elementName).length *
                          Math.max(1, elementZoneIds.length) *
                          Math.max(1, Math.min(20, Math.floor(elementQuantity) || 1)),
                      })}
                </button>
                {pendingNames.length || elementName ? (
                  <button type="button" onClick={resetElementForm}>{t("connectors.cancel")}</button>
                ) : null}
              </div>
            </form>
            )}
          </Panel>

          <Panel id="cleaning.elements.table" t={t} title={t("cleaning.elementsTitle")}>
            {uncategorizedCount ? (
              <div className="entry-actions">
                <button type="button" onClick={() => setOnlyUncategorized((value) => !value)} aria-pressed={onlyUncategorized}>
                  {onlyUncategorized ? t("cleaning.showAllEquipment") : t("cleaning.onlyUncategorized", { count: uncategorizedCount })}
                </button>
              </div>
            ) : null}
            {elements.length === 0 ? (
              <p className="muted">{t("cleaning.noElements")}</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>{t("cleaning.planElement")}</th>
                    <th>{t("cleaning.elementZones")}</th>
                    <th>{t("cleaning.elementCategory")}</th>
                    <th>{t("cleaning.col.plans")}</th>
                    <th>{t("common.action")}</th>
                  </tr>
                </thead>
                {visibleByZone.map((group) => (
                <tbody key={group.key}>
                  <tr className="cleaning-zone-row">
                    <th colSpan={5}>{group.label} <span className="muted">({group.items.length})</span></th>
                  </tr>
                  {group.items.map((element) => (
                    <Fragment key={`${group.key}-${element.id}`}>
                    <tr>
                      <td>{element.name}</td>
                      <td>{element.areas.map((area) => area.sector_name).join(", ") || "-"}</td>
                      <td>{categoryName_(element.category) || <span className="cleaning-warning">{t("cleaning.uncategorized")}</span>}</td>
                      <td>{plansCount(element.id)}</td>
                      <td>
                        <div className="entry-actions">
                          <button
                            type="button"
                            onClick={() => openEditElement(element, `${group.key}-${element.id}`)}
                            disabled={disabled || Boolean(editingElementId)}
                          >
                            {t("action.edit")}
                          </button>
                          <button
                            type="button"
                            onClick={() => void onAddUnit(element)}
                            disabled={disabled}
                            title={t("cleaning.addUnitHint")}
                          >
                            {t("cleaning.addUnit")}
                          </button>
                          <button type="button" className="danger-btn" onClick={() => void onDeleteElement(element)} disabled={disabled}>
                            {t("action.delete")}
                          </button>
                        </div>
                      </td>
                    </tr>
                    {editingRowKey === `${group.key}-${element.id}` ? (
                      <tr className="cleaning-edit-row">
                        <td colSpan={5}>
                          <form onSubmit={(e) => void onSaveElements(e)} className="cleaning-form">
                            <label>{t("cleaning.elementName")}</label>
                            <input value={elementName} onChange={(e) => setElementName(e.target.value)} maxLength={200} autoFocus />
                            <label>{t("cleaning.elementZones")}</label>
                            {zoneCheckboxes(elementZoneIds, setElementZoneIds)}
                            <label>{t("cleaning.elementCategory")}</label>
                            <select value={elementCategory} onChange={(e) => setElementCategory(e.target.value)}>
                              <option value="">{t("cleaning.noneOption")}</option>
                              {categories.map((cat) => (
                                <option key={cat.id} value={cat.id}>{cat.name}</option>
                              ))}
                            </select>
                            {protocolText(elementCategory) ? (
                              <p className="cleaning-selection">{t("cleaning.protocolWillApply", { protocol: protocolText(elementCategory) })}</p>
                            ) : (
                              <p className="muted cleaning-hint">{t("cleaning.categoryHint")}</p>
                            )}
                            <label>{t("cleaning.singleProcedure")}</label>
                            <select value={elementProcedure} onChange={(e) => setElementProcedure(e.target.value)}>
                              <option value="">{t("cleaning.noneOption")}</option>
                              {procedures.map((proc) => (
                                <option key={proc.id} value={proc.id}>{proc.name}</option>
                              ))}
                            </select>
                            <div className="entry-actions">
                              <button type="submit" disabled={disabled || !elementName.trim()}>{t("connectors.save")}</button>
                              <button type="button" onClick={resetElementForm}>{t("connectors.cancel")}</button>
                            </div>
                          </form>
                        </td>
                      </tr>
                    ) : null}
                    </Fragment>
                  ))}
                </tbody>
                ))}
              </table>
            )}
          </Panel>
        </div>
      ) : null}

      {tab === "categories" ? (
        <div className="grid grid-single">
          <Panel id="cleaning.categories.new" t={t} title={editingCategoryId ? t("cleaning.editCategory") : t("cleaning.newCategory")} canExpand={false}>
            <p className="muted">{t("cleaning.library.categoriesHint")}</p>
            <form onSubmit={(e) => void onSaveCategory(e)} className="cleaning-form">
              <label>{t("cleaning.categoryName")}</label>
              <input value={categoryName} onChange={(e) => setCategoryName(e.target.value)} placeholder={t("cleaning.categoryNamePlaceholder")} />
              <label>{t("cleaning.categoryDesc")}</label>
              <input value={categoryDescription} onChange={(e) => setCategoryDescription(e.target.value)} placeholder={t("cleaning.categoryDescPlaceholder")} />
              <div className="entry-actions">
                <button type="submit" disabled={disabled || !categoryName.trim()}>
                  {editingCategoryId ? t("connectors.save") : t("cleaning.createCategory")}
                </button>
                {editingCategoryId ? <button type="button" onClick={resetCategoryForm}>{t("connectors.cancel")}</button> : null}
              </div>
            </form>
          </Panel>

          {categories.length === 0 ? (
            <p className="muted">{t("cleaning.noCategories")}</p>
          ) : (
            categories.map((cat) => {
              const routines = cat.routines || [];
              const members = elements.filter((element) => element.category === cat.id).sort((a, b) => a.name.localeCompare(b.name));
              const count = members.length;
              const activeLines = routines.filter((routine) => routine.is_active !== false).length;
              const memberIds = new Set(members.map((element) => element.id));
              const catPlans = plans.filter((plan) => plan.routine && plan.is_active && memberIds.has(plan.element)).length;
              const isFormHere = ficheTarget?.categoryId === cat.id;
              const isPickerHere = pickerCategoryId === cat.id;
              const pickable = elementsByZone
                .map((group) => ({
                  ...group,
                  items: group.items.filter((element) => element.category !== cat.id && (!pickerOnlyFree || !element.category)),
                }))
                .filter((group) => group.items.length > 0);
              // Equipment already in another category, hidden while "only those without category" is on.
              const hiddenInPicker = elements.filter((element) => element.category && element.category !== cat.id).length;
              return (
                <Panel
                  key={cat.id}
                  id={`cleaning.category.${cat.id}`}
                  t={t}
                  title={cat.name}
                  subtitle={`${cat.description ? `${cat.description} · ` : ""}${t("cleaning.categoryElements", { count })}`}
                  actions={
                    <div className="entry-actions">
                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => {
                          setEditingCategoryId(cat.id);
                          setCategoryName(cat.name);
                          setCategoryDescription(cat.description || "");
                          window.scrollTo({ top: 0, behavior: "smooth" });
                        }}
                      >
                        {t("action.edit")}
                      </button>
                      <button type="button" className="danger-btn" disabled={disabled} onClick={() => void onDeleteCategory(cat)}>
                        {t("action.delete")}
                      </button>
                    </div>
                  }
                >
                  {count && activeLines ? (
                    <p className="cleaning-selection">{t("cleaning.categoryStatus.ok", { count, lines: activeLines, plans: catPlans })}</p>
                  ) : count ? (
                    <p className="cleaning-warning">{t("cleaning.categoryStatus.noProtocol", { count })}</p>
                  ) : activeLines ? (
                    <p className="cleaning-warning">{t("cleaning.categoryStatus.noEquipment", { lines: activeLines })}</p>
                  ) : (
                    <p className="cleaning-warning">{t("cleaning.categoryStatus.empty")}</p>
                  )}
                  <h4>{t("cleaning.equipmentTitle")}</h4>
                  {members.length ? (
                    <ul className="cleaning-equipment-list">
                      {members.map((element) => (
                        <li key={element.id}>
                          {element.name}
                          {element.areas.length ? <span className="muted"> · {element.areas.map((area) => area.sector_name).join(", ")}</span> : null}
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => void onUnlinkEquipment(element)}
                            title={t("cleaning.unlinkEquipment")}
                            aria-label={`${t("cleaning.unlinkEquipment")}: ${element.name}`}
                          >
                            ×
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">{t("cleaning.categoryNoEquipment")}</p>
                  )}
                  {isPickerHere ? (
                    <div className="cleaning-picker">
                      <label>
                        <input type="checkbox" checked={pickerOnlyFree} onChange={(e) => setPickerOnlyFree(e.target.checked)} />
                        {t("cleaning.pickerOnlyFree")}
                      </label>
                      {pickerOnlyFree && hiddenInPicker ? (
                        <p className="muted cleaning-hint">{t("cleaning.pickerHidden", { count: hiddenInPicker })}</p>
                      ) : null}
                      {pickable.length === 0 ? (
                        <p className="muted">{t("cleaning.pickerNothing")}</p>
                      ) : (
                        pickable.map((group) => (
                          <div key={group.key}>
                            <div className="cleaning-picker__zone">{group.label}</div>
                            {group.items.map((element) => (
                              <label key={`${group.key}-${element.id}`}>
                                <input
                                  type="checkbox"
                                  checked={pickerSelection.includes(element.id)}
                                  onChange={() =>
                                    setPickerSelection((current) =>
                                      current.includes(element.id) ? current.filter((id) => id !== element.id) : [...current, element.id],
                                    )
                                  }
                                />
                                {element.name}
                                {element.category ? <span className="muted"> · {categoryName_(element.category)}</span> : null}
                              </label>
                            ))}
                          </div>
                        ))
                      )}
                      <div className="entry-actions">
                        <button type="button" disabled={disabled || pickerSelection.length === 0} onClick={() => void onLinkPicked(cat)}>
                          {t("cleaning.linkEquipmentCount", { count: pickerSelection.length })}
                        </button>
                        <button type="button" onClick={() => setPickerCategoryId("")}>{t("connectors.cancel")}</button>
                      </div>
                    </div>
                  ) : (
                    <div className="entry-actions">
                      <button type="button" disabled={disabled} onClick={() => openPicker(cat.id)}>
                        {t("cleaning.linkEquipment")}
                      </button>
                    </div>
                  )}
                  <h4>{t("cleaning.fiche.title")}</h4>
                  {routines.length === 0 ? (
                    <p className="muted">{t("cleaning.noRoutines")}</p>
                  ) : (
                    routines.map((routine) => {
                      const proc = procedureOf(routine.procedure);
                      if (isFormHere && ficheTarget?.routine?.id === routine.id) return null;
                      return (
                        <div key={routine.id} className={routine.is_active === false ? "cleaning-fiche-row cleaning-fiche-row--off" : "cleaning-fiche-row"}>
                          <CleaningFicheView
                            t={t}
                            name={proc?.name || "-"}
                            cadence={routine.cadence}
                            time={routine.due_time}
                            steps={toSteps(proc?.steps)}
                            executedBy={routine.executed_by}
                            checkedBy={routine.checked_by}
                            sourceNote={routine.source_note || ""}
                            siteProducts={siteProducts}
                          />
                          <div className="entry-actions">
                            <button type="button" disabled={disabled || Boolean(ficheTarget)} onClick={() => setFicheTarget({ categoryId: cat.id, routine })}>{t("action.edit")}</button>
                            <button type="button" className="danger-btn" disabled={disabled || Boolean(ficheTarget)} onClick={() => void onDeleteRoutine(routine)}>
                              {t("action.delete")}
                            </button>
                          </div>
                        </div>
                      );
                    })
                  )}
                  {isFormHere && ficheTarget ? (
                    <CleaningFicheEditor
                      key={ficheTarget.routine?.id || "new"}
                      t={t}
                      initial={ficheDraftOf(cat.id, ficheTarget.routine)}
                      library={procedures}
                      sharedWith={ficheTarget.routine ? categoriesUsing(ficheTarget.routine.procedure || null, ficheTarget.routine.id) : []}
                      busy={disabled}
                      onCancel={() => setFicheTarget(null)}
                      onSave={(draft, scope) => void onSaveFiche(cat.id, ficheTarget.routine, draft, scope)}
                    />
                  ) : (
                    <div className="entry-actions">
                      <button type="button" disabled={disabled || Boolean(ficheTarget)} onClick={() => setFicheTarget({ categoryId: cat.id, routine: null })}>
                        {t("cleaning.fiche.add")}
                      </button>
                    </div>
                  )}
                </Panel>
              );
            })
          )}
        </div>
      ) : null}

      {tab === "procedures" ? (
        <div className="grid grid-single">
          <Panel id="cleaning.siteProducts" t={t} title={t("cleaning.siteProducts.title")}>
            <p className="muted">{t("cleaning.siteProducts.hint")}</p>
            <table className="cleaning-products-table">
              <thead>
                <tr>
                  <th>{t("cleaning.siteProducts.type")}</th>
                  <th>{t("cleaning.siteProducts.product")}</th>
                  <th>{t("cleaning.siteProducts.dilution")}</th>
                  <th>{t("cleaning.siteProducts.contactTime")}</th>
                  <th>{t("cleaning.siteProducts.technicalSheet")}</th>
                  <th>{t("cleaning.siteProducts.safetySheet")}</th>
                </tr>
              </thead>
              <tbody>
                {PRODUCT_TYPES.map((type) => {
                  const row = productDrafts[type] || EMPTY_PRODUCT;
                  const set = (patch: Partial<SiteProduct>) =>
                    setProductDrafts((current) => ({ ...current, [type]: { ...(current[type] || EMPTY_PRODUCT), ...patch } }));
                  const label = productLabel(t, type);
                  return (
                    <tr key={type}>
                      <td>{label}</td>
                      <td>
                        <input value={row.product} maxLength={200} onChange={(e) => set({ product: e.target.value })} placeholder={t("cleaning.siteProducts.placeholder")} aria-label={`${t("cleaning.siteProducts.product")}: ${label}`} />
                      </td>
                      <td>
                        <input value={row.dilution} maxLength={120} disabled={!row.product.trim()} onChange={(e) => set({ dilution: e.target.value })} placeholder={t("cleaning.siteProducts.dilutionPlaceholder")} aria-label={`${t("cleaning.siteProducts.dilution")}: ${label}`} />
                      </td>
                      <td>
                        <input value={row.contact_time} maxLength={80} disabled={!row.product.trim()} onChange={(e) => set({ contact_time: e.target.value })} placeholder={t("cleaning.siteProducts.contactTimePlaceholder")} aria-label={`${t("cleaning.siteProducts.contactTime")}: ${label}`} />
                      </td>
                      {(["technical_sheet_url", "safety_sheet_url"] as const).map((field) => (
                        <td key={field}>
                          <div className="cleaning-link-cell">
                            <input
                              type="url"
                              value={row[field]}
                              maxLength={500}
                              disabled={!row.product.trim()}
                              onChange={(e) => set({ [field]: e.target.value })}
                              placeholder="https://"
                              aria-label={`${t(field === "technical_sheet_url" ? "cleaning.siteProducts.technicalSheet" : "cleaning.siteProducts.safetySheet")}: ${label}`}
                            />
                            {isWebLink(productRows[type]?.[field]) ? (
                              <a href={productRows[type]![field]} target="_blank" rel="noopener noreferrer">{t("cleaning.siteProducts.open")}</a>
                            ) : null}
                          </div>
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="muted cleaning-hint">{t("cleaning.siteProducts.sheetsHint")}</p>
            <div className="entry-actions">
              <button type="button" disabled={disabled || !siteId} onClick={() => void onSaveSiteProducts()}>{t("connectors.save")}</button>
            </div>
          </Panel>
          <Panel id="cleaning.library.procedures" t={t} title={t("cleaning.procedureTitle")}>
            <p className="muted">{t("cleaning.library.proceduresHint")}</p>
            <form onSubmit={(e) => void onSaveProcedure(e)} className="cleaning-form">
              <label>{t("cleaning.procedureName")}</label>
              <input value={procedureName} onChange={(e) => setProcedureName(e.target.value)} placeholder={t("cleaning.procedureNamePlaceholder")} />
              <label>{t("cleaning.procedureSteps")}</label>
              <CleaningStepsEditor t={t} steps={procedureSteps} onChange={setProcedureSteps} />
              <label>{t("cleaning.procedureNotes")}</label>
              <input value={procedureNotes} onChange={(e) => setProcedureNotes(e.target.value)} placeholder={t("cleaning.procedureNotesPlaceholder")} />
              <div className="entry-actions">
                <button type="submit" disabled={disabled || !procedureName.trim()}>
                  {editingProcedureId ? t("connectors.save") : t("cleaning.createProcedure")}
                </button>
                {editingProcedureId ? <button type="button" onClick={resetProcedureForm}>{t("connectors.cancel")}</button> : null}
              </div>
            </form>
            {procedures.length === 0 ? (
              <p className="muted">{t("cleaning.noProcedures")}</p>
            ) : (
              <ul className="clean-list">
                {procedures.map((proc) => (
                  <li key={proc.id}>
                    <strong>{proc.name}</strong>
                    <CleaningStepsList t={t} steps={toSteps(proc.steps)} siteProducts={siteProducts} />
                    {proc.notes ? <div className="muted">{proc.notes}</div> : null}
                    <div className="muted">
                      {categoriesUsing(proc.id).length
                        ? t("cleaning.fiche.usedBy", { names: categoriesUsing(proc.id).join(", ") })
                        : t("cleaning.fiche.unused")}
                    </div>
                    <div className="entry-actions">
                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => {
                          setEditingProcedureId(proc.id);
                          setProcedureName(proc.name);
                          setProcedureCategory(proc.category || "");
                          setProcedureSteps(toSteps(proc.steps));
                          setProcedureNotes(proc.notes || "");
                        }}
                      >
                        {t("action.edit")}
                      </button>
                      <button
                        type="button"
                        className="danger-btn"
                        disabled={disabled}
                        onClick={() => {
                          if (window.confirm(t("cleaning.confirmDeleteProcedure"))) {
                            void deleteAndReload(`/haccp/cleaning/procedures/${proc.id}/`, "op.saveCleaningProcedure", false);
                          }
                        }}
                      >
                        {t("action.delete")}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      ) : null}
    </div>
  );
}
