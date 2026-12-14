import { useState } from "react";
import { apiFetch } from "../api/client";
import { Panel } from "./Panel";
import {
  EQUIPMENT_TYPE,
  GUIDE_METHODS,
  GUIDE_TYPES,
  SUGGESTED_ELEMENTS,
  guideLang,
  nameKey,
  type GuideType,
} from "../data/cleaningGuide";

// Guided setup of the cleaning plan, in the order the work is thought out:
// zones → who does and who checks → types of surface/equipment with their protocol (GBPH values
// proposed, editable) → equipment present in each zone → summary. It only uses the normal API, so
// everything it creates can be changed afterwards in the tabs.

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type Category = { id: string; name: string; routines?: Array<{ id: string }> };
type Procedure = { id: string; name: string };
type Element = { id: string; name: string; areas: Array<{ sector_id: string }> };
type Sector = { id: string; name: string };

type Props = {
  t: Translate;
  lang: string;
  siteId: string;
  sectors: Sector[];
  categories: Category[];
  procedures: Procedure[];
  elements: Element[];
  onChanged: () => Promise<void>;
  onClose: (goTo?: "today" | "plan") => void;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

const STEPS = ["zones", "roles", "types", "equipment", "summary"] as const;
type Step = (typeof STEPS)[number];

async function readBody(res: Response) {
  return res.json().catch(() => null);
}

export function CleaningSetupWizard({
  t,
  lang,
  siteId,
  sectors,
  categories,
  procedures,
  elements,
  onChanged,
  onClose,
  notifyOk,
  notifyWarn,
  notifyFailure,
  notifyCaught,
}: Props) {
  const gl = guideLang(lang);
  const [step, setStep] = useState<Step>("zones");
  const [executedBy, setExecutedBy] = useState(t("cleaning.wizard.defaultExecutedBy"));
  const [checkedBy, setCheckedBy] = useState(t("cleaning.wizard.defaultCheckedBy"));
  const existingType = (type: GuideType) => categories.find((cat) => nameKey(cat.name) === nameKey(type.name[gl]));
  const [chosenTypes, setChosenTypes] = useState<string[]>(() =>
    GUIDE_TYPES.filter((type) => type.routines.length > 0).map((type) => type.key),
  );
  // zone id → equipment key → quantity
  const [equipment, setEquipment] = useState<Record<string, Record<string, number>>>({});
  const [isBusy, setIsBusy] = useState(false);
  const [done, setDone] = useState({ types: 0, elements: 0, plans: 0 });

  const stepIndex = STEPS.indexOf(step);
  const methodName = (key: string) => GUIDE_METHODS.find((method) => method.key === key)?.name[gl] || key;
  const typeOfEquipment = (key: string) => GUIDE_TYPES.find((type) => type.key === EQUIPMENT_TYPE[key]);

  function protocolLine(type: GuideType) {
    return type.routines
      .map((routine) => {
        const when =
          routine.cadence === "after_use" ? t(`cleaning.cadence.${routine.cadence}`) : `${t(`cleaning.cadence.${routine.cadence}`)} ${routine.time}`;
        return `${when}: ${methodName(routine.method)}`;
      })
      .join(" · ");
  }

  async function createTypes() {
    const wanted = GUIDE_TYPES.filter((type) => chosenTypes.includes(type.key) && !existingType(type));
    if (!wanted.length) {
      setStep("equipment");
      return;
    }
    setIsBusy(true);
    try {
      // Methods are reused by name, so running the guide twice does not duplicate them.
      const methodIds: Record<string, string> = {};
      for (const proc of procedures) {
        const match = GUIDE_METHODS.find((method) => nameKey(method.name[gl]) === nameKey(proc.name));
        if (match) methodIds[match.key] = proc.id;
      }
      let created = 0;
      for (const type of wanted) {
        for (const routine of type.routines) {
          if (methodIds[routine.method]) continue;
          const method = GUIDE_METHODS.find((item) => item.key === routine.method);
          if (!method) continue;
          const res = await apiFetch("/haccp/cleaning/procedures/", {
            method: "POST",
            body: JSON.stringify({ name: method.name[gl], steps: method.steps[gl], is_active: true }),
          });
          const body = await readBody(res);
          if (!res.ok) {
            notifyFailure("op.saveCleaningProcedure", body);
            return;
          }
          methodIds[routine.method] = body.id;
        }
        const catRes = await apiFetch("/haccp/cleaning/categories/", {
          method: "POST",
          body: JSON.stringify({
            name: type.name[gl],
            description: type.analogy ? t("cleaning.wizard.analogyNote") : null,
            is_active: true,
          }),
        });
        const category = await readBody(catRes);
        if (!catRes.ok) {
          notifyFailure("op.saveCleaningCategory", category);
          return;
        }
        for (const [index, routine] of type.routines.entries()) {
          const res = await apiFetch("/haccp/cleaning/routines/", {
            method: "POST",
            body: JSON.stringify({
              category: category.id,
              procedure: methodIds[routine.method],
              cadence: routine.cadence,
              due_time: routine.time,
              executed_by: executedBy.trim(),
              checked_by: checkedBy.trim(),
              source_note: routine.source,
              sort_order: index,
              is_active: true,
            }),
          });
          if (!res.ok) {
            notifyFailure("op.saveCleaningRoutine", await readBody(res));
            return;
          }
        }
        created += 1;
      }
      setDone((current) => ({ ...current, types: current.types + created }));
      notifyOk(t("cleaning.wizard.typesCreated", { count: created }));
      await onChanged();
      setStep("equipment");
    } catch (err) {
      notifyCaught("op.saveCleaningCategory", err);
    } finally {
      setIsBusy(false);
    }
  }

  function setQuantity(zoneId: string, key: string, quantity: number) {
    setEquipment((current) => {
      const zone = { ...(current[zoneId] || {}) };
      if (quantity <= 0) delete zone[key];
      else zone[key] = Math.min(20, quantity);
      return { ...current, [zoneId]: zone };
    });
  }

  async function createEquipment() {
    const rows = Object.entries(equipment).flatMap(([zoneId, items]) =>
      Object.entries(items).map(([key, quantity]) => ({ zoneId, key, quantity })),
    );
    if (!rows.length) {
      setStep("summary");
      return;
    }
    setIsBusy(true);
    let elementsCreated = 0;
    let plansCreated = 0;
    try {
      for (const row of rows) {
        const sector = sectors.find((item) => item.id === row.zoneId);
        const base = t(`cleaning.suggest.${row.key}`);
        const type = typeOfEquipment(row.key);
        const category = type ? categories.find((cat) => nameKey(cat.name) === nameKey(type.name[gl])) : undefined;
        const taken = new Set(
          elements.filter((item) => item.areas.some((area) => area.sector_id === row.zoneId)).map((item) => nameKey(item.name)),
        );
        const names: string[] = [];
        if (row.quantity === 1) {
          if (!taken.has(nameKey(base))) names.push(base);
        } else {
          for (let number = taken.has(nameKey(base)) ? 2 : 1; names.length < row.quantity; number += 1) {
            if (!taken.has(nameKey(`${base} ${number}`))) names.push(`${base} ${number}`);
          }
        }
        for (const name of names) {
          const res = await apiFetch("/haccp/cleaning/elements/", {
            method: "POST",
            body: JSON.stringify({
              site: siteId,
              name,
              category: category?.id || null,
              is_active: true,
              areas: sector ? [{ sector_id: sector.id, sector_name: sector.name, sort_order: 0 }] : [],
            }),
          });
          const body = await readBody(res);
          if (!res.ok) {
            notifyFailure("op.saveCleaningElement", body);
            return;
          }
          elementsCreated += 1;
          plansCreated += Number(body?.protocol?.created || 0);
        }
      }
      setDone((current) => ({ ...current, elements: current.elements + elementsCreated, plans: current.plans + plansCreated }));
      if (plansCreated === 0 && elementsCreated > 0) notifyWarn(t("cleaning.wizard.noPlansWarning"));
      setEquipment({});
      await onChanged();
      setStep("summary");
    } catch (err) {
      notifyCaught("op.saveCleaningElement", err);
    } finally {
      setIsBusy(false);
    }
  }

  const header = (
    <ol className="cleaning-wizard__steps">
      {STEPS.map((item, index) => (
        <li
          key={item}
          className={
            index === stepIndex ? "cleaning-wizard__step cleaning-wizard__step--active" : index < stepIndex ? "cleaning-wizard__step cleaning-wizard__step--done" : "cleaning-wizard__step"
          }
        >
          <button type="button" onClick={() => setStep(item)} disabled={isBusy}>
            {index + 1}. {t(`cleaning.wizard.step.${item}`)}
          </button>
        </li>
      ))}
    </ol>
  );

  const nav = (next?: () => void, nextLabel?: string, nextDisabled?: boolean) => (
    <div className="entry-actions cleaning-wizard__nav">
      {stepIndex > 0 ? (
        <button type="button" onClick={() => setStep(STEPS[stepIndex - 1])} disabled={isBusy}>
          {t("cleaning.wizard.back")}
        </button>
      ) : null}
      {next ? (
        <button type="button" onClick={next} disabled={isBusy || nextDisabled}>
          {isBusy ? t("common.saving") : nextLabel || t("cleaning.wizard.next")}
        </button>
      ) : null}
      <button type="button" onClick={() => onClose()} disabled={isBusy}>
        {t("cleaning.wizard.close")}
      </button>
    </div>
  );

  return (
    <Panel id="cleaning.wizard" t={t} title={t("cleaning.wizard.title")} canFold={false} canExpand={false}>
      {header}

      {step === "zones" ? (
        <>
          <p>{t("cleaning.wizard.zonesIntro")}</p>
          {sectors.length === 0 ? (
            <p className="cleaning-selection">{t("cleaning.noZones")}</p>
          ) : (
            <ul className="cleaning-wizard__list">
              {sectors.map((sector) => (
                <li key={sector.id}>{sector.name}</li>
              ))}
            </ul>
          )}
          {nav(() => setStep("roles"), undefined, sectors.length === 0)}
        </>
      ) : null}

      {step === "roles" ? (
        <>
          <p>{t("cleaning.wizard.rolesIntro")}</p>
          <div className="cleaning-form">
            <label>{t("cleaning.executedBy")}</label>
            <input value={executedBy} onChange={(e) => setExecutedBy(e.target.value)} maxLength={120} />
            <label>{t("cleaning.checkedBy")}</label>
            <input value={checkedBy} onChange={(e) => setCheckedBy(e.target.value)} maxLength={120} />
          </div>
          {nav(() => setStep("types"))}
        </>
      ) : null}

      {step === "types" ? (
        <>
          <p>{t("cleaning.wizard.typesIntro")}</p>
          <table>
            <thead>
              <tr>
                <th />
                <th>{t("cleaning.col.type")}</th>
                <th>{t("cleaning.protocol")}</th>
                <th>{t("cleaning.col.reference")}</th>
              </tr>
            </thead>
            <tbody>
              {GUIDE_TYPES.map((type) => {
                const existing = existingType(type);
                const checked = !existing && chosenTypes.includes(type.key);
                return (
                  <tr key={type.key} className={existing ? "cleaning-row--inactive" : undefined}>
                    <td>
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={Boolean(existing) || isBusy}
                        onChange={() =>
                          setChosenTypes((current) => (current.includes(type.key) ? current.filter((key) => key !== type.key) : [...current, type.key]))
                        }
                        aria-label={type.name[gl]}
                      />
                    </td>
                    <td>
                      {type.name[gl]}
                      {existing ? <span className="muted"> · {t("cleaning.wizard.alreadyThere")}</span> : null}
                    </td>
                    <td>{type.routines.length ? protocolLine(type) : <span className="muted">{t("cleaning.wizard.noGuideValue")}</span>}</td>
                    <td className="muted">
                      {type.routines.length ? Array.from(new Set(type.routines.map((routine) => routine.source))).join(" · ") : "-"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="muted cleaning-hint">{t("cleaning.wizard.typesDisclaimer")}</p>
          {nav(
            () => void createTypes(),
            t("cleaning.wizard.createTypes", {
              count: GUIDE_TYPES.filter((type) => chosenTypes.includes(type.key) && !existingType(type)).length,
            }),
          )}
        </>
      ) : null}

      {step === "equipment" ? (
        <>
          <p>{t("cleaning.wizard.equipmentIntro")}</p>
          {sectors.map((sector) => {
            const zone = equipment[sector.id] || {};
            const present = new Set(
              elements.filter((item) => item.areas.some((area) => area.sector_id === sector.id)).map((item) => nameKey(item.name)),
            );
            return (
              <div key={sector.id} className="cleaning-wizard__zone">
                <h4>{sector.name}</h4>
                <div className="cleaning-chips">
                  {SUGGESTED_ELEMENTS.map((key) => {
                    const name = t(`cleaning.suggest.${key}`);
                    const quantity = zone[key] || 0;
                    const type = typeOfEquipment(key);
                    if (present.has(nameKey(name))) {
                      return (
                        <span key={key} className="cleaning-chip cleaning-chip--present" title={t("cleaning.wizard.alreadyThere")}>
                          ✓ {name}
                        </span>
                      );
                    }
                    return quantity ? (
                      <span key={key} className="cleaning-chip cleaning-chip--on cleaning-chip--qty" title={type ? type.name[gl] : undefined}>
                        <button type="button" onClick={() => setQuantity(sector.id, key, quantity - 1)} aria-label={t("cleaning.wizard.less")}>−</button>
                        {name} ×{quantity}
                        <button type="button" onClick={() => setQuantity(sector.id, key, quantity + 1)} aria-label={t("cleaning.wizard.more")}>+</button>
                      </span>
                    ) : (
                      <button
                        key={key}
                        type="button"
                        className="cleaning-chip"
                        title={type ? type.name[gl] : t("cleaning.wizard.noType")}
                        onClick={() => setQuantity(sector.id, key, 1)}
                      >
                        {name}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          <p className="muted cleaning-hint">{t("cleaning.wizard.equipmentHint")}</p>
          {nav(
            () => void createEquipment(),
            t("cleaning.wizard.createEquipment", {
              count: Object.values(equipment).reduce((sum, items) => sum + Object.values(items).reduce((acc, value) => acc + value, 0), 0),
            }),
          )}
        </>
      ) : null}

      {step === "summary" ? (
        <>
          <p className="cleaning-selection">
            {t("cleaning.wizard.summary", { types: done.types, elements: done.elements, plans: done.plans })}
          </p>
          <p>{t("cleaning.wizard.summaryNext")}</p>
          <div className="entry-actions cleaning-wizard__nav">
            <button type="button" onClick={() => onClose("plan")}>{t("cleaning.wizard.seePlan")}</button>
            <button type="button" onClick={() => onClose("today")}>{t("cleaning.wizard.seeToday")}</button>
          </div>
        </>
      ) : null}
    </Panel>
  );
}
