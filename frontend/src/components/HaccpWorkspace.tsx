import { useState } from "react";
import type { FormEvent } from "react";
import { Panel } from "./Panel";

type HaccpOcrQueueItem = {
  document_id: string;
  filename: string;
  document_type: "goods_receipt" | "invoice" | "label_capture";
  document_status: string;
  validation_status: string;
  extraction?: {
    confidence?: string | null;
    status?: string | null;
    normalized_payload?: Record<string, unknown>;
  } | null;
};

type HaccpScheduleItem = {
  id: string;
  task_type: "label_print" | "temperature_register" | "cleaning";
  title: string;
  area?: string | null;
  sector?: string | null;
  sector_code?: string | null;
  sector_label?: string | null;
  cold_point?: string | null;
  cold_point_code?: string | null;
  cold_point_label?: string | null;
  equipment_type?: "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER" | "" | null;
  starts_at: string;
  ends_at?: string | null;
  status: "planned" | "done" | "skipped" | "cancelled";
  metadata?: Record<string, unknown> | null;
};

type CleaningCategory = {
  id: string;
  name: string;
  description?: string | null;
  is_active?: boolean;
};

type CleaningProcedure = {
  id: string;
  category?: string | null;
  name: string;
  steps?: string[];
  notes?: string | null;
  is_active?: boolean;
};

type CleaningElementArea = {
  id?: string;
  sector_id: string;
  sector_name: string;
  sort_order?: number;
  is_active?: boolean;
};

type CleaningElement = {
  id: string;
  site: string;
  name: string;
  category?: string | null;
  procedure?: string | null;
  is_global?: boolean;
  is_active?: boolean;
  metadata?: Record<string, unknown>;
  areas: CleaningElementArea[];
};

type CleaningPlan = {
  id: string;
  site: string;
  element: string;
  sector_id?: string | null;
  sector_name?: string | null;
  cadence: string;
  due_time: string;
  start_date: string;
  timezone?: string | null;
  is_active?: boolean;
  metadata?: Record<string, unknown>;
};

type HaccpLabelProfile = {
  id: string;
  name: string;
  category?: string | null;
  template_type: "PREPARATION" | "RAW_MATERIAL" | "TRANSFORMATION";
  shelf_life_value?: number | null;
  shelf_life_unit?: "hours" | "days" | "months" | null;
  packaging?: string | null;
  storage_hint?: string | null;
  allergens_text?: string | null;
  is_active?: boolean;
};

type HaccpLabelSession = {
  id: string;
  profile_id: string;
  profile_name?: string | null;
  planned_schedule_id?: string | null;
  source_lot_code?: string | null;
  quantity: number;
  status: "planned" | "done" | "cancelled";
  created_at?: string | null;
};

type HaccpSectorItem = {
  id: string;
  internal_id?: string | null;
  external_code?: string | null;
  name: string;
};

type HaccpColdPointItem = {
  id: string;
  internal_id?: string | null;
  external_code?: string | null;
  sector?: string | null;
  name: string;
  equipment_type?: "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER" | "" | null;
};

type HaccpViewKey = "temperature" | "labels" | "cleaning";

export const HACCP_VIEWS: Array<{ key: HaccpViewKey; labelKey: string; descKey: string }> = [
  { key: "temperature", labelKey: "haccp.view.temperature", descKey: "haccp.view.temperatureDesc" },
  { key: "labels", labelKey: "haccp.view.labels", descKey: "haccp.view.labelsDesc" },
  { key: "cleaning", labelKey: "haccp.view.cleaning", descKey: "haccp.view.cleaningDesc" },
];

const LABEL_CATEGORY_KEYS: Record<string, string> = {
  Carni: "haccp.labelCategory.meat",
  Pesci: "haccp.labelCategory.fish",
  Formaggi: "haccp.labelCategory.cheese",
  Salse: "haccp.labelCategory.sauces",
  Pasticceria: "haccp.labelCategory.pastry",
  Verdure: "haccp.labelCategory.vegetables",
  Base: "haccp.labelCategory.base",
  Altro: "haccp.labelCategory.other",
};

const EQUIPMENT_KEYS: Record<string, string> = {
  FRIDGE: "haccp.equipment.fridge",
  FREEZER: "haccp.equipment.freezer",
  COLD_ROOM: "haccp.equipment.coldRoom",
  OTHER: "haccp.equipment.other",
};

const TEMPLATE_KEYS: Record<string, string> = {
  PREPARATION: "haccp.template.preparation",
  RAW_MATERIAL: "haccp.template.rawMaterial",
  TRANSFORMATION: "haccp.template.transformation",
};

const SHELF_LIFE_UNIT_KEYS: Record<string, string> = {
  hours: "common.unit.hours",
  days: "common.unit.days",
  months: "common.unit.months",
};

const HACCP_STATUS_KEYS: Record<string, string> = {
  planned: "haccp.status.planned",
  done: "haccp.status.done",
  skipped: "haccp.status.skipped",
  cancelled: "haccp.status.cancelled",
};

