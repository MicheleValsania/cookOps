import { useState } from "react";
import { CleaningStepsEditor, CleaningStepsList } from "./CleaningStepsEditor";
import { cleanSteps, toSteps, type CleaningStep, type ProductType } from "../data/cleaningProducts";

// A cleaning sheet ("fiche de nettoyage") of a category: the rows of the PND for that kind of
// equipment — when, how and with what, who does it and who checks it. The same editor is used in
// the category card and in the guided setup, so there is one way to write it.
// Stored as a category routine (when, who) pointing to a procedure (name, steps with product).

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export const CADENCES = ["after_use", "end_of_service", "daily", "twice_weekly", "weekly", "fortnightly", "monthly", "quarterly", "semiannual", "annual"];

export type FicheDraft = {
  key: string;
  // The procedure this sheet starts from (edited, or picked in the library); null for a new one.
  procedureId: string | null;
  // The guide method it comes from, untouched steps let the guided setup reuse one procedure.
  guideMethod?: string;
  name: string;
  cadence: string;
  time: string;
  steps: CleaningStep[];
  executed_by: string;
  checked_by: string;
  source_note: string;
};

export type LibraryProcedure = { id: string; name: string; steps?: unknown };
export type FicheScope = "all" | "here";

// Quick steps: the usual actions, with the product they usually need.
const QUICK_STEPS: Array<{ key: string; product: ProductType | null }> = [
  { key: "residue", product: null },
  { key: "wash", product: "detergent" },
  { key: "rinse", product: null },
  { key: "disinfect", product: "disinfectant" },
  { key: "contact", product: null },
  { key: "dry", product: null },
];

export function sameSteps(a: CleaningStep[], b: CleaningStep[]) {
  return JSON.stringify(cleanSteps(a)) === JSON.stringify(cleanSteps(b));
}

export function ficheWhen(t: Translate, cadence: string, time: string) {
  const label = t(`cleaning.cadence.${cadence}`);
  return cadence === "after_use" ? label : `${label} ${time.slice(0, 5)}`;
}

export function CleaningFicheView({
  t,
  name,
  cadence,
  time,
  steps,
  executedBy,
  checkedBy,
  sourceNote,
  siteProducts,
}: {
  t: Translate;
  name: string;
  cadence: string;
  time: string;
  steps: CleaningStep[];
  executedBy?: string;
  checkedBy?: string;
  sourceNote?: string;
  siteProducts?: Record<string, string>;
}) {
  return (
    <div className="cleaning-fiche">
      <div className="cleaning-fiche__head">
        <strong>{name}</strong>
        <span className="cleaning-fiche__when">{ficheWhen(t, cadence, time)}</span>
      </div>
      <CleaningStepsList t={t} steps={steps} siteProducts={siteProducts} />
      <div className="muted">
        {t("cleaning.fiche.who", { executed: executedBy || "-", checked: checkedBy || "-" })}
        {" · "}
        {sourceNote || t("cleaning.source.chef")}
      </div>
    </div>
  );
}

