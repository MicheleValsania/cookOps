import { PRODUCT_TYPES, type CleaningStep, type ProductType } from "../data/cleaningProducts";

// The steps of a cleaning procedure: what to do, and with which kind of product.
// Used wherever a procedure is written, so that the product is always a field, never buried in text.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

export function productLabel(t: Translate, type: ProductType | null) {
  return type ? t(`cleaning.product.${type}`) : "";
}

// siteProducts: the commercial product the site uses for each kind, shown next to the kind.
export function CleaningStepsList({ t, steps, siteProducts }: { t: Translate; steps: CleaningStep[]; siteProducts?: Record<string, string> }) {
  if (!steps.length) return null;
  return (
    <ol className="cleaning-steps">
      {steps.map((step, index) => (
        <li key={index}>
          {step.text}
          {step.product_type ? (
            <span className="cleaning-product-tag">
              {productLabel(t, step.product_type)}
              {siteProducts?.[step.product_type] ? ` · ${siteProducts[step.product_type]}` : ""}
            </span>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

export function CleaningStepsEditor({
  t,
  steps,
  onChange,
}: {
  t: Translate;
  steps: CleaningStep[];
  onChange: (steps: CleaningStep[]) => void;
}) {
  const rows = steps.length ? steps : [{ text: "", product_type: null }];
  const update = (index: number, patch: Partial<CleaningStep>) =>
    onChange(rows.map((step, position) => (position === index ? { ...step, ...patch } : step)));
  const move = (index: number, delta: number) => {
    const next = [...rows];
    [next[index], next[index + delta]] = [next[index + delta], next[index]];
    onChange(next);
  };
  return (
    <div className="cleaning-steps-editor">
      {rows.map((step, index) => (
        <div key={index} className="cleaning-step-row">
          <span className="cleaning-step-row__number">{index + 1}.</span>
          <input
            value={step.text}
            maxLength={500}
            onChange={(e) => update(index, { text: e.target.value })}
            placeholder={t("cleaning.stepTextPlaceholder")}
            aria-label={t("cleaning.stepText", { number: index + 1 })}
          />
          <select
            value={step.product_type || ""}
            onChange={(e) => update(index, { product_type: (e.target.value || null) as ProductType | null })}
            aria-label={t("cleaning.stepProduct", { number: index + 1 })}
          >
            <option value="">{t("cleaning.noProduct")}</option>
            {PRODUCT_TYPES.map((type) => (
              <option key={type} value={type}>{productLabel(t, type)}</option>
            ))}
          </select>
          <button type="button" disabled={index === 0} onClick={() => move(index, -1)} aria-label={t("cleaning.wizard.movePhaseUp")}>↑</button>
          <button type="button" onClick={() => onChange(rows.filter((_, position) => position !== index))} aria-label={t("cleaning.wizard.removePhase")}>×</button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...rows, { text: "", product_type: null }])}>{t("cleaning.addStep")}</button>
    </div>
  );
}