type Props = {
  siteId: string;
  isHaccpLoading: boolean;
  isHaccpSaving: boolean;
  haccpView: HaccpViewKey;
  setHaccpView: (value: HaccpViewKey) => void;
  haccpOcrQueue: HaccpOcrQueueItem[];
  haccpSchedules: HaccpScheduleItem[];
  haccpLabelProfiles: HaccpLabelProfile[];
  haccpLabelSessions: HaccpLabelSession[];
  haccpSectors: HaccpSectorItem[];
  haccpColdPoints: HaccpColdPointItem[];
  cleaningCategories: CleaningCategory[];
  cleaningProcedures: CleaningProcedure[];
  cleaningElements: CleaningElement[];
  cleaningPlans: CleaningPlan[];
  isCleaningLoading: boolean;
  newCleaningCategoryName: string;
  setNewCleaningCategoryName: (value: string) => void;
  newCleaningCategoryDescription: string;
  setNewCleaningCategoryDescription: (value: string) => void;
  newCleaningProcedureName: string;
  setNewCleaningProcedureName: (value: string) => void;
  newCleaningProcedureCategory: string;
  setNewCleaningProcedureCategory: (value: string) => void;
  newCleaningProcedureSteps: string;
  setNewCleaningProcedureSteps: (value: string) => void;
  newCleaningProcedureNotes: string;
  setNewCleaningProcedureNotes: (value: string) => void;
  newCleaningElementName: string;
  setNewCleaningElementName: (value: string) => void;
  newCleaningElementCategory: string;
  setNewCleaningElementCategory: (value: string) => void;
  newCleaningElementProcedure: string;
  setNewCleaningElementProcedure: (value: string) => void;
  newCleaningElementIsGlobal: boolean;
  setNewCleaningElementIsGlobal: (value: boolean) => void;
  newCleaningElementAreaIds: string[];
  setNewCleaningElementAreaIds: (value: string[]) => void;
  newCleaningCadence: string;
  setNewCleaningCadence: (value: string) => void;
  newCleaningDueTime: string;
  setNewCleaningDueTime: (value: string) => void;
  newCleaningStartDate: string;
  setNewCleaningStartDate: (value: string) => void;
  newCleaningPlanElementId: string;
  setNewCleaningPlanElementId: (value: string) => void;
  newCleaningPlanAreaIds: string[];
  setNewCleaningPlanAreaIds: (value: string[]) => void;
  editingCleaningPlanId: string;
  onCreateCleaningCategory: (e: FormEvent) => void | Promise<void>;
  onCreateCleaningProcedure: (e: FormEvent) => void | Promise<void>;
  onCreateCleaningElement: (e: FormEvent) => void | Promise<void>;
  onCreateCleaningPlan: (e: FormEvent) => void | Promise<void>;
  onCompleteCleaningSchedules: (scheduleIds: string[]) => void | Promise<void>;
  onEditCleaningPlan: (planId: string) => void;
  onToggleCleaningPlanActive: (planId: string, nextActive: boolean) => void | Promise<void>;
  newHaccpTitle: string;
  setNewHaccpTitle: (value: string) => void;
  selectedHaccpSectorId: string;
  setSelectedHaccpSectorId: (value: string) => void;
  selectedHaccpColdPointId: string;
  setSelectedHaccpColdPointId: (value: string) => void;
  newHaccpSectorName: string;
  setNewHaccpSectorName: (value: string) => void;
  editingHaccpSectorId: string;
  newHaccpColdPointName: string;
  setNewHaccpColdPointName: (value: string) => void;
  newHaccpColdPointEquipmentType: "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER";
  setNewHaccpColdPointEquipmentType: (value: "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER") => void;
  editingHaccpColdPointId: string;
  newHaccpStartsAt: string;
  setNewHaccpStartsAt: (value: string) => void;
  newHaccpEndsAt: string;
  setNewHaccpEndsAt: (value: string) => void;
  newLabelProfileName: string;
  setNewLabelProfileName: (value: string) => void;
  newLabelProfileCategory: string;
  setNewLabelProfileCategory: (value: string) => void;
  editingLabelProfileId: string;
  newLabelTemplateType: HaccpLabelProfile["template_type"];
  setNewLabelTemplateType: (value: HaccpLabelProfile["template_type"]) => void;
  newLabelShelfLifeValue: string;
  setNewLabelShelfLifeValue: (value: string) => void;
  newLabelShelfLifeUnit: NonNullable<HaccpLabelProfile["shelf_life_unit"]>;
  setNewLabelShelfLifeUnit: (value: NonNullable<HaccpLabelProfile["shelf_life_unit"]>) => void;
  newLabelPackaging: string;
  setNewLabelPackaging: (value: string) => void;
  newLabelStorageHint: string;
  setNewLabelStorageHint: (value: string) => void;
  newLabelAllergensText: string;
  setNewLabelAllergensText: (value: string) => void;
  selectedLabelProfileId: string;
  setSelectedLabelProfileId: (value: string) => void;
  selectedLabelPlannedScheduleId: string;
  setSelectedLabelPlannedScheduleId: (value: string) => void;
  newLabelSessionQuantity: string;
  setNewLabelSessionQuantity: (value: string) => void;
  newLabelSessionSourceLotCode: string;
  setNewLabelSessionSourceLotCode: (value: string) => void;
  loadHaccpData: () => void;
  onSetHaccpScheduleStatus: (scheduleId: string, statusValue: "planned" | "done" | "skipped" | "cancelled") => void;
  onDeleteHaccpSchedule: (scheduleId: string) => void;
  onCreateHaccpSector: (e: FormEvent) => void | Promise<void>;
  onEditHaccpSector: (sectorId: string) => void;
  onDeleteHaccpSector: (sectorId: string) => void | Promise<void>;
  onCreateHaccpColdPoint: (e: FormEvent) => void | Promise<void>;
  onEditHaccpColdPoint: (pointId: string) => void;
  onDeleteHaccpColdPoint: (pointId: string) => void | Promise<void>;
  onCreateHaccpSchedule: (
    e: FormEvent,
    forcedTaskType?: "label_print" | "temperature_register" | "cleaning"
  ) => void | Promise<void>;
  onCreateHaccpLabelProfile: (e: FormEvent) => void | Promise<void>;
  onEditHaccpLabelProfile: (profileId: string) => void;
  onDeleteHaccpLabelProfile: (profileId: string) => void | Promise<void>;
  onCreateHaccpLabelSession: (e: FormEvent) => void | Promise<void>;
  t: (key: string, vars?: Record<string, string | number>) => string;
};

