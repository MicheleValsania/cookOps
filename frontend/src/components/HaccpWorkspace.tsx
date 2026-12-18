import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { apiFetch } from "../api/client";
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

/** Id sent with a new schedule so that a retried request does not create it twice. */
function createClientUuid() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `haccp-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

type HaccpViewKey = "temperature" | "labels" | "cleaning" | "controls" | "nonconformities";

export const HACCP_VIEWS: Array<{ key: HaccpViewKey; labelKey: string; descKey: string }> = [
  { key: "temperature", labelKey: "haccp.view.temperature", descKey: "haccp.view.temperatureDesc" },
  { key: "labels", labelKey: "haccp.view.labels", descKey: "haccp.view.labelsDesc" },
  { key: "cleaning", labelKey: "haccp.view.cleaning", descKey: "haccp.view.cleaningDesc" },
  { key: "controls", labelKey: "haccp.view.controls", descKey: "haccp.view.controlsDesc" },
  { key: "nonconformities", labelKey: "haccp.view.nonconformities", descKey: "haccp.view.nonconformitiesDesc" },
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
  cleaningContent: ReactNode;
  nonConformityContent: ReactNode;
  controlsContent: ReactNode;
  siteId: string;
  isHaccpLoading: boolean;
  /** Label photos of the traceability queue (from the documents). */
  haccpOcrQueue: HaccpOcrQueueItem[];
  haccpSchedules: HaccpScheduleItem[];
  haccpLabelProfiles: HaccpLabelProfile[];
  haccpLabelSessions: HaccpLabelSession[];
  haccpSectors: HaccpSectorItem[];
  /** Every cold point of the site; the page shows those of the chosen sector. */
  allHaccpColdPoints: HaccpColdPointItem[];
  /** Reloads the HACCP data shared with the dashboard and the reports. */
  loadHaccpData: () => Promise<void>;
  /** Checks that the site exists for the kitchen app before writing (warns and returns false otherwise). */
  ensureHaccpSiteSynced: (siteId?: string) => Promise<boolean>;
  t: (key: string, vars?: Record<string, string | number>) => string;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

export function HaccpWorkspace(props: Props) {
  const {
    cleaningContent,
    nonConformityContent,
    controlsContent,
    siteId,
    isHaccpLoading,
    haccpOcrQueue,
    haccpSchedules,
    haccpLabelProfiles,
    haccpLabelSessions,
    haccpSectors,
    allHaccpColdPoints,
    loadHaccpData,
    ensureHaccpSiteSynced,
    t,
    notifyOk,
    notifyWarn,
    notifyFailure,
    notifyCaught,
  } = props;
  // Forms and selections of the temperature and label pages (they used to live in App).
  // Task type of a schedule created without an explicit one (the forms always pass theirs).
  const newHaccpTaskType: "label_print" | "temperature_register" | "cleaning" = "label_print";
  const [newHaccpTitle, setNewHaccpTitle] = useState("");
  const [newHaccpArea, setNewHaccpArea] = useState("");
  const [selectedHaccpSectorId, setSelectedHaccpSectorId] = useState("");
  const [selectedHaccpColdPointId, setSelectedHaccpColdPointId] = useState("");
  const [newHaccpSectorName, setNewHaccpSectorName] = useState("");
  const [editingHaccpSectorId, setEditingHaccpSectorId] = useState("");
  const [newHaccpColdPointName, setNewHaccpColdPointName] = useState("");
  const [newHaccpColdPointEquipmentType, setNewHaccpColdPointEquipmentType] = useState<"FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER">("FRIDGE");
  const [editingHaccpColdPointId, setEditingHaccpColdPointId] = useState("");
  const [newHaccpStartsAt, setNewHaccpStartsAt] = useState("");
  const [newHaccpEndsAt, setNewHaccpEndsAt] = useState("");
  const [newLabelProfileName, setNewLabelProfileName] = useState("");
  const [newLabelProfileCategory, setNewLabelProfileCategory] = useState("Carni");
  const [editingLabelProfileId, setEditingLabelProfileId] = useState("");
  const [newLabelTemplateType, setNewLabelTemplateType] = useState<HaccpLabelProfile["template_type"]>("PREPARATION");
  const [newLabelShelfLifeValue, setNewLabelShelfLifeValue] = useState("3");
  const [newLabelShelfLifeUnit, setNewLabelShelfLifeUnit] = useState<NonNullable<HaccpLabelProfile["shelf_life_unit"]>>("days");
  const [newLabelPackaging, setNewLabelPackaging] = useState("");
  const [newLabelStorageHint, setNewLabelStorageHint] = useState("");
  const [newLabelAllergensText, setNewLabelAllergensText] = useState("");
  const [selectedLabelProfileId, setSelectedLabelProfileId] = useState("");
  const [selectedLabelPlannedScheduleId, setSelectedLabelPlannedScheduleId] = useState("");
  const [newLabelSessionQuantity, setNewLabelSessionQuantity] = useState("12");
  const [newLabelSessionSourceLotCode, setNewLabelSessionSourceLotCode] = useState("");
  const [haccpView, setHaccpView] = useState<HaccpViewKey>("temperature");
  const [isHaccpSaving, setIsHaccpSaving] = useState(false);

  const selectedHaccpSector = useMemo(
    () => haccpSectors.find((item) => item.id === selectedHaccpSectorId) ?? null,
    [haccpSectors, selectedHaccpSectorId]
  );

  const filteredHaccpColdPoints = useMemo(
    () =>
      allHaccpColdPoints.filter((item) => {
        if (!selectedHaccpSectorId) return true;
        return (
          item.sector === selectedHaccpSectorId ||
          (!!selectedHaccpSector?.internal_id && item.sector === selectedHaccpSector.internal_id)
        );
      }),
    [allHaccpColdPoints, selectedHaccpSectorId, selectedHaccpSector]
  );
  const labelPlanningSchedules = useMemo(
    () => haccpSchedules.filter((item) => item.task_type === "label_print"),
    [haccpSchedules]
  );

  useEffect(() => {
    if (!haccpSectors.length) {
      setSelectedHaccpSectorId("");
      return;
    }
    if (selectedHaccpSectorId && haccpSectors.some((item) => item.id === selectedHaccpSectorId)) {
      return;
    }
    setSelectedHaccpSectorId(haccpSectors[0].id);
  }, [haccpSectors, selectedHaccpSectorId]);

  useEffect(() => {
    if (!filteredHaccpColdPoints.length) {
      setSelectedHaccpColdPointId("");
      return;
    }
    if (selectedHaccpColdPointId && filteredHaccpColdPoints.some((item) => item.id === selectedHaccpColdPointId)) {
      return;
    }
    setSelectedHaccpColdPointId(filteredHaccpColdPoints[0].id);
  }, [filteredHaccpColdPoints, selectedHaccpColdPointId]);

  useEffect(() => {
    if (editingHaccpSectorId && !haccpSectors.some((item) => item.id === editingHaccpSectorId)) {
      resetHaccpSectorForm();
    }
  }, [editingHaccpSectorId, haccpSectors]);

  useEffect(() => {
    if (editingHaccpColdPointId && !allHaccpColdPoints.some((item) => item.id === editingHaccpColdPointId)) {
      resetHaccpColdPointForm();
    }
  }, [editingHaccpColdPointId, allHaccpColdPoints]);

  useEffect(() => {
    if (!haccpLabelProfiles.length) {
      setSelectedLabelProfileId("");
      return;
    }
    if (selectedLabelProfileId && haccpLabelProfiles.some((item) => item.id === selectedLabelProfileId)) {
      return;
    }
    setSelectedLabelProfileId(haccpLabelProfiles[0].id);
  }, [haccpLabelProfiles, selectedLabelProfileId]);

  useEffect(() => {
    if (!labelPlanningSchedules.length) {
      setSelectedLabelPlannedScheduleId("");
      return;
    }
    if (selectedLabelPlannedScheduleId && labelPlanningSchedules.some((item) => item.id === selectedLabelPlannedScheduleId)) {
      return;
    }
    setSelectedLabelPlannedScheduleId(labelPlanningSchedules[0].id);
  }, [labelPlanningSchedules, selectedLabelPlannedScheduleId]);

  function resetHaccpSectorForm() {
    setEditingHaccpSectorId("");
    setNewHaccpSectorName("");
  }

  function resetHaccpColdPointForm() {
    setEditingHaccpColdPointId("");
    setNewHaccpColdPointName("");
    setNewHaccpColdPointEquipmentType("FRIDGE");
  }

  function onEditHaccpSector(sectorId: string) {
    const sector = haccpSectors.find((item) => item.id === sectorId);
    if (!sector) return;
    setSelectedHaccpSectorId(sector.id);
    setEditingHaccpSectorId(sector.id);
    setNewHaccpSectorName(sector.name);
  }

  async function onDeleteHaccpSector(sectorId: string) {
    const sector = haccpSectors.find((item) => item.id === sectorId);
    const targetId = sector?.internal_id || sectorId;
    if (!window.confirm(t("haccp.confirmDeleteSector"))) {
      return;
    }
    setIsHaccpSaving(true);
    try {
      const res = await apiFetch(`/haccp/traccia/sectors/${targetId}/?site=${encodeURIComponent(siteId)}`, { method: "DELETE" });
      const body = res.status === 204 ? {} : await res.json();
      if (!res.ok) {
        notifyFailure("op.deleteHaccpSector", body);
        return;
      }
      if (editingHaccpSectorId === sectorId) {
        resetHaccpSectorForm();
      }
      if (selectedHaccpSectorId === sectorId) {
        setSelectedHaccpSectorId("");
        setSelectedHaccpColdPointId("");
      }
      notifyOk(t("msg.haccpSectorDeleted"));
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.deleteHaccpSector", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onCreateHaccpSector(e: FormEvent) {
    e.preventDefault();
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!newHaccpSectorName.trim()) {
      notifyWarn(t("msg.enterSector"));
      return;
    }
    setIsHaccpSaving(true);
    const synced = await ensureHaccpSiteSynced(siteId);
    if (!synced) {
      setIsHaccpSaving(false);
      return;
    }
    try {
      const payload = {
        site: siteId,
        external_code: newHaccpSectorName.trim().toLowerCase().replace(/\s+/g, "-").slice(0, 64),
        name: newHaccpSectorName.trim(),
        sort_order: haccpSectors.length + 1,
        is_active: true,
      };
      const editingSector = haccpSectors.find((item) => item.id === editingHaccpSectorId);
      const editTargetId = editingSector?.internal_id || editingHaccpSectorId;
      const res = await apiFetch(editingHaccpSectorId ? `/haccp/traccia/sectors/${editTargetId}/` : "/haccp/traccia/sectors/sync/", {
        method: editingHaccpSectorId ? "PATCH" : "POST",
        body: JSON.stringify(
          editingHaccpSectorId
            ? payload
            : {
                sectors: [
                  {
                    external_id: createClientUuid(),
                    ...payload,
                  },
                ],
              }
        ),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveHaccpSector", body);
        return;
      }
      const savedSectorId =
        editingHaccpSectorId ||
        String(
          (body as Record<string, unknown>).id ||
            ((body as { results?: Array<{ id?: string }> }).results?.[0]?.id ?? "")
        );
      notifyOk(t(editingHaccpSectorId ? "msg.haccpSectorUpdated" : "msg.haccpSectorCreated", { name: newHaccpSectorName.trim() }));
      resetHaccpSectorForm();
      await loadHaccpData();
      if (savedSectorId) {
        setSelectedHaccpSectorId(savedSectorId);
      }
    } catch (err) {
      notifyCaught("op.saveHaccpSector", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  function onEditHaccpColdPoint(pointId: string) {
    const point = allHaccpColdPoints.find((item) => item.id === pointId);
    if (!point) return;
    if (point.sector) {
      const sectorMatch = haccpSectors.find((item) => item.id === point.sector || item.internal_id === point.sector);
      setSelectedHaccpSectorId(sectorMatch?.id || point.sector);
    }
    setEditingHaccpColdPointId(point.id);
    setNewHaccpColdPointName(point.name);
    setNewHaccpColdPointEquipmentType((point.equipment_type || "FRIDGE") as "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER");
  }

  async function onDeleteHaccpColdPoint(pointId: string) {
    const point = allHaccpColdPoints.find((item) => item.id === pointId);
    const targetId = point?.internal_id || pointId;
    if (!window.confirm(t("haccp.confirmDeleteColdPoint"))) {
      return;
    }
    setIsHaccpSaving(true);
    try {
      const res = await apiFetch(`/haccp/traccia/cold-points/${targetId}/?site=${encodeURIComponent(siteId)}`, { method: "DELETE" });
      const body = res.status === 204 ? {} : await res.json();
      if (!res.ok) {
        notifyFailure("op.deleteColdPoint", body);
        return;
      }
      if (editingHaccpColdPointId === pointId) {
        resetHaccpColdPointForm();
      }
      if (selectedHaccpColdPointId === pointId) {
        setSelectedHaccpColdPointId("");
      }
      notifyOk(t("msg.coldPointDeleted"));
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.deleteColdPoint", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onCreateHaccpColdPoint(e: FormEvent) {
    e.preventDefault();
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!selectedHaccpSectorId) {
      notifyWarn(t("msg.selectSectorFirst"));
      return;
    }
    if (!newHaccpColdPointName.trim()) {
      notifyWarn(t("msg.enterColdPoint"));
      return;
    }
    setIsHaccpSaving(true);
    const synced = await ensureHaccpSiteSynced(siteId);
    if (!synced) {
      setIsHaccpSaving(false);
      return;
    }
    try {
      const payload = {
        site: siteId,
        sector: selectedHaccpSector?.internal_id || selectedHaccpSectorId,
        external_code: newHaccpColdPointName.trim().toLowerCase().replace(/\s+/g, "-").slice(0, 64),
        name: newHaccpColdPointName.trim(),
        equipment_type: newHaccpColdPointEquipmentType,
        sort_order: filteredHaccpColdPoints.length + 1,
        is_active: true,
      };
      const editingPoint = allHaccpColdPoints.find((item) => item.id === editingHaccpColdPointId);
      const editTargetId = editingPoint?.internal_id || editingHaccpColdPointId;
      const res = await apiFetch(editingHaccpColdPointId ? `/haccp/traccia/cold-points/${editTargetId}/` : "/haccp/traccia/cold-points/sync/", {
        method: editingHaccpColdPointId ? "PATCH" : "POST",
        body: JSON.stringify(
          editingHaccpColdPointId
            ? payload
            : {
                cold_points: [
                  {
                    external_id: createClientUuid(),
                    ...payload,
                  },
                ],
              }
        ),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveColdPoint", body);
        return;
      }
      const savedPointId =
        editingHaccpColdPointId ||
        String(
          (body as Record<string, unknown>).id ||
            ((body as { results?: Array<{ id?: string }> }).results?.[0]?.id ?? "")
        );
      notifyOk(t(editingHaccpColdPointId ? "msg.coldPointUpdated" : "msg.coldPointCreated", { name: newHaccpColdPointName.trim() }));
      resetHaccpColdPointForm();
      await loadHaccpData();
      if (savedPointId) {
        setSelectedHaccpColdPointId(savedPointId);
      }
    } catch (err) {
      notifyCaught("op.saveColdPoint", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onCreateHaccpSchedule(
    e: FormEvent,
    forcedTaskType?: "label_print" | "temperature_register" | "cleaning"
  ) {
    e.preventDefault();
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!newHaccpTitle.trim()) {
      notifyWarn(t("validation.entryTitleRequired"));
      return;
    }
    if (!newHaccpStartsAt.trim()) {
      notifyWarn(t("msg.enterStart"));
      return;
    }
    const startDate = new Date(newHaccpStartsAt);
    if (Number.isNaN(startDate.getTime())) {
      notifyWarn(t("msg.invalidStart"));
      return;
    }
    const startsAtIso = startDate.toISOString();
    let endsAtIso: string | null = null;
    if (newHaccpEndsAt.trim()) {
      const endDate = new Date(newHaccpEndsAt);
      if (Number.isNaN(endDate.getTime())) {
        notifyWarn(t("msg.invalidEnd"));
        return;
      }
      endsAtIso = endDate.toISOString();
    }
    setIsHaccpSaving(true);
    const synced = await ensureHaccpSiteSynced(siteId);
    if (!synced) {
      setIsHaccpSaving(false);
      return;
    }
    const taskType = forcedTaskType ?? newHaccpTaskType;
    const selectedSector = selectedHaccpSector;
    const selectedColdPoint =
      taskType === "temperature_register"
        ? filteredHaccpColdPoints.find((item) => item.id === selectedHaccpColdPointId) ?? null
        : null;
    if ((taskType === "temperature_register" || taskType === "label_print") && !selectedSector) {
      notifyWarn(t("msg.selectHaccpSector"));
      setIsHaccpSaving(false);
      return;
    }
    if (taskType === "temperature_register" && !selectedColdPoint) {
      notifyWarn(t("msg.selectColdPoint"));
      setIsHaccpSaving(false);
      return;
    }
    const derivedArea = [selectedSector?.name || "", selectedColdPoint?.name || ""].filter(Boolean).join(" / ");
    try {
      const res = await apiFetch("/haccp/schedules/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          task_type: taskType,
          title: newHaccpTitle.trim(),
          area: derivedArea || newHaccpArea.trim() || null,
          sector: selectedSector?.id || null,
          sector_code: selectedSector?.external_code || "",
          sector_label: selectedSector?.name || "",
          cold_point: selectedColdPoint?.id || null,
          cold_point_code: selectedColdPoint?.external_code || "",
          cold_point_label: selectedColdPoint?.name || "",
          equipment_type: selectedColdPoint?.equipment_type || "",
          starts_at: startsAtIso,
          ends_at: endsAtIso,
          status: "planned",
          recurrence_rule: {},
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.createHaccpTask", body);
        return;
      }
      notifyOk(t("msg.haccpTaskCreated", { title: String(body.title ?? "") }));
      setNewHaccpTitle("");
      setNewHaccpArea("");
      setSelectedHaccpColdPointId("");
      setNewHaccpStartsAt("");
      setNewHaccpEndsAt("");
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.createHaccpTask", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onCreateHaccpLabelProfile(e: FormEvent) {
    e.preventDefault();
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!newLabelProfileName.trim()) {
      notifyWarn(t("msg.enterLabelProfileName"));
      return;
    }
    const shelfLifeValue = newLabelShelfLifeValue.trim() ? Number(newLabelShelfLifeValue) : null;
    if (shelfLifeValue !== null && (!Number.isInteger(shelfLifeValue) || shelfLifeValue < 0)) {
      notifyWarn(t("msg.invalidShelfLife"));
      return;
    }
    setIsHaccpSaving(true);
    const synced = await ensureHaccpSiteSynced(siteId);
    if (!synced) {
      setIsHaccpSaving(false);
      return;
    }
    try {
      const res = await apiFetch(editingLabelProfileId ? `/haccp/label-profiles/${editingLabelProfileId}/?site=${encodeURIComponent(siteId)}` : "/haccp/label-profiles/", {
        method: editingLabelProfileId ? "PATCH" : "POST",
        body: JSON.stringify({
          site: siteId,
          name: newLabelProfileName.trim(),
          category: newLabelProfileCategory.trim(),
          template_type: newLabelTemplateType,
          shelf_life_value: shelfLifeValue,
          shelf_life_unit: newLabelShelfLifeUnit,
          packaging: newLabelPackaging.trim(),
          storage_hint: newLabelStorageHint.trim(),
          allergens_text: newLabelAllergensText.trim(),
          is_active: true,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveLabelProfile", body);
        return;
      }
      notifyOk(t(editingLabelProfileId ? "msg.labelProfileUpdated" : "msg.labelProfileCreated", { name: String(body.name ?? newLabelProfileName.trim()) }));
      setNewLabelProfileName("");
      setNewLabelProfileCategory("Carni");
      setEditingLabelProfileId("");
      setNewLabelTemplateType("PREPARATION");
      setNewLabelShelfLifeValue("3");
      setNewLabelShelfLifeUnit("days");
      setNewLabelPackaging("");
      setNewLabelStorageHint("");
      setNewLabelAllergensText("");
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.saveLabelProfile", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  function onEditHaccpLabelProfile(profileId: string) {
    const profile = haccpLabelProfiles.find((item) => item.id === profileId);
    if (!profile) return;
    setEditingLabelProfileId(profile.id);
    setNewLabelProfileName(profile.name);
    setNewLabelProfileCategory((profile.category || "Carni").trim() || "Carni");
    setNewLabelTemplateType(profile.template_type);
    setNewLabelShelfLifeValue(profile.shelf_life_value == null ? "3" : String(profile.shelf_life_value));
    setNewLabelShelfLifeUnit(profile.shelf_life_unit || "days");
    setNewLabelPackaging(profile.packaging || "");
    setNewLabelStorageHint(profile.storage_hint || "");
    setNewLabelAllergensText(profile.allergens_text || "");
  }

  async function onDeleteHaccpLabelProfile(profileId: string) {
    if (!window.confirm(t("haccp.confirmDeleteLabelProfile"))) {
      return;
    }
    setIsHaccpSaving(true);
    try {
      const res = await apiFetch(`/haccp/label-profiles/${profileId}/?site=${encodeURIComponent(siteId)}`, { method: "DELETE" });
      const body = res.status === 204 ? {} : await res.json();
      if (!res.ok) {
        notifyFailure("op.deleteLabelProfile", body);
        return;
      }
      if (editingLabelProfileId === profileId) {
        setEditingLabelProfileId("");
        setNewLabelProfileName("");
        setNewLabelProfileCategory("Carni");
        setNewLabelTemplateType("PREPARATION");
        setNewLabelShelfLifeValue("3");
        setNewLabelShelfLifeUnit("days");
        setNewLabelPackaging("");
        setNewLabelStorageHint("");
        setNewLabelAllergensText("");
      }
      notifyOk(t("msg.labelProfileDeleted"));
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.deleteLabelProfile", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onCreateHaccpLabelSession(e: FormEvent) {
    e.preventDefault();
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    if (!selectedLabelProfileId) {
      notifyWarn(t("msg.selectLabelProfile"));
      return;
    }
    const quantity = Number(newLabelSessionQuantity);
    if (!Number.isInteger(quantity) || quantity <= 0) {
      notifyWarn(t("msg.invalidLabelQty"));
      return;
    }
    setIsHaccpSaving(true);
    const synced = await ensureHaccpSiteSynced(siteId);
    if (!synced) {
      setIsHaccpSaving(false);
      return;
    }
    try {
      const res = await apiFetch("/haccp/label-sessions/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          profile_id: selectedLabelProfileId,
          planned_schedule_id: selectedLabelPlannedScheduleId || null,
          source_lot_code: newLabelSessionSourceLotCode.trim(),
          quantity,
          status: "planned",
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.createLabelSession", body);
        return;
      }
      notifyOk(t("msg.labelSessionCreated"));
      setNewLabelSessionQuantity("12");
      setNewLabelSessionSourceLotCode("");
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.createLabelSession", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onSetHaccpScheduleStatus(scheduleId: string, statusValue: "planned" | "done" | "skipped" | "cancelled") {
    if (!siteId) return;
    try {
      const res = await apiFetch(`/haccp/schedules/${scheduleId}/?site=${encodeURIComponent(siteId)}`, {
        method: "PATCH",
        body: JSON.stringify({ status: statusValue }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.updateHaccpTask", body);
        return;
      }
      notifyOk(t("msg.haccpTaskUpdated", { title: String(body.title ?? scheduleId) }));
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.updateHaccpTask", err);
    }
  }

  async function onDeleteHaccpSchedule(scheduleId: string) {
    if (!siteId) return;
    try {
      const res = await apiFetch(`/haccp/schedules/${scheduleId}/?site=${encodeURIComponent(siteId)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const body = await res.json();
        notifyFailure("op.deleteHaccpTask", body);
        return;
      }
      notifyOk(t("msg.haccpTaskDeleted"));
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.deleteHaccpTask", err);
    }
  }

  const haccpColdPoints = filteredHaccpColdPoints;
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
      ) : haccpView === "controls" ? (
        controlsContent
      ) : haccpView === "nonconformities" ? (
        nonConformityContent
      ) : (
        cleaningContent

      )}
    </div>
  );
}
