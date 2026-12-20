/** Menu spaces of «Recettes et cartes»: also read by «Commandes». */
export type EntryScheduleMode = "permanent" | "date_specific" | "recurring_weekly";

export type MenuSpaceType = "recipes" | "supplier_products" | "mixed";

export type MenuEntry = {
  id: string;
  title: string;
  item_kind: "recipe" | "product";
  section: string;
  recipe_category?: string;
  fiche_product_id?: string | null;
  expected_qty?: string;
  valid_from: string;
  valid_to: string;
  schedule_mode: EntryScheduleMode;
  weekdays: number[];
};

export type MenuSpace = {
  id: string;
  label: string;
  enabled: boolean;
  order: number;
  type: MenuSpaceType;
  schedule_mode: EntryScheduleMode;
  sections: string[];
  entries: MenuEntry[];
};
