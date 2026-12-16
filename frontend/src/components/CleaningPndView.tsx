import { useRef } from "react";
import { productLabel } from "./CleaningStepsEditor";
import { ficheWhen } from "./CleaningFicheEditor";
import { isWebLink, toSteps, type ProductType, type SiteProduct } from "../data/cleaningProducts";

// The cleaning and disinfection plan (PND) as a document, zone by zone, with the columns the
// GBPH asks for (p. 18): what, when, how, with what, who does it, who checks it. It is read from the
// active plans, so it shows exactly what Traccia receives. Equipment of a zone that follows the
// same sheet at the same time is grouped on one row ("Table réfrigérée 1, 2, 3").

type Translate = (key: string, vars?: Record<string, string | number>) => string;
type Routine = { id: string; procedure?: string | null; executed_by?: string; checked_by?: string };
type Category = { id: string; routines?: Routine[] };
type Procedure = { id: string; name: string; steps?: unknown };
type Element = { id: string; name: string; category?: string | null; procedure?: string | null };
type Plan = {
  id: string;
  element: string;
  routine?: string | null;
  procedure?: string | null;
  sector_name?: string | null;
  cadence: string;
  due_time: string;
  is_active?: boolean;
};

type Row = {
  key: string;
  what: string[];
  cadence: string;
  time: string;
  sheet: string;
  steps: string[];
  products: string[];
  executedBy: string;
  checkedBy: string;
};

const byName = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });

const CADENCE_ORDER = ["after_use", "end_of_service", "daily", "twice_weekly", "weekly", "fortnightly", "monthly", "quarterly", "semiannual", "annual"];

