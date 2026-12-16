// Starting values for the cleaning plan (PND), from the GBPH restaurateur (DILA, version novembre 2015),
// "Fréquences indicatives de nettoyage et désinfection", pp. 19-24 — "à personnaliser en fonction de
// l'établissement et des produits utilisés". Everything here is a proposal the chef edits; it is not a
// certification. Values marked `analogy` are not in the guide (decided with the chef on 14/12/2026).
// Full reference: project doc claude/gbph_frequenze_pulizia.md.

import type { CleaningStep, ProductType } from "./cleaningProducts";

export type GuideLang = "it" | "fr" | "en";
type Text = Record<GuideLang, string>;

export type GuideMethod = { key: string; name: Text; steps: Record<GuideLang, string[]> };
export type GuideRoutine = { method: string; cadence: string; time: string; source: string };
export type GuideType = { key: string; name: Text; routines: GuideRoutine[]; analogy?: boolean };

const STEPS_GENERAL: Record<GuideLang, string[]> = {
  it: ["Togliere le derrate e i residui", "Lavare con la soluzione detergente", "Sciacquare", "Applicare il disinfettante", "Lasciare agire il tempo indicato dal fabbricante", "Sciacquare", "Asciugare con carta monouso"],
  fr: ["Débarrasser les denrées et les résidus", "Laver avec la solution détergente", "Rincer", "Appliquer le désinfectant", "Laisser agir le temps indiqué par le fabricant", "Rincer", "Sécher avec du papier à usage unique"],
  en: ["Remove food and residues", "Wash with detergent solution", "Rinse", "Apply disinfectant", "Leave for the contact time given by the maker", "Rinse", "Dry with single-use paper"],
};

