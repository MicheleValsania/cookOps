import { Fragment, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import { Panel } from "./Panel";
import { CleaningFicheEditor, CleaningFicheView, ficheWhen, sameSteps, type FicheDraft } from "./CleaningFicheEditor";
import { toSteps } from "../data/cleaningProducts";
import {
  EQUIPMENT_TYPE,
  GUIDE_METHODS,
  GUIDE_TYPES,
  SUGGESTED_ELEMENTS,
  guideLang,
  guideSteps,
  nameKey,
  type GuideType,
} from "../data/cleaningGuide";

// Guided setup of the cleaning plan, in the order the work is thought out:
// zones → who does and who checks → equipment present in each zone → the category of each kind of
// equipment (an existing one, or a new one) and its cleaning sheets (the GBPH ones proposed, editable,
// in the same editor as the category card) → summary of what will be
// created, then one button creates it. Nothing is written before the last step, and every piece of
// equipment gets the category chosen for it: none is left without one unless the user says so.
// It only uses the normal API, so everything it creates can be changed afterwards in the tabs.

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type Routine = { id: string; procedure?: string | null; cadence: string; due_time: string; executed_by?: string; checked_by?: string; source_note?: string; sort_order?: number; is_active?: boolean };
type Category = { id: string; name: string; routines?: Routine[] };
type Procedure = { id: string; name: string; steps?: unknown };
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
  // Sheets to create, by category (new category: the group key; existing one: its id). Absent: the
  // guide's sheets for a new category, none for an existing one.
  const [drafts, setDrafts] = useState<Record<string, FicheDraft[]>>({});
  const [editor, setEditor] = useState<{ groupKey: string; draftKey: string | null } | null>(null);
  const saved = useRef(new Map<string, { id?: string; plans?: number }>());
  const [isBusy, setIsBusy] = useState(false);
  const [result, setResult] = useState<{ categories: number; elements: number; plans: number; empty: string[] } | null>(null);

  const stepIndex = STEPS.indexOf(step);
  const methodName = (key: string) => GUIDE_METHODS.find((method) => method.key === key)?.name[gl] || key;
  const procedureOf = (id?: string | null) => procedures.find((proc) => proc.id === id);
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

  function protocolKey(group: Group) {
    const choice = choiceOf(group);
    return choice === NEW ? group.key : choice;
  }

  // The guide's sheets for a new category, as drafts the chef can change or remove.
  function guideDrafts(group: Group): FicheDraft[] {
    return (group.type?.routines || []).map((routine, index) => {
      const method = GUIDE_METHODS.find((item) => item.key === routine.method);
      return {
        key: `guide:${group.key}:${index}`,
        procedureId: null,
        guideMethod: routine.method,
        name: methodName(routine.method),
        cadence: routine.cadence,
        time: routine.time,
        steps: method ? guideSteps(method, gl) : [],
        executed_by: executedBy.trim(),
        checked_by: checkedBy.trim(),
        source_note: routine.source,
      };
    });
  }

  function draftsFor(group: Group): FicheDraft[] {
    const key = protocolKey(group);
    if (key in drafts) return drafts[key];
    return choiceOf(group) === NEW ? guideDrafts(group) : [];
  }

  function setDraftsFor(group: Group, next: FicheDraft[]) {
    setDrafts((current) => ({ ...current, [protocolKey(group)]: next }));
  }

  // A guide sheet left as proposed reuses one procedure per guide method.
  function isGuideAsProposed(draft: FicheDraft) {
    const method = GUIDE_METHODS.find((item) => item.key === draft.guideMethod);
    return Boolean(method) && draft.name === method!.name[gl] && sameSteps(draft.steps, guideSteps(method!, gl));
  }

  function sheetLine(name: string, cadence: string, time: string) {
    return `${ficheWhen(t, cadence, time)}: ${name}`;
  }

  // What a group will get: its category's label, the sheets as text and their number.
  function outcome(group: Group) {
    const choice = choiceOf(group);
    const extra = draftsFor(group).map((draft) => sheetLine(draft.name, draft.cadence, draft.time));
    if (choice === NEW && group.type) {
      return { label: group.type.name[gl], isNew: true, protocol: extra.join(" · "), lines: extra.length };
    }
    const cat = choice ? categoryOf(choice) : undefined;
    if (!cat) return { label: "", isNew: false, protocol: "", lines: 0 };
    const existing = activeRoutines(cat).map((routine) => sheetLine(procedureOf(routine.procedure)?.name || "-", routine.cadence, routine.due_time));
    return { label: cat.name, isNew: false, protocol: [...existing, ...extra].join(" · "), lines: existing.length + extra.length };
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
  const existingCategoriesWithChanges = categories.filter((category) =>
    groups.some((group) => choiceOf(group) === category.id && draftsFor(group).length > 0),
  );
  const withoutCategory = groups.filter((group) => !outcome(group).label);
  const withoutProtocol = groups.filter((group) => outcome(group).label && outcome(group).lines === 0);

  async function createAll() {
    setIsBusy(true);
    let categoriesCreated = 0;
    let elementsCreated = 0;
    let plansCreated = 0;
    let opKey = "op.saveCleaningCategory";
    async function createOnce(key: string, path: string, payload: object) {
      const previous = saved.current.get(key);
      if (previous) return previous;
      const response = await apiFetch(path, { method: "POST", body: JSON.stringify(payload) });
      const body = await readBody(response);
      if (!response.ok) {
        notifyFailure(opKey, body);
        return null;
      }
      const result = { id: body?.id as string | undefined, plans: Number(body?.protocol?.created || 0) };
      saved.current.set(key, result);
      return result;
    }
    try {
      // A guide sheet left as proposed reuses the procedure already there with the same name and
      // steps, so running the guide twice does not duplicate them.
      const methodIds: Record<string, string> = {};
      for (const method of GUIDE_METHODS) {
        const match = procedures.find((proc) => nameKey(proc.name) === nameKey(method.name[gl]) && sameSteps(toSteps(proc.steps), guideSteps(method, gl)));
        if (match) methodIds[method.key] = match.id;
      }
      const categoryIds: Record<string, string> = {};
      for (const group of groups) {
        const choice = choiceOf(group);
        if (choice !== NEW || !group.type) {
          categoryIds[group.key] = choice;
          continue;
        }
        opKey = "op.saveCleaningCategory";
        const category = await createOnce(`category:${group.key}`, "/haccp/cleaning/categories/", {
          name: group.type.name[gl],
          description: group.type.analogy ? t("cleaning.wizard.analogyNote") : null,
          is_active: true,
        });
        if (!category?.id) return;
        categoryIds[group.key] = category.id;
        categoriesCreated += 1;
      }
      // Then the sheets of each category: procedure (reused, picked, or new), then the routine.
      const handledCategories = new Set<string>();
      for (const group of groups) {
        const category = categoryIds[group.key];
        if (!category || handledCategories.has(category)) continue;
        handledCategories.add(category);
        const existing = categoryOf(category)?.routines || [];
        const firstOrder = Math.max(-1, ...existing.map((routine) => routine.sort_order || 0)) + 1;
        for (const [index, draft] of draftsFor(group).entries()) {
          let procedureId: string | undefined;
          const picked = procedureOf(draft.procedureId);
          if (picked && picked.name === draft.name && sameSteps(toSteps(picked.steps), draft.steps)) {
            procedureId = picked.id;
          } else if (draft.guideMethod && isGuideAsProposed(draft) && methodIds[draft.guideMethod]) {
            procedureId = methodIds[draft.guideMethod];
          } else {
            opKey = "op.saveCleaningProcedure";
            const onceKey = draft.guideMethod && isGuideAsProposed(draft) ? `guide-method:${draft.guideMethod}` : `procedure:${draft.key}`;
            const procedure = await createOnce(onceKey, "/haccp/cleaning/procedures/", { name: draft.name, steps: draft.steps, is_active: true });
            if (!procedure?.id) return;
            procedureId = procedure.id;
            if (draft.guideMethod && isGuideAsProposed(draft)) methodIds[draft.guideMethod] = procedure.id;
          }
          opKey = "op.saveCleaningRoutine";
          const routine = await createOnce(`routine:${category}:${draft.key}`, "/haccp/cleaning/routines/", {
            category,
            procedure: procedureId,
            cadence: draft.cadence,
            due_time: draft.time || "22:00",
            executed_by: draft.executed_by.trim(),
            checked_by: draft.checked_by.trim(),
            source_note: draft.source_note,
            sort_order: firstOrder + index,
            is_active: true,
          });
          if (!routine) return;
          plansCreated += routine.plans || 0;
        }
      }
      for (const zone of preview) {
        for (const item of zone.items) {
          for (const name of item.names) {
            opKey = "op.saveCleaningElement";
            const element = await createOnce(JSON.stringify([zone.sector.id, name]), "/haccp/cleaning/elements/", {
              site: siteId,
              name,
              category: categoryIds[groupOf(item.key)] || null,
              is_active: true,
              areas: [{ sector_id: zone.sector.id, sector_name: zone.sector.name, sort_order: 0 }],
            });
            if (!element) return;
            elementsCreated += 1;
            plansCreated += element.plans || 0;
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
      setDrafts({});
      await onChanged();
    } catch (err) {
      notifyCaught(opKey, err);
    } finally {
      setIsBusy(false);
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
          <button type="button" onClick={() => setStep(item)} disabled={isBusy || Boolean(editor) || saved.current.size > 0 || index > stepIndex || Boolean(result)}>
            {index + 1}. {t(`cleaning.wizard.step.${item}`)}
          </button>
        </li>
      ))}
    </ol>
  );

  const nav = (next?: () => void, nextLabel?: string, nextDisabled?: boolean) => (
    <div className="entry-actions cleaning-wizard__nav">
      {stepIndex > 0 ? (
        <button type="button" onClick={() => setStep(STEPS[stepIndex - 1])} disabled={isBusy || Boolean(editor) || saved.current.size > 0}>
          {t("cleaning.wizard.back")}
        </button>
      ) : null}
      {next ? (
        <button type="button" onClick={next} disabled={isBusy || nextDisabled}>
          {isBusy ? t("common.saving") : nextLabel || t("cleaning.wizard.next")}
        </button>
      ) : null}
      <button type="button" onClick={() => {
        if (saved.current.size) void onChanged();
        onClose();
      }} disabled={isBusy}>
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
                  <Fragment key={group.key}>
                  <tr>
                    <td>{group.equipment.map((key) => t(`cleaning.suggest.${key}`)).join(", ")}</td>
                    <td>
                      <select
                        value={choice}
                        onChange={(e) => {
                          setEditor(null);
                          setChoices((current) => ({ ...current, [group.key]: e.target.value }));
                        }}
                        disabled={Boolean(editor)}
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
                      {choice === NEW ? <div className="muted cleaning-hint">{t("cleaning.wizard.createdAtSummary")}</div> : null}
                    </td>
                    <td>
                      {!result_.label ? (
                        <span className="cleaning-warning">{t("cleaning.wizard.noCategoryNoPlan")}</span>
                      ) : null}
                      {choice && choice !== NEW
                        ? activeRoutines(categoryOf(choice)).map((routine) => (
                            <div key={routine.id} className="cleaning-fiche-row cleaning-fiche-row--existing">
                              <CleaningFicheView
                                t={t}
                                name={procedureOf(routine.procedure)?.name || "-"}
                                cadence={routine.cadence}
                                time={routine.due_time}
                                steps={toSteps(procedureOf(routine.procedure)?.steps)}
                                executedBy={routine.executed_by}
                                checkedBy={routine.checked_by}
                                sourceNote={routine.source_note}
                              />
                            </div>
                          ))
                        : null}
                      {choice
                        ? draftsFor(group).map((draft) =>
                            editor?.groupKey === group.key && editor.draftKey === draft.key ? null : (
                              <div key={draft.key} className="cleaning-fiche-row">
                                <CleaningFicheView
                                  t={t}
                                  name={draft.name}
                                  cadence={draft.cadence}
                                  time={draft.time}
                                  steps={draft.steps}
                                  executedBy={draft.executed_by}
                                  checkedBy={draft.checked_by}
                                  sourceNote={draft.source_note}
                                />
                                <div className="entry-actions">
                                  <button type="button" disabled={Boolean(editor)} onClick={() => setEditor({ groupKey: group.key, draftKey: draft.key })}>{t("action.edit")}</button>
                                  <button type="button" disabled={Boolean(editor)} onClick={() => setDraftsFor(group, draftsFor(group).filter((item) => item.key !== draft.key))}>
                                    {t("cleaning.fiche.remove")}
                                  </button>
                                </div>
                              </div>
                            ),
                          )
                        : null}
                      {result_.label && result_.lines === 0 && editor?.groupKey !== group.key ? (
                        <p className="cleaning-warning">{result_.isNew ? t("cleaning.wizard.noGuideValue") : t("cleaning.wizard.emptyProtocol")}</p>
                      ) : null}
                      {choice && editor?.groupKey === group.key ? (
                        <>
                          {choice !== NEW ? <p className="cleaning-warning">{t("cleaning.wizard.sharedProtocol")}</p> : null}
                          <CleaningFicheEditor
                            key={editor.draftKey || "new"}
                            t={t}
                            initial={
                              draftsFor(group).find((item) => item.key === editor.draftKey) || {
                                key: `new:${Date.now()}`,
                                procedureId: null,
                                name: "",
                                cadence: "end_of_service",
                                time: "22:30",
                                steps: [],
                                executed_by: executedBy.trim(),
                                checked_by: checkedBy.trim(),
                                source_note: "",
                              }
                            }
                            library={procedures}
                            sharedWith={[]}
                            onCancel={() => setEditor(null)}
                            onSave={(draft) => {
                              const current = draftsFor(group);
                              setDraftsFor(
                                group,
                                current.some((item) => item.key === draft.key)
                                  ? current.map((item) => (item.key === draft.key ? draft : item))
                                  : [...current, draft],
                              );
                              setEditor(null);
                            }}
                          />
                        </>
                      ) : choice ? (
                        <button type="button" disabled={Boolean(editor)} onClick={() => setEditor({ groupKey: group.key, draftKey: null })}>
                          {t("cleaning.fiche.add")}
                        </button>
                      ) : null}
                    </td>
                  </tr>
                  </Fragment>
                );
              })}
            </tbody>
          </table>
          <p className="muted cleaning-hint">{t("cleaning.wizard.typesDisclaimer")}</p>
          {nav(() => setStep("summary"), t("cleaning.wizard.nextSummary"), Boolean(editor))}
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
          {existingCategoriesWithChanges.length ? (
            <p className="cleaning-warning">{t("cleaning.wizard.sharedProtocol")} {existingCategoriesWithChanges.map((category) => category.name).join(", ")}</p>
          ) : null}
          {nav(() => void createAll(), t(withoutCategory.length || withoutProtocol.length ? "cleaning.wizard.createPartialPlan" : "cleaning.wizard.createPlan"), equipmentCount === 0)}
        </>
      ) : null}
    </Panel>
  );
}