export function HaccpWorkspace(props: Props) {
  const {
    siteId,
    isHaccpLoading,
    isHaccpSaving,
    haccpView,
    setHaccpView,
    haccpOcrQueue,
    haccpSchedules,
    haccpLabelProfiles,
    haccpLabelSessions,
    haccpSectors,
    haccpColdPoints,
    cleaningCategories,
    cleaningProcedures,
    cleaningElements,
    cleaningPlans,
    isCleaningLoading,
    newCleaningCategoryName,
    setNewCleaningCategoryName,
    newCleaningCategoryDescription,
    setNewCleaningCategoryDescription,
    newCleaningProcedureName,
    setNewCleaningProcedureName,
    newCleaningProcedureCategory,
    setNewCleaningProcedureCategory,
    newCleaningProcedureSteps,
    setNewCleaningProcedureSteps,
    newCleaningProcedureNotes,
    setNewCleaningProcedureNotes,
    newCleaningElementName,
    setNewCleaningElementName,
    newCleaningElementCategory,
    setNewCleaningElementCategory,
    newCleaningElementProcedure,
    setNewCleaningElementProcedure,
    newCleaningElementIsGlobal,
    setNewCleaningElementIsGlobal,
    newCleaningElementAreaIds,
    setNewCleaningElementAreaIds,
    newCleaningCadence,
    setNewCleaningCadence,
    newCleaningDueTime,
    setNewCleaningDueTime,
    newCleaningStartDate,
    setNewCleaningStartDate,
    newCleaningPlanElementId,
    setNewCleaningPlanElementId,
    newCleaningPlanAreaIds,
    setNewCleaningPlanAreaIds,
    editingCleaningPlanId,
    onCreateCleaningCategory,
    onCreateCleaningProcedure,
    onCreateCleaningElement,
    onCreateCleaningPlan,
    onCompleteCleaningSchedules,
    onEditCleaningPlan,
    onToggleCleaningPlanActive,
    newHaccpTitle,
    setNewHaccpTitle,
    selectedHaccpSectorId,
    setSelectedHaccpSectorId,
    selectedHaccpColdPointId,
    setSelectedHaccpColdPointId,
    newHaccpSectorName,
    setNewHaccpSectorName,
    editingHaccpSectorId,
    newHaccpColdPointName,
    setNewHaccpColdPointName,
    newHaccpColdPointEquipmentType,
    setNewHaccpColdPointEquipmentType,
    editingHaccpColdPointId,
    newHaccpStartsAt,
    setNewHaccpStartsAt,
    newHaccpEndsAt,
    setNewHaccpEndsAt,
    newLabelProfileName,
    setNewLabelProfileName,
    newLabelProfileCategory,
    setNewLabelProfileCategory,
    editingLabelProfileId,
    newLabelTemplateType,
    setNewLabelTemplateType,
    newLabelShelfLifeValue,
    setNewLabelShelfLifeValue,
    newLabelShelfLifeUnit,
    setNewLabelShelfLifeUnit,
    newLabelPackaging,
    setNewLabelPackaging,
    newLabelStorageHint,
    setNewLabelStorageHint,
    newLabelAllergensText,
    setNewLabelAllergensText,
    selectedLabelProfileId,
    setSelectedLabelProfileId,
    selectedLabelPlannedScheduleId,
    setSelectedLabelPlannedScheduleId,
    newLabelSessionQuantity,
    setNewLabelSessionQuantity,
    newLabelSessionSourceLotCode,
    setNewLabelSessionSourceLotCode,
    loadHaccpData,
    onSetHaccpScheduleStatus,
    onDeleteHaccpSchedule,
    onCreateHaccpSector,
    onEditHaccpSector,
    onDeleteHaccpSector,
    onCreateHaccpColdPoint,
    onEditHaccpColdPoint,
    onDeleteHaccpColdPoint,
    onCreateHaccpSchedule,
    onCreateHaccpLabelProfile,
    onEditHaccpLabelProfile,
    onDeleteHaccpLabelProfile,
    onCreateHaccpLabelSession,
    t,
  } = props;
  const [showCleaningFuture, setShowCleaningFuture] = useState(false);
  const now = new Date();
  const cleaningSchedules = haccpSchedules.filter((item) => item.task_type === "cleaning");
  const cleaningPlanned = cleaningSchedules.filter((item) => {
    if (item.status !== "planned") return false;
    if (showCleaningFuture) return true;
    const startsAt = new Date(item.starts_at);
    if (Number.isNaN(startsAt.getTime())) return false;
    return startsAt <= now;
  });
  const cleaningAfterUsePlans = cleaningPlans.filter((plan) => plan.cadence === "after_use");
  const availableAreas = haccpSectors;
  const cleaningBySector = cleaningPlanned.reduce<Record<string, HaccpScheduleItem[]>>((acc, item) => {
    const meta = (item.metadata || {}) as Record<string, unknown>;
    const areaLabel = String(item.sector_label || item.area || meta.cleaning_sector_name || "-");
    if (!acc[areaLabel]) acc[areaLabel] = [];
    acc[areaLabel].push(item);
    return acc;
  }, {});
  const cleaningSectorRows = Object.entries(cleaningBySector)
    .map(([areaLabel, items]) => ({ areaLabel, items }))
    .sort((a, b) => a.areaLabel.localeCompare(b.areaLabel));
  const labelProfileGroups = haccpLabelProfiles.reduce<Record<string, HaccpLabelProfile[]>>((acc, item) => {
    const key = (item.category || "").trim() || t("label.noCategory");
    if (!acc[key]) acc[key] = [];
    acc[key].push(item);
    return acc;
  }, {});
  const labelProfileCategories = Object.keys(labelProfileGroups).sort((a, b) => a.localeCompare(b));
  // Stored category values stay as they are (Traccia reads them); only their display is translated.
  const labelCategoryOptions = ["Carni", "Pesci", "Formaggi", "Salse", "Pasticceria", "Verdure", "Base", "Altro"];
  const labelCategoryText = (value: string) => (LABEL_CATEGORY_KEYS[value] ? t(LABEL_CATEGORY_KEYS[value]) : value);
  const equipmentText = (value: string) => (EQUIPMENT_KEYS[value] ? t(EQUIPMENT_KEYS[value]) : value);
  const templateText = (value: string) => (TEMPLATE_KEYS[value] ? t(TEMPLATE_KEYS[value]) : value);
  const shelfLifeUnitText = (value: string) => (SHELF_LIFE_UNIT_KEYS[value] ? t(SHELF_LIFE_UNIT_KEYS[value]) : value);
  const statusText = (value: string) => (HACCP_STATUS_KEYS[value] ? t(HACCP_STATUS_KEYS[value]) : value);

  return (
    <div className="grid grid-single">
      <section className="panel">
        <div className="menu-space-header-row">
          <div>
            <h2>{t("haccp.areaTitle")}</h2>
            <p className="muted">{t("haccp.areaIntro")}</p>
          </div>
          <div className="entry-actions no-print">
            <button type="button" onClick={loadHaccpData} disabled={!siteId || isHaccpLoading}>
              {isHaccpLoading ? t("action.loading") : t("suppliers.refreshList")}
            </button>
          </div>
        </div>
        <div className="space-tabs no-print">
          {HACCP_VIEWS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={haccpView === item.key ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"}
              onClick={() => setHaccpView(item.key)}
            >
              {t(item.labelKey)}
            </button>
          ))}
        </div>
        <p className="muted">
          {(() => {
            const item = HACCP_VIEWS.find((entry) => entry.key === haccpView);
            return item ? t(item.descKey) : "";
          })()}
        </p>
      </section>

      {!siteId ? (
        <section className="panel">
          <p className="muted">{t("validation.selectSite")}</p>
        </section>
      ) : haccpView === "temperature" ? (
        <div className="grid">
          <Panel id="haccp.programmazione-rilevamento-temperature" t={t} title={t("haccp.temp.planTitle")}>
            <p className="muted">{t("haccp.temp.planIntro")}</p>
            <h4>{t("haccp.sectors")}</h4>
            <ul className="clean-list">
              {haccpSectors.map((item) => (
                <li key={item.id}>
                  <button type="button" className={selectedHaccpSectorId === item.id ? "space-tab-btn space-tab-btn--active" : "space-tab-btn"} onClick={() => setSelectedHaccpSectorId(item.id)}>
                    {item.name}
                  </button>
                  <span className="inline-icon-actions">
                    <button type="button" className="icon-action-btn" title={t("haccp.editSector")} aria-label={t("haccp.editSector")} onClick={() => onEditHaccpSector(item.id)}>✎</button>
                    <button type="button" className="icon-action-btn icon-action-btn--danger" title={t("haccp.deleteSector")} aria-label={t("haccp.deleteSector")} onClick={() => void onDeleteHaccpSector(item.id)}>✕</button>
                  </span>
                </li>
              ))}
            </ul>
            <form onSubmit={(e) => void onCreateHaccpSector(e)}>
              <label>{editingHaccpSectorId ? t("haccp.editSector") : t("haccp.newSector")}</label>
              <input value={newHaccpSectorName} onChange={(e) => setNewHaccpSectorName(e.target.value)} placeholder={t("haccp.sectorPlaceholder")} />
              <button type="submit" disabled={isHaccpSaving}>{isHaccpSaving ? t("action.loading") : editingHaccpSectorId ? t("haccp.saveSector") : t("haccp.addSector")}</button>
            </form>
            <h4>{t("haccp.coldPoints")}</h4>
            <ul className="clean-list">
              {haccpColdPoints.map((item) => (
                <li key={item.id}>
                  {item.name}{item.equipment_type ? ` (${equipmentText(item.equipment_type)})` : ""}
                  <span className="inline-icon-actions">
                    <button type="button" className="icon-action-btn" title={t("haccp.editColdPoint")} aria-label={t("haccp.editColdPoint")} onClick={() => onEditHaccpColdPoint(item.id)}>✎</button>
                    <button type="button" className="icon-action-btn icon-action-btn--danger" title={t("haccp.deleteColdPoint")} aria-label={t("haccp.deleteColdPoint")} onClick={() => void onDeleteHaccpColdPoint(item.id)}>✕</button>
                  </span>
                </li>
              ))}
            </ul>
            <form onSubmit={(e) => void onCreateHaccpColdPoint(e)}>
              <label>{editingHaccpColdPointId ? t("haccp.editColdPoint") : t("haccp.newColdPoint")}</label>
              <input value={newHaccpColdPointName} onChange={(e) => setNewHaccpColdPointName(e.target.value)} placeholder={t("haccp.coldPointPlaceholder")} />
              <label>{t("haccp.equipmentType")}</label>
              <select
                value={newHaccpColdPointEquipmentType}
                onChange={(e) => setNewHaccpColdPointEquipmentType(e.target.value as "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER")}
              >
                <option value="FRIDGE">{t("haccp.equipment.fridge")}</option>
                <option value="FREEZER">{t("haccp.equipment.freezer")}</option>
                <option value="COLD_ROOM">{t("haccp.equipment.coldRoom")}</option>
                <option value="OTHER">{t("haccp.equipment.other")}</option>
              </select>
              <button type="submit" disabled={isHaccpSaving || !selectedHaccpSectorId}>
                {isHaccpSaving ? t("action.loading") : editingHaccpColdPointId ? t("haccp.saveColdPoint") : t("haccp.addColdPoint")}
              </button>
            </form>
            <ul className="clean-list">
              {haccpSchedules
                .filter((item) => item.task_type === "temperature_register")
                .slice(0, 12)
                .map((item) => (
                  <li key={item.id}>
                    {item.title} - {item.sector_label || "-"} / {item.cold_point_label || "-"} - {String(item.starts_at).replace("T", " ").slice(0, 16)} [{statusText(item.status)}]
                    <span className="entry-actions">
                      <button type="button" onClick={() => onSetHaccpScheduleStatus(item.id, "done")}>{t("haccp.markDone")}</button>
                      <button type="button" className="danger-btn" onClick={() => onDeleteHaccpSchedule(item.id)}>{t("action.delete")}</button>
                    </span>
                  </li>
                ))}
            </ul>
          </Panel>
          <Panel id="haccp.nuovo-rilevamento-temperature" t={t} canExpand={false} title={t("haccp.temp.newTitle")}>
            <form onSubmit={(e) => void onCreateHaccpSchedule(e, "temperature_register")}>
              <label>{t("menuEditor.title")}</label>
              <input value={newHaccpTitle} onChange={(e) => setNewHaccpTitle(e.target.value)} placeholder={t("haccp.temp.titlePlaceholder")} />
              <label>{t("report.temp.sector")}</label>
              <select value={selectedHaccpSectorId} onChange={(e) => setSelectedHaccpSectorId(e.target.value)}>
                {haccpSectors.map((item) => (
                  <option key={item.id} value={item.id}>{item.name}</option>
                ))}
              </select>
              <label>{t("report.temp.coldPoint")}</label>
              <select value={selectedHaccpColdPointId} onChange={(e) => setSelectedHaccpColdPointId(e.target.value)}>
                {haccpColdPoints.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}{item.equipment_type ? ` (${equipmentText(item.equipment_type)})` : ""}
                  </option>
                ))}
              </select>
              <label>{t("common.start")}</label>
              <input type="datetime-local" value={newHaccpStartsAt} onChange={(e) => setNewHaccpStartsAt(e.target.value)} />
              <label>{t("common.end")}</label>
              <input type="datetime-local" value={newHaccpEndsAt} onChange={(e) => setNewHaccpEndsAt(e.target.value)} />
              <button type="submit" disabled={isHaccpSaving}>{isHaccpSaving ? t("action.loading") : t("haccp.temp.schedule")}</button>
            </form>
          </Panel>
        </div>
      ) : haccpView === "labels" ? (
        <div className="grid">
          <Panel id="haccp.profili-etichette" t={t} title={t("haccp.labels.profilesTitle")}>
            <p className="muted">{t("haccp.labels.profilesIntro")}</p>
            {labelProfileCategories.length === 0 ? (
              <p className="muted">{t("haccp.labels.noProfiles")}</p>
            ) : (
              labelProfileCategories.map((category) => (
                <div key={category} style={{ marginBottom: 16 }}>
                  <h4>{labelCategoryText(category)}</h4>
                  <ul className="clean-list">
                    {labelProfileGroups[category].map((item) => (
                      <li key={item.id}>
                        <strong>{item.name}</strong> - {templateText(item.template_type)} - {t("haccp.labels.shelfLife")} {item.shelf_life_value ?? "-"} {item.shelf_life_unit ? shelfLifeUnitText(item.shelf_life_unit) : ""}
                        {item.storage_hint ? ` - ${item.storage_hint}` : ""} [{item.is_active === false ? t("common.inactive") : t("settings.active")}]
                        <span className="inline-icon-actions">
                          <button
                            type="button"
                            className="icon-action-btn"
                            title={t("action.edit")}
                            aria-label={t("action.edit")}
                            onClick={() => onEditHaccpLabelProfile(item.id)}
                          >
                            ✎
                          </button>
                          <button
                            type="button"
                            className="icon-action-btn icon-action-btn--danger"
                            title={t("action.delete")}
                            aria-label={t("action.delete")}
                            onClick={() => void onDeleteHaccpLabelProfile(item.id)}
                          >
                            ✕
                          </button>
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))
            )}
            <h4>{t("haccp.labels.validatedDocs")}</h4>
            <ul className="clean-list">
              {haccpOcrQueue.filter((item) => item.validation_status === "validated").slice(0, 10).map((item) => (
                <li key={item.document_id}>{item.filename}</li>
              ))}
            </ul>
          </Panel>
          <Panel id="haccp.label-profile-form" t={t} canExpand={false} title={editingLabelProfileId ? t("haccp.labels.editProfile") : t("haccp.labels.newProfile")}>
            <form onSubmit={(e) => void onCreateHaccpLabelProfile(e)}>
              <label>{t("haccp.labels.profileName")}</label>
              <input value={newLabelProfileName} onChange={(e) => setNewLabelProfileName(e.target.value)} placeholder={t("haccp.labels.profileNamePlaceholder")} />
              <label>{t("suppliers.tableCategory")}</label>
              <select value={newLabelProfileCategory} onChange={(e) => setNewLabelProfileCategory(e.target.value)}>
                {labelCategoryOptions.map((item) => (
                  <option key={item} value={item}>{labelCategoryText(item)}</option>
                ))}
              </select>
              <label>{t("haccp.labels.template")}</label>
              <select value={newLabelTemplateType} onChange={(e) => setNewLabelTemplateType(e.target.value as HaccpLabelProfile["template_type"])}>
                <option value="PREPARATION">{t("haccp.template.preparation")}</option>
                <option value="RAW_MATERIAL">{t("haccp.template.rawMaterial")}</option>
                <option value="TRANSFORMATION">{t("haccp.template.transformation")}</option>
              </select>
              <label>{t("haccp.labels.shelfLife")}</label>
              <div className="row-inline">
                <input value={newLabelShelfLifeValue} onChange={(e) => setNewLabelShelfLifeValue(e.target.value)} inputMode="numeric" placeholder="3" />
                <select value={newLabelShelfLifeUnit} onChange={(e) => setNewLabelShelfLifeUnit(e.target.value as NonNullable<HaccpLabelProfile["shelf_life_unit"]>)}>
                  <option value="hours">{t("common.unit.hours")}</option>
                  <option value="days">{t("common.unit.days")}</option>
                  <option value="months">{t("common.unit.months")}</option>
                </select>
              </div>
              <label>{t("trace.field.packaging")}</label>
              <input value={newLabelPackaging} onChange={(e) => setNewLabelPackaging(e.target.value)} placeholder={t("haccp.labels.packagingPlaceholder")} />
              <label>{t("trace.field.storage")}</label>
              <input value={newLabelStorageHint} onChange={(e) => setNewLabelStorageHint(e.target.value)} placeholder={t("haccp.labels.storagePlaceholder")} />
              <label>{t("haccp.labels.allergens")}</label>
              <input value={newLabelAllergensText} onChange={(e) => setNewLabelAllergensText(e.target.value)} placeholder={t("haccp.labels.allergensPlaceholder")} />
              <button type="submit" disabled={isHaccpSaving}>{isHaccpSaving ? t("action.loading") : editingLabelProfileId ? t("haccp.labels.saveProfile") : t("haccp.labels.createProfile")}</button>
            </form>
          </Panel>
          <Panel id="haccp.sessioni-di-stampa" t={t} title={t("haccp.labels.sessionsTitle")}>
            <p className="muted">{t("haccp.labels.sessionsIntro")}</p>
            <ul className="clean-list">
              {haccpLabelSessions.slice(0, 12).map((item) => (
                <li key={item.id}>
                  {item.profile_name || item.profile_id} - {t("haccp.labels.sessionQty", { qty: item.quantity })}
                  {item.source_lot_code ? ` - ${t("reco.lotInline", { lot: item.source_lot_code })}` : ""}
                  {item.created_at ? ` - ${String(item.created_at).replace("T", " ").slice(0, 16)}` : ""}
                  [{statusText(item.status)}]
                </li>
              ))}
            </ul>
          </Panel>
          <Panel id="haccp.nuova-sessione-etichette" t={t} canExpand={false} title={t("haccp.labels.newSession")}>
            <form onSubmit={(e) => void onCreateHaccpLabelSession(e)}>
              <label>{t("haccp.labels.profile")}</label>
              <select value={selectedLabelProfileId} onChange={(e) => setSelectedLabelProfileId(e.target.value)}>
                {haccpLabelProfiles.map((item) => (
                  <option key={item.id} value={item.id}>{item.category ? `${labelCategoryText(item.category)} - ` : ""}{item.name}</option>
                ))}
              </select>
              <label>{t("haccp.labels.linkedSchedule")}</label>
              <select value={selectedLabelPlannedScheduleId} onChange={(e) => setSelectedLabelPlannedScheduleId(e.target.value)}>
                <option value="">{t("common.none")}</option>
                {haccpSchedules
                  .filter((item) => item.task_type === "label_print")
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title} - {String(item.starts_at).replace("T", " ").slice(0, 16)}
                    </option>
                  ))}
              </select>
              <label>{t("common.quantity")}</label>
              <input value={newLabelSessionQuantity} onChange={(e) => setNewLabelSessionQuantity(e.target.value)} inputMode="numeric" placeholder="12" />
              <label>{t("haccp.labels.sourceLot")}</label>
              <input value={newLabelSessionSourceLotCode} onChange={(e) => setNewLabelSessionSourceLotCode(e.target.value)} placeholder={t("haccp.labels.sourceLotPlaceholder")} />
              <button type="submit" disabled={isHaccpSaving}>{isHaccpSaving ? t("action.loading") : t("haccp.labels.scheduleSession")}</button>
            </form>
          </Panel>
        </div>
      ) : (
        <div className="grid">
          <Panel id="haccp.cleaning-setuptitle" t={t} title={<>{t("cleaning.setupTitle")}</>}>
            <p className="muted">{t("cleaning.setupDesc")}</p>
            <h4>{t("cleaning.areasTitle")}</h4>
            <ul className="clean-list">
              {availableAreas.length === 0 ? (
                <li className="muted">{t("cleaning.noAreas")}</li>
              ) : (
                availableAreas.map((area) => (
                  <li key={area.id}>{area.name}</li>
                ))
              )}
            </ul>
            <h4>{t("cleaning.elementsTitle")}</h4>
            <ul className="clean-list">
              {cleaningElements.length === 0 ? (
                <li className="muted">{t("cleaning.noElements")}</li>
              ) : (
                cleaningElements.map((element) => (
                  <li key={element.id}>
                    <strong>{element.name}</strong>
                    {element.category ? ` ? ${cleaningCategories.find((cat) => cat.id === element.category)?.name ?? ""}` : ""}
                    {element.procedure ? ` ? ${cleaningProcedures.find((proc) => proc.id === element.procedure)?.name ?? ""}` : ""}
                    <div className="muted">
                      {t("cleaning.elementAreas")}: {element.areas.map((area) => area.sector_name).join(", ") || "-"}
                    </div>
                  </li>
                ))
              )}
            </ul>
            <h4>{t("cleaning.newElementTitle")}</h4>
            <form onSubmit={(e) => void onCreateCleaningElement(e)}>
              <label>{t("cleaning.elementName")}</label>
              <input
                value={newCleaningElementName}
                onChange={(e) => setNewCleaningElementName(e.target.value)}
                placeholder={t("cleaning.elementNamePlaceholder")}
              />
              <label>{t("cleaning.elementCategory")}</label>
              <select value={newCleaningElementCategory} onChange={(e) => setNewCleaningElementCategory(e.target.value)}>
                <option value="">{t("cleaning.noneOption")}</option>
                {cleaningCategories.map((cat) => (
                  <option key={cat.id} value={cat.id}>{cat.name}</option>
                ))}
              </select>
              <label>{t("cleaning.elementProcedure")}</label>
              <select value={newCleaningElementProcedure} onChange={(e) => setNewCleaningElementProcedure(e.target.value)}>
                <option value="">{t("cleaning.noneOption")}</option>
                {cleaningProcedures.map((proc) => (
                  <option key={proc.id} value={proc.id}>{proc.name}</option>
                ))}
              </select>
              <label className="inline-check">
                <input
                  type="checkbox"
                  checked={newCleaningElementIsGlobal}
                  onChange={(e) => setNewCleaningElementIsGlobal(e.target.checked)}
                />
                {t("cleaning.elementGlobal")}
              </label>
              <label>{t("cleaning.elementAreas")}</label>
              <div className="inline-options">
                {availableAreas.map((area) => {
                  const checked = newCleaningElementAreaIds.includes(area.id);
                  return (
                    <label key={area.id} className="inline-check">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => {
                          const next = checked
                            ? newCleaningElementAreaIds.filter((id) => id !== area.id)
                            : [...newCleaningElementAreaIds, area.id];
                          setNewCleaningElementAreaIds(next);
                        }}
                      />
                      {area.name}
                    </label>
                  );
                })}
              </div>
              <button type="submit" disabled={isHaccpSaving || isCleaningLoading}>{isHaccpSaving ? t("action.loading") : t("cleaning.createElement")}</button>
            </form>
            <h4>{t("cleaning.categoryTitle")}</h4>
            <form onSubmit={(e) => void onCreateCleaningCategory(e)}>
              <label>{t("cleaning.categoryName")}</label>
              <input
                value={newCleaningCategoryName}
                onChange={(e) => setNewCleaningCategoryName(e.target.value)}
                placeholder={t("cleaning.categoryNamePlaceholder")}
              />
              <label>{t("cleaning.categoryDesc")}</label>
              <input
                value={newCleaningCategoryDescription}
                onChange={(e) => setNewCleaningCategoryDescription(e.target.value)}
                placeholder={t("cleaning.categoryDescPlaceholder")}
              />
              <button type="submit" disabled={isHaccpSaving || isCleaningLoading}>{isHaccpSaving ? t("action.loading") : t("cleaning.createCategory")}</button>
            </form>
            <h4>{t("cleaning.procedureTitle")}</h4>
            <form onSubmit={(e) => void onCreateCleaningProcedure(e)}>
              <label>{t("cleaning.procedureName")}</label>
              <input
                value={newCleaningProcedureName}
                onChange={(e) => setNewCleaningProcedureName(e.target.value)}
                placeholder={t("cleaning.procedureNamePlaceholder")}
              />
              <label>{t("cleaning.procedureCategory")}</label>
              <select value={newCleaningProcedureCategory} onChange={(e) => setNewCleaningProcedureCategory(e.target.value)}>
                <option value="">{t("cleaning.noneOption")}</option>
                {cleaningCategories.map((cat) => (
                  <option key={cat.id} value={cat.id}>{cat.name}</option>
                ))}
              </select>
              <label>{t("cleaning.procedureSteps")}</label>
              <textarea value={newCleaningProcedureSteps} onChange={(e) => setNewCleaningProcedureSteps(e.target.value)} rows={4} placeholder={t("cleaning.procedureStepsPlaceholder")} />
              <label>{t("cleaning.procedureNotes")}</label>
              <input
                value={newCleaningProcedureNotes}
                onChange={(e) => setNewCleaningProcedureNotes(e.target.value)}
                placeholder={t("cleaning.procedureNotesPlaceholder")}
              />
              <button type="submit" disabled={isHaccpSaving || isCleaningLoading}>{isHaccpSaving ? t("action.loading") : t("cleaning.createProcedure")}</button>
            </form>
          </Panel>
          <Panel id="haccp.cleaning-plantitle" t={t} title={<>{t("cleaning.planTitle")}</>}>
            <p className="muted">{t("cleaning.planDesc")}</p>
            <form onSubmit={(e) => void onCreateCleaningPlan(e)}>
              <label>{t("cleaning.planElement")}</label>
              <select value={newCleaningPlanElementId} onChange={(e) => setNewCleaningPlanElementId(e.target.value)}>
                <option value="">{t("cleaning.selectElement")}</option>
                {cleaningElements.map((element) => (
                  <option key={element.id} value={element.id}>{element.name}</option>
                ))}
              </select>
              <label>{t("cleaning.cadence")}</label>
              <select value={newCleaningCadence} onChange={(e) => setNewCleaningCadence(e.target.value)}>
                <option value="after_use">{t("cleaning.cadence.after_use")}</option>
                <option value="end_of_service">{t("cleaning.cadence.end_of_service")}</option>
                <option value="daily">{t("cleaning.cadence.daily")}</option>
                <option value="twice_weekly">{t("cleaning.cadence.twice_weekly")}</option>
                <option value="weekly">{t("cleaning.cadence.weekly")}</option>
                <option value="fortnightly">{t("cleaning.cadence.fortnightly")}</option>
                <option value="monthly">{t("cleaning.cadence.monthly")}</option>
                <option value="quarterly">{t("cleaning.cadence.quarterly")}</option>
                <option value="semiannual">{t("cleaning.cadence.semiannual")}</option>
                <option value="annual">{t("cleaning.cadence.annual")}</option>
              </select>
              <label>{t("cleaning.planAreas")}</label>
              <div className="inline-options">
                {availableAreas.map((area) => {
                  const checked = newCleaningPlanAreaIds.includes(area.id);
                  return (
                    <label key={area.id} className="inline-check">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => {
                          const next = checked
                            ? newCleaningPlanAreaIds.filter((id) => id !== area.id)
                            : [...newCleaningPlanAreaIds, area.id];
                          setNewCleaningPlanAreaIds(next);
                        }}
                      />
                      {area.name}
                    </label>
                  );
                })}
              </div>
              <label>{t("cleaning.planStartDate")}</label>
              <input type="date" value={newCleaningStartDate} onChange={(e) => setNewCleaningStartDate(e.target.value)} />
              <label>{t("cleaning.planDueTime")}</label>
              <input type="time" value={newCleaningDueTime} onChange={(e) => setNewCleaningDueTime(e.target.value)} />
              <button type="submit" disabled={isHaccpSaving || isCleaningLoading}>
                {isHaccpSaving ? t("action.loading") : editingCleaningPlanId ? t("cleaning.updatePlan") : t("cleaning.createPlan")}
              </button>
            </form>
            <h4>{t("cleaning.planListTitle")}</h4>
            {cleaningPlans.length === 0 ? (
              <p className="muted">{t("cleaning.noPlans")}</p>
            ) : (
              <ul className="clean-list">
                {cleaningPlans.map((plan) => {
                  const element = cleaningElements.find((item) => item.id === plan.element);
                  return (
                    <li key={plan.id}>
                      <strong>{element?.name || plan.element}</strong> - {plan.sector_name || "-"} · {t(`cleaning.cadence.${plan.cadence}`)} · {plan.due_time}
                      <div className="muted">
                        {plan.is_active ? t("cleaning.planActive") : t("cleaning.planInactive")}
                      </div>
                      <div className="entry-actions">
                        <button type="button" onClick={() => onEditCleaningPlan(plan.id)}>
                          {t("action.edit")}
                        </button>
                        <button type="button" onClick={() => void onToggleCleaningPlanActive(plan.id, !plan.is_active)}>
                          {plan.is_active ? t("cleaning.deactivatePlan") : t("cleaning.activatePlan")}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            <h4>{t("cleaning.groupValidateTitle")}</h4>
            <label className="inline-check" style={{ marginBottom: 12 }}>
              <input
                type="checkbox"
                checked={showCleaningFuture}
                onChange={(event) => setShowCleaningFuture(event.target.checked)}
              />
              {t("cleaning.showFuture")}
            </label>
            {cleaningPlanned.length === 0 ? (
              <p className="muted">{t("cleaning.noPending")}</p>
            ) : (
              <>
                <div className="entry-actions" style={{ marginBottom: 12 }}>
                  <button
                    type="button"
                    onClick={() => void onCompleteCleaningSchedules(cleaningPlanned.map((item) => item.id))}
                  >
                    {t("cleaning.confirmSite")}
                  </button>
                </div>
                {cleaningSectorRows.map((group) => (
                  <div key={group.areaLabel} style={{ marginBottom: 16 }}>
                    <strong>{group.areaLabel}</strong>
                    <div className="muted">{t("cleaning.pendingCount", { count: group.items.length })}</div>
                    <button
                      type="button"
                      onClick={() => void onCompleteCleaningSchedules(group.items.map((item) => item.id))}
                    >
                      {t("cleaning.confirmSection")}
                    </button>
                  </div>
                ))}
              </>
            )}
            <h4>{t("cleaning.afterUseTitle")}</h4>
            {cleaningAfterUsePlans.length === 0 ? (
              <p className="muted">{t("cleaning.noAfterUse")}</p>
            ) : (
              <ul className="clean-list">
                {cleaningAfterUsePlans.map((plan) => {
                  const element = cleaningElements.find((item) => item.id === plan.element);
                  return (
                    <li key={plan.id}>
                      {element?.name || plan.element} ? {plan.sector_name || "-"}
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