export const GUIDE_METHODS: GuideMethod[] = [
  {
    key: "floor",
    name: { it: "Pavimenti: lavaggio e disinfezione", fr: "Sols : nettoyage et désinfection", en: "Floors: cleaning and disinfection" },
    steps: {
      it: ["Proteggere le derrate: niente a terra", "Stendere la soluzione detergente", "Spazzolare e lasciare agire", "Sciacquare e togliere l'acqua con il tergipavimento", "Stendere la soluzione disinfettante", "Lasciare agire", "Sciacquare e togliere l'acqua stagnante"],
      fr: ["Protéger les denrées : rien à même le sol", "Répartir la solution nettoyante", "Brosser et laisser agir", "Rincer et éliminer l'eau à la raclette", "Répartir la solution désinfectante", "Laisser agir", "Rincer et éliminer l'eau stagnante"],
      en: ["Protect food: nothing on the floor", "Spread detergent solution", "Scrub and leave to act", "Rinse and squeegee the water off", "Spread disinfectant solution", "Leave to act", "Rinse and remove standing water"],
    },
  },
  {
    key: "floorDeep",
    name: { it: "Pavimenti: parti difficili da raggiungere", fr: "Sols : parties difficilement accessibles", en: "Floors: hard-to-reach parts" },
    steps: STEPS_GENERAL,
  },
  {
    key: "walls",
    name: { it: "Muri accessibili", fr: "Murs accessibles", en: "Accessible walls" },
    steps: STEPS_GENERAL,
  },
  {
    key: "ceilings",
    name: { it: "Soffitti", fr: "Plafonds", en: "Ceilings" },
    steps: STEPS_GENERAL,
  },
  {
    key: "surfaceQuick",
    name: { it: "Pulizia tra due lavorazioni", fr: "Nettoyage entre deux opérations", en: "Cleaning between two tasks" },
    steps: {
      it: ["Togliere i residui", "Lavare con un panno pulito e soluzione detergente", "Sciacquare", "Asciugare con carta monouso"],
      fr: ["Enlever les résidus", "Laver avec une lavette propre et la solution détergente", "Rincer", "Sécher avec du papier à usage unique"],
      en: ["Remove residues", "Wash with a clean cloth and detergent solution", "Rinse", "Dry with single-use paper"],
    },
  },
  {
    key: "surface",
    name: { it: "Piani di lavoro: pulizia e disinfezione", fr: "Plans de travail : nettoyage et désinfection", en: "Work surfaces: cleaning and disinfection" },
    steps: STEPS_GENERAL,
  },
  {
    key: "utensils",
    name: { it: "Utensili: lavaggio e disinfezione", fr: "Ustensiles : lavage et désinfection", en: "Utensils: washing and disinfection" },
    steps: {
      it: ["Eliminare i residui", "Immergere in soluzione detergente-disinfettante", "Spazzolare e lasciare agire", "Sciacquare in acqua calda", "Lasciare asciugare o asciugare con carta monouso"],
      fr: ["Évacuer les débris", "Plonger dans une solution détergente-désinfectante", "Brosser et laisser agir", "Rincer à l'eau chaude", "Laisser sécher ou essuyer au papier à usage unique"],
      en: ["Remove debris", "Soak in detergent-disinfectant solution", "Scrub and leave to act", "Rinse in hot water", "Air-dry or wipe with single-use paper"],
    },
  },
  {
    key: "machines",
    name: { it: "Macchine: smontaggio, lavaggio e disinfezione", fr: "Machines : démontage, lavage et désinfection", en: "Machines: dismantling, washing and disinfection" },
    steps: {
      it: ["Scollegare e smontare le parti", "Lavare in lavastoviglie o con soluzione detergente", "Sciacquare in acqua calda", "Disinfettare rispettando le dosi del fabbricante", "Asciugare e rimontare"],
      fr: ["Débrancher et démonter les parties", "Laver au lave-vaisselle ou avec la solution détergente", "Rincer à l'eau chaude", "Désinfecter en respectant les doses du fabricant", "Sécher et remonter"],
      en: ["Unplug and dismantle the parts", "Wash in the dishwasher or with detergent solution", "Rinse in hot water", "Disinfect at the maker's dose", "Dry and reassemble"],
    },
  },
  {
    key: "coldRoom",
    name: { it: "Celle e frigo: pulizia e disinfezione", fr: "Enceintes froides : nettoyage et désinfection", en: "Cold rooms and fridges: cleaning and disinfection" },
    steps: {
      it: ["Svuotare e mettere le derrate in un altro freddo", "Stendere il detergente su pareti e scaffali", "Spazzolare e lasciare agire", "Sciacquare", "Stendere il disinfettante", "Lasciare agire", "Togliere l'acqua stagnante"],
      fr: ["Vider et entreposer les denrées dans une autre enceinte froide", "Répartir la solution nettoyante sur parois et étagères", "Brosser et laisser agir", "Rincer", "Répartir la solution désinfectante", "Laisser agir", "Éliminer l'eau stagnante"],
      en: ["Empty and store food in another cold unit", "Spread detergent on walls and shelves", "Scrub and leave to act", "Rinse", "Spread disinfectant", "Leave to act", "Remove standing water"],
    },
  },
  {
    key: "ceilingEvaporator",
    name: { it: "Soffitto ed evaporatore", fr: "Plafond et évaporateur", en: "Ceiling and evaporator" },
    steps: STEPS_GENERAL,
  },
  {
    key: "cleaningTools",
    name: { it: "Materiale di pulizia: ammollo disinfettante", fr: "Matériel de nettoyage : trempage désinfectant", en: "Cleaning tools: disinfectant soak" },
    steps: {
      it: ["Sciacquare panni e attrezzi dopo l'uso", "A fine giornata immergere in soluzione disinfettante", "Sciacquare abbondantemente", "Far asciugare al riparo dalle contaminazioni"],
      fr: ["Rincer lavettes et matériel après usage", "En fin de journée, tremper dans une solution désinfectante", "Rincer abondamment", "Faire sécher à l'abri des contaminations"],
      en: ["Rinse cloths and tools after use", "At the end of the day, soak in disinfectant solution", "Rinse well", "Leave to dry away from contamination"],
    },
  },
  {
    key: "general",
    name: { it: "Pulizia e disinfezione", fr: "Nettoyage et désinfection", en: "Cleaning and disinfection" },
    steps: STEPS_GENERAL,
  },
  {
    key: "disinfect",
    name: { it: "Disinfezione", fr: "Désinfection", en: "Disinfection" },
    steps: {
      it: ["Applicare il disinfettante sulla superficie pulita", "Lasciare agire il tempo indicato dal fabbricante", "Sciacquare", "Asciugare con carta monouso"],
      fr: ["Appliquer le désinfectant sur la surface propre", "Laisser agir le temps indiqué par le fabricant", "Rincer", "Sécher avec du papier à usage unique"],
      en: ["Apply disinfectant on the clean surface", "Leave for the maker's contact time", "Rinse", "Dry with single-use paper"],
    },
  },
  {
    key: "hoodFilters",
    name: { it: "Filtri e griglie della cappa: lavaggio", fr: "Filtres et grilles de hotte : nettoyage", en: "Hood filters and grilles: washing" },
    steps: {
      it: ["Smontare filtri e griglie", "Lavare con sgrassante o in lavastoviglie", "Sciacquare", "Asciugare e rimontare"],
      fr: ["Démonter filtres et grilles", "Laver au dégraissant ou au lave-vaisselle", "Rincer", "Sécher et remonter"],
      en: ["Remove filters and grilles", "Wash with degreaser or in the dishwasher", "Rinse", "Dry and refit"],
    },
  },
  {
    key: "hoodBody",
    name: { it: "Cappa e bocca aspirante", fr: "Hotte et bouche aspirante", en: "Hood and suction mouth" },
    steps: {
      it: ["Smontare le griglie", "Sgrassare la bocca aspirante e le superfici interne raggiungibili", "Sciacquare", "Asciugare e rimontare"],
      fr: ["Démonter les grilles", "Dégraisser la bouche aspirante et les surfaces intérieures accessibles", "Rincer", "Sécher et remonter"],
      en: ["Remove the grilles", "Degrease the suction mouth and reachable inner surfaces", "Rinse", "Dry and refit"],
    },
  },
];

