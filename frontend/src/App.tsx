import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiFetch, clearAccessToken, getAccessToken, getAuthHeaders } from "./api/client";
import { describeApiError, errorMessage, isNetworkError } from "./api/errors";
import { PRODUCT_CATEGORY_OPTIONS } from "./lib/categories";
import AuthPortal, { takeAuthLinkFromUrl } from "./components/AuthPortal";
import TeamWorkspace from "./components/TeamWorkspace";
import NonConformityWorkspace from "./components/NonConformityWorkspace";
import ControlsWorkspace from "./components/ControlsWorkspace";
import { HaccpWorkspace } from "./components/HaccpWorkspace";
import { CleaningWorkspace } from "./components/CleaningWorkspace";
import { TraceabilityWorkspace } from "./components/TraceabilityWorkspace";
import { FichesLinksWorkspace } from "./components/FichesLinksWorkspace";
import { InventoriesWorkspace } from "./components/InventoriesWorkspace";
import { InvoiceConnectorsPanel } from "./components/InvoiceConnectorsPanel";
import { PurchaseReview, reviewStatus } from "./components/PurchaseReview";
import { ReportWorkspace } from "./components/ReportWorkspace";
import { NoticeBanner } from "./components/NoticeBanner";
import { Panel } from "./components/Panel";
import { StockWorkspace } from "./components/StockWorkspace";
import { OrdersWorkspace } from "./components/OrdersWorkspace";
import { RecipesWorkspace } from "./components/RecipesWorkspace";
import { useServiceMenu } from "./hooks/useServiceMenu";
import { SuppliersWorkspace, type SupplierItem } from "./components/SuppliersWorkspace";
import { ProductsWorkspace } from "./components/ProductsWorkspace";
import { LabelsWorkspace } from "./components/LabelsWorkspace";
import { ReceptionCheckWorkspace } from "./components/ReceptionCheckWorkspace";
import { FreezeRegisterPanel } from "./components/FreezeRegisterPanel";
import { LotRegisterWorkspace } from "./components/LotRegisterWorkspace";
import { SetupChecklistPanel } from "./components/SetupChecklistPanel";
import { TraceabilitySettingsPanel } from "./components/TraceabilitySettingsPanel";
import { TraceabilityReconciliationWorkspace } from "./components/TraceabilityReconciliationWorkspace";
import { getInitialLang, LANG_STORAGE_KEY, t as translate, type Lang } from "./i18n";
import type { Notice, NoticeTone } from "./notice";
import { localIsoDate } from "./lib/dates";
import type { EntryScheduleMode, MenuSpaceType } from "./lib/menu";
import { buildSiteCode, normalizeSearchText } from "./lib/text";
import { getDocumentFileUrl, normalizeDocumentDateToken, normalizeDocumentToken } from "./lib/documents";
import { asArray, asRecord } from "./lib/records";
import {
  normalizeHaccpReconciliationOverview,
  parseTraceabilityReconciliationHash,
  TRACEABILITY_RECONCILIATION_HASH,
  type HaccpReconciliationOverview,
  type TraceabilityReconciliationDecision,
} from "./lib/reconciliation";

const FICHES_RECETTES_URL = (import.meta.env.VITE_FICHES_RECETTES_URL ?? "").toString().trim();

type NavKey =
  | "dashboard"
  | "inventario"
  | "inventari"
  | "acquisti"
  | "fornitori"
  | "prodotti"
  | "ricette"
  | "comande"
  | "riconciliazioni"
  | "tracciabilita"
  | "haccp"
  | "report"
  | "equipe";

type DocumentItem = {
  id: string;
  filename: string;
  document_type: "goods_receipt" | "invoice" | "label_capture";
  status: string;
  site: string;
  content_type?: string | null;
  file_size?: number | string | null;
  created_at?: string;
  updated_at?: string;
  metadata?: Record<string, unknown> | null;
  content_sha256?: string | null;
  file?: string | null;
  file_url?: string | null;
  storage_path?: string | null;
  latest_extraction?: {
    id?: string | null;
    extractor_name?: string | null;
    extractor_version?: string | null;
    status?: string | null;
    raw_payload?: Record<string, unknown> | null;
    normalized_payload?: Record<string, unknown> | null;
    confidence?: string | null;
    error_message?: string | null;
    created_at?: string | null;
    updated_at?: string | null;
  } | null;
};


type SiteItem = {
  id: string;
  name: string;
  code: string;
  is_active: boolean;
};

type HaccpOcrQueueItem = {
  document_id: string;
  filename: string;
  document_type: "goods_receipt" | "invoice" | "label_capture";
  document_status: string;
  validation_status: string;
  validation_notes?: string;
  reviewed_at?: string;
  created_at?: string;
  updated_at?: string;
  extraction?: {
    id?: string | null;
    status?: string | null;
    confidence?: string | null;
    normalized_payload?: Record<string, unknown>;
    created_at?: string | null;
  } | null;
};

type HaccpLifecycleEvent = {
  event_id: string;
  event_type: string;
  happened_at: string;
  qty_value: string;
  qty_unit: string;
  product_label: string;
  supplier_code?: string | null;
  ref_type?: string | null;
  ref_id?: string | null;
  lot?: {
    id?: string | null;
    internal_lot_code?: string | null;
    supplier_lot_code?: string | null;
    status?: string | null;
    dlc_date?: string | null;
  } | null;
};

type HaccpScheduleItem = {
  id: string;
  site: string;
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
  completed_at?: string | null;
  // Who validated the task in Traccia (name of the signed-in person; empty with the shared access).
  completed_by_name?: string | null;
  metadata?: Record<string, unknown> | null;
};

type HaccpTemperatureReadingItem = {
  id: string;
  register_id?: string | null;
  register_name?: string | null;
  cold_point_id?: string | null;
  cold_point_name?: string | null;
  sector_id?: string | null;
  sector_name?: string | null;
  device_type?: string | null;
  device_label?: string | null;
  reference_temperature_celsius?: string | null;
  temperature_celsius?: string | null;
  unit?: string | null;
  observed_at?: string | null;
  source?: string | null;
  confidence?: string | null;
  created_at?: string | null;
};

type HaccpSectorItem = {
  id: string;
  internal_id?: string | null;
  external_id?: string | null;
  external_code?: string | null;
  name: string;
  sort_order?: number;
  is_active?: boolean;
};

type HaccpColdPointItem = {
  id: string;
  internal_id?: string | null;
  external_id?: string | null;
  external_code?: string | null;
  sector?: string | null;
  sector_code?: string | null;
  sector_label?: string | null;
  name: string;
  cold_point_label?: string | null;
  equipment_type?: "FRIDGE" | "FREEZER" | "COLD_ROOM" | "OTHER" | "" | null;
  sort_order?: number;
  is_active?: boolean;
};

const NAV_ITEMS: Array<{ key: NavKey; labelKey: string; helpKey: string }> = [
  { key: "dashboard", labelKey: "nav.dashboard", helpKey: "nav.dashboardHelp" },
  { key: "inventario", labelKey: "nav.inventory", helpKey: "nav.inventoryHelp" },
  { key: "inventari", labelKey: "nav.inventories", helpKey: "nav.inventoriesHelp" },
  { key: "acquisti", labelKey: "nav.purchases", helpKey: "nav.purchasesHelp" },
  { key: "fornitori", labelKey: "nav.suppliers", helpKey: "nav.suppliersHelp" },
  { key: "prodotti", labelKey: "nav.products", helpKey: "nav.productsHelp" },
  { key: "ricette", labelKey: "nav.recipes", helpKey: "nav.recipesHelp" },
  { key: "comande", labelKey: "nav.orders", helpKey: "nav.ordersHelp" },
  { key: "riconciliazioni", labelKey: "nav.reconciliations", helpKey: "nav.reconciliationsHelp" },
  { key: "tracciabilita", labelKey: "nav.traceability", helpKey: "nav.traceabilityHelp" },
  { key: "haccp", labelKey: "nav.haccp", helpKey: "nav.haccpHelp" },
  { key: "report", labelKey: "nav.reports", helpKey: "nav.reportsHelp" },
  { key: "equipe", labelKey: "nav.team", helpKey: "nav.teamHelp" },
];

// The menu groups the pages in the five areas of the kitchen's work; the dashboard stays on top.
const NAV_AREAS: Array<{ key: string; labelKey: string; items: NavKey[] }> = [
  { key: "purchasing", labelKey: "nav.area.purchasing", items: ["comande", "acquisti", "riconciliazioni", "fornitori", "prodotti"] },
  { key: "storage", labelKey: "nav.area.storage", items: ["inventario", "inventari"] },
  { key: "production", labelKey: "nav.area.production", items: ["ricette"] },
  { key: "haccp", labelKey: "nav.area.haccp", items: ["haccp", "tracciabilita"] },
  { key: "reports", labelKey: "nav.area.reports", items: ["report"] },
  // Shown only to owners and admins (the server refuses the team page to everyone else).
  { key: "organization", labelKey: "nav.area.organization", items: ["equipe"] },
];
const TEAM_MANAGER_ROLES = new Set(["owner", "admin"]);
// Roles that only read in CookOps (the server refuses their changes).
const READ_ONLY_ROLES = new Set(["viewer", "operator"]);

// Each page has its own address, so it can be bookmarked, reloaded and reached with the browser's back button.
const NAV_PATHS: Record<NavKey, string> = {
  dashboard: "/",
  comande: "/orders",
  acquisti: "/purchases",
  riconciliazioni: "/reconciliations",
  fornitori: "/suppliers",
  prodotti: "/products",
  inventario: "/stock",
  inventari: "/inventories",
  ricette: "/recipes",
  haccp: "/haccp",
  tracciabilita: "/traceability",
  report: "/reports",
  equipe: "/team",
};

function navFromPath(pathname: string): NavKey {
  const path = pathname.replace(/\/+$/, "") || "/";
  const found = (Object.keys(NAV_PATHS) as NavKey[]).find((key) => NAV_PATHS[key] === path);
  return found ?? "dashboard";
}

const SELECTED_SITE_STORAGE_KEY = "cookops_selected_site_v1";

type IntakeStage = "idle" | "uploading" | "extracting" | "review" | "ingesting";
type InvoiceIngestMode = "invoice_with_transport" | "invoice_direct" | "invoice_after_delivery";



function describeValidationError(body: Record<string, unknown> | null) {
  if (!body || typeof body !== "object") return "";
  const detail = String(body.detail ?? "").trim();
  const fieldErrors = body.field_errors as Record<string, unknown> | undefined;
  if (fieldErrors && typeof fieldErrors === "object") {
    const parts = Object.entries(fieldErrors).map(([field, messages]) => {
      if (Array.isArray(messages)) {
        const rendered = messages.map((msg) =>
          typeof msg === "string" ? msg : JSON.stringify(msg)
        );
        return `${field}: ${rendered.join(", ")}`;
      }
      return `${field}: ${typeof messages === "string" ? messages : JSON.stringify(messages)}`;
    });
    if (parts.length > 0) {
      return detail ? `${detail} (${parts.join(" | ")})` : parts.join(" | ");
    }
  }
  return detail;
}


function getDocumentDuplicateKey(doc: DocumentItem): string {
  const metadata = asRecord(doc.metadata);
  const extraction = asRecord(doc.latest_extraction ?? {});
  const payload = asRecord(extraction.normalized_payload);
  const driveFileId = normalizeDocumentToken(metadata.drive_file_id);
  if (driveFileId) {
    return `${doc.site}|${doc.document_type}|drive:${driveFileId}`;
  }

  const supplier = normalizeDocumentToken(payload.supplier_name ?? payload.supplier ?? payload.vendor_name);
  const number = normalizeDocumentToken(payload.document_number ?? payload.invoice_number ?? payload.delivery_note_number);
  const date = normalizeDocumentDateToken(payload.document_date ?? payload.invoice_date ?? payload.received_at);
  const total = normalizeDocumentToken(payload.total_amount ?? payload.total ?? payload.total_ht);
  if (supplier && number) {
    return `${doc.site}|${doc.document_type}|doc:${supplier}|${number}|${date}|${total}`;
  }

  // Not read yet (no supplier and number): the same PDF under another name is still the same document.
  const contentHash = normalizeDocumentToken(doc.content_sha256);
  if (contentHash) {
    return `${doc.site}|${doc.document_type}|sha:${contentHash}`;
  }

  const filename = normalizeDocumentToken(doc.filename);
  const fileSize = normalizeDocumentToken(doc.file_size);
  if (filename && fileSize) {
    return `${doc.site}|${doc.document_type}|file:${filename}|${fileSize}`;
  }
  return "";
}


function getTodayIsoDate() {
  return localIsoDate();
}

function normalizeHaccpOcrQueueRowsFromDocuments(documents: DocumentItem[]): HaccpOcrQueueItem[] {
  return documents
    .filter((doc) => doc.document_type === "label_capture")
    .map((doc) => {
      const extraction = asRecord(doc.latest_extraction ?? {});
      const payload = asRecord(extraction.normalized_payload);
      const reviewStatus = String(asRecord(doc.metadata ?? {}).review_status ?? "").trim();
      const extractionStatus = String(extraction.status ?? "").trim();
      let validationStatus = reviewStatus || "pending";
      if (!reviewStatus) {
        if (extractionStatus === "succeeded") validationStatus = "pending_review";
        else if (extractionStatus === "failed") validationStatus = "failed";
        else if (extractionStatus) validationStatus = extractionStatus;
      }
      return {
        document_id: doc.id,
        filename: doc.filename,
        document_type: "label_capture",
        document_status: doc.status,
        validation_status: validationStatus,
        validation_notes: String(asRecord(doc.metadata ?? {}).review_notes ?? ""),
        reviewed_at: String(asRecord(doc.metadata ?? {}).reviewed_at ?? ""),
        created_at: String(doc.created_at ?? ""),
        updated_at: String(doc.updated_at ?? ""),
        extraction: {
          id: String(extraction.id ?? ""),
          status: extractionStatus,
          confidence: String(extraction.confidence ?? ""),
          normalized_payload: payload,
          created_at: String(extraction.created_at ?? ""),
        },
      };
    });
}

