import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import {
  formatDay,
  formatMoment,
  LABEL_KINDS,
  DEFAULT_LABEL_FORMAT,
  labelPreviewDocument,
  labelsDocument,
  type LabelFormat,
  normalizePrint,
  normalizeProfile,
  ruleText,
  type LabelKind,
  type LabelPrint,
  type LabelProfile,
  type ShelfLifeUnit,
} from "../lib/labels";
import { printHtml } from "../lib/print";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Schedule = { id: string; title: string; starts_at: string; task_type: string };
type ProductOption = { id: string; name: string; supplier_name?: string };

type Props = {
  siteId: string;
  lang: string;
  /** HACCP schedules: label prints can be linked to a planned one. */
  schedules: Schedule[];
  t: Translate;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

const EMPTY_MODEL = {
  name: "",
  category: "",
  template_type: "PREPARATION" as LabelKind,
  shelf_life_value: "3",
  shelf_life_unit: "days" as ShelfLifeUnit,
  storage_hint: "",
  packaging: "",
  allergens_text: "",
  creates_production_lot: false,
  supplier_product: "",
};

/** Local "YYYY-MM-DDTHH:mm" for a datetime-local field. */
function localInputValue(date: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/**
 * Kitchen labels in CookOps: models (kind, use-by rule decided by the chef, production lot for sensitive
 * products), printing with a 60 x 40 mm preview, and the register of every print. The phone (Traccia)
 * uses the same models and the same register.
 */
export function LabelsWorkspace({ siteId, lang, schedules, t, notifyOk, notifyWarn, notifyFailure, notifyCaught }: Props) {
  const locale = lang === "fr" ? "fr-FR" : lang === "it" ? "it-IT" : "en-GB";
  const [profiles, setProfiles] = useState<LabelProfile[]>([]);
  const [prints, setPrints] = useState<LabelPrint[]>([]);
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [model, setModel] = useState(EMPTY_MODEL);
  const [editingId, setEditingId] = useState("");
  const [showModelForm, setShowModelForm] = useState(false);
  const [printDraft, setPrintDraft] = useState({
    profileId: "",
    labelName: "",
    producedAt: localInputValue(),
    copies: "1",
    originLots: "",
    scheduleId: "",
  });
  const [preview, setPreview] = useState<LabelPrint | null>(null);
  // The roll in the site's printer and where the phones send the labels (one setting per site).
  const [printer, setPrinter] = useState({ width: "60", height: "40", host: "", port: "9100" });
  const [printerSaving, setPrinterSaving] = useState(false);
  const format: LabelFormat = {
    width_mm: Number(printer.width) || DEFAULT_LABEL_FORMAT.width_mm,
    height_mm: Number(printer.height) || DEFAULT_LABEL_FORMAT.height_mm,
  };

  const load = useCallback(async () => {
    if (!siteId) return;
    setLoading(true);
    try {
      const site = encodeURIComponent(siteId);
      const [profilesRes, printsRes, printerRes] = await Promise.all([
        apiFetch(`/haccp/label-profiles/?site=${site}`),
        apiFetch(`/haccp/label-sessions/?site=${site}`),
        apiFetch(`/haccp/label-printer/?site=${site}`),
      ]);
      if (printerRes.ok) {
        const body = await printerRes.json();
        setPrinter({
          width: String(body.label_width_mm ?? 60),
          height: String(body.label_height_mm ?? 40),
          host: String(body.printer_host ?? ""),
          port: String(body.printer_port ?? 9100),
        });
      }
      const [profilesBody, printsBody] = await Promise.all([profilesRes.json(), printsRes.json()]);
      if (!profilesRes.ok) {
        notifyFailure("op.loadLabels", profilesBody);
        return;
      }
      if (!printsRes.ok) {
        notifyFailure("op.loadLabels", printsBody);
        return;
      }
      const rows = (body: unknown) => (Array.isArray((body as { results?: unknown[] })?.results) ? (body as { results: Record<string, unknown>[] }).results : []);
      setProfiles(rows(profilesBody).map(normalizeProfile));
      setPrints(rows(printsBody).map(normalizePrint));
    } catch (err) {
      notifyCaught("op.loadLabels", err);
    } finally {
      setLoading(false);
    }
  }, [siteId, notifyFailure, notifyCaught]);

  useEffect(() => {
    void load();
    // Reloaded when the site changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  // Purchased products, to name a raw-material model after the product of the invoice.
  useEffect(() => {
    if (!showModelForm || products.length) return;
    void (async () => {
      try {
        const res = await apiFetch("/supplier-products/");
        const body = await res.json();
        if (res.ok && Array.isArray(body)) setProducts(body as ProductOption[]);
      } catch {
        // Optional help only: the model can still be named by hand.
      }
    })();
  }, [showModelForm, products.length]);

  // Families used to find a model quickly (also on the phone): the ones already used plus the usual ones.
  const categorySuggestions = useMemo(() => {
    const usual = ["meat", "fish", "cheese", "sauces", "pastry", "vegetables", "base", "other"].map((key) => t(`haccp.labelCategory.${key}`));
    return Array.from(new Set([...profiles.map((item) => item.category).filter(Boolean), ...usual])).sort((a, b) => a.localeCompare(b));
  }, [profiles, t]);

  const profileById = useMemo(() => new Map(profiles.map((item) => [item.id, item])), [profiles]);
  const activeProfiles = useMemo(() => profiles.filter((item) => item.is_active), [profiles]);
  const labelSchedules = useMemo(() => schedules.filter((item) => item.task_type === "label_print"), [schedules]);
  const groups = useMemo(() => {
    const byKind = new Map<string, LabelProfile[]>();
    profiles.forEach((item) => byKind.set(item.template_type, [...(byKind.get(item.template_type) ?? []), item]));
    return LABEL_KINDS.filter((kind) => byKind.has(kind)).map((kind) => ({ kind, items: byKind.get(kind) ?? [] }));
  }, [profiles]);

  useEffect(() => {
    if (!printDraft.profileId && activeProfiles.length) setPrintDraft((prev) => ({ ...prev, profileId: activeProfiles[0].id }));
  }, [activeProfiles, printDraft.profileId]);

  function editModel(profile: LabelProfile) {
    setEditingId(profile.id);
    setShowModelForm(true);
    setModel({
      name: profile.name,
      category: profile.category,
      template_type: profile.template_type,
      shelf_life_value: String(profile.shelf_life_value),
      shelf_life_unit: profile.shelf_life_unit,
      storage_hint: profile.storage_hint,
      packaging: profile.packaging,
      allergens_text: profile.allergens_text,
      creates_production_lot: profile.creates_production_lot,
      supplier_product: profile.supplier_product ?? "",
    });
  }

  function resetModel() {
    setEditingId("");
    setModel(EMPTY_MODEL);
    setShowModelForm(false);
  }

  async function saveModel(e: FormEvent) {
    e.preventDefault();
    const value = Number(model.shelf_life_value);
    if (!model.name.trim()) {
      notifyWarn(t("lbl.model.nameRequired"));
      return;
    }
    if (!Number.isInteger(value) || value < 1) {
      notifyWarn(t("lbl.model.ruleRequired"));
      return;
    }
    setSaving(true);
    try {
      const res = await apiFetch(
        editingId ? `/haccp/label-profiles/${editingId}/?site=${encodeURIComponent(siteId)}` : "/haccp/label-profiles/",
        {
          method: editingId ? "PATCH" : "POST",
          body: JSON.stringify({
            site: siteId,
            name: model.name.trim(),
            category: model.category.trim(),
            template_type: model.template_type,
            shelf_life_value: value,
            shelf_life_unit: model.shelf_life_unit,
            storage_hint: model.storage_hint.trim(),
            packaging: model.packaging.trim(),
            allergens_text: model.allergens_text.trim(),
            creates_production_lot: model.creates_production_lot,
            supplier_product: model.supplier_product || null,
          }),
        },
      );
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveLabelProfile", body);
        return;
      }
      notifyOk(t(editingId ? "msg.labelProfileUpdated" : "msg.labelProfileCreated", { name: model.name.trim() }));
      resetModel();
      await load();
    } catch (err) {
      notifyCaught("op.saveLabelProfile", err);
    } finally {
      setSaving(false);
    }
  }

  async function deleteModel(profile: LabelProfile) {
    if (!window.confirm(t("lbl.model.confirmDelete", { name: profile.name }))) return;
    try {
      const res = await apiFetch(`/haccp/label-profiles/${profile.id}/?site=${encodeURIComponent(siteId)}`, { method: "DELETE" });
      if (!res.ok) {
        // A model already printed is kept for the register: deactivate it instead.
        notifyWarn(t("lbl.model.deleteRefused", { name: profile.name }));
        return;
      }
      notifyOk(t("msg.labelProfileDeleted"));
      if (editingId === profile.id) resetModel();
      await load();
    } catch (err) {
      notifyCaught("op.deleteLabelProfile", err);
    }
  }

  async function toggleActive(profile: LabelProfile) {
    try {
      const res = await apiFetch(`/haccp/label-profiles/${profile.id}/?site=${encodeURIComponent(siteId)}`, {
        method: "PATCH",
        body: JSON.stringify({ site: siteId, name: profile.name, template_type: profile.template_type, is_active: !profile.is_active }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveLabelProfile", body);
        return;
      }
      await load();
    } catch (err) {
      notifyCaught("op.saveLabelProfile", err);
    }
  }

  async function printLabels(e: FormEvent) {
    e.preventDefault();
    const copies = Number(printDraft.copies);
    if (!printDraft.profileId) {
      notifyWarn(t("msg.selectLabelProfile"));
      return;
    }
    if (!Number.isInteger(copies) || copies < 1 || copies > 200) {
      notifyWarn(t("msg.invalidLabelQty"));
      return;
    }
    setSaving(true);
    try {
      const res = await apiFetch("/haccp/label-sessions/", {
        method: "POST",
        body: JSON.stringify({
          site: siteId,
          profile_id: printDraft.profileId,
          quantity: copies,
          status: "done",
          label_name: printDraft.labelName.trim(),
          produced_at: printDraft.producedAt ? new Date(printDraft.producedAt).toISOString() : undefined,
          origin_lot_codes: printDraft.originLots.split(/[,;\s]+/).map((code) => code.trim()).filter(Boolean),
          planned_schedule_id: printDraft.scheduleId || null,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.printLabels", body);
        return;
      }
      const recorded = normalizePrint(body);
      setPreview(recorded);
      notifyOk(t("lbl.print.recorded", { count: recorded.quantity }));
      setPrintDraft((prev) => ({ ...prev, labelName: "", copies: "1", originLots: "", producedAt: localInputValue() }));
      await load();
      // The labels go to the printer chosen in the browser's dialog (driver of the label printer).
      printHtml(labelsDocument(recorded, profileById.get(recorded.profile_id), t, locale, undefined, format));
    } catch (err) {
      notifyCaught("op.printLabels", err);
    } finally {
      setSaving(false);
    }
  }

  const selectedProfile = profileById.get(printDraft.profileId);

  async function savePrinter(event: FormEvent) {
    event.preventDefault();
    setPrinterSaving(true);
    try {
      const res = await apiFetch("/haccp/label-printer/", {
        method: "PUT",
        body: JSON.stringify({
          site: siteId,
          label_width_mm: Number(printer.width),
          label_height_mm: Number(printer.height),
          printer_host: printer.host.trim(),
          printer_port: Number(printer.port) || 9100,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        notifyFailure("op.saveLabelPrinter", body);
        return;
      }
      notifyOk(t("lbl.printer.saved", { width: body.label_width_mm, height: body.label_height_mm }));
    } catch (err) {
      notifyCaught("op.saveLabelPrinter", err);
    } finally {
      setPrinterSaving(false);
    }
  }

  return (
    <div className="grid">
      <section className="panel">
        <div className="library-header">
          <div>
            <h2 className="section-title">{t("lbl.print.title")}</h2>
            <p className="muted">{t("lbl.print.desc", { width: format.width_mm, height: format.height_mm })}</p>
          </div>
        </div>
        {activeProfiles.length === 0 ? (
          <p className="muted">{loading ? t("action.loading") : t("lbl.print.noModel")}</p>
        ) : (
          <form className="labels-print-form" onSubmit={(e) => void printLabels(e)}>
            <label>
              {t("lbl.print.model")}
              <select value={printDraft.profileId} onChange={(e) => setPrintDraft((prev) => ({ ...prev, profileId: e.target.value }))}>
                {activeProfiles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {t(`lbl.kind.${item.template_type}`)} · {item.name} ({ruleText(item, t)})
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("lbl.print.name")}
              <input
                value={printDraft.labelName}
                onChange={(e) => setPrintDraft((prev) => ({ ...prev, labelName: e.target.value }))}
                placeholder={selectedProfile?.name ?? ""}
              />
            </label>
            <label>
              {t(`lbl.print.when.${selectedProfile?.template_type ?? "PREPARATION"}`, {})}
              <input
                type="datetime-local"
                value={printDraft.producedAt}
                onChange={(e) => setPrintDraft((prev) => ({ ...prev, producedAt: e.target.value }))}
              />
            </label>
            <label>
              {t("lbl.print.copies")}
              <input inputMode="numeric" value={printDraft.copies} onChange={(e) => setPrintDraft((prev) => ({ ...prev, copies: e.target.value }))} />
            </label>
            <label>
              {t("lbl.print.originLots")}
              <input
                value={printDraft.originLots}
                onChange={(e) => setPrintDraft((prev) => ({ ...prev, originLots: e.target.value }))}
                placeholder={t("lbl.print.originLotsPlaceholder")}
              />
            </label>
            {labelSchedules.length ? (
              <label>
                {t("haccp.labels.linkedSchedule")}
                <select value={printDraft.scheduleId} onChange={(e) => setPrintDraft((prev) => ({ ...prev, scheduleId: e.target.value }))}>
                  <option value="">{t("common.none")}</option>
                  {labelSchedules.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title} - {String(item.starts_at).replace("T", " ").slice(0, 16)}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            {selectedProfile?.creates_production_lot ? <p className="muted">{t("lbl.print.lotWillBeCreated")}</p> : null}
            <button type="submit" disabled={saving}>
              {saving ? t("action.loading") : t("lbl.print.submit")}
            </button>
          </form>
        )}
        {preview ? (
          <div className="labels-preview">
            <iframe title={t("lbl.print.preview")} srcDoc={labelPreviewDocument(preview, profileById.get(preview.profile_id), t, locale, format)} />
            <div>
              <p className="muted">{t("lbl.print.previewHint", { width: format.width_mm, height: format.height_mm })}</p>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => printHtml(labelsDocument(preview, profileById.get(preview.profile_id), t, locale, undefined, format))}
              >
                {t("lbl.print.again")}
              </button>
            </div>
          </div>
        ) : null}
      </section>

      <section className="panel">
        <div className="library-header">
          <div>
            <h2 className="section-title">{t("lbl.printer.title")}</h2>
            <p className="muted">{t("lbl.printer.desc")}</p>
          </div>
        </div>
        <form className="labels-print-form" onSubmit={(e) => void savePrinter(e)}>
          <label>
            {t("lbl.printer.format")}
            <select
              value={`${printer.width}x${printer.height}`}
              onChange={(e) => {
                const [width, height] = e.target.value.split("x");
                if (width && height) setPrinter((prev) => ({ ...prev, width, height }));
              }}
            >
              {[...new Set(["60x40", "56x40", `${printer.width}x${printer.height}`])].map((value) => (
                <option key={value} value={value}>
                  {value.replace("x", " × ")} mm
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("lbl.printer.width")}
            <input inputMode="numeric" value={printer.width} onChange={(e) => setPrinter((prev) => ({ ...prev, width: e.target.value }))} />
          </label>
          <label>
            {t("lbl.printer.height")}
            <input inputMode="numeric" value={printer.height} onChange={(e) => setPrinter((prev) => ({ ...prev, height: e.target.value }))} />
          </label>
          <label>
            {t("lbl.printer.host")}
            <input value={printer.host} onChange={(e) => setPrinter((prev) => ({ ...prev, host: e.target.value }))} placeholder="192.168.1.50" />
          </label>
          <button type="submit" disabled={printerSaving}>
            {printerSaving ? t("action.loading") : t("lbl.printer.save")}
          </button>
        </form>
      </section>

      <section className="panel">
        <div className="library-header">
          <div>
            <h2 className="section-title">{t("lbl.model.title")}</h2>
            <p className="muted">{t("lbl.model.desc")}</p>
          </div>
          <div className="library-actions">
            <button type="button" className="btn btn-outline" onClick={() => (showModelForm ? resetModel() : setShowModelForm(true))}>
              {showModelForm ? t("action.close") : t("lbl.model.new")}
            </button>
          </div>
        </div>

        {showModelForm ? (
          <form className="labels-model-form" onSubmit={(e) => void saveModel(e)}>
            <label>
              {t("lbl.model.kind")}
              <select value={model.template_type} onChange={(e) => setModel((prev) => ({ ...prev, template_type: e.target.value as LabelKind }))}>
                {LABEL_KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {t(`lbl.kind.${kind}`)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("lbl.model.name")}
              <input
                value={model.name}
                onChange={(e) => setModel((prev) => ({ ...prev, name: e.target.value }))}
                placeholder={t("lbl.model.namePlaceholder")}
              />
            </label>
            <label>
              {t("lbl.model.category")}
              <input
                list="label-category-suggestions"
                value={model.category}
                onChange={(e) => setModel((prev) => ({ ...prev, category: e.target.value }))}
                placeholder={t("lbl.model.categoryPlaceholder")}
              />
              <datalist id="label-category-suggestions">
                {categorySuggestions.map((value) => (
                  <option key={value} value={value} />
                ))}
              </datalist>
            </label>
            <label>
              {t("lbl.model.fromProduct")}
              <select
                value={model.supplier_product}
                onChange={(e) => {
                  const product = products.find((item) => item.id === e.target.value);
                  setModel((prev) => ({ ...prev, supplier_product: e.target.value, name: prev.name || product?.name || "" }));
                }}
              >
                <option value="">{t("common.none")}</option>
                {products.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                    {item.supplier_name ? ` · ${item.supplier_name}` : ""}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("lbl.model.rule")}
              <span className="row-inline">
                <input
                  inputMode="numeric"
                  value={model.shelf_life_value}
                  onChange={(e) => setModel((prev) => ({ ...prev, shelf_life_value: e.target.value }))}
                />
                <select value={model.shelf_life_unit} onChange={(e) => setModel((prev) => ({ ...prev, shelf_life_unit: e.target.value as ShelfLifeUnit }))}>
                  <option value="hours">{t("common.unit.hours")}</option>
                  <option value="days">{t("common.unit.days")}</option>
                  <option value="months">{t("common.unit.months")}</option>
                </select>
              </span>
            </label>
            <label>
              {t("trace.field.storage")}
              <input
                value={model.storage_hint}
                onChange={(e) => setModel((prev) => ({ ...prev, storage_hint: e.target.value }))}
                placeholder={t("haccp.labels.storagePlaceholder")}
              />
            </label>
            <label>
              {t("haccp.labels.allergens")}
              <input
                value={model.allergens_text}
                onChange={(e) => setModel((prev) => ({ ...prev, allergens_text: e.target.value }))}
                placeholder={t("haccp.labels.allergensPlaceholder")}
              />
            </label>
            <label className="labels-checkbox">
              <input
                type="checkbox"
                checked={model.creates_production_lot}
                onChange={(e) => setModel((prev) => ({ ...prev, creates_production_lot: e.target.checked }))}
              />
              {t("lbl.model.productionLot")}
            </label>
            <p className="muted labels-form-note">{t("lbl.model.ruleNote")}</p>
            <button type="submit" disabled={saving}>
              {saving ? t("action.loading") : editingId ? t("haccp.labels.saveProfile") : t("lbl.model.create")}
            </button>
          </form>
        ) : null}

        {groups.length === 0 ? (
          <p className="muted">{loading ? t("action.loading") : t("haccp.labels.noProfiles")}</p>
        ) : (
          groups.map((group) => (
            <div key={group.kind} className="labels-group">
              <h3>{t(`lbl.kind.${group.kind}`)}</h3>
              <ul className="clean-list">
                {group.items.map((item) => (
                  <li key={item.id} className={item.is_active ? undefined : "muted"}>
                    <strong>{item.name}</strong>
                    {item.category ? ` · ${item.category}` : ""} · {ruleText(item, t)}
                    {item.storage_hint ? ` · ${item.storage_hint}` : ""}
                    {item.creates_production_lot ? ` · ${t("lbl.model.productionLotShort")}` : ""}
                    {item.is_active ? "" : ` · ${t("common.inactive")}`}
                    <span className="inline-icon-actions">
                      <button type="button" className="icon-action-btn" title={t("action.edit")} aria-label={t("action.edit")} onClick={() => editModel(item)}>
                        ✎
                      </button>
                      <button type="button" className="link-btn" onClick={() => void toggleActive(item)}>
                        {item.is_active ? t("inv2.deactivate") : t("inv2.activate")}
                      </button>
                      <button
                        type="button"
                        className="icon-action-btn icon-action-btn--danger"
                        title={t("action.delete")}
                        aria-label={t("action.delete")}
                        onClick={() => void deleteModel(item)}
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
      </section>

      <section className="panel labels-register">
        <div className="library-header">
          <div>
            <h2 className="section-title">{t("lbl.register.title")}</h2>
            <p className="muted">{t("lbl.register.desc")}</p>
          </div>
          <div className="library-actions">
            <button type="button" className="btn btn-outline" onClick={() => void load()}>
              {t("suppliers.refreshList")}
            </button>
          </div>
        </div>
        <div className="sheet-wrap">
          <table className="sheet-table">
            <thead>
              <tr>
                <th>{t("lbl.register.when")}</th>
                <th>{t("lbl.register.label")}</th>
                <th>{t("lbl.model.kind")}</th>
                <th>{t("lbl.register.useBy")}</th>
                <th>{t("lbl.register.lot")}</th>
                <th>{t("lbl.print.copies")}</th>
                <th>{t("lbl.register.status")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {prints.length === 0 ? (
                <tr>
                  <td colSpan={8}>{loading ? t("action.loading") : t("lbl.register.empty")}</td>
                </tr>
              ) : (
                prints.slice(0, 100).map((item) => (
                  <tr key={item.id}>
                    <td>{item.produced_at ? formatMoment(item.produced_at, locale) : formatDay(item.production_date, locale)}</td>
                    <td>{item.label_name}</td>
                    <td>{item.template_type ? t(`lbl.kind.${item.template_type}`) : "-"}</td>
                    <td>{item.dlc_at ? formatMoment(item.dlc_at, locale) : formatDay(item.dlc_date, locale)}</td>
                    <td>
                      {item.production_lot_code || item.source_lot_code || "-"}
                      {item.origin_lot_codes.length ? <div className="muted">{t("lbl.print.origin", { lots: item.origin_lot_codes.join(", ") })}</div> : null}
                    </td>
                    <td>{item.quantity}</td>
                    <td>{t(`lbl.status.${item.status}`)}</td>
                    <td>
                      <button type="button" className="link-btn" onClick={() => setPreview(item)}>
                        {t("lbl.register.show")}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