// The kind of product of each step, read from the step text above (null: no product).
const P_GENERAL: Array<ProductType | null> = [null, "detergent", null, "disinfectant", null, null, null];
const GUIDE_STEP_PRODUCTS: Record<string, Array<ProductType | null>> = {
  floor: [null, "floor_cleaner", null, null, "floor_disinfectant", null, null],
  floorDeep: P_GENERAL,
  walls: P_GENERAL,
  ceilings: P_GENERAL,
  surfaceQuick: [null, "detergent", null, null],
  surface: P_GENERAL,
  utensils: [null, "detergent_disinfectant", null, null, null],
  machines: [null, "detergent", null, "disinfectant", null],
  coldRoom: [null, "detergent", null, null, "disinfectant", null, null],
  ceilingEvaporator: P_GENERAL,
  cleaningTools: [null, "disinfectant", null, null],
  general: P_GENERAL,
  disinfect: ["disinfectant", null, null, null],
  hoodFilters: [null, "degreaser", null, null],
  hoodBody: [null, "degreaser", null, null],
};

export function guideSteps(method: GuideMethod, lang: GuideLang): CleaningStep[] {
  const products = GUIDE_STEP_PRODUCTS[method.key] || [];
  return method.steps[lang].map((text, index) => ({ text, product_type: products[index] ?? null }));
}

const r = (method: string, cadence: string, time: string, source: string): GuideRoutine => ({ method, cadence, time, source });