function normalizeHaccpLifecycleRows(body: unknown): HaccpLifecycleEvent[] {
  const results = Array.isArray(body) ? asArray(body) : asArray(asRecord(body).results);
  return results.map((row) => {
    const lot = asRecord(row.lot);
    return {
      event_id: String(row.event_id ?? row.id ?? ""),
      event_type: String(row.event_type ?? row.type ?? "movement"),
      happened_at: String(row.happened_at ?? row.created_at ?? ""),
      qty_value: String(row.qty_value ?? row.quantity ?? "0"),
      qty_unit: String(row.qty_unit ?? row.unit ?? "pc"),
      product_label: String(row.product_label ?? row.product_name ?? row.label ?? "-"),
      supplier_code: String(row.supplier_code ?? ""),
      ref_type: String(row.ref_type ?? ""),
      ref_id: String(row.ref_id ?? ""),
      lot: {
        id: String(lot.id ?? row.lot_id ?? ""),
        internal_lot_code: String(lot.internal_lot_code ?? lot.code ?? row.internal_lot_code ?? ""),
        supplier_lot_code: String(lot.supplier_lot_code ?? ""),
        status: String(lot.status ?? ""),
        dlc_date: String(lot.dlc_date ?? ""),
      },
    };
  }).filter((row) => row.event_id.trim().length > 0);
}

function normalizeHaccpScheduleRows(body: unknown): HaccpScheduleItem[] {
  const results = Array.isArray(body) ? asArray(body) : asArray(asRecord(body).results);
  return results.map((row) => ({
    id: String(row.id ?? ""),
    site: String(row.site ?? ""),
    task_type: String(row.task_type ?? "label_print") as "label_print" | "temperature_register" | "cleaning",
    title: String(row.title ?? row.name ?? "Task"),
    area: String(row.area ?? ""),
    sector: row.sector ? String(row.sector) : null,
    sector_code: row.sector_code ? String(row.sector_code) : null,
    sector_label: row.sector_label ? String(row.sector_label) : null,
    cold_point: row.cold_point ? String(row.cold_point) : null,
    cold_point_code: row.cold_point_code ? String(row.cold_point_code) : null,
    cold_point_label: row.cold_point_label ? String(row.cold_point_label) : null,
    equipment_type: row.equipment_type ? String(row.equipment_type) as HaccpScheduleItem["equipment_type"] : null,
    starts_at: String(row.starts_at ?? row.start_at ?? row.scheduled_for ?? ""),
    ends_at: String(row.ends_at ?? row.end_at ?? ""),
    status: String(row.status ?? "planned") as "planned" | "done" | "skipped" | "cancelled",
    completed_at: row.completed_at ? String(row.completed_at) : null,
    completed_by_name: row.completed_by_name ? String(row.completed_by_name) : null,
    metadata: (row.metadata ?? null) as Record<string, unknown> | null,
  })).filter((row) => row.id.trim().length > 0);
}

function normalizeHaccpSectorRows(body: unknown): HaccpSectorItem[] {
  const results = Array.isArray(body) ? asArray(body) : asArray(asRecord(body).results);
  return results
    .map((row) => ({
      id: String(row.external_id ?? row.id ?? ""),
      internal_id: row.id ? String(row.id) : null,
      external_id: row.external_id ? String(row.external_id) : null,
      external_code: row.external_code ? String(row.external_code) : null,
      name: String(row.name ?? row.sector_label ?? ""),
      sort_order: Number(row.sort_order ?? 0),
      is_active: row.is_active !== false,
    }))
    .filter((row) => row.id.trim().length > 0 && row.name.trim().length > 0);
}

function normalizeHaccpColdPointRows(body: unknown): HaccpColdPointItem[] {
  const results = Array.isArray(body) ? asArray(body) : asArray(asRecord(body).results);
  return results
    .map((row) => ({
      id: String(row.external_id ?? row.id ?? ""),
      internal_id: row.id ? String(row.id) : null,
      external_id: row.external_id ? String(row.external_id) : null,
      external_code: row.external_code ? String(row.external_code) : null,
      sector: row.sector ? String(row.sector) : null,
      sector_code: row.sector_code ? String(row.sector_code) : null,
      sector_label: row.sector_label ? String(row.sector_label) : null,
      name: String(row.name ?? row.cold_point_label ?? ""),
      cold_point_label: row.cold_point_label ? String(row.cold_point_label) : null,
      equipment_type: row.equipment_type ? String(row.equipment_type) as HaccpColdPointItem["equipment_type"] : null,
      sort_order: Number(row.sort_order ?? 0),
      is_active: row.is_active !== false,
    }))
    .filter((row) => row.id.trim().length > 0 && row.name.trim().length > 0);
}

function normalizeHaccpTemperatureReadingRows(body: unknown): HaccpTemperatureReadingItem[] {
  const results = Array.isArray(body) ? asArray(body) : asArray(asRecord(body).results);
  return results
    .map((row) => ({
      id: String(row.id ?? ""),
      register_id: row.register_id ? String(row.register_id) : null,
      register_name: row.register_name ? String(row.register_name) : null,
      cold_point_id: row.cold_point_id ? String(row.cold_point_id) : null,
      cold_point_name: row.cold_point_name ? String(row.cold_point_name) : null,
      sector_id: row.sector_id ? String(row.sector_id) : null,
      sector_name: row.sector_name ? String(row.sector_name) : null,
      device_type: row.device_type ? String(row.device_type) : null,
      device_label: row.device_label ? String(row.device_label) : null,
      reference_temperature_celsius: row.reference_temperature_celsius != null ? String(row.reference_temperature_celsius) : null,
      temperature_celsius: row.temperature_celsius != null ? String(row.temperature_celsius) : null,
      unit: row.unit ? String(row.unit) : null,
      observed_at: row.observed_at ? String(row.observed_at) : null,
      source: row.source ? String(row.source) : null,
      confidence: row.confidence != null ? String(row.confidence) : null,
      created_at: row.created_at ? String(row.created_at) : null,
    }))
    .filter((row) => row.id.trim().length > 0);
}