export function CleaningFicheEditor({
  t,
  initial,
  library,
  sharedWith,
  busy,
  onSave,
  onCancel,
}: {
  t: Translate;
  initial: FicheDraft;
  library: LibraryProcedure[];
  // Other categories whose sheets use the same procedure (edit mode).
  sharedWith: string[];
  busy?: boolean;
  onSave: (draft: FicheDraft, scope: FicheScope) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<FicheDraft>(initial);
  const [scope, setScope] = useState<FicheScope>("here");
  const set = (patch: Partial<FicheDraft>) => setDraft((current) => ({ ...current, ...patch }));
  const contentChanged = draft.name.trim() !== initial.name.trim() || !sameSteps(draft.steps, initial.steps);
  const steps = cleanSteps(draft.steps);
  const valid = draft.name.trim() && draft.cadence && (draft.cadence === "after_use" || draft.time) && steps.length > 0;

  function addQuick(key: string, product: ProductType | null) {
    set({ steps: [...cleanSteps(draft.steps), { text: t(`cleaning.quickStep.${key}`), product_type: product }] });
  }

  function startFrom(id: string) {
    const proc = library.find((item) => item.id === id);
    if (!proc) return;
    set({ procedureId: proc.id, guideMethod: undefined, name: proc.name, steps: toSteps(proc.steps) });
  }

  return (
    <div className="cleaning-selection cleaning-fiche-editor">
      {!initial.procedureId && library.length ? (
        <div className="cleaning-form">
          <label>{t("cleaning.fiche.startFrom")}</label>
          <select value="" onChange={(e) => startFrom(e.target.value)}>
            <option value="">{t("cleaning.fiche.startBlank")}</option>
            {library.map((proc) => (
              <option key={proc.id} value={proc.id}>{proc.name}</option>
            ))}
          </select>
        </div>
      ) : null}
      <div className="cleaning-form">
        <label>{t("cleaning.fiche.name")}</label>
        <input value={draft.name} maxLength={200} onChange={(e) => set({ name: e.target.value })} placeholder={t("cleaning.fiche.namePlaceholder")} />
      </div>
      <h5>{t("cleaning.fiche.when")}</h5>
      <div className="entry-actions">
        <select
          value={draft.cadence}
          aria-label={t("cleaning.cadence")}
          onChange={(e) => set({ cadence: e.target.value, source_note: e.target.value === initial.cadence ? initial.source_note : "" })}
        >
          {CADENCES.map((cadence) => (
            <option key={cadence} value={cadence}>{t(`cleaning.cadence.${cadence}`)}</option>
          ))}
        </select>
        {draft.cadence !== "after_use" ? (
          <input
            type="time"
            value={draft.time}
            aria-label={t("cleaning.planDueTime")}
            onChange={(e) => set({ time: e.target.value, source_note: e.target.value === initial.time ? initial.source_note : "" })}
          />
        ) : null}
      </div>
      <h5>{t("cleaning.fiche.how")}</h5>
      <div className="cleaning-chips">
        {QUICK_STEPS.map((item) => (
          <button key={item.key} type="button" className="cleaning-chip" onClick={() => addQuick(item.key, item.product)}>
            + {t(`cleaning.quickStep.${item.key}`)}
          </button>
        ))}
      </div>
      <CleaningStepsEditor t={t} steps={draft.steps} onChange={(next) => set({ steps: next })} />
      <h5>{t("cleaning.fiche.whoTitle")}</h5>
      <div className="cleaning-form">
        <label>{t("cleaning.executedBy")}</label>
        <input value={draft.executed_by} maxLength={120} onChange={(e) => set({ executed_by: e.target.value })} placeholder={t("cleaning.wizard.defaultExecutedBy")} />
        <label>{t("cleaning.checkedBy")}</label>
        <input value={draft.checked_by} maxLength={120} onChange={(e) => set({ checked_by: e.target.value })} placeholder={t("cleaning.wizard.defaultCheckedBy")} />
      </div>
      {draft.source_note ? <p className="muted cleaning-hint">{t("cleaning.sourceNote", { source: draft.source_note })}</p> : null}
      {sharedWith.length && contentChanged ? (
        <div className="cleaning-warning cleaning-fiche-scope">
          <p>{t("cleaning.fiche.sharedWith", { names: sharedWith.join(", ") })}</p>
          <label>
            <input type="radio" checked={scope === "here"} onChange={() => setScope("here")} /> {t("cleaning.fiche.scopeHere")}
          </label>
          <label>
            <input type="radio" checked={scope === "all"} onChange={() => setScope("all")} /> {t("cleaning.fiche.scopeAll")}
          </label>
        </div>
      ) : null}
      <div className="entry-actions">
        <button type="button" disabled={busy || !valid} onClick={() => onSave({ ...draft, name: draft.name.trim(), steps }, scope)}>
          {t("cleaning.fiche.save")}
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>{t("connectors.cancel")}</button>
      </div>
      {!valid ? <p className="muted cleaning-hint">{t("cleaning.fiche.required")}</p> : null}
    </div>
  );
}