export const GUIDE_TYPES: GuideType[] = [
  { key: "floorKitchen", name: { it: "Pavimenti cucina", fr: "Sols cuisine", en: "Kitchen floors" }, routines: [r("floor", "daily", "22:30", "GBPH 2015 p. 19"), r("floorDeep", "monthly", "15:00", "GBPH 2015 p. 19")] },
  { key: "floorDining", name: { it: "Pavimenti sala", fr: "Sols salle", en: "Dining room floors" }, routines: [r("floor", "daily", "10:00", "GBPH 2015 p. 19 (avant le service)")] },
  { key: "walls", name: { it: "Muri e soffitti cucina", fr: "Murs et plafonds cuisine", en: "Kitchen walls and ceilings" }, routines: [r("walls", "weekly", "15:00", "GBPH 2015 p. 20"), r("ceilings", "annual", "15:00", "GBPH 2015 p. 20")] },
  { key: "workSurfaces", name: { it: "Piani di lavoro", fr: "Plans de travail", en: "Work surfaces" }, routines: [r("surfaceQuick", "after_use", "22:30", "GBPH 2015 p. 20"), r("surface", "end_of_service", "22:30", "GBPH 2015 p. 20")] },
  { key: "utensils", name: { it: "Utensili", fr: "Ustensiles", en: "Utensils" }, routines: [r("utensils", "after_use", "22:30", "GBPH 2015 p. 21")] },
  { key: "machines", name: { it: "Macchine (affettatrice, robot…)", fr: "Machines (trancheuse, robot…)", en: "Machines (slicer, processor…)" }, routines: [r("machines", "end_of_service", "22:30", "GBPH 2015 p. 21")] },
  { key: "cleaningTools", name: { it: "Materiale di pulizia", fr: "Matériel de nettoyage", en: "Cleaning tools" }, routines: [r("cleaningTools", "daily", "22:30", "GBPH 2015 p. 22")] },
  { key: "coldRoomPositive", name: { it: "Celle frigorifere positive", fr: "Chambres froides positives", en: "Chilled cold rooms" }, routines: [r("coldRoom", "weekly", "15:00", "GBPH 2015 p. 22"), r("ceilingEvaporator", "monthly", "15:00", "GBPH 2015 p. 22")] },
  { key: "coldRoomNegative", name: { it: "Celle frigorifere negative", fr: "Chambres froides négatives", en: "Freezer rooms" }, routines: [r("coldRoom", "annual", "15:00", "GBPH 2015 p. 22")] },
  { key: "fridges", analogy: true, name: { it: "Frigo e banchi frigo", fr: "Armoires et tables réfrigérées", en: "Fridges and refrigerated counters" }, routines: [r("coldRoom", "weekly", "15:00", "Par analogie : chambres froides positives (GBPH p. 22)")] },
  { key: "freezers", analogy: true, name: { it: "Congelatori", fr: "Congélateurs", en: "Freezers" }, routines: [r("coldRoom", "annual", "15:00", "Par analogie : chambres froides négatives (GBPH p. 22)")] },
  { key: "blastChillers", name: { it: "Abbattitori", fr: "Cellules de refroidissement", en: "Blast chillers" }, routines: [r("general", "daily", "22:30", "GBPH 2015 p. 23")] },
  { key: "displays", name: { it: "Vetrine", fr: "Vitrines", en: "Display cases" }, routines: [r("general", "daily", "10:00", "GBPH 2015 p. 23")] },
  { key: "vacuum", name: { it: "Macchina sottovuoto", fr: "Machine sous vide", en: "Vacuum sealer" }, routines: [r("surfaceQuick", "after_use", "22:30", "GBPH 2015 p. 23"), r("disinfect", "weekly", "15:00", "GBPH 2015 p. 23")] },
  { key: "binsKitchen", name: { it: "Pattumiere cucina", fr: "Poubelles cuisine", en: "Kitchen bins" }, routines: [r("general", "daily", "22:30", "GBPH 2015 p. 23")] },
  { key: "binsOutdoor", name: { it: "Pattumiere esterne", fr: "Poubelles de voirie", en: "Outdoor bins" }, routines: [r("general", "weekly", "15:00", "GBPH 2015 p. 23")] },
  { key: "hoodFilters", name: { it: "Filtri e griglie cappa", fr: "Filtres et grilles de hotte", en: "Hood filters and grilles" }, routines: [r("hoodFilters", "weekly", "15:00", "GBPH 2015 p. 23"), r("disinfect", "monthly", "15:00", "GBPH 2015 p. 23")] },
  { key: "hood", name: { it: "Cappa (corpo e bocca aspirante)", fr: "Hotte (corps et bouche aspirante)", en: "Hood (body and suction mouth)" }, routines: [r("hoodBody", "monthly", "15:00", "GBPH 2015 p. 24")] },
  // No figure in the guide: the chef fills the protocol.
  { key: "cooking", name: { it: "Attrezzature di cottura", fr: "Matériel de cuisson", en: "Cooking equipment" }, routines: [] },
  { key: "washing", name: { it: "Lavastoviglie e lavelli", fr: "Lave-vaisselle et éviers", en: "Dishwashers and sinks" }, routines: [] },
  { key: "handBasins", name: { it: "Lavamani", fr: "Lave-mains", en: "Hand-wash basins" }, routines: [] },
  { key: "iceMachines", name: { it: "Macchine del ghiaccio", fr: "Machines à glaçons", en: "Ice machines" }, routines: [] },
  { key: "shelving", name: { it: "Scaffalature", fr: "Étagères", en: "Shelving" }, routines: [] },
  { key: "drains", name: { it: "Scarichi a pavimento", fr: "Siphons de sol", en: "Floor drains" }, routines: [] },
];

