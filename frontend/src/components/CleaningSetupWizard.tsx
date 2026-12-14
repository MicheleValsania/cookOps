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
// zones → who does and who checks → equipment present in each zone → the category of each kind of
// equipment (an existing one, or a new one with the GBPH values, editable) → summary of what will be
// created, then one button creates it. Nothing is written before the last step, and every piece of
// equipment gets the category chosen for it: none is left without one unless the user says so.
// It only uses the normal API, so everything it creates can be changed afterwards in the tabs.

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type Routine = { id: string; procedure?: string | null; cadence: string; due_time: string; is_active?: boolean };
type Category = { id: string; name: string; routines?: Routine[] };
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
  onClose: (goTo?: "today" | "plan" | "categories") => void;
  notifyOk: (text: string) => void;
  notifyWarn: (text: string) => void;
  notifyFailure: (opKey: string, body?: unknown) => void;
  notifyCaught: (opKey: string, error: unknown) => void;
};

const STEPS = ["zones", "roles", "equipment", "categories", "summary"] as const;
type Step = (typeof STEPS)[number];

// The value of a category choice: an existing category id, NEW (create the guide's category) or NONE.
const NEW = "new";
const NONE = "";

// Equipment of the same kind share one choice: all refrigerated counters and upright fridges go
// in the same category. Equipment the guide has no kind for is chosen one by one.
type Group = { key: string; type?: GuideType; equipment: string[] };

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
  notifyFailure,
  notifyCaught,
}: Props) {
  const gl = guideLang(lang);
  const [step, setStep] = useState<Step>("zones");
  const [executedBy, setExecutedBy] = useState(t("cleaning.wizard.defaultExecutedBy"));
  const [checkedBy, setCheckedBy] = useState(t("cleaning.wizard.defaultCheckedBy"));
  // zone id → equipment key → quantity
  const [equipment, setEquipment] = useState<Record<string, Record<string, number>>>({});
  // group key → category choice
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [isBusy, setIsBusy] = useState(false);
  const [result, setResult] = useState<{ categories: number; elements: number; plans: number; empty: string[] } | null>(null);

  const stepIndex = STEPS.indexOf(step);
  const methodName = (key: string) => GUIDE_METHODS.find((method) => method.key === key)?.name[gl] || key;
  const procedureName = (id?: string | null) => procedures.find((proc) => proc.id === id)?.name || "-";
  const typeOfEquipment = (key: string) => GUIDE_TYPES.find((type) => type.key === EQUIPMENT_TYPE[key]);
  const existingType = (type: GuideType) => categories.find((cat) => nameKey(cat.name) === nameKey(type.name[gl]));
  const categoryOf = (id: string) => categories.find((cat) => cat.id === id);
  const activeRoutines = (cat?: Category) => (cat?.routines || []).filter((routine) => routine.is_active !== false);

  const rows = Object.entries(equipment).flatMap(([zoneId, items]) =>
    Object.entries(items).map(([key, quantity]) => ({ zoneId, key, quantity })),
  );
  const equipmentCount = rows.reduce((sum, row) => sum + row.quantity, 0);

  const groups: Group[] = [];
  for (const row of rows) {
    const type = typeOfEquipment(row.key);
    const key = type ? `type:${type.key}` : `item:${row.key}`;
    const group = groups.find((item) => item.key === key);
    if (!group) groups.push({ key, type, equipment: [row.key] });
    else if (!group.equipment.includes(row.key)) group.equipment.push(row.key);
  }
  const groupOf = (equipmentKey: string) => {
    const type = typeOfEquipment(equipmentKey);
    return type ? `type:${type.key}` : `item:${equipmentKey}`;
  };

  // Default: the category already there with the guide's name, else the guide's new category;
  // without a kind in the guide, no category until the user picks one.
  function choiceOf(group: Group) {
    if (group.key in choices) return choices[group.key];
    if (!group.type) return NONE;
    return existingType(group.type)?.id || NEW;
  }

  function protocolLine(type: GuideType) {
    return type.routines
      .map((routine) => {
        const when =
          routine.cadence === "after_use" ? t(`cleaning.cadence.${routine.cadence}`) : `${t(`cleaning.cadence.${routine.cadence}`)} ${routine.time}`;
        return `${when}: ${methodName(routine.method)}`;
      })
      .join(" · ");
  }

  function categoryProtocol(cat?: Category) {
    return activeRoutines(cat)
      .map((routine) => {
        const when =
          routine.cadence === "after_use" ? t(`cleaning.cadence.${routine.cadence}`) : `${t(`cleaning.cadence.${routine.cadence}`)} ${routine.due_time.slice(0, 5)}`;
        return `${when}: ${procedureName(routine.procedure)}`;
      })
      .join(" · ");
  }

  // What a group will get: its category's label, protocol text and number of lines.
  function outcome(group: Group) {
    const choice = choiceOf(group);
    if (choice === NEW && group.type) {
      return { label: group.type.name[gl], isNew: true, protocol: protocolLine(group.type), lines: group.type.routines.length };
    }
    const cat = choice ? categoryOf(choice) : undefined;
    if (!cat) return { label: "", isNew: false, protocol: "", lines: 0 };
    return { label: cat.name, isNew: false, protocol: categoryProtocol(cat), lines: activeRoutines(cat).length };
  }

  // The names to create in a zone: numbered units continue after the ones already there.
  function namesFor(zoneId: string, key: string, quantity: number) {
    const base = t(`cleaning.suggest.${key}`);
    const taken = new Set(
      elements.filter((item) => item.areas.some((area) => area.sector_id === zoneId)).map((item) => nameKey(item.name)),
    );
    const names: string[] = [];
    if (quantity === 1) {
      if (!taken.has(nameKey(base))) names.push(base);
    } else {
      for (let number = taken.has(nameKey(base)) ? 2 : 1; names.length < quantity; number += 1) {
        if (!taken.has(nameKey(`${base} ${number}`))) names.push(`${base} ${number}`);
      }
    }
    return names;
  }

  function setQuantity(zoneId: string, key: string, quantity: number) {
    setEquipment((current) => {
      const zone = { ...(current[zoneId] || {}) };
      if (quantity <= 0) delete zone[key];
      else zone[key] = Math.min(20, quantity);
      return { ...current, [zoneId]: zone };
    });
  }

  const preview = sectors
    .map((sector) => ({
      sector,
      items: Object.entries(equipment[sector.id] || {}).map(([key, quantity]) => {
        const group = groups.find((item) => item.key === groupOf(key));
        return { key, names: namesFor(sector.id, key, quantity), outcome: group ? outcome(group) : null };
      }),
    }))
    .filter((zone) => zone.items.length > 0);
  const expectedPlans = preview.reduce(
    (sum, zone) => sum + zone.items.reduce((acc, item) => acc + item.names.length * (item.outcome?.lines || 0), 0),
    0,
  );
  const withoutCategory = groups.filter((group) => !outcome(group).label);
  const withoutProtocol = groups.filter((group) => outcome(group).label && outcome(group).lines === 0);

  async function createAll() {
    setIsBusy(true);
    let categoriesCreated = 0;
    let elementsCreated = 0;
    let plansCreated = 0;
    try {
      // Methods are reused by name, so running the guide twice does not duplicate them.
      const methodIds: Record<string, string> = {};
      for (const proc of procedures) {
        const match = GUIDE_METHODS.find((method) => nameKey(method.name[gl]) === nameKey(proc.name));
        if (match) methodIds[match.key] = proc.id;
      }
      const categoryIds: Record<string, string> = {};
      for (const group of groups) {
        const choice = choiceOf(group);
        if (choice !== NEW || !group.type) {
          categoryIds[group.key] = choice;
          continue;
        }
        const type = group.type;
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
        categoryIds[group.key] = category.id;
        categoriesCreated += 1;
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
      }
      for (const zone of preview) {
        for (const item of zone.items) {
          for (const name of item.names) {
            const res = await apiFetch("/haccp/cleaning/elements/", {
              method: "POST",
              body: JSON.stringify({
                site: siteId,
                name,
                category: categoryIds[groupOf(item.key)] || null,
                is_active: true,
                areas: [{ sector_id: zone.sector.id, sector_name: zone.sector.name, sort_order: 0 }],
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
      }
      setResult({
        categories: categoriesCreated,
        elements: elementsCreated,
        plans: plansCreated,
        empty: withoutProtocol.map((group) => outcome(group).label),
      });
      setEquipment({});
      setChoices({});
    } catch (err) {
      notifyCaught("op.saveCleaningElement", err);
    } finally {
      setIsBusy(false);
      // Whatever was created, even if a later call failed, is shown in the tabs.
      if (categoriesCreated || elementsCreated) await onChanged();
    }
  }

  // Only the steps already seen can be reopened: the order matters, nothing is skipped.
  const header = (
    <ol className="cleaning-wizard__steps">
      {STEPS.map((item, index) => (
        <li
          key={item}
          className={
            index === stepIndex ? "cleaning-wizard__step cleaning-wizard__step--active" : index < stepIndex ? "cleaning-wizard__step cleaning-wizard__step--done" : "cleaning-wizard__step"
          }
        >
          <button type="button" onClick={() => setStep(item)} disabled={isBusy || index > stepIndex || Boolean(result)}>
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

  if (result) {
    return (
      <Panel id="cleaning.wizard" t={t} title={t("cleaning.wizard.title")} canFold={false} canExpand={false}>
        <p className="cleaning-selection">
          {t("cleaning.wizard.summary", { types: result.categories, elements: result.elements, plans: result.plans })}
        </p>
        {result.empty.length ? (
          <p className="cleaning-warning">{t("cleaning.wizard.emptyProtocols", { names: result.empty.join(", ") })}</p>
        ) : (
          <p>{t("cleaning.wizard.summaryNext")}</p>
        )}
        <div className="entry-actions cleaning-wizard__nav">
          {result.empty.length ? (
            <button type="button" onClick={() => onClose("categories")}>{t("cleaning.wizard.completeProtocols")}</button>
          ) : null}
          <button type="button" onClick={() => onClose("plan")}>{t("cleaning.wizard.seePlan")}</button>
          <button type="button" onClick={() => onClose("today")}>{t("cleaning.wizard.seeToday")}</button>
        </div>
      </Panel>
    );
  }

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
          {nav(() => setStep("equipment"))}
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
                    if (present.has(nameKey(name)) && !quantity) {
                      return (
                        <span key={key} className="cleaning-chip cleaning-chip--present" title={t("cleaning.wizard.alreadyThere")}>
                          ✓ {name}
                        </span>
                      );
                    }
                    return quantity ? (
                      <span key={key} className="cleaning-chip cleaning-chip--on cleaning-chip--qty">
                        <button type="button" onClick={() => setQuantity(sector.id, key, quantity - 1)} aria-label={t("cleaning.wizard.less")}>−</button>
                        {name} ×{quantity}
                        <button type="button" onClick={() => setQuantity(sector.id, key, quantity + 1)} aria-label={t("cleaning.wizard.more")}>+</button>
                      </span>
                    ) : (
                      <button key={key} type="button" className="cleaning-chip" onClick={() => setQuantity(sector.id, key, 1)}>
                        {name}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          <p className="muted cleaning-hint">{t("cleaning.wizard.equipmentHint")}</p>
          {nav(() => setStep("categories"), t("cleaning.wizard.nextCount", { count: equipmentCount }), equipmentCount === 0)}
        </>
      ) : null}

      {step === "categories" ? (
        <>
          <p>{t("cleaning.wizard.categoriesIntro")}</p>
          <table>
            <thead>
              <tr>
                <th>{t("cleaning.equipmentTitle")}</th>
                <th>{t("cleaning.elementCategory")}</th>
                <th>{t("cleaning.protocol")}</th>
              </tr>
            </thead>
            <tbody>
              {groups.map((group) => {
                const choice = choiceOf(group);
                const result_ = outcome(group);
                return (
                  <tr key={group.key}>
                    <td>{group.equipment.map((key) => t(`cleaning.suggest.${key}`)).join(", ")}</td>
                    <td>
                      <select
                        value={choice}
                        onChange={(e) => setChoices((current) => ({ ...current, [group.key]: e.target.value }))}
                        aria-label={t("cleaning.elementCategory")}
                      >
                        {group.type && !existingType(group.type) ? (
                          <option value={NEW}>{t("cleaning.wizard.newGuideCategory", { name: group.type.name[gl] })}</option>
                        ) : null}
                        {categories.map((cat) => (
                          <option key={cat.id} value={cat.id}>{cat.name}</option>
                        ))}
                        <option value={NONE}>{t("cleaning.wizard.noCategory")}</option>
                      </select>
                    </td>
                    <td>
                      {!result_.label ? (
                        <span className="cleaning-warning">{t("cleaning.wizard.noCategoryNoPlan")}</span>
                      ) : result_.lines ? (
                        <>
                          {result_.protocol}
                          {result_.isNew && group.type ? (
                            <div className="muted">{Array.from(new Set(group.type.routines.map((routine) => routine.source))).join(" · ")}</div>
                          ) : null}
                        </>
                      ) : (
                        <span className="cleaning-warning">
                          {result_.isNew ? t("cleaning.wizard.noGuideValue") : t("cleaning.wizard.emptyProtocol")}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="muted cleaning-hint">{t("cleaning.wizard.typesDisclaimer")}</p>
          {nav(() => setStep("summary"))}
        </>
      ) : null}

      {step === "summary" ? (
        <>
          <p>{t("cleaning.wizard.previewIntro", { elements: equipmentCount, plans: expectedPlans })}</p>
          <table>
            <thead>
              <tr>
                <th>{t("cleaning.equipmentTitle")}</th>
                <th>{t("cleaning.elementCategory")}</th>
                <th>{t("cleaning.protocol")}</th>
              </tr>
            </thead>
            {preview.map((zone) => (
              <tbody key={zone.sector.id}>
                <tr className="cleaning-zone-row">
                  <th colSpan={3}>{zone.sector.name}</th>
                </tr>
                {zone.items.map((item) => (
                  <tr key={item.key}>
                    <td>{item.names.join(", ") || <span className="muted">{t("cleaning.wizard.alreadyThere")}</span>}</td>
                    <td>
                      {item.outcome?.label ? (
                        <>
                          {item.outcome.label}
                          {item.outcome.isNew ? <span className="muted"> · {t("cleaning.wizard.willBeCreated")}</span> : null}
                        </>
                      ) : (
                        <span className="cleaning-warning">{t("cleaning.wizard.noCategory")}</span>
                      )}
                    </td>
                    <td>{item.outcome?.protocol || <span className="cleaning-warning">{t("cleaning.wizard.noPlan")}</span>}</td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
          {withoutCategory.length || withoutProtocol.length ? (
            <p className="cleaning-warning">
              {t("cleaning.wizard.previewWarning", {
                names: [...withoutCategory, ...withoutProtocol]
                  .map((group) => outcome(group).label || group.equipment.map((key) => t(`cleaning.suggest.${key}`)).join(", "))
                  .join(", "),
              })}
            </p>
          ) : null}
          {nav(() => void createAll(), t("cleaning.wizard.createPlan"), equipmentCount === 0)}
        </>
      ) : null}
    </Panel>
  );
}
