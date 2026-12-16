import { useState } from "react";
import { PRODUCT_TYPES, type CleaningStep, type ProductType } from "../data/cleaningProducts";

const PHASES = ["residue", "wash", "rinse", "disinfect", "other"] as const;
const CADENCES = ["after_use", "end_of_service", "daily", "twice_weekly", "weekly", "fortnightly", "monthly", "quarterly", "semiannual", "annual"];

type Translate = (key: string) => string;
// product_type: the generic kind (detergent, disinfectant...); product: the commercial name, optional.
export type CleaningPhase = {
  kind: (typeof PHASES)[number];
  product_type: ProductType | null;
  product: string;
  instructions: string;
  remember: boolean;
};
export type CleaningOperation = { id: string; name: string; cadence: string; time: string; phases: CleaningPhase[] };

export function formatCleaningPhase(phase: CleaningPhase, t: Translate) {
  const label = t(`cleaning.wizard.phase.${phase.kind}`);
  const instructions = phase.instructions.trim().replace(/\s*\r?\n\s*/g, " ");
  return [label, phase.product.trim(), instructions].filter(Boolean).join(" — ");
}

// The step saved in the procedure: the text, and the kind of product as a field of its own.
export function phaseToStep(phase: CleaningPhase, t: Translate): CleaningStep {
  return { text: formatCleaningPhase(phase, t), product_type: phase.product_type };
}

type Props = {
  t: Translate;
  habits: Record<string, string>;
  operation?: CleaningOperation;
  onSave: (operation: CleaningOperation) => void;
  onCancel: () => void;
};

export function GuidedCleaningOperation({ t, habits, operation, onSave, onCancel }: Props) {
  const [name, setName] = useState(operation?.name || "");
  const [cadence, setCadence] = useState(operation?.cadence || "");
  const [time, setTime] = useState(operation?.time || "");
  const [phases, setPhases] = useState<CleaningPhase[]>(operation?.phases || []);
  const [kind, setKind] = useState<CleaningPhase["kind"]>("residue");
  const valid = name.trim() && cadence && (cadence === "after_use" || time) && phases.length && phases.every((phase) =>
    (phase.kind !== "other" || phase.instructions.trim()) && (!phase.remember || (phase.product_type && phase.product.trim())),
  );

  function updatePhase(index: number, patch: Partial<CleaningPhase>) {
    setPhases((current) => current.map((phase, position) => position === index ? { ...phase, ...patch } : phase));
  }

  return (
    <div className="cleaning-selection">
      <div className="entry-actions">
        <label>{t("cleaning.wizard.operationName")} <input value={name} maxLength={200} onChange={(event) => setName(event.target.value)} /></label>
        <label>{t("cleaning.wizard.operationCadence")}{" "}
          <select value={cadence} onChange={(event) => setCadence(event.target.value)}>
            <option value="">—</option>
            {CADENCES.map((value) => <option key={value} value={value}>{t(`cleaning.cadence.${value}`)}</option>)}
          </select>
        </label>
        {cadence && cadence !== "after_use" ? <label>{t("cleaning.wizard.operationTime")} <input type="time" value={time} onChange={(event) => setTime(event.target.value)} /></label> : null}
      </div>
      {phases.map((phase, index) => {
        const suggested = phase.product_type ? habits[phase.product_type] : undefined;
        return (
          <fieldset key={`${phase.kind}:${index}`}>
            <legend>{index + 1}. {t(`cleaning.wizard.phase.${phase.kind}`)}</legend>
            <div className="entry-actions">
              <label>{t("cleaning.wizard.productUse")}{" "}
                <select value={phase.product_type || ""} onChange={(event) => updatePhase(index, { product_type: (event.target.value || null) as ProductType | null })}>
                  <option value="">{t("cleaning.noProduct")}</option>
                  {PRODUCT_TYPES.map((type) => <option key={type} value={type}>{t(`cleaning.product.${type}`)}</option>)}
                </select>
              </label>
              <label>{t("cleaning.wizard.productName")} <input value={phase.product} maxLength={200} onChange={(event) => updatePhase(index, { product: event.target.value })} /></label>
              {suggested && suggested !== phase.product ? <button type="button" onClick={() => updatePhase(index, { product: suggested })}>{t("cleaning.wizard.useSuggested")} {suggested}</button> : null}
              <label><input type="checkbox" checked={phase.remember} onChange={(event) => updatePhase(index, { remember: event.target.checked })} /> {t("cleaning.wizard.rememberProduct")}</label>
            </div>
            <label>{t("cleaning.wizard.phaseInstructions")} <textarea value={phase.instructions} maxLength={2000} onChange={(event) => updatePhase(index, { instructions: event.target.value })} /></label>
            <div className="entry-actions">
              <button type="button" disabled={index === 0} onClick={() => setPhases((current) => {
                const next = [...current];
                [next[index - 1], next[index]] = [next[index], next[index - 1]];
                return next;
              })}>{t("cleaning.wizard.movePhaseUp")}</button>
              <button type="button" onClick={() => setPhases((current) => current.filter((_, position) => position !== index))}>{t("cleaning.wizard.removePhase")}</button>
            </div>
          </fieldset>
        );
      })}
      <div className="entry-actions">
        <select aria-label={t("cleaning.wizard.addPhase")} value={kind} onChange={(event) => setKind(event.target.value as CleaningPhase["kind"])}>
          {PHASES.map((value) => <option key={value} value={value}>{t(`cleaning.wizard.phase.${value}`)}</option>)}
        </select>
        <button type="button" onClick={() => setPhases((current) => [...current, { kind, product_type: null, product: "", instructions: "", remember: false }])}>{t("cleaning.wizard.addPhase")}</button>
        <button type="button" disabled={!valid} onClick={() => onSave({ id: operation?.id || crypto.randomUUID(), name: name.trim(), cadence, time, phases })}>{t("cleaning.wizard.keepOperation")}</button>
        <button type="button" onClick={onCancel}>{t("cleaning.wizard.cancelOperation")}</button>
      </div>
    </div>
  );
}