// Suggested equipment (keys of cleaning.suggest.*) → the type it usually belongs to.
export const EQUIPMENT_TYPE: Record<string, string> = {
  workSurface: "workSurfaces",
  refrigeratedCounter: "fridges",
  uprightFridge: "fridges",
  uprightFreezer: "freezers",
  coldRoom: "coldRoomPositive",
  blastChiller: "blastChillers",
  stove: "cooking",
  pizzaOven: "cooking",
  combiOven: "cooking",
  salamander: "cooking",
  fryer: "cooking",
  griddle: "cooking",
  cookingPlate: "cooking",
  grill: "cooking",
  bainMarie: "cooking",
  microwave: "cooking",
  planetaryMixer: "machines",
  doughMixer: "machines",
  foodProcessor: "machines",
  handBlender: "machines",
  slicer: "machines",
  vacuumSealer: "vacuum",
  cuttingBoards: "utensils",
  knivesUtensils: "utensils",
  hood: "hood",
  hoodFilters: "hoodFilters",
  dishwasher: "washing",
  sink: "washing",
  handBasin: "handBasins",
  iceMachine: "iceMachines",
  shelving: "shelving",
  bins: "binsKitchen",
  floor: "floorKitchen",
  walls: "walls",
  floorDrains: "drains",
  diningFloor: "floorDining",
  displayCase: "displays",
  outdoorBins: "binsOutdoor",
  cleaningTools: "cleaningTools",
};

export function guideLang(lang: string): GuideLang {
  return lang === "fr" || lang === "en" ? lang : "it";
}

// Equipment found in most professional kitchens: names only, the chef decides what applies and how.
export const SUGGESTED_ELEMENTS = [
  "workSurface", "refrigeratedCounter", "uprightFridge", "uprightFreezer", "coldRoom", "blastChiller",
  "stove", "pizzaOven", "combiOven", "salamander", "fryer", "griddle", "cookingPlate", "grill", "bainMarie",
  "microwave", "planetaryMixer", "doughMixer", "foodProcessor", "handBlender", "slicer", "vacuumSealer",
  "scales", "cuttingBoards", "knivesUtensils", "hood", "hoodFilters", "dishwasher", "sink", "handBasin",
  "iceMachine", "shelving", "bins", "outdoorBins", "floor", "diningFloor", "walls", "floorDrains", "displayCase",
  "cleaningTools", "handlesSwitches",
];

// Comparison key for names: case and accents ignored ("evier", "Évier" and "EVIER" are the same).
export function nameKey(value: string) {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
}