function App() {
  const [lang, setLang] = useState<Lang>(() => getInitialLang());
  // An invitation or password link opens the sign-in page even if another session is open in this tab.
  const [authLink] = useState(() => {
    const link = takeAuthLinkFromUrl();
    if (link) clearAccessToken();
    return link;
  });
  const [isAuthenticated, setIsAuthenticated] = useState(() => Boolean(getAccessToken()));
  const [sessionRole, setSessionRole] = useState("");
  const [nav, setNavState] = useState<NavKey>(() => navFromPath(window.location.pathname));
  const setNav = useCallback((next: NavKey) => {
    setNavState(next);
    const path = NAV_PATHS[next];
    if (window.location.pathname !== path) {
      window.history.pushState({ nav: next }, "", path);
    }
  }, []);
  const [isTraceabilityReconciliationPage, setIsTraceabilityReconciliationPage] = useState(
    () => parseTraceabilityReconciliationHash(window.location.hash).active
  );
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isSidebarOpenMobile, setIsSidebarOpenMobile] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [traceSettingsVersion, setTraceSettingsVersion] = useState(0); // reception check reloads after a settings change
  const [siteId, setSiteId] = useState(() => localStorage.getItem(SELECTED_SITE_STORAGE_KEY) ?? "");
  const [sites, setSites] = useState<SiteItem[]>([]);
  // Acquisti: original document and its reading side by side on the whole screen, to check an invoice.
  const [purchaseReviewFull, setPurchaseReviewFull] = useState(false);
  const [newSiteName, setNewSiteName] = useState("");
  const [newSiteCode, setNewSiteCode] = useState("");
  const [siteToDelete, setSiteToDelete] = useState<SiteItem | null>(null);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [notice, setNotice] = useState<(Notice & { id: number }) | null>(null);
  const noticeSeqRef = useRef(0);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState("");
  const [selectedDocType, setSelectedDocType] = useState<"goods_receipt" | "invoice" | "label_capture">("goods_receipt");
  const [selectedExtractionId, setSelectedExtractionId] = useState("");
  const [isDeletingDocumentId, setIsDeletingDocumentId] = useState("");
  const [isClaudeExtracting, setIsClaudeExtracting] = useState(false);
  const [intakeStage, setIntakeStage] = useState<IntakeStage>("idle");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadDocType, setUploadDocType] = useState<"goods_receipt" | "invoice">("invoice");
  const [invoiceIngestMode] = useState<InvoiceIngestMode>("invoice_direct");
  const [originalDocumentBlobUrl, setOriginalDocumentBlobUrl] = useState("");
  const [isOriginalDocumentLoading, setIsOriginalDocumentLoading] = useState(false);
  const [isSavingManualExtraction, setIsSavingManualExtraction] = useState(false);

  const [normalizedPayload, setNormalizedPayload] = useState(`{\n  "site": "",\n  "supplier": "",\n  "delivery_note_number": "BL-001",\n  "received_at": "2026-02-27T10:00:00Z",\n  "metadata": {"source": "ocr"},\n  "lines": [{"raw_product_name": "Tomato", "qty_value": "3.000", "qty_unit": "kg"}]\n}`);

  const [recoInvoiceLine, setRecoInvoiceLine] = useState("");
  const [recoGoodsReceiptLine, setRecoGoodsReceiptLine] = useState("");
  const [autoMatchInvoiceId, setAutoMatchInvoiceId] = useState("");
  const [isAutoMatching, setIsAutoMatching] = useState(false);

  const [suppliers, setSuppliers] = useState<SupplierItem[]>([]);

  const [salesDate, setSalesDate] = useState(getTodayIsoDate());
  const [posSourceId, setPosSourceId] = useState("");
  const [salesLines, setSalesLines] = useState('[{"pos_name":"Pizza Margherita","qty":12}]');
  const [isBulkIngesting, setIsBulkIngesting] = useState<"goods_receipt" | "invoice" | null>(null);
  const [bulkIngestErrors, setBulkIngestErrors] = useState<Record<string, string[]>>({});
  const [lastIngestError, setLastIngestError] = useState("");
  const [haccpLifecycleEvents, setHaccpLifecycleEvents] = useState<HaccpLifecycleEvent[]>([]);
  const [haccpSchedules, setHaccpSchedules] = useState<HaccpScheduleItem[]>([]);
  const [haccpSectors, setHaccpSectors] = useState<HaccpSectorItem[]>([]);
  const [haccpColdPoints, setHaccpColdPoints] = useState<HaccpColdPointItem[]>([]);
  const [haccpTemperatureReadings, setHaccpTemperatureReadings] = useState<HaccpTemperatureReadingItem[]>([]);
  const [haccpReconciliationOverview, setHaccpReconciliationOverview] = useState<HaccpReconciliationOverview | null>(null);
  const [isHaccpLoading, setIsHaccpLoading] = useState(false);
  const [isHaccpSaving, setIsHaccpSaving] = useState(false);
  const [selectedHaccpDocumentId, setSelectedHaccpDocumentId] = useState("");
  const [traceabilityImportStatus, setTraceabilityImportStatus] = useState("");
  // Loaded by the reconciliation page, read by the reports too (allocated quantity, linked invoice).
  const [reconciliationDecisions, setReconciliationDecisions] = useState<TraceabilityReconciliationDecision[]>([]);
  const [lastTraceabilityImportSummary, setLastTraceabilityImportSummary] = useState<{
    created_count: number;
    skipped_existing: number;
    skipped_invalid: number;
    error_count: number;
    extracted_count: number;
  } | null>(null);


  const canUpload = useMemo(() => siteId.trim().length > 0 && uploadFile !== null, [siteId, uploadFile]);
  const t = (key: string, vars?: Record<string, string | number>) => translate(lang, key, vars);

  // Messages for the person: one at a time, with a tone. Errors always name the operation that failed.
  const notify = (tone: NoticeTone, text: string) => {
    noticeSeqRef.current += 1;
    setNotice({ tone, text, id: noticeSeqRef.current });
  };
  const notifyOk = (text: string) => notify("ok", text);
  const notifyWarn = (text: string) => notify("warn", text);
  const notifyError = (text: string) => notify("error", text);
  const closeNotice = useCallback(() => setNotice(null), []);

  // The role decides which pages the menu offers; the server checks it again on every request.
  useEffect(() => {
    if (!isAuthenticated) return;
    apiFetch("/auth/status")
      .then((response) => (response.ok ? response.json() : null))
      .then((body: { role?: string } | null) => setSessionRole(body?.role ?? ""))
      .catch(() => setSessionRole(""));
  }, [isAuthenticated]);
  // The server answered with an error: show what it said (detail or field errors).
  const notifyFailure = (opKey: string, body?: unknown) =>
    notifyError(t("notice.opFailed", { op: t(opKey), detail: describeApiError(body) }).trim());
  // An exception: either the server could not be reached, or our own code failed after the request.
  // In the second case the data may already be saved, so say so instead of blaming the connection.
  const caughtText = (opKey: string, error: unknown) => {
    if (isNetworkError(error)) return t("notice.opNetwork", { op: t(opKey) });
    const readOnly = opKey.startsWith("op.load");
    return t(readOnly ? "notice.opUnexpectedRead" : "notice.opUnexpected", { op: t(opKey), detail: errorMessage(error) });
  };
  const notifyCaught = (opKey: string, error: unknown) => notifyError(caughtText(opKey, error));
  const menu = useServiceMenu({ siteId, nav, t, notifyOk, notifyWarn, notifyError, notifyFailure, notifyCaught, caughtText });
  const {
    isMenuAdvancedMode,
    setIsMenuAdvancedMode,
    editingSpaceId,
    setEditingSpaceId,
    editingSpace,
    menuSpaces,
    setMenuSpaces,
    sortedEnabledSpaces,
    loadServiceMenuEntries,
    loadSupplierProductSuggestions,
    vociCartaTotali,
    newSpaceLabel,
    setNewSpaceLabel,
    newSpaceType,
    setNewSpaceType,
    newSectionName,
    setNewSectionName,
    addMenuSpace,
    updateMenuSpace,
    removeMenuSpace,
    addMenuSection,
    syncServiceMenuEntries,
  } = menu;

  // Safety net: an action without its own try/catch must not fail silently.
  useEffect(() => {
    const onUnhandled = (event: PromiseRejectionEvent) => {
      notifyCaught("op.generic", event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    return () => window.removeEventListener("unhandledrejection", onUnhandled);
  }, [lang]);

  const normalizedData = useMemo(() => {
    try {
      return asRecord(JSON.parse(normalizedPayload));
    } catch {
      return {};
    }
  }, [normalizedPayload]);

  const previewLines = useMemo(() => asArray(normalizedData.lines), [normalizedData]);
  const ownCompanyNames = useMemo(() => sites.map((site) => site.name), [sites]);
  const reviewState = useMemo(() => reviewStatus(normalizedData, ownCompanyNames), [normalizedData, ownCompanyNames]);
  const [reviewChecksConfirmed, setReviewChecksConfirmed] = useState(false);
  useEffect(() => {
    // A new document or a new extraction asks for a new confirmation.
    setReviewChecksConfirmed(false);
  }, [selectedDocId, selectedExtractionId]);
  const latestNormalizedPayloadText = useMemo(() => {
    const selected = documents.find((doc) => doc.id === selectedDocId) ?? null;
    const latest = selected?.latest_extraction;
    return JSON.stringify(latest?.normalized_payload ?? {}, null, 2);
  }, [documents, selectedDocId]);
  const hasManualExtractionChanges = useMemo(() => {
    return normalizedPayload.trim() !== latestNormalizedPayloadText.trim();
  }, [latestNormalizedPayloadText, normalizedPayload]);
  useEffect(() => {
    localStorage.setItem(LANG_STORAGE_KEY, lang);
  }, [lang]);

  useEffect(() => {
    const syncNavFromPath = () => setNavState(navFromPath(window.location.pathname));
    window.addEventListener("popstate", syncNavFromPath);
    return () => window.removeEventListener("popstate", syncNavFromPath);
  }, []);

  useEffect(() => {
    const label = NAV_ITEMS.find((item) => item.key === nav)?.labelKey;
    document.title = label ? `${translate(lang, label)} · CookOps` : "CookOps";
  }, [nav, lang]);

  useEffect(() => {
    const syncHashState = () => {
      const parsed = parseTraceabilityReconciliationHash(window.location.hash);
      setIsTraceabilityReconciliationPage(parsed.active);
    };
    syncHashState();
    window.addEventListener("hashchange", syncHashState);
    return () => window.removeEventListener("hashchange", syncHashState);
  }, []);

  useEffect(() => {
    if (siteId) {
      localStorage.setItem(SELECTED_SITE_STORAGE_KEY, siteId);
    } else {
      localStorage.removeItem(SELECTED_SITE_STORAGE_KEY);
    }
  }, [siteId]);


  useEffect(() => {
    void loadSites();
  }, []);

  useEffect(() => {
    if (nav !== "acquisti") return;
    if (!selectedDocId) return;
    if (isClaudeExtracting) return;
    if (selectedExtractionId) return;
    // A document already read is not sent to the AI again (cost, and the review would be replaced):
    // this effect runs before the one that selects the document's latest extraction.
    const selected = documents.find((doc) => doc.id === selectedDocId);
    if (selected?.latest_extraction?.status === "succeeded") return;
    void onExtractWithClaude(selectedDocId);
  }, [nav, selectedDocId]);

  useEffect(() => {
    if (nav !== "acquisti" && nav !== "haccp" && nav !== "tracciabilita" && nav !== "dashboard" && nav !== "report") return;
    if (!siteId) {
      setDocuments([]);
      return;
    }
    void loadDocuments();
  }, [nav, siteId]);

  useEffect(() => {
    if (nav !== "haccp" && nav !== "tracciabilita" && nav !== "dashboard" && nav !== "report") return;
    // Wait for the site list and for a site that is in it (a site remembered by the browser may be gone).
    if (!siteId || !sites.some((site) => site.id === siteId)) return;
    void loadHaccpData();
  }, [nav, siteId, sites]);

  useEffect(() => {
    const queue = normalizeHaccpOcrQueueRowsFromDocuments(documents);
    if (!queue.length) {
      setSelectedHaccpDocumentId("");
      return;
    }
    if (selectedHaccpDocumentId && queue.some((item) => item.document_id === selectedHaccpDocumentId)) {
      return;
    }
    setSelectedHaccpDocumentId(queue[0].document_id);
  }, [documents, selectedHaccpDocumentId]);

  useEffect(() => {
    // The suppliers' names are needed by the purchases pages and the Suppliers page; they were loaded
    // only by the "refresh" button before.
    if (nav !== "acquisti" && nav !== "fornitori" && nav !== "prodotti") return;
    void loadSuppliers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav]);

  useEffect(() => {
    const selected = documents.find((doc) => doc.id === selectedDocId) ?? null;
    const resolvedUrl = getDocumentFileUrl(selected);

    if (!resolvedUrl) {
      setOriginalDocumentBlobUrl("");
      setIsOriginalDocumentLoading(false);
      return;
    }
    let active = true;
    let nextBlobUrl = "";
    setIsOriginalDocumentLoading(true);
    fetch(resolvedUrl, {
      headers: getAuthHeaders(),
    })
      .then((res) => {
        if (!res.ok) throw new Error(`preview_http_${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        if (!active) return;
        nextBlobUrl = URL.createObjectURL(blob);
        setOriginalDocumentBlobUrl(nextBlobUrl);
      })
      .catch(() => {
        if (!active) return;
        setOriginalDocumentBlobUrl("");
      })
      .finally(() => {
        if (active) setIsOriginalDocumentLoading(false);
      });
    return () => {
      active = false;
      if (nextBlobUrl) URL.revokeObjectURL(nextBlobUrl);
    };
  }, [documents, selectedDocId]);

  useEffect(() => {
    const selected = documents.find((doc) => doc.id === selectedDocId) ?? null;
    const latest = selected?.latest_extraction;
    if (latest?.status === "succeeded") {
      if (latest.id) {
        setSelectedExtractionId(latest.id);
      }
      setNormalizedPayload(JSON.stringify(latest.normalized_payload ?? {}, null, 2));
      setIntakeStage("review");
    } else if (!latest) {
      setSelectedExtractionId("");
    }
  }, [documents, selectedDocId]);


  useEffect(() => {
    if (!purchaseReviewFull) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPurchaseReviewFull(false);
    };
    document.addEventListener("keydown", onKey);
    document.body.classList.add("has-full-page-panel");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("has-full-page-panel");
    };
  }, [purchaseReviewFull]);

  useEffect(() => {
    if (nav !== "acquisti") setPurchaseReviewFull(false);
  }, [nav]);

  async function loadSites() {
    try {
      const res = await apiFetch("/sites/?include_inactive=1");
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.loadSites", body);
        return;
      }
      const data = body as SiteItem[];
      setSites(data);
      const activeSites = data.filter((site) => site.is_active);
      const selectedIsActive = activeSites.some((site) => site.id === siteId);
      if (!selectedIsActive) {
        setSiteId(activeSites[0]?.id ?? "");
      }
      if (data.length === 0) {
        setSiteId("");
        notifyWarn(t("notice.noActiveSites"));
        return;
      }
    } catch (err) {
      notifyCaught("op.loadSites", err);
    }
  }

  /** The chosen site is known in this session (warns and returns false otherwise). */
  async function ensureHaccpSiteSynced(targetSiteId?: string) {
    const resolvedSiteId = (targetSiteId || siteId || "").trim();
    if (!resolvedSiteId) {
      notifyWarn(t("validation.selectSite"));
      return false;
    }
    // The site list may not be loaded yet (the selected site is restored from the browser at start-up):
    // the caller runs again once it is, so no warning here.
    if (sites.length === 0) return false;
    const site = sites.find((item) => item.id === resolvedSiteId);
    if (!site) {
      notifyWarn(t("msg.siteNotInSession", { id: resolvedSiteId }));
      return false;
    }
    // Since the backends were merged (cookOps #59) the kitchen uses the CookOps sites themselves: the former
    // copy of the site to Traccia (/haccp/traccia/sites/sync/) answers without doing anything, so it is no
    // longer called before every HACCP action.
    return true;
  }

  async function onCreateSite(e: FormEvent) {
    e.preventDefault();
    const name = newSiteName.trim();
    if (!name) {
      notifyWarn(t("validation.siteNameRequired"));
      return;
    }
    const code = buildSiteCode(newSiteCode.trim() || name);
    if (!code) {
      notifyWarn(t("validation.siteCodeInvalid"));
      return;
    }

    try {
      const res = await apiFetch("/sites/", {
        method: "POST",
        body: JSON.stringify({ name, code }),
      });
      const body = await res.json();
      if (!res.ok) {
        const fieldError = body.code?.[0] ?? body.name?.[0];
        notifyFailure("op.createSite", body.detail ?? fieldError ?? JSON.stringify(body));
        return;
      }
      setNewSiteName("");
      setNewSiteCode("");
      notifyOk(t("notice.siteCreated", { name: body.name }));
      await loadSites();
    } catch (err) {
      notifyCaught("op.createSite", err);
    }
  }

  async function onDisableSite(targetSiteId: string) {
    if (!window.confirm(t("confirm.disableSite"))) {
      return;
    }
    const res = await apiFetch(`/sites/${targetSiteId}/`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: false }),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.disableSite", body);
      return;
    }
    if (siteId === targetSiteId) {
      setSiteId("");
    }
    notifyOk(t("notice.siteDisabled"));
    await loadSites();
  }

  async function onHardDeleteSite() {
    if (!siteToDelete) return;
    const res = await apiFetch(`/sites/${siteToDelete.id}/`, {
      method: "DELETE",
      body: JSON.stringify({ confirm_text: deleteConfirmText }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      if (body?.code === "site_has_records") {
        // Invoices, receipts, documents... must be kept: say what blocks and point to deactivation.
        const records = Object.entries((body.blocking || {}) as Record<string, number>)
          .map(([model, count]) => {
            const key = `deleteSite.record.${model}`;
            const label = t(key);
            return `${count} ${label === key ? model : label}`;
          })
          .join(", ");
        notifyError(t("deleteSite.hasRecords", { name: siteToDelete.name, records }));
        closeDeleteSiteDialog();
        return;
      }
      if (body?.code === "invalid_confirmation") {
        notifyError(t("deleteSite.invalidConfirmation", { phrase: t("deleteSite.confirmText") }));
        return;
      }
      notifyFailure("op.deleteSite", body);
      return;
    }
    if (siteId === siteToDelete.id) {
      setSiteId("");
    }
    notifyOk(t("notice.siteDeleted", { name: siteToDelete.name }));
    setSiteToDelete(null);
    setDeleteConfirmText("");
    await loadSites();
  }

  function closeDeleteSiteDialog() {
    setSiteToDelete(null);
    setDeleteConfirmText("");
  }

  async function onReactivateSite(targetSiteId: string) {
    const res = await apiFetch(`/sites/${targetSiteId}/`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: true }),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.reactivateSite", body);
      return;
    }
    notifyOk(t("notice.siteReactivated", { name: body.name }));
    if (!siteId) {
      setSiteId(body.id);
    }
    await loadSites();
  }

  async function loadSuppliers() {
    const res = await apiFetch("/suppliers/");
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.loadSuppliers", body);
      return;
    }
    setSuppliers(body as SupplierItem[]);
  }


  async function loadDocuments(options?: { silent?: boolean }) {
    const siteParam = siteId ? `?site=${encodeURIComponent(siteId)}` : "";
    const res = await apiFetch(`/integration/documents/${siteParam}`);
    const body = await res.json();
    if (!res.ok) {
      if (!options?.silent) {
        notifyFailure("op.loadDocuments", body);
      }
      return;
    }
    const data = body as DocumentItem[];
    setDocuments(data);
    const intakeDocs = data.filter((doc) => doc.document_type === "goods_receipt" || doc.document_type === "invoice");
    if (intakeDocs.length > 0) {
      // Keep the selected document (and its type) when it is still listed.
      const kept = intakeDocs.find((doc) => doc.id === selectedDocId) ?? intakeDocs[0];
      setSelectedDocId(kept.id);
      setSelectedDocType(kept.document_type);
    }
  }

  function onUploadFileSelected(file: File | null) {
    setUploadFile(file);
    const name = (file?.name || "").toLowerCase();
    if (!name) return;
    if (name.includes("facture") || name.includes("invoice")) {
      setUploadDocType("invoice");
      return;
    }
    if (name.includes("bl") || name.includes("bon") || name.includes("livraison") || name.includes("ddt")) {
      setUploadDocType("goods_receipt");
    }
  }

  async function onUploadDocument(e: FormEvent) {
    e.preventDefault();
    if (!canUpload || !uploadFile) return;
    setIntakeStage("uploading");

    const form = new FormData();
    form.append("site", siteId);
    form.append("document_type", uploadDocType);
    form.append("source", "upload");
    form.append("file", uploadFile);

    const res = await apiFetch("/integration/documents/", { method: "POST", body: form }, false);
    const body = await res.json();
    if (res.status === 409 && body?.code === "duplicate_content") {
      // Already in CookOps: open it instead of keeping a copy and reading it again with the AI.
      const existing = asRecord(body.existing_document);
      const sameSite = String(existing.site ?? "") === siteId;
      const values = {
        name: String(existing.filename ?? ""),
        site: String(existing.site_name ?? ""),
        date: String(existing.created_at ?? "").slice(0, 10),
      };
      notifyWarn(t(sameSite ? "notice.documentAlreadyHere" : "notice.documentAlreadyOtherSite", values));
      setUploadFile(null);
      setIntakeStage("idle");
      // Opening it reads it only if nobody read it yet (the selection effect skips documents already read).
      if (sameSite && documents.some((doc) => doc.id === String(existing.id ?? ""))) {
        setSelectedDocId(String(existing.id));
        setSelectedDocType((existing.document_type as "goods_receipt" | "invoice" | undefined) ?? uploadDocType);
        setSelectedExtractionId("");
      }
      return;
    }
    if (!res.ok) {
      notifyFailure("op.uploadDocument", body);
      setIntakeStage("idle");
      return;
    }
    notifyOk(t("notice.documentUploaded", { name: body.filename }));
    const uploadedId = String(body.id ?? "");
    const uploadedType = (body.document_type as "goods_receipt" | "invoice" | undefined) ?? uploadDocType;
    setUploadFile(null);
    await loadDocuments();
    if (uploadedId) {
      setSelectedDocId(uploadedId);
      setSelectedDocType(uploadedType);
      setSelectedExtractionId("");
      await onExtractWithClaude(uploadedId);
    } else {
      setIntakeStage("idle");
    }
  }

  async function onCreateExtraction(e?: FormEvent): Promise<string> {
    e?.preventDefault();
    if (!selectedDocId) return "";

    let normalized: unknown;
    try {
      normalized = JSON.parse(normalizedPayload);
    } catch {
      notifyWarn(t("validation.invalidExtractionJson"));
      return "";
    }

    const payload = {
      extractor_name: "manual-review",
      extractor_version: "0.1",
      status: "succeeded",
      raw_payload: { source: "manual" },
      normalized_payload: normalized,
      confidence: "99.00",
    };

    setIsSavingManualExtraction(true);
    try {
      const res = await apiFetch(`/integration/documents/${selectedDocId}/extractions/`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveExtraction", body);
        return "";
      }
      const nextExtractionId = String(body.id ?? "");
      if (nextExtractionId) {
        setSelectedExtractionId(nextExtractionId);
        notifyOk(t("notice.extractionSaved", { id: nextExtractionId }));
      }
      return nextExtractionId;
    } catch (err) {
      notifyCaught("op.saveExtraction", err);
      return "";
    } finally {
      setIsSavingManualExtraction(false);
    }
  }

  async function runClaudeExtraction(targetDocId: string, options?: { silent?: boolean }) {
    const silent = Boolean(options?.silent);
    if (!targetDocId) {
      if (!silent) {
        notifyWarn(t("validation.selectDocument"));
      }
      return { ok: false, extractionId: "" };
    }
    setIsClaudeExtracting(true);
    if (!silent) {
      setIntakeStage("extracting");
    }
    try {
      const res = await apiFetch(`/integration/documents/${targetDocId}/extract-claude/`, {
        method: "POST",
        body: JSON.stringify({ idempotency_key: `ui-claude-${targetDocId}-${Date.now()}` }),
      });
      const body = await res.json();
      if (!res.ok) {
        const extraction = body?.extraction;
        const detail = extraction?.error_message || body.detail || JSON.stringify(body);
        if (!silent) {
          notifyFailure("op.aiExtraction", detail);
          setIntakeStage("idle");
        }
        return { ok: false, extractionId: String(body?.id ?? "") };
      }
      if (body.status && String(body.status) !== "succeeded") {
        const detail = body.error_message || t("error.claudeExtract");
        if (!silent) {
          notifyFailure("op.aiExtraction", detail);
          setIntakeStage("idle");
        }
        return { ok: false, extractionId: String(body?.id ?? "") };
      }
      if (!silent && body.id) {
        setSelectedExtractionId(String(body.id));
      }
      if (!silent && body.normalized_payload && typeof body.normalized_payload === "object") {
        setNormalizedPayload(JSON.stringify(body.normalized_payload, null, 2));
      }
      if (!silent) {
        setIntakeStage("review");
        notifyOk(t("notice.claudeExtractionSaved", { id: body.id ?? "-" }));
      }
      return { ok: Boolean(body.id), extractionId: String(body.id ?? "") };
    } catch (err) {
      if (!silent) {
        notifyCaught("op.aiExtraction", err);
        setIntakeStage("idle");
      }
      return { ok: false, extractionId: "" };
    } finally {
      setIsClaudeExtracting(false);
    }
  }

  async function onExtractWithClaude(forcedDocId?: string) {
    const targetDocId = (forcedDocId || selectedDocId || "").trim();
    if (!targetDocId) {
      notifyWarn(t("validation.selectDocument"));
      return;
    }
    const result = await runClaudeExtraction(targetDocId);
    if (!result.ok && !result.extractionId) {
      return;
    }
    if (!result.extractionId) {
      notifyFailure("op.aiExtraction", "missing extraction id in response");
      setIntakeStage("idle");
    }
  }

  async function onIngestExtraction(e?: FormEvent) {
    e?.preventDefault();
    if (!selectedDocId || !selectedExtractionId) return;
    setIntakeStage("ingesting");

    let extractionIdForIngest = selectedExtractionId;
    if (hasManualExtractionChanges) {
      const manualExtractionId = await onCreateExtraction();
      if (!manualExtractionId) {
        setIntakeStage("review");
        return;
      }
      extractionIdForIngest = manualExtractionId;
    }

    const payload = {
      extraction_id: extractionIdForIngest,
      idempotency_key: `ui-ingest-${extractionIdForIngest}`,
      target: selectedDocType,
    };

    const res = await apiFetch(`/integration/documents/${selectedDocId}/ingest/`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (!res.ok) {
      const detail = describeValidationError(body as Record<string, unknown>) || JSON.stringify(body);
      notifyFailure("op.ingestDocument", detail);
      setLastIngestError(detail);
      setIntakeStage("review");
      return;
    }
    setLastIngestError("");
    // The documents list shows the recorded state (flow, duplicate): refresh it, as "Tout enregistrer" does.
    await loadDocuments({ silent: true });
    if (selectedDocType === "invoice" && body.id) {
      setAutoMatchInvoiceId(String(body.id));
      if (invoiceIngestMode === "invoice_after_delivery") {
        const matched = await autoMatchInvoiceById(String(body.id), true);
        if (matched) {
          notifyOk(t("notice.invoiceAfterDeliveryProcessed", { id: body.id }));
          setIntakeStage("review");
          return;
        }
      }
    }
    setIntakeStage("review");
    notifyOk(t("notice.documentIngested", { id: body.id }));
  }

  function isDocumentIngested(doc: DocumentItem) {
    const ingest = asRecord(doc.metadata?.ingest);
    return String(ingest.status || "") === "completed";
  }

  async function onBulkIngestDocuments(targetType: "goods_receipt" | "invoice") {
    if (!siteId) return;
    setIsBulkIngesting(targetType);
    try {
      setBulkIngestErrors((prev) => ({ ...prev, [targetType]: [] }));
      const candidates = documents.filter(
        (doc) =>
          doc.site === siteId
          && doc.document_type === targetType
          && !isDocumentIngested(doc)
          && String(doc.latest_extraction?.status || "") === "succeeded"
          && String(doc.latest_extraction?.id || "").trim().length > 0
      );
      if (candidates.length === 0) {
        notifyWarn(t("msg.noDocumentsToRecord"));
        return;
      }
      let ingested = 0;
      const failures: string[] = [];
      for (const doc of candidates) {
        const extractionId = String(doc.latest_extraction?.id || "");
        if (!extractionId) continue;
        const res = await apiFetch(`/integration/documents/${doc.id}/ingest/`, {
          method: "POST",
          body: JSON.stringify({
            extraction_id: extractionId,
            idempotency_key: `ui-ingest-${extractionId}`,
            target: targetType,
          }),
        });
        const body = await res.json();
        if (!res.ok) {
          const detail = describeValidationError(body as Record<string, unknown>) || JSON.stringify(body);
          failures.push(`${doc.filename}: ${detail}`);
          continue;
        }
        ingested += 1;
      }
      if (failures.length > 0) {
        setBulkIngestErrors((prev) => ({ ...prev, [targetType]: failures }));
      }
      if (failures.length > 0) {
        const preview = failures.slice(0, 3).join(" | ");
        const more = failures.length > 3 ? ` (+${failures.length - 3} autres)` : "";
        notifyWarn(t("msg.documentsRecordedWithErrors", { done: ingested, total: candidates.length, errors: `${preview}${more}` }));
      } else {
        notifyOk(t("msg.documentsRecorded", { done: ingested, total: candidates.length }));
      }
      await loadDocuments({ silent: true });
    } catch (err) {
      notifyCaught("op.bulkIngest", err);
    } finally {
      setIsBulkIngesting(null);
    }
  }

  async function onDeleteIntakeDocument(doc: DocumentItem) {
    if (!doc.id) return;
    const duplicateCount = getDocumentDuplicateCount(doc);
    const prompt = duplicateCount > 1
      ? t("purchases.confirmDeleteDuplicate", { name: doc.filename })
      : t("purchases.confirmDelete", { name: doc.filename });
    if (!window.confirm(prompt)) {
      return;
    }

    setIsDeletingDocumentId(doc.id);
    try {
      const res = await apiFetch(`/integration/documents/${doc.id}/`, { method: "DELETE" });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const body = await res.json();
          detail = String(body.detail ?? JSON.stringify(body));
        } catch {
          // keep generic detail
        }
        notifyFailure("op.deleteDocument", detail);
        return;
      }
      if (selectedDocId === doc.id) {
        setSelectedDocId("");
        setSelectedExtractionId("");
      }
      await loadDocuments();
      notifyOk(t("msg.documentDeleted", { name: doc.filename }));
    } catch (err) {
      notifyCaught("op.deleteDocument", err);
    } finally {
      setIsDeletingDocumentId("");
    }
  }

  async function onCreateReconciliation(e: FormEvent) {
    e.preventDefault();
    if (!recoInvoiceLine || !recoGoodsReceiptLine) return;

    const payload = {
      invoice_line: recoInvoiceLine,
      goods_receipt_line: recoGoodsReceiptLine,
      status: "manual",
      note: "Abbinamento manuale front-office",
      metadata: { source: "frontend" },
    };

    const res = await apiFetch("/reconciliation/matches/", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.createReconciliation", body);
      return;
    }
    notifyOk(t("notice.reconciliationCreated", { id: body.id }));
  }

  async function onAutoMatchInvoice() {
    if (!autoMatchInvoiceId.trim()) {
      notifyWarn(t("validation.invoiceIdRequired"));
      return;
    }
    setIsAutoMatching(true);
    try {
      await autoMatchInvoiceById(autoMatchInvoiceId, false);
    } finally {
      setIsAutoMatching(false);
    }
  }

  async function autoMatchInvoiceById(invoiceId: string, silent = false): Promise<boolean> {
    try {
      const res = await apiFetch("/reconciliation/auto-match/", {
        method: "POST",
        body: JSON.stringify({
          invoice_id: invoiceId.trim(),
          qty_tolerance_ratio: "0.0500",
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        if (!silent) {
          notifyFailure("op.autoMatch", body);
        }
        return false;
      }
      const warningsCount = Array.isArray(body.warnings) ? body.warnings.length : 0;
      if (!silent) {
        notifyOk(t("notice.reconciliationAutoMatched", { matches: Number(body.created_matches ?? 0), linked: Number(body.linked_invoice_lines ?? 0), warnings: warningsCount, }));
      }
      return true;
    } catch (err) {
      if (!silent) {
        notifyCaught("op.autoMatch", err);
      }
      return false;
    }
  }

  async function onImportPos(e: FormEvent) {
    e.preventDefault();
    let lines: unknown;
    try {
      lines = JSON.parse(salesLines);
    } catch {
      notifyWarn(t("validation.invalidSalesJson"));
      return;
    }

    const payload = {
      site_id: siteId,
      pos_source_id: posSourceId,
      sales_date: salesDate,
      lines,
    };

    const res = await apiFetch("/pos/import/daily/", {
      method: "POST",
      headers: { "Idempotency-Key": `ui-pos-${salesDate}-${Date.now()}` },
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (!res.ok) {
      notifyFailure("op.importPos", body);
      return;
    }
    notifyOk(t("notice.salesImported", { id: body.id }));
  }

  async function loadHaccpData() {
    if (!siteId) return;
    setIsHaccpLoading(true);
    try {
      const synced = await ensureHaccpSiteSynced(siteId);
      if (!synced) return;
      const [lifecycleResult, schedulesResult, overviewResult, sectorsResult, coldPointsResult, temperatureReadingsResult] = await Promise.allSettled([
        apiFetch(`/haccp/traccia/lifecycle/?site=${encodeURIComponent(siteId)}&limit=120`),
        apiFetch(`/haccp/schedules/?site=${encodeURIComponent(siteId)}`),
        apiFetch(`/haccp/traccia/reconciliation-overview/?site=${encodeURIComponent(siteId)}&limit=80`),
        apiFetch(`/haccp/traccia/sectors/?site=${encodeURIComponent(siteId)}`),
        apiFetch(`/haccp/traccia/cold-points/?site=${encodeURIComponent(siteId)}`),
        apiFetch(`/haccp/traccia/temperature-readings/?site=${encodeURIComponent(siteId)}&limit=120`),
      ]);

      async function readSettledJson(result: PromiseSettledResult<Response>) {
        if (result.status !== "fulfilled") {
          return { ok: false, body: null as unknown };
        }
        try {
          return { ok: result.value.ok, body: await result.value.json() };
        } catch {
          return { ok: result.value.ok, body: null as unknown };
        }
      }

      const [lifecycle, schedules, overview, sectors, coldPoints, temperatureReadings] = await Promise.all([
        readSettledJson(lifecycleResult),
        readSettledJson(schedulesResult),
        readSettledJson(overviewResult),
        readSettledJson(sectorsResult),
        readSettledJson(coldPointsResult),
        readSettledJson(temperatureReadingsResult),
      ]);

      if (lifecycle.ok && schedules.ok && sectors.ok && coldPoints.ok && temperatureReadings.ok) {
        setHaccpLifecycleEvents(normalizeHaccpLifecycleRows(lifecycle.body));
        setHaccpSchedules(normalizeHaccpScheduleRows(schedules.body));
        setHaccpSectors(normalizeHaccpSectorRows(sectors.body));
        setHaccpColdPoints(normalizeHaccpColdPointRows(coldPoints.body));
        setHaccpTemperatureReadings(normalizeHaccpTemperatureReadingRows(temperatureReadings.body));
        setHaccpReconciliationOverview(overview.ok ? normalizeHaccpReconciliationOverview(overview.body) : null);
        return;
      }

      if (!lifecycle.ok) {
        notifyFailure("op.loadHaccp", lifecycle.body);
        return;
      }
      if (!schedules.ok) {
        notifyFailure("op.loadHaccp", schedules.body);
        return;
      }
      if (!sectors.ok) {
        notifyFailure("op.loadHaccp", sectors.body);
        return;
      }
      if (!coldPoints.ok) {
        notifyFailure("op.loadHaccp", coldPoints.body);
        return;
      }
      if (!temperatureReadings.ok) {
        notifyFailure("op.loadHaccp", temperatureReadings.body);
      }
    } catch (err) {
      notifyCaught("op.loadHaccp", err);
    } finally {
      setIsHaccpLoading(false);
    }
  }


  /** Follows a Drive import started in the background, up to 15 minutes; returns its last state. */
  async function waitForDriveImport(batchId: string): Promise<Record<string, unknown>> {
    const deadline = Date.now() + 15 * 60_000;
    let last: Record<string, unknown> = { status: "started" };
    while (Date.now() < deadline) {
      await new Promise((resolve) => window.setTimeout(resolve, 2500));
      const res = await apiFetch(`/integration/import-batches/${batchId}/`);
      if (!res.ok) continue; // a network hiccup: try again
      last = await res.json();
      if (last.status !== "started") return last;
      setTraceabilityImportStatus(
        t("trace.import.progress", { created: Number(last.created_count ?? 0), scanned: Number(last.scanned_count ?? 0) })
      );
    }
    return last;
  }

  async function onImportHaccpAssets() {
    if (!siteId) {
      notifyWarn(t("validation.selectSite"));
      return;
    }
    setIsHaccpSaving(true);
    setTraceabilityImportStatus(t("trace.import.running"));
    notifyOk(t("msg.driveImportStarted"));
    try {
      const res = await apiFetch("/integration/drive-assets/import/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          document_type: "label_capture",
          limit: 80,
          idempotency_key: `drive-assets-${siteId}-${Date.now()}`,
        }),
      });
      const started = await res.json();
      if (!res.ok) {
        notifyFailure("op.importDrive", started);
        return;
      }
      // The server answers at once and imports in the background: follow the import until it ends.
      if (started.already_running) notifyWarn(t("msg.driveImportAlreadyRunning"));
      const body = await waitForDriveImport(String(started.batch_id));
      if (body.status === "failed") {
        setTraceabilityImportStatus(t("trace.import.failed"));
        notifyFailure("op.importDrive", body.errors_detail ?? body);
        return;
      }
      if (body.status !== "completed") {
        setTraceabilityImportStatus(t("trace.import.stillRunning"));
        return;
      }
      // Every new photo goes to the background reading queue (shown as «being read»).
      const extractedCount = Number(body.created_count ?? 0);
      await loadDocuments();
      await loadHaccpData();
      // The photos are read a little later: refresh the list once more.
      window.setTimeout(() => {
        void loadDocuments();
        void loadHaccpData();
      }, 60_000);
      const createdCount = Number(body.created_count ?? 0);
      const skippedExisting = Number(body.skipped_existing ?? 0);
      const skippedInvalid = Number(body.skipped_invalid ?? 0);
      const errorCount = Number(body.error_count ?? 0);
      setLastTraceabilityImportSummary({
        created_count: createdCount,
        skipped_existing: skippedExisting,
        skipped_invalid: skippedInvalid,
        error_count: errorCount,
        extracted_count: extractedCount,
      });
      if (createdCount === 0 && skippedExisting === 0 && skippedInvalid === 0 && errorCount === 0) {
        setTraceabilityImportStatus(t("trace.import.empty"));
        notifyWarn(t("msg.driveImportEmpty"));
        return;
      }
      setTraceabilityImportStatus(
        t("trace.import.done", { created: createdCount, existing: skippedExisting, extracted: extractedCount })
      );
      notifyOk(t("msg.driveImportDone", { created: createdCount, existing: skippedExisting, extracted: extractedCount }));
    } catch (err) {
      setTraceabilityImportStatus(t("trace.import.failed"));
      notifyCaught("op.importDrive", err);
    } finally {
      setIsHaccpSaving(false);
    }
  }

  async function onExtractHaccpDocument(documentId: string) {
    if (!documentId) return;
    await onExtractWithClaude(documentId);
    await loadDocuments();
  }

  async function onValidateHaccpOcr(
    documentId: string,
    statusValue: "validated" | "rejected",
    correctedPayload?: Record<string, unknown>,
    notes = ""
  ) {
    try {
      const res = await apiFetch(`/integration/documents/${documentId}/review/`, {
        method: "POST",
        body: JSON.stringify({
          status: statusValue,
          notes,
          corrected_payload: correctedPayload,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.validateOcr", body);
        return;
      }
      const syncError = String((body as Record<string, unknown>).traccia_sync_error ? JSON.stringify((body as Record<string, unknown>).traccia_sync_error) : "").trim();
      notify(syncError ? "warn" : "ok", syncError ? t("msg.ocrValidatedSyncFailed", { status: statusValue, error: syncError }) : t("msg.ocrValidated", { status: statusValue }));
      await loadDocuments();
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.validateOcr", err);
    }
  }

  async function onDeleteTraceabilityDocument(documentId: string) {
    if (!window.confirm(t("trace.confirmDeletePhoto"))) {
      return;
    }
    try {
      const res = await apiFetch(`/integration/documents/${documentId}/`, {
        method: "DELETE",
      }, false);
      if (!res.ok) {
        let body: unknown = null;
        try {
          body = await res.json();
        } catch {
          body = null;
        }
        notifyFailure("op.deletePhoto", body);
        return;
      }
      if (selectedHaccpDocumentId === documentId) {
        setSelectedHaccpDocumentId("");
      }
      notifyOk(t("msg.photoDeleted"));
      await loadDocuments();
      await loadHaccpData();
    } catch (err) {
      notifyCaught("op.deletePhoto", err);
    }
  }

  const activeSite = sites.find((site) => site.id === siteId);
  const selectedDocument = useMemo(
    () => documents.find((doc) => doc.id === selectedDocId) ?? null,
    [documents, selectedDocId]
  );
  const intakeDocuments = useMemo(
    () => documents.filter((doc) => doc.document_type === "goods_receipt" || doc.document_type === "invoice"),
    [documents]
  );
  const originalDocumentUrl = useMemo(() => getDocumentFileUrl(selectedDocument), [selectedDocument]);
  const haccpLabelCaptureQueue = useMemo(() => normalizeHaccpOcrQueueRowsFromDocuments(documents), [documents]);
  const selectedHaccpQueueItem = useMemo(
    () => haccpLabelCaptureQueue.find((item) => item.document_id === selectedHaccpDocumentId) ?? haccpLabelCaptureQueue[0] ?? null,
    [haccpLabelCaptureQueue, selectedHaccpDocumentId]
  );
  const selectedHaccpDocument = useMemo(
    () => documents.find((doc) => doc.id === selectedHaccpQueueItem?.document_id) ?? null,
    [documents, selectedHaccpQueueItem]
  );
  const selectedHaccpDocumentUrl = useMemo(() => getDocumentFileUrl(selectedHaccpDocument), [selectedHaccpDocument]);
  const duplicateDocuments = useMemo(
    () => documents.filter((doc) => doc.status === "archived_duplicate"),
    [documents]
  );
  const archivedDeliveryNotes = useMemo(
    () => documents.filter((doc) => doc.document_type === "goods_receipt" && doc.status !== "archived_duplicate"),
    [documents]
  );
  const archivedInvoices = useMemo(
    () => documents.filter((doc) => doc.document_type === "invoice" && doc.status !== "archived_duplicate"),
    [documents]
  );
  const duplicateDeliveryNotes = useMemo(
    () => duplicateDocuments.filter((doc) => doc.document_type === "goods_receipt"),
    [duplicateDocuments]
  );
  const duplicateInvoices = useMemo(
    () => duplicateDocuments.filter((doc) => doc.document_type === "invoice"),
    [duplicateDocuments]
  );
  // Duplicates point to the record (invoice / receipt) made from another document: show that document's name.
  const documentNameByRecordId = useMemo(() => {
    const names = new Map<string, string>();
    documents.forEach((doc) => {
      if (doc.status === "archived_duplicate") return;
      const recordId = String(asRecord(asRecord(doc.metadata).ingest).record_id ?? "");
      if (recordId) names.set(recordId, doc.filename);
    });
    return names;
  }, [documents]);
  const describeDuplicate = (doc: DocumentItem): { original: string; reason: string } => {
    const meta = asRecord(doc.metadata);
    const dup = asRecord(meta.duplicate);
    const ingest = asRecord(meta.ingest);
    const recordId = String(dup.duplicate_of ?? ingest.duplicate_of ?? "");
    const reason = String(dup.reason ?? ingest.duplicate_reason ?? "");
    const reasonKey =
      reason === "invoice_file_sha256"
        ? "purchases.dupReason.sameFile"
        : reason === "invoice_number_normalized"
          ? "purchases.dupReason.sameNumber"
          : "purchases.dupReason.other";
    return {
      original: documentNameByRecordId.get(recordId) ?? t("purchases.dupOriginalNotListed"),
      reason: t(reasonKey),
    };
  };
  const documentDuplicateCounts = useMemo(() => {
    const counts = new Map<string, number>();
    intakeDocuments.forEach((doc) => {
      const key = getDocumentDuplicateKey(doc);
      if (!key) return;
      counts.set(key, (counts.get(key) ?? 0) + 1);
    });
    return counts;
  }, [intakeDocuments]);
  const getDocumentDuplicateCount = (doc: DocumentItem): number => {
    const key = getDocumentDuplicateKey(doc);
    return key ? documentDuplicateCounts.get(key) ?? 0 : 0;
  };
  const selectedDocumentDuplicateCount = useMemo(
    () => (selectedDocument ? getDocumentDuplicateCount(selectedDocument) : 0),
    [documentDuplicateCounts, selectedDocument]
  );
  const previewDocumentUrl = originalDocumentBlobUrl;
  const haccpAnomalyRows = useMemo(() => {
    // Only counted on the dashboard for now; detail is raw data (no sentence), to be worded where it is shown.
    const rows: Array<{ id: string; happened_at: string; source: string; category: string; detail: string; severity: string }> = [];
    haccpLabelCaptureQueue
      .filter((item) => item.validation_status === "rejected")
      .forEach((item) => {
        rows.push({
          id: `ocr-${item.document_id}`,
          happened_at: String(item.updated_at || item.created_at || ""),
          source: "Convalida OCR",
          category: "Documento respinto",
          detail: item.filename,
          severity: "high",
        });
      });

    (haccpReconciliationOverview?.results ?? [])
      .filter((item) => item.reconcile_status !== "reconciled" || item.alerts.length > 0)
      .forEach((item) => {
        rows.push({
          id: `reco-${item.event_id}`,
          happened_at: String(item.happened_at || ""),
          source: "Lifecycle / riconciliazione",
          category: item.reconcile_status,
          detail: item.alerts.join(" ") || item.product_label,
          severity: item.reconcile_status === "missing" ? "high" : "medium",
        });
      });

    const now = Date.now();
    haccpSchedules
      .filter((item) => item.status === "planned")
      .forEach((item) => {
        const startsAt = new Date(item.starts_at).getTime();
        if (Number.isNaN(startsAt) || startsAt > now) return;
        const category =
          item.task_type === "temperature_register"
            ? "Temperatura scaduta"
            : item.task_type === "cleaning"
              ? "Pulizia non validata"
              : "Etichetta non eseguita";
        rows.push({
          id: `schedule-${item.id}`,
          happened_at: String(item.starts_at || ""),
          source: "Programmazione HACCP",
          category,
          detail: item.title,
          severity: item.task_type === "temperature_register" ? "high" : "medium",
        });
      });

    return rows.sort((a, b) => String(b.happened_at).localeCompare(String(a.happened_at)));
  }, [haccpLabelCaptureQueue, haccpReconciliationOverview, haccpSchedules]);
  // A document is recorded once Achats gives it a flow (delivery note / invoice to stock): see flowLabelForDocument.
  const documentsToRegisterCount = useMemo(
    () => documents.filter((doc) => !asRecord(asRecord(doc.metadata).ingest).flow_type).length,
    [documents]
  );
  const dashboardPendingReviewCount = useMemo(
    () => haccpLabelCaptureQueue.filter((item) => item.validation_status === "pending_review" || item.validation_status === "pending").length,
    [haccpLabelCaptureQueue]
  );
  const dashboardValidatedCount = useMemo(
    () => haccpLabelCaptureQueue.filter((item) => item.validation_status === "validated").length,
    [haccpLabelCaptureQueue]
  );
  const dashboardFailedOcrCount = useMemo(
    () => haccpLabelCaptureQueue.filter((item) => item.validation_status === "failed" || item.extraction?.status === "failed").length,
    [haccpLabelCaptureQueue]
  );
  const dashboardTemperatureAlertCount = useMemo(() => {
    return haccpTemperatureReadings.filter((item) => {
      const observed = Number.parseFloat(String(item.temperature_celsius ?? ""));
      const reference = Number.parseFloat(String(item.reference_temperature_celsius ?? ""));
      if (!Number.isFinite(observed) || !Number.isFinite(reference)) return false;
      return observed > reference;
    }).length;
  }, [haccpTemperatureReadings]);
  const traceabilityReportRows = useMemo(() => {
    const decisionByDocumentId = new Map<string, TraceabilityReconciliationDecision>();
    reconciliationDecisions.forEach((decision) => {
      const metadata = asRecord(decision.metadata);
      const sourceDocumentId = String(metadata.source_document_id ?? "").trim();
      if (!sourceDocumentId) return;
      decisionByDocumentId.set(sourceDocumentId, decision);
    });
    return haccpLabelCaptureQueue.map((row) => {
      const payload = asRecord(row.extraction?.normalized_payload ?? {});
      const decision = decisionByDocumentId.get(row.document_id);
      const decisionMetadata = asRecord(decision?.metadata);
      return {
        ...row,
        productGuess: String(payload.product_guess ?? payload.product_name ?? payload.label ?? "-"),
        supplierName: String(payload.supplier_name ?? payload.supplier ?? payload.vendor_name ?? "-"),
        originLotCode: String(payload.origin_lot_code ?? payload.source_lot_code ?? "-"),
        supplierLotCode: String(payload.supplier_lot_code ?? payload.lot_code ?? payload.lot ?? "-"),
        productionDate: String(payload.production_date ?? payload.manufactured_at ?? "-"),
        dlcDate: String(payload.dlc_date ?? payload.expiry_date ?? "-"),
        reviewNotes: String(row.validation_notes ?? "-") || "-",
        reviewedAt: String(row.reviewed_at ?? row.updated_at ?? ""),
        allocatedQty: String(decisionMetadata.allocated_qty ?? "-"),
        allocatedUnit: String(decisionMetadata.allocated_unit ?? "-"),
        linkedDocumentName: String(decisionMetadata.registered_invoice_number ?? decisionMetadata.linked_document_filename ?? "-"),
        allocationStatus: String(decision?.decision_status ?? ""),
      };
    });
  }, [haccpLabelCaptureQueue, reconciliationDecisions]);
  const temperatureReportRows = useMemo(() => {
    return haccpTemperatureReadings.map((row) => {
      const observed = Number.parseFloat(String(row.temperature_celsius ?? ""));
      const reference = Number.parseFloat(String(row.reference_temperature_celsius ?? ""));
      const isAlert = Number.isFinite(observed) && Number.isFinite(reference) ? observed > reference : false;
      return {
        ...row,
        isAlert,
      };
    });
  }, [haccpTemperatureReadings]);
  function flowLabelForDocument(doc: DocumentItem): string {
    const metadata = asRecord(doc.metadata);
    const ingest = asRecord(metadata.ingest);
    const flowType = String(ingest.flow_type ?? "");
    if (!flowType) {
      return doc.status === "extracted" ? t("purchases.flow.extracted") : t("purchases.flow.processing");
    }
    if (flowType === "delivery_note_to_stock") return t("purchases.flow.noteToStock");
    if (flowType === "invoice_direct_to_stock") return t("purchases.flow.invoiceToStock");
    if (flowType === "invoice_after_delivery_note") return t("purchases.flow.invoiceAfterNote");
    return flowType;
  }


  function openTraceabilityReconciliationWindow() {
    const suffix = siteId ? `?site=${encodeURIComponent(siteId)}` : "";
    const targetUrl = `${window.location.origin}${window.location.pathname}${TRACEABILITY_RECONCILIATION_HASH}${suffix}`;
    window.open(targetUrl, "_blank", "noopener,noreferrer");
  }

  // "Ouvrir" in the documents tables (at the bottom of the page): select the document and bring its
  // preview and extraction into view.
  function openDocumentForReview(doc: DocumentItem) {
    setSelectedDocId(doc.id);
    setSelectedDocType(doc.document_type);
    window.requestAnimationFrame(() => {
      document.getElementById("purchase-review")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  async function openDocumentPdfInNewTab(doc: DocumentItem) {
    const resolvedUrl = getDocumentFileUrl(doc);
    if (!resolvedUrl) {
      notifyWarn(t("msg.pdfUnavailable"));
      return;
    }
    try {
      const response = await fetch(resolvedUrl, {
        headers: getAuthHeaders(),
      });
      if (!response.ok) {
        // The original is kept on Google Drive: say whether it was removed there or Drive refused the access.
        const body = (await response.json().catch(() => ({}))) as { code?: string; detail?: string };
        if (body.code === "drive_file_missing") {
          notifyError(t("msg.pdfDriveMissing"));
          return;
        }
        if (body.code === "drive_unavailable") {
          notifyError(t("msg.pdfDriveUnavailable", { detail: body.detail || "-" }));
          return;
        }
        throw new Error(`pdf_http_${response.status}`);
      }
      const blob = await response.blob();
      const blobUrl = URL.createObjectURL(blob);
      // No "noopener" feature here: with it window.open returns null even when the tab opens, which showed
      // "pop-up blocked" by mistake and revoked the PDF too early. The new tab is detached right after.
      const popup = window.open(blobUrl, "_blank");
      if (popup) popup.opener = null;
      if (!popup) {
        URL.revokeObjectURL(blobUrl);
        notifyError(t("msg.pdfWindowBlocked"));
        return;
      }
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
    } catch (err) {
      notifyCaught("op.loadPdf", err);
    }
  }

  // The file address needs the session token: a plain link opens a 401 page. Fetch it with the token instead.
  function openSelectedDocumentPdf(event: { preventDefault: () => void }) {
    event.preventDefault();
    if (selectedDocument) void openDocumentPdfInNewTab(selectedDocument);
  }

  function renderNavButton(key: NavKey) {
    const item = NAV_ITEMS.find((entry) => entry.key === key);
    if (!item) return null;
    return (
      <button
        key={key}
        type="button"
        className={`side-btn ${nav === key ? "side-btn--active" : ""}`}
        title={t(item.helpKey)}
        aria-current={nav === key ? "page" : undefined}
        onClick={() => {
          setNav(key);
          setIsSidebarOpenMobile(false);
        }}
      >
        <span>{t(item.labelKey)}</span>
      </button>
    );
  }

  function closeTraceabilityReconciliationPage() {
    window.location.hash = "";
    setIsTraceabilityReconciliationPage(false);
    setNav("tracciabilita");
  }

  const showLanding = !isAuthenticated;

  const logout = () => {
    clearAccessToken();
    setIsAuthenticated(false);
  };

  return showLanding ? (
    <AuthPortal
      lang={lang}
      onLangChange={setLang}
      authLink={authLink}
      onAuthenticated={() => {
        setIsAuthenticated(true);
        window.location.reload();
      }}
    />
  ) : (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <button
            type="button"
            className="nav-menu-btn"
            onClick={() => setIsSidebarOpenMobile((prev) => !prev)}
            aria-label={t("app.menuToggle")}
          >
            {t("app.menuShort")}
          </button>
          <img className="brand-logo-image" src="/chefside-logo.svg" alt="Chef Side" />
          <p className="brand-sub">{t("app.brandSub")}</p>
        </div>
        <div className="header-actions">
          <select className="nav-lang-select" value={lang} onChange={(e) => setLang(e.target.value as Lang)} aria-label={t("label.language")}>
            <option value="it">{t("lang.it")}</option>
            <option value="fr">{t("lang.fr")}</option>
            <option value="en">{t("lang.en")}</option>
          </select>
          <select className="nav-site-select" value={siteId} onChange={(e) => setSiteId(e.target.value)} disabled={isTraceabilityReconciliationPage}>
            <option value="">{t("app.selectSite")}</option>
            {sites.filter((site) => site.is_active).map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
              </option>
            ))}
          </select>
          {READ_ONLY_ROLES.has(sessionRole) ? (
            <span className="nav-readonly-badge" title={t("app.readOnlyHelp")}>{t("app.readOnly")}</span>
          ) : null}
          <button type="button" className="nav-gear-btn" onClick={() => setIsSettingsOpen(true)} aria-label={t("app.settings")}>
            {t("app.configShort")}
          </button>
          <button type="button" className="nav-gear-btn nav-gear-btn--text" onClick={logout} aria-label={t("app.logoutLabel")}>
            {t("app.logout")}
          </button>
        </div>
      </header>

      <div className={`app-layout ${isSidebarCollapsed ? "app-layout--collapsed" : ""} ${isTraceabilityReconciliationPage ? "app-layout--focus" : ""}`}>
        {!isTraceabilityReconciliationPage ? (
        <aside className={`sidebar ${isSidebarCollapsed ? "sidebar--collapsed" : ""} ${isSidebarOpenMobile ? "sidebar--open-mobile" : ""}`}>
          <div className="sidebar-title">{t("app.sidebarTitle")}</div>
          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={() => setIsSidebarCollapsed((prev) => !prev)}
            aria-label={t("app.sidebarToggle")}
          >
            {isSidebarCollapsed ? ">>" : "<<"}
          </button>
          {renderNavButton("dashboard")}
          {NAV_AREAS.filter((area) => area.key !== "organization" || TEAM_MANAGER_ROLES.has(sessionRole)).map((area) => (
            <div key={area.key} className="side-area">
              <div className="side-area__title">{t(area.labelKey)}</div>
              {area.items.map((key) => renderNavButton(key))}
            </div>
          ))}
          {FICHES_RECETTES_URL ? (
            <a
              className="side-btn side-btn--link"
              href={FICHES_RECETTES_URL}
              target="_blank"
              rel="noreferrer"
            >
              <span>{t("app.fichesLinkTitle")}</span>
              <small>{t("app.fichesLinkDesc")}</small>
            </a>
          ) : null}
        </aside>
        ) : null}

        <main className="content">
          {isTraceabilityReconciliationPage ? (
            <TraceabilityReconciliationWorkspace
              t={t}
              sites={sites}
              defaultSiteId={siteId}
              documents={documents}
              suppliers={suppliers}
              reconciliationDecisions={reconciliationDecisions}
              setReconciliationDecisions={setReconciliationDecisions}
              ensureHaccpSiteSynced={ensureHaccpSiteSynced}
              notifyOk={notifyOk}
              notifyWarn={notifyWarn}
              notifyFailure={notifyFailure}
              notifyCaught={notifyCaught}
              onClose={closeTraceabilityReconciliationPage}
            />
          ) : nav !== "ricette" && nav !== "comande" && nav !== "acquisti" && nav !== "inventario" && nav !== "inventari" && nav !== "haccp" && nav !== "tracciabilita" && nav !== "fornitori" && nav !== "prodotti" ? (
            <section className="panel page-head">
              <h2>{t(NAV_ITEMS.find((item) => item.key === nav)?.labelKey ?? "")}</h2>
              <p>{t("app.pageHead", { site: activeSite?.name ?? t("app.siteNotSelected") })}</p>
            </section>
          ) : null}

          {!isTraceabilityReconciliationPage ? (
          <>
          {nav === "dashboard" && (
            <div className="grid grid-single">
              <SetupChecklistPanel
                siteId={siteId}
                siteName={activeSite?.name ?? ""}
                t={t}
                notifyError={notifyError}
                onOpen={(target) => setNav(target as NavKey)}
              />
              <section className="grid grid-3">
                <article className="panel metric-card"><strong>{sites.filter((s) => s.is_active).length}</strong><span>{t("dashboard.activeSites")}</span></article>
                <article className="panel metric-card">
                  <strong>{documents.length}</strong>
                  <span>{t("dashboard.importedDocs")}</span>
                  {/* Received is not recorded: a document enters purchases and stock once recorded (Achats). */}
                  <span className="muted" style={{ display: "block" }}>{t("dashboard.docsToRegister", { count: documentsToRegisterCount })}</span>
                </article>
                <article className="panel metric-card"><strong>{vociCartaTotali}</strong><span>{t("dashboard.activeMenuItems")}</span></article>
                <article className="panel metric-card"><strong>{dashboardPendingReviewCount}</strong><span>{t("dashboard.pendingPhotos")}</span></article>
                <article className="panel metric-card"><strong>{dashboardFailedOcrCount}</strong><span>{t("dashboard.ocrErrors")}</span></article>
                <article className="panel metric-card"><strong>{dashboardTemperatureAlertCount}</strong><span>{t("dashboard.temperatureAlerts")}</span></article>
              </section>
              <section className="grid">
                <article className="panel">
                  <div className="doc-preview__head">
                    <h3>{t("dashboard.traceabilityTitle")}</h3>
                    <button type="button" onClick={() => setNav("report")}>{t("dashboard.openReport")}</button>
                  </div>
                  <p className="muted">{t("dashboard.traceabilityDesc")}</p>
                  <ul className="clean-list">
                    <li>{t("dashboard.docsToValidate", { count: dashboardPendingReviewCount })}</li>
                    <li>{t("dashboard.docsValidated", { count: dashboardValidatedCount })}</li>
                    <li>{t("dashboard.ocrToRetry", { count: dashboardFailedOcrCount })}</li>
                  </ul>
                  <div className="entry-actions">
                    <button type="button" onClick={() => setNav("tracciabilita")}>{t("dashboard.goTraceability")}</button>
                    <button type="button" onClick={() => setNav("report")}>{t("dashboard.goReports")}</button>
                  </div>
                </article>
                <article className="panel">
                  <div className="doc-preview__head">
                    <h3>{t("dashboard.haccpTitle")}</h3>
                    <button type="button" onClick={() => setNav("haccp")}>{t("dashboard.openHaccp")}</button>
                  </div>
                  <p className="muted">{t("dashboard.haccpDesc")}</p>
                  <ul className="clean-list">
                    <li>{t("dashboard.temperatureReadings", { count: temperatureReportRows.length })}</li>
                    <li>{t("dashboard.temperatureAbove", { count: dashboardTemperatureAlertCount })}</li>
                    <li>{t("dashboard.anomaliesAggregated", { count: haccpAnomalyRows.length })}</li>
                  </ul>
                  <div className="entry-actions">
                    <button type="button" onClick={() => setNav("report")}>{t("dashboard.temperatureReport")}</button>
                    <button type="button" onClick={() => setNav("haccp")}>{t("dashboard.goHaccp")}</button>
                  </div>
                </article>
              </section>
            </div>
          )}

          {nav === "ricette" && <RecipesWorkspace menu={menu} t={t} lang={lang} />}
          {nav === "comande" && (
            <OrdersWorkspace
              t={t}
              lang={lang}
              siteId={siteId}
              siteName={activeSite?.name ?? ""}
              sites={sites}
              menuSpaces={menuSpaces}
              enabledSpaces={sortedEnabledSpaces}
              reloadMenu={(site, date) => loadServiceMenuEntries(site, date, false, false)}
              notifyOk={notifyOk}
              notifyWarn={notifyWarn}
              notifyError={notifyError}
              notifyFailure={notifyFailure}
              notifyCaught={notifyCaught}
            />
          )}

          {nav === "fornitori" && (
            <div className="grid">
              <SuppliersWorkspace
                suppliers={suppliers}
                onSuppliersChanged={loadSuppliers}
                onSupplierUpdated={(updated) => setSuppliers((prev) => prev.map((item) => (item.id === updated.id ? updated : item)))}
                t={t}
                notifyOk={notifyOk}
                notifyWarn={notifyWarn}
                notifyFailure={notifyFailure}
                notifyCaught={notifyCaught}
              />
            </div>
          )}

          {nav === "prodotti" && (
            <div className="grid grid-single">
              <ProductsWorkspace
                suppliers={suppliers}
                onProductCreated={() => void loadSupplierProductSuggestions()}
                t={t}
                notifyOk={notifyOk}
                notifyWarn={notifyWarn}
                notifyFailure={notifyFailure}
                notifyCaught={notifyCaught}
              />
              <FichesLinksWorkspace t={t} />
            </div>
          )}

          {nav === "acquisti" && (
            <div className="grid grid-single">
              <section className="panel">
                <div className="purchase-toolbar">
                  <form onSubmit={onUploadDocument} className="purchase-toolbar__form">
                    <label>{t("purchases.file")}</label>
                    <input type="file" accept=".pdf,.xml,application/xml,text/xml,image/*" onChange={(e) => onUploadFileSelected(e.target.files?.[0] ?? null)} />
                    <div className="doc-type-checks">
                      <label className="checkline">
                        <input
                          type="checkbox"
                          checked={uploadDocType === "invoice"}
                          onChange={() => setUploadDocType("invoice")}
                        />
                        {t("purchases.invoice")}
                      </label>
                      <label className="checkline">
                        <input
                          type="checkbox"
                          checked={uploadDocType === "goods_receipt"}
                          onChange={() => setUploadDocType("goods_receipt")}
                        />
                        {t("purchases.deliveryNote")}
                      </label>
                    </div>
                    <button disabled={!canUpload || isClaudeExtracting || intakeStage === "uploading"} type="submit">
                      {intakeStage === "uploading" || intakeStage === "extracting"
                        ? t("purchases.processing")
                        : t("purchases.uploadAndExtract")}
                    </button>
                  </form>
                  <div className="purchase-toolbar__doc">
                    <label>{t("purchases.document")}</label>
                    <select
                      value={selectedDocId}
                      onChange={(e) => {
                        const id = e.target.value;
                        // Browsers may report the same choice twice (input + change): keep the extraction.
                        if (id === selectedDocId) return;
                        setSelectedDocId(id);
                        setSelectedExtractionId("");
                        const doc = intakeDocuments.find((d) => d.id === id);
                        if (doc) setSelectedDocType(doc.document_type);
                      }}
                    >
                      <option value="">{t("action.select")}</option>
                      {intakeDocuments.map((d) => (
                        <option key={d.id} value={d.id}>{d.filename} ({d.document_type})</option>
                      ))}
                    </select>
                  </div>
                </div>
              </section>

              <div id="purchase-review" className={`grid grid-2 purchase-review${purchaseReviewFull ? " purchase-review--full" : ""}`} role={purchaseReviewFull ? "dialog" : undefined}>
                <Panel id="purchases.original" t={t} title={t("purchases.originalDoc")} canFold={false} canExpand={false} className="purchase-doc-panel">
                  {originalDocumentUrl ? (
                    <div className="doc-frame-wrap">
                      {isOriginalDocumentLoading ? <p className="muted doc-loading">{t("purchases.processing")}</p> : null}
                      {previewDocumentUrl ? (
                        <object className="doc-frame" data={previewDocumentUrl} type="application/pdf">
                          <p className="muted">
                            {t("purchases.previewFallback")}
                            {" "}
                            <a href={originalDocumentUrl} onClick={openSelectedDocumentPdf}>{t("purchases.openNewTab")}</a>
                          </p>
                        </object>
                      ) : (
                        <p className="muted">{t("purchases.previewFallback")}</p>
                      )}
                      <a className="doc-open-link" href={originalDocumentUrl} onClick={openSelectedDocumentPdf}>
                        {t("purchases.openNewTab")}
                      </a>
                    </div>
                  ) : (
                    <p className="muted">{t("purchases.selectDocToPreview")}</p>
                  )}
                </Panel>

                <Panel
                  id="purchases.review"
                  t={t}
                  title={t("purchases.previewTitle")}
                  canFold={false}
                  canExpand={false}
                  actions={
                    <>
                      <button type="button" onClick={() => onExtractWithClaude()} disabled={!selectedDocId || isClaudeExtracting}>
                        {isClaudeExtracting ? t("purchases.extractClaudeLoading") : t("purchases.extractClaude")}
                      </button>
                      <button type="button" className="ui-panel__expand" onClick={() => setPurchaseReviewFull((value) => !value)}>
                        {t(purchaseReviewFull ? "purchases.closeSideBySide" : "purchases.sideBySide")}
                      </button>
                    </>
                  }
                >
                  {selectedDocumentDuplicateCount > 1 ? (
                    <p className="duplicate-note">
                      {t("purchases.duplicateDetected", { count: selectedDocumentDuplicateCount })}
                    </p>
                  ) : null}
                  {previewLines.length > 0 ? (
                    <div className="purchase-correction-panel">
                      <p className="muted">{t("purchases.correctionHint")}</p>
                      <div className="entry-actions">
                        <button type="button" onClick={() => void onCreateExtraction()} disabled={!selectedDocId || isSavingManualExtraction || !hasManualExtractionChanges}>
                          {isSavingManualExtraction ? t("common.saving") : t("purchases.saveOcrCorrections")}
                        </button>
                        {hasManualExtractionChanges ? <span className="purchase-correction-panel__status">{t("orders.unsaved")}</span> : null}
                      </div>
                    </div>
                  ) : null}
                  <PurchaseReview
                    payload={normalizedData}
                    onChange={(next) => setNormalizedPayload(JSON.stringify(next, null, 2))}
                    categories={PRODUCT_CATEGORY_OPTIONS}
                    ownNames={ownCompanyNames}
                    t={t}
                    notifyFailure={notifyFailure}
                  />
                  {reviewState.issueCount > 0 && !reviewState.supplierMissing ? (
                    <label className="purchase-check__confirm no-print">
                      <input type="checkbox" checked={reviewChecksConfirmed} onChange={(e) => setReviewChecksConfirmed(e.target.checked)} />
                      {t("purchases.check.confirm", { count: reviewState.issueCount })}
                    </label>
                  ) : null}
                  <div className="entry-actions no-print">
                    <button
                      type="button"
                      onClick={onIngestExtraction}
                      disabled={
                        !selectedExtractionId ||
                        intakeStage === "ingesting" ||
                        reviewState.supplierMissing ||
                        (reviewState.issueCount > 0 && !reviewChecksConfirmed)
                      }
                      title={reviewState.supplierMissing ? t("purchases.supplierMissing") : undefined}
                    >
                      {t("purchases.registerDocument")}
                    </button>
                  </div>
                  {lastIngestError ? (
                    <p className="muted">{t("purchases.ingestError", { error: lastIngestError })}</p>
                  ) : null}
                </Panel>
              </div>

              <div className="grid grid-2">
                <Panel
                  id="purchases.archivedNotes"
                  t={t}
                  level={3}
                  title={t("purchases.archivedNotesTitle")}
                  actions={
                    <>
                      <button
                        type="button"
                        onClick={() => void onBulkIngestDocuments("goods_receipt")}
                        disabled={!siteId || isBulkIngesting === "goods_receipt"}
                      >
                        {isBulkIngesting === "goods_receipt" ? t("purchases.processing") : t("purchases.registerAll")}
                      </button>
                    </>
                  }
                >
                  {bulkIngestErrors.goods_receipt && bulkIngestErrors.goods_receipt.length > 0 ? (
                    <div className="reconciliation-warning">
                      {bulkIngestErrors.goods_receipt.slice(0, 5).join(" | ")}
                      {bulkIngestErrors.goods_receipt.length > 5 ? ` ${t("common.andMore")}` : ""}
                    </div>
                  ) : null}
                  {archivedDeliveryNotes.length === 0 ? (
                    <p className="muted">{t("purchases.noArchivedNotes")}</p>
                  ) : (
                    <table className="table-cards">
                      <thead>
                        <tr>
                          <th>{t("purchases.col.importDate")}</th>
                          <th>{t("purchases.document")}</th>
                          <th>{t("purchases.col.flow")}</th>
                          <th>{t("common.action")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {archivedDeliveryNotes.map((doc) => {
                          const url = getDocumentFileUrl(doc);
                          const duplicateCount = getDocumentDuplicateCount(doc);
                          return (
                            <tr key={doc.id}>
                              <td data-label={t("purchases.col.importDate")}>{String(doc.created_at ?? "").slice(0, 10) || "-"}</td>
                              <td className="card-title">
                                <div className="doc-listing-cell">
                                  <span>{doc.filename}</span>
                                  {duplicateCount > 1 ? <span className="status-chip status-chip--duplicate">{t("reco.duplicateCount", { count: duplicateCount })}</span> : null}
                                </div>
                              </td>
                              <td data-label={t("purchases.col.flow")}>{flowLabelForDocument(doc)}</td>
                              <td className="card-wide">
                                <div className="entry-actions">
                                  <button
                                    type="button"
                                    onClick={() => openDocumentForReview(doc)}
                                  >
                                    {t("common.open")}
                                  </button>
                                  {url ? (
                                    <a className="doc-open-link" href={url} onClick={(event) => {
                                      event.preventDefault();
                                      void openDocumentPdfInNewTab(doc);
                                    }}>
                                      PDF
                                    </a>
                                  ) : null}
                                  <button
                                    type="button"
                                    className="danger-btn"
                                    onClick={() => void onDeleteIntakeDocument(doc)}
                                    disabled={isDeletingDocumentId === doc.id}
                                  >
                                    {isDeletingDocumentId === doc.id ? t("purchases.deleting") : t("purchases.delete")}
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </Panel>

                <Panel
                  id="purchases.archivedInvoices"
                  t={t}
                  level={3}
                  title={t("purchases.archivedInvoicesTitle")}
                  actions={
                    <>
                      <button
                        type="button"
                        onClick={() => void onBulkIngestDocuments("invoice")}
                        disabled={!siteId || isBulkIngesting === "invoice"}
                      >
                        {isBulkIngesting === "invoice" ? t("purchases.processing") : t("purchases.registerAll")}
                      </button>
                    </>
                  }
                >
                  {bulkIngestErrors.invoice && bulkIngestErrors.invoice.length > 0 ? (
                    <div className="reconciliation-warning">
                      {bulkIngestErrors.invoice.slice(0, 5).join(" | ")}
                      {bulkIngestErrors.invoice.length > 5 ? ` ${t("common.andMore")}` : ""}
                    </div>
                  ) : null}
                  {archivedInvoices.length === 0 ? (
                    <p className="muted">{t("purchases.noArchivedInvoices")}</p>
                  ) : (
                    <table className="table-cards">
                      <thead>
                        <tr>
                          <th>{t("purchases.col.importDate")}</th>
                          <th>{t("purchases.document")}</th>
                          <th>{t("purchases.col.flow")}</th>
                          <th>{t("common.action")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {archivedInvoices.map((doc) => {
                          const url = getDocumentFileUrl(doc);
                          const duplicateCount = getDocumentDuplicateCount(doc);
                          return (
                            <tr key={doc.id}>
                              <td data-label={t("purchases.col.importDate")}>{String(doc.created_at ?? "").slice(0, 10) || "-"}</td>
                              <td className="card-title">
                                <div className="doc-listing-cell">
                                  <span>{doc.filename}</span>
                                  {duplicateCount > 1 ? <span className="status-chip status-chip--duplicate">{t("reco.duplicateCount", { count: duplicateCount })}</span> : null}
                                </div>
                              </td>
                              <td data-label={t("purchases.col.flow")}>{flowLabelForDocument(doc)}</td>
                              <td className="card-wide">
                                <div className="entry-actions">
                                  <button
                                    type="button"
                                    onClick={() => openDocumentForReview(doc)}
                                  >
                                    {t("common.open")}
                                  </button>
                                  {url ? (
                                    <a className="doc-open-link" href={url} onClick={(event) => {
                                      event.preventDefault();
                                      void openDocumentPdfInNewTab(doc);
                                    }}>
                                      PDF
                                    </a>
                                  ) : null}
                                  <button
                                    type="button"
                                    className="danger-btn"
                                    onClick={() => void onDeleteIntakeDocument(doc)}
                                    disabled={isDeletingDocumentId === doc.id}
                                  >
                                    {isDeletingDocumentId === doc.id ? t("purchases.deleting") : t("purchases.delete")}
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </Panel>
              </div>
              <div className="grid grid-2">
                <Panel id="purchases.duplicateNotes" t={t} level={3} title={t("purchases.duplicateNotesTitle")} defaultFolded>
                  {duplicateDeliveryNotes.length === 0 ? (
                    <p className="muted">{t("purchases.noDuplicateNotes")}</p>
                  ) : (
                    <table className="table-cards">
                      <thead>
                        <tr>
                          <th>{t("purchases.col.importDate")}</th>
                          <th>{t("purchases.document")}</th>
                          <th>{t("purchases.col.duplicateOf")}</th>
                          <th>{t("purchases.col.reason")}</th>
                          <th>{t("common.action")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {duplicateDeliveryNotes.map((doc) => {
                          const url = getDocumentFileUrl(doc);
                          const { original: duplicateOf, reason } = describeDuplicate(doc);
                          return (
                            <tr key={doc.id}>
                              <td data-label={t("purchases.col.importDate")}>{String(doc.created_at ?? "").slice(0, 10) || "-"}</td>
                              <td className="card-title">{doc.filename}</td>
                              <td data-label={t("purchases.col.duplicateOf")}>{duplicateOf || "-"}</td>
                              <td data-label={t("purchases.col.reason")}>{reason || "-"}</td>
                              <td className="card-wide">
                                <div className="entry-actions">
                                  <button
                                    type="button"
                                    onClick={() => openDocumentForReview(doc)}
                                  >
                                    {t("common.open")}
                                  </button>
                                  {url ? (
                                    <a className="doc-open-link" href={url} onClick={(event) => {
                                      event.preventDefault();
                                      void openDocumentPdfInNewTab(doc);
                                    }}>
                                      PDF
                                    </a>
                                  ) : null}
                                  <button
                                    type="button"
                                    className="danger-btn"
                                    onClick={() => void onDeleteIntakeDocument(doc)}
                                    disabled={isDeletingDocumentId === doc.id}
                                  >
                                    {isDeletingDocumentId === doc.id ? t("purchases.deleting") : t("purchases.delete")}
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </Panel>
                <Panel id="purchases.duplicateInvoices" t={t} level={3} title={t("purchases.duplicateInvoicesTitle")} defaultFolded>
                  {duplicateInvoices.length === 0 ? (
                    <p className="muted">{t("purchases.noDuplicateInvoices")}</p>
                  ) : (
                    <table className="table-cards">
                      <thead>
                        <tr>
                          <th>{t("purchases.col.importDate")}</th>
                          <th>{t("purchases.document")}</th>
                          <th>{t("purchases.col.duplicateOf")}</th>
                          <th>{t("purchases.col.reason")}</th>
                          <th>{t("common.action")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {duplicateInvoices.map((doc) => {
                          const url = getDocumentFileUrl(doc);
                          const { original: duplicateOf, reason } = describeDuplicate(doc);
                          return (
                            <tr key={doc.id}>
                              <td data-label={t("purchases.col.importDate")}>{String(doc.created_at ?? "").slice(0, 10) || "-"}</td>
                              <td className="card-title">{doc.filename}</td>
                              <td data-label={t("purchases.col.duplicateOf")}>{duplicateOf || "-"}</td>
                              <td data-label={t("purchases.col.reason")}>{reason || "-"}</td>
                              <td className="card-wide">
                                <div className="entry-actions">
                                  <button
                                    type="button"
                                    onClick={() => openDocumentForReview(doc)}
                                  >
                                    {t("common.open")}
                                  </button>
                                  {url ? (
                                    <a className="doc-open-link" href={url} onClick={(event) => {
                                      event.preventDefault();
                                      void openDocumentPdfInNewTab(doc);
                                    }}>
                                      PDF
                                    </a>
                                  ) : null}
                                  <button
                                    type="button"
                                    className="danger-btn"
                                    onClick={() => void onDeleteIntakeDocument(doc)}
                                    disabled={isDeletingDocumentId === doc.id}
                                  >
                                    {isDeletingDocumentId === doc.id ? t("purchases.deleting") : t("purchases.delete")}
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </Panel>
              </div>
              <InvoiceConnectorsPanel
                t={t}
                sites={sites.filter((site) => site.is_active).map((site) => ({ id: site.id, name: site.name }))}
                siteId={siteId}
                notify={notify}
                onDocumentsArrived={() => void loadDocuments({ silent: true })}
              />
            </div>
          )}

          {nav === "riconciliazioni" && (
            <div className="grid">
              <section className="panel">
                <h2>{t("reco.manualTitle")}</h2>
                <form onSubmit={onCreateReconciliation}>
                  <label>{t("reco.invoiceLine")}</label>
                  <input value={recoInvoiceLine} onChange={(e) => setRecoInvoiceLine(e.target.value)} />
                  <label>{t("reco.goodsReceiptLine")}</label>
                  <input value={recoGoodsReceiptLine} onChange={(e) => setRecoGoodsReceiptLine(e.target.value)} />
                  <button type="submit">{t("reco.linkInvoiceAndNote")}</button>
                </form>
              </section>
              <section className="panel">
                <h2>{t("reco.status")}</h2>
                <h3>{t("reco.autoMatchTitle")}</h3>
                <label>{t("reco.invoiceId")}</label>
                <input value={autoMatchInvoiceId} onChange={(e) => setAutoMatchInvoiceId(e.target.value)} />
                <button type="button" onClick={onAutoMatchInvoice} disabled={isAutoMatching}>
                  {isAutoMatching ? t("reco.autoMatchLoading") : t("reco.autoMatchButton")}
                </button>
              </section>
            </div>
          )}

          {nav === "inventario" && (
            <StockWorkspace
              siteId={siteId}
              siteName={activeSite?.name ?? ""}
              t={t}
              notifyOk={notifyOk}
              notifyError={notifyError}
              notifyFailure={notifyFailure}
              notifyCaught={notifyCaught}
            />
          )}

          {nav === "equipe" && <TeamWorkspace t={t} lang={lang} notify={notify} />}

          {nav === "inventari" && (
            <InventoriesWorkspace siteId={siteId} siteName={activeSite?.name ?? ""} t={t} />
          )}

          {nav === "haccp" && (
            <HaccpWorkspace
              controlsContent={
                <ControlsWorkspace
                  siteId={siteId}
                  lang={lang}
                  t={t}
                  notifyOk={notifyOk}
                  notifyFailure={notifyFailure}
                  notifyCaught={notifyCaught}
                />
              }
              nonConformityContent={
                <NonConformityWorkspace
                  siteId={siteId}
                  lang={lang}
                  t={t}
                  notifyOk={notifyOk}
                  notifyFailure={notifyFailure}
                  notifyCaught={notifyCaught}
                />
              }
              cleaningContent={
                <CleaningWorkspace
                  siteId={siteId}
                  siteName={activeSite?.name || ""}
                  lang={lang}
                  t={t}
                  sectors={haccpSectors}
                  schedules={haccpSchedules}
                  onSchedulesChanged={loadHaccpData}
                  notifyOk={notifyOk}
                  notifyWarn={notifyWarn}
                  notifyFailure={notifyFailure}
                  notifyCaught={notifyCaught}
                />
              }
              siteId={siteId}
              isHaccpLoading={isHaccpLoading}
              haccpSchedules={haccpSchedules}
              labelsContent={
                <LabelsWorkspace
                  siteId={siteId}
                  lang={lang}
                  schedules={haccpSchedules}
                  t={t}
                  notifyOk={notifyOk}
                  notifyWarn={notifyWarn}
                  notifyFailure={notifyFailure}
                  notifyCaught={notifyCaught}
                />
              }
              haccpSectors={haccpSectors}
              allHaccpColdPoints={haccpColdPoints}
              loadHaccpData={loadHaccpData}
              ensureHaccpSiteSynced={ensureHaccpSiteSynced}
              t={t}
              notifyOk={notifyOk}
              notifyWarn={notifyWarn}
              notifyFailure={notifyFailure}
              notifyCaught={notifyCaught}
            />
          )}

          {nav === "tracciabilita" && siteId ? (
            <ReceptionCheckWorkspace
              key={traceSettingsVersion}
              siteId={siteId}
              locale={lang === "fr" ? "fr-FR" : lang === "it" ? "it-IT" : "en-GB"}
              t={t}
              notifyError={notifyError}
            />
          ) : null}

          {nav === "tracciabilita" && siteId ? (
            <LotRegisterWorkspace
              siteId={siteId}
              sites={sites}
              locale={lang === "fr" ? "fr-FR" : lang === "it" ? "it-IT" : "en-GB"}
              t={t}
              notifyError={notifyError}
              notifyOk={notifyOk}
            />
          ) : null}

          {nav === "tracciabilita" ? (
            <TraceabilitySettingsPanel
              sites={sites}
              t={t}
              notifyError={notifyError}
              notifyOk={notifyOk}
              onSaved={() => setTraceSettingsVersion((value) => value + 1)}
            />
          ) : null}

          {nav === "tracciabilita" && siteId ? (
            <FreezeRegisterPanel
              siteId={siteId}
              locale={lang === "fr" ? "fr-FR" : lang === "it" ? "it-IT" : "en-GB"}
              t={t}
              notifyError={notifyError}
            />
          ) : null}

          {nav === "tracciabilita" && (
            <TraceabilityWorkspace
              siteId={siteId}
              isLoading={isHaccpLoading}
              isSaving={isHaccpSaving}
              queue={haccpLabelCaptureQueue}
              lifecycleEvents={haccpLifecycleEvents}
              reconciliationOverview={haccpReconciliationOverview}
              selectedQueueItem={selectedHaccpQueueItem}
              selectedDocumentId={selectedHaccpDocumentId}
              selectedDocumentUrl={selectedHaccpDocumentUrl}
              selectedDocumentContentType={selectedHaccpDocument?.content_type ?? null}
              setSelectedDocumentId={setSelectedHaccpDocumentId}
              onImportAssets={onImportHaccpAssets}
              onRefresh={loadHaccpData}
              onExtractDocument={onExtractHaccpDocument}
              onValidateDocument={onValidateHaccpOcr}
              onDeleteDocument={onDeleteTraceabilityDocument}
              onOpenReconciliation={openTraceabilityReconciliationWindow}
              importSummary={lastTraceabilityImportSummary}
              importStatus={traceabilityImportStatus}
              t={t}
            />
          )}

          {nav === "report" && (
            <ReportWorkspace
              traceabilityRows={traceabilityReportRows}
              temperatureRows={temperatureReportRows}
              siteName={activeSite?.name ?? ""}
              locale={lang === "fr" ? "fr-FR" : lang === "it" ? "it-IT" : "en-GB"}
              t={t}
              notifyError={notifyError}
            />
          )}

          {nav === "report" && (
            <div className="grid grid-single">
              <Panel id="report.posImport" t={t} title={t("report.dailyPosImport")} defaultFolded canExpand={false}>
                <form onSubmit={onImportPos}>
                  <label>{t("report.salesDate")}</label>
                  <input type="date" value={salesDate} onChange={(e) => setSalesDate(e.target.value)} />
                  <label>{t("report.posSourceId")}</label>
                  <input value={posSourceId} onChange={(e) => setPosSourceId(e.target.value)} placeholder={t("report.posSourcePlaceholder")} />
                  <label>{t("report.salesLinesJson")}</label>
                  <textarea value={salesLines} onChange={(e) => setSalesLines(e.target.value)} rows={8} />
                  <button type="submit">{t("report.importSales")}</button>
                </form>
              </Panel>
              <Panel id="report.analysis" t={t} title={t("report.analysis")} defaultFolded canExpand={false}>
                <p className="muted">{t("report.analysisDesc")}</p>
              </Panel>
            </div>
          )}
          </>
          ) : null}
        </main>
      </div>
      {isSidebarOpenMobile ? <button type="button" className="sidebar-mobile-backdrop" onClick={() => setIsSidebarOpenMobile(false)} /> : null}

      {isSettingsOpen ? (
        <div className="modal-backdrop" onClick={() => setIsSettingsOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <button type="button" className="modal-close-btn" onClick={() => setIsSettingsOpen(false)}>
              {t("action.close")}
            </button>
            <h2>{t("settings.title")}</h2>
            <button type="button" onClick={loadSites}>{t("settings.refreshSites")}</button>
            <div className="site-admin-grid">
              <form onSubmit={onCreateSite}>
                <h3>{t("settings.newSite")}</h3>
                <label>{t("settings.name")}</label>
                <input value={newSiteName} onChange={(e) => setNewSiteName(e.target.value)} placeholder={t("settings.siteNamePlaceholder")} />
                <label>{t("settings.code")}</label>
                <input value={newSiteCode} onChange={(e) => setNewSiteCode(e.target.value)} placeholder={t("settings.siteCodePlaceholder")} />
                <button type="submit">{t("settings.createSite")}</button>
              </form>
              <section>
                <h3>{t("settings.availableSites")}</h3>
                <ul className="site-list">
                  {sites.map((site) => (
                    <li key={site.id} className="site-row">
                      <div className="site-main">
                        <strong>{site.name}</strong>
                        <small>{site.code}</small>
                        <span className={`site-status ${site.is_active ? "site-status--active" : "site-status--inactive"}`}>
                          {site.is_active ? t("settings.active") : t("settings.disabled")}
                        </span>
                      </div>
                      <div className="site-actions">
                        {site.is_active ? (
                          <button type="button" className="warning-btn" onClick={() => onDisableSite(site.id)}>
                            {t("settings.disable")}
                          </button>
                        ) : (
                          <button type="button" className="success-btn" onClick={() => onReactivateSite(site.id)}>
                            {t("settings.reactivate")}
                          </button>
                        )}
                        <button type="button" className="danger-btn" onClick={() => setSiteToDelete(site)}>
                          {t("action.delete")}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
            <hr />
            <h3>{t("settings.recipesPageSettings")}</h3>
            <label className="checkline">
              <input type="checkbox" checked={isMenuAdvancedMode} onChange={(e) => setIsMenuAdvancedMode(e.target.checked)} />
              {t("settings.advancedMenuSpaces")}
            </label>
            {isMenuAdvancedMode ? (
              <div className="menu-advanced-grid">
                <section>
                  <h3>{t("settings.spaces")}</h3>
                  {menuSpaces
                    .slice()
                    .sort((a, b) => a.order - b.order)
                    .map((space) => (
                      <div key={space.id} className="space-row">
                        <input value={space.label} onChange={(e) => updateMenuSpace(space.id, { label: e.target.value })} />
                        <select value={space.type} onChange={(e) => updateMenuSpace(space.id, { type: e.target.value as MenuSpaceType })}>
                          <option value="recipes">{t("settings.spaceTypeRecipes")}</option>
                          <option value="supplier_products">{t("settings.spaceTypeSupplierProducts")}</option>
                          <option value="mixed">{t("settings.spaceTypeMixed")}</option>
                        </select>
                        <select
                          value={space.schedule_mode}
                          onChange={(e) => updateMenuSpace(space.id, { schedule_mode: e.target.value as EntryScheduleMode })}
                        >
                          <option value="permanent">{t("settings.schedulePermanent")}</option>
                          <option value="date_specific">{t("settings.scheduleDate")}</option>
                          <option value="recurring_weekly">{t("settings.scheduleRecurring")}</option>
                        </select>
                        <label className="checkline">
                          <input type="checkbox" checked={space.enabled} onChange={(e) => updateMenuSpace(space.id, { enabled: e.target.checked })} />
                          {t("settings.activeShort")}
                        </label>
                        <button type="button" className="danger-btn" onClick={() => removeMenuSpace(space.id)}>{t("action.remove")}</button>
                      </div>
                    ))}
                  <label>{t("settings.newSpace")}</label>
                  <input value={newSpaceLabel} onChange={(e) => setNewSpaceLabel(e.target.value)} placeholder={t("settings.newSpacePlaceholder")} />
                  <label>{t("settings.spaceType")}</label>
                  <select value={newSpaceType} onChange={(e) => setNewSpaceType(e.target.value as MenuSpaceType)}>
                    <option value="recipes">{t("settings.spaceTypeRecipes")}</option>
                    <option value="supplier_products">{t("settings.spaceTypeSupplierProducts")}</option>
                    <option value="mixed">{t("settings.spaceTypeMixed")}</option>
                  </select>
                  <button type="button" onClick={addMenuSpace}>{t("settings.addSpace")}</button>
                </section>
                <section>
                  <h3>{t("settings.sectionsForSpace")}</h3>
                  <label>{t("settings.space")}</label>
                  <select value={editingSpaceId} onChange={(e) => setEditingSpaceId(e.target.value)}>
                    {menuSpaces.map((space) => (
                      <option key={space.id} value={space.id}>{space.label}</option>
                    ))}
                  </select>
                  <ul className="clean-list">
                    {editingSpace?.sections.map((section) => (
                      <li key={section}>
                        {section}
                        <button
                          type="button"
                          className="danger-btn"
                          onClick={() =>
                            setMenuSpaces((prev) =>
                              {
                                const next = prev.map((space) =>
                                  space.id === editingSpace.id
                                    ? { ...space, sections: space.sections.filter((current) => current !== section) }
                                    : space
                                );
                                void syncServiceMenuEntries(next, false);
                                return next;
                              }
                            )
                          }
                        >
                          {t("action.delete")}
                        </button>
                      </li>
                    ))}
                  </ul>
                  <label>{t("settings.newSection")}</label>
                  <input value={newSectionName} onChange={(e) => setNewSectionName(e.target.value)} placeholder={t("settings.newSectionPlaceholder")} />
                  <button type="button" onClick={addMenuSection}>{t("settings.addSection")}</button>
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}


      {siteToDelete ? (
        <div className="modal-backdrop" onClick={closeDeleteSiteDialog}>
          <div className="modal-card modal-card--narrow" onClick={(e) => e.stopPropagation()}>
            <button type="button" className="modal-close-btn" onClick={closeDeleteSiteDialog}>
              {t("action.close")}
            </button>
            <h2>{t("deleteSite.title")}</h2>
            <p className="muted">
              {t("deleteSite.descStart")} <strong>{siteToDelete.name}</strong>.
            </p>
            <p className="muted">{t("deleteSite.onlyEmpty")}</p>
            <p className="muted">{t("deleteSite.confirmPrompt")} <strong>{t("deleteSite.confirmText")}</strong></p>
            <input
              value={deleteConfirmText}
              onChange={(e) => setDeleteConfirmText(e.target.value)}
              placeholder={t("deleteSite.confirmText")}
            />
            <button
              type="button"
              className="danger-btn"
              onClick={onHardDeleteSite}
              disabled={normalizeSearchText(deleteConfirmText).replace(/\s+/g, " ") !== normalizeSearchText(t("deleteSite.confirmText"))}
            >
              {t("deleteSite.deleteForever")}
            </button>
          </div>
        </div>
      ) : null}

      <NoticeBanner notice={notice} onClose={closeNotice} closeLabel={t("action.close")} />
    </div>
  );
}

export default App;