export function CleaningPndView({
  t,
  lang,
  siteName,
  plans,
  elements,
  categories,
  procedures,
  siteProducts,
  noZoneLabel,
}: {
  t: Translate;
  lang: string;
  siteName: string;
  plans: Plan[];
  elements: Element[];
  categories: Category[];
  procedures: Procedure[];
  siteProducts: Record<string, SiteProduct>;
  noZoneLabel: string;
}) {
  const docRef = useRef<HTMLDivElement>(null);
  const routines = new Map(categories.flatMap((cat) => cat.routines || []).map((routine) => [routine.id, routine]));
  const procedureOf = (id?: string | null) => procedures.find((proc) => proc.id === id);
  const elementOf = (id: string) => elements.find((element) => element.id === id);

  // "Détergent : Bactalim PAE (2 %, 5 min)" — the kind, then what the site uses, when known.
  function productText(type: ProductType) {
    const product = siteProducts[type];
    if (!product?.product) return productLabel(t, type);
    const details = [product.dilution, product.contact_time].filter(Boolean).join(", ");
    return `${productLabel(t, type)} : ${product.product}${details ? ` (${details})` : ""}`;
  }

  const usedTypes = new Set<ProductType>();
  const zones = new Map<string, Map<string, Row>>();
  for (const plan of plans) {
    if (plan.is_active === false) continue;
    const element = elementOf(plan.element);
    if (!element) continue;
    const routine = plan.routine ? routines.get(plan.routine) : undefined;
    const proc = procedureOf(plan.procedure || routine?.procedure || element.procedure);
    const steps = toSteps(proc?.steps);
    const types = Array.from(new Set(steps.map((step) => step.product_type).filter(Boolean) as ProductType[]));
    types.forEach((type) => usedTypes.add(type));
    const products = types.map((type) => productText(type));
    const zone = plan.sector_name || noZoneLabel;
    const time = plan.cadence === "after_use" ? "" : plan.due_time.slice(0, 5);
    const executedBy = routine?.executed_by || "";
    const checkedBy = routine?.checked_by || "";
    const key = [proc?.id || "", plan.cadence, time, executedBy, checkedBy].join("|");
    if (!zones.has(zone)) zones.set(zone, new Map());
    const rows = zones.get(zone)!;
    const row = rows.get(key);
    if (row) {
      if (!row.what.includes(element.name)) row.what.push(element.name);
    } else {
      rows.set(key, {
        key,
        what: [element.name],
        cadence: plan.cadence,
        time,
        sheet: proc?.name || "",
        steps: steps.map((step) => step.text).filter(Boolean),
        products,
        executedBy,
        checkedBy,
      });
    }
  }
  const sections = Array.from(zones.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([zone, rows]) => ({
      zone,
      rows: Array.from(rows.values()).map((row) => ({ ...row, what: [...row.what].sort(byName) })).sort(
        (a, b) =>
          byName(a.what[0], b.what[0]) ||
          CADENCE_ORDER.indexOf(a.cadence) - CADENCE_ORDER.indexOf(b.cadence) ||
          a.time.localeCompare(b.time),
      ),
    }));

  // A sheet link shows the site it points to: readable on paper, clickable on screen.
  function sheetLink(url?: string) {
    if (!isWebLink(url)) return "-";
    let host = url!;
    try {
      host = new URL(url!).hostname.replace(/^www\./, "");
    } catch {
      // keep the raw text
    }
    return (
      <a href={url} target="_blank" rel="noopener noreferrer">{host}</a>
    );
  }

  // Printed from its own window, so the page around it (menus, tabs) never ends up on paper.
  function print() {
    const html = docRef.current?.outerHTML;
    if (!html) return;
    const win = window.open("", "_blank");
    if (!win) return;
    win.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${t("cleaning.pnd.title")}</title><style>
      @page{size:A4 landscape;margin:10mm}
      body{font-family:Arial,sans-serif;font-size:10.5pt;color:#111}
      h1{font-size:16pt;margin:0 0 2px}h2{font-size:12pt;margin:14px 0 4px;page-break-after:avoid}
      table{width:100%;border-collapse:collapse}th,td{border:1px solid #888;padding:4px 5px;text-align:left;vertical-align:top}
      th{background:#eef5df}tr{page-break-inside:avoid}ol{margin:0;padding-left:16px}
      .pnd-meta,.pnd-note{color:#444}.pnd-sign{margin-top:18px;display:flex;gap:40px}.pnd-sign div{flex:1;border-top:1px solid #888;padding-top:4px}
      .pnd-sheet{font-weight:bold}
      </style></head><body>${html}</body></html>`);
    win.document.close();
    win.focus();
    win.print();
  }

  return (
    <>
      <div className="entry-actions">
        <button type="button" onClick={print} disabled={sections.length === 0}>{t("cleaning.pnd.print")}</button>
      </div>
      {sections.length === 0 ? (
        <p className="muted">{t("cleaning.pnd.empty")}</p>
      ) : (
        <div ref={docRef} className="cleaning-pnd">
          <h1>{t("cleaning.pnd.title")}</h1>
          <p className="pnd-meta">
            {siteName} · {t("cleaning.pnd.edition", { date: new Date().toLocaleDateString(lang) })}
          </p>
          {sections.map((section) => (
            <section key={section.zone}>
              <h2>{section.zone}</h2>
              <table>
                <thead>
                  <tr>
                    <th>{t("cleaning.pnd.what")}</th>
                    <th>{t("cleaning.pnd.when")}</th>
                    <th>{t("cleaning.pnd.how")}</th>
                    <th>{t("cleaning.pnd.withWhat")}</th>
                    <th>{t("cleaning.pnd.doneBy")}</th>
                    <th>{t("cleaning.pnd.checkedBy")}</th>
                  </tr>
                </thead>
                <tbody>
                  {section.rows.map((row) => (
                    <tr key={row.key}>
                      <td>{row.what.join(", ")}</td>
                      <td>{ficheWhen(t, row.cadence, row.time)}</td>
                      <td>
                        {row.sheet ? <div className="pnd-sheet">{row.sheet}</div> : null}
                        {row.steps.length ? (
                          <ol>
                            {row.steps.map((step, index) => <li key={index}>{step}</li>)}
                          </ol>
                        ) : !row.sheet ? "-" : null}
                      </td>
                      <td>{row.products.join(", ") || "-"}</td>
                      <td>{row.executedBy || "-"}</td>
                      <td>{row.checkedBy || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          ))}
          {usedTypes.size ? (
            <section>
              <h2>{t("cleaning.pnd.productsTitle")}</h2>
              <table>
                <thead>
                  <tr>
                    <th>{t("cleaning.siteProducts.type")}</th>
                    <th>{t("cleaning.siteProducts.product")}</th>
                    <th>{t("cleaning.siteProducts.dilution")}</th>
                    <th>{t("cleaning.siteProducts.contactTime")}</th>
                    <th>{t("cleaning.siteProducts.technicalSheet")}</th>
                    <th>{t("cleaning.siteProducts.safetySheet")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Array.from(usedTypes).map((type) => {
                    const product = siteProducts[type];
                    return (
                      <tr key={type}>
                        <td>{productLabel(t, type)}</td>
                        <td>{product?.product || t("cleaning.pnd.productMissing")}</td>
                        <td>{product?.dilution || "-"}</td>
                        <td>{product?.contact_time || "-"}</td>
                        <td>{sheetLink(product?.technical_sheet_url)}</td>
                        <td>{sheetLink(product?.safety_sheet_url)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>
          ) : null}
          <p className="pnd-note">{t("cleaning.pnd.note")}</p>
          <div className="pnd-sign">
            <div>{t("cleaning.pnd.validatedBy")}</div>
            <div>{t("cleaning.pnd.date")}</div>
          </div>
        </div>
      )}
    </>
  );
}
