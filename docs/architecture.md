# CookOps — Documentation de développement (v0.1)

Dernière mise à jour : 2026-02-26 · Intégration Fiches revue le 2026-12-10 (§1.1, 1.3, 2.6, 3.1, 3.2) ; accès direct à la base Fiches supprimé · §3.3 et §4 revus le 2026-12-20 (Traccia dans CookOps, état des fonctionnalités)

CookOps est le **hub opérationnel** (achats, stocks, réceptions BL, factures, ventes POS, rapprochements) qui s’intègre avec :
- **Fiches** (`fiches-recettes`) : authoring recettes + food-cost théorique.
- **Traccia** : lots, lifecycle, OCR étiquettes, alert DLC.

## 1) Principes d’architecture

### 1.1 Un owner par donnée
- **Fiches** : recettes, ingrédients, allergènes “recette”, profils stockage “base”, label hints, et le **catalogue des recettes** : les produits utilisés dans les fiches, avec le prix opérationnel du food cost théorique.
- **CookOps** : le **catalogue d'achat** tel que les fournisseurs le facturent (codes, SKU/EAN, conditionnements), prix d'achat réels, achats, BL, factures, stocks réels, ventes POS, reporting.

Deux catalogues, deux usages : aucun des deux ne crée ni ne modifie les produits de l'autre. Ils sont reliés produit par produit (§3.2), et le prix réel va de CookOps vers Fiches.
- **Traccia** : acquisition (photo/OCR), création & mise à jour lots, événements lifecycle, impressions étiquettes.

### 1.2 Pas de DB partagée
Toutes les intégrations passent par **API versionnées** ou **enveloppes JSON versionnées**.

### 1.3 IDs stables
- UUID pour entités internes.
- Lien CookOps → Fiches par produit : le code fournisseur écrit dans Fiches, ou l'id du produit Fiches (`fiches_product_id`) gardé dans les métadonnées du produit CookOps. Jamais par nom seul pour les prix.
- `fiche_product_id` (UUID) identifie une recette/produit “vendable”.

### 1.4 Snapshot immuable
Quand CookOps consomme des fiches pour calculs/forecast, il stocke un **snapshot** (hash, version, date) pour audit.

---

## 2) Modules CookOps

### 2.1 Catalog
- Suppliers
- SupplierProducts
- PriceLists (optionnel au départ)
- Product metadata (EAN, SKU, UoM, allergènes “produit”, traceability flags)

### 2.2 Purchasing
- Purchase Orders (optionnel MVP)
- Goods Receipts (BL)
- Invoices
- Reconciliation (BL ↔ facture ↔ lots)

### 2.3 Inventory
- Lots
- Stock Movements
- Stock Snapshots (inventaires)
- Transformations (dérivés / reconditionnement)

### 2.4 POS
- Import ventes (CSV d’abord)
- Mapping articles POS ↔ recipe/product/category
- Sales events (agrégés journalier)

### 2.5 Accounting
- Exports (CSV) vers Sage/Pennylane
- Journal lines + TVA (phase 3/4)

### 2.6 Integration
- **Fiches ⇄ CookOps** : liens produit, prix d'achat vers Fiches, snapshots recettes depuis Fiches
- **Traccia ⇄ CookOps** : lots, events, reconciliation
- **Documents (factures, BL)** : e-mail dédié, Drive, envoi manuel. Un document par contenu (SHA-256) dans
  l'organisation, quel que soit le canal ; un import Drive par dossier à la fois (verrou PostgreSQL). Les
  originaux sont sur Google Drive ; supprimer un document n'efface le fichier Drive que s'il a été déposé par
  CookOps et qu'aucun autre document ne l'utilise (jamais l'original d'un dossier Drive du client).

---

## 3) Flux d’intégration (officiel)

### 3.1 Fiches → CookOps (lecture)
Objectif : analyses, explosion besoins, forecast & calcul théorique vs réel.
- Source : API Fiches avec le token de service (`GET /api/fiches`, `GET /api/fiches/:id`, fiches actives) ou fichier d'export JSON v1.1 (`POST /api/v1/integration/fiches/snapshots/import-envelope/`).
- CookOps stocke un snapshot :
  - `recipe_snapshot_hash`
  - `source_updated_at`
- Catalogue Fiches : `GET /api/integration/catalog` (fournisseurs et produits du tenant de service, avec codes et prix), pour proposer les liens.
- Les snapshots d'une fiche que Fiches ne liste plus parmi ses fiches actives (archivée ou supprimée) sont marqués `source_active = false` après une synchronisation complète : gardés pour l'historique et les menus, plus proposés dans « Recettes et cartes ».
- CookOps ne lit jamais la base de Fiches (accès SQL direct supprimé le 2026-12-10, conforme au §1.2).
- **Besoins d'achat (Comande)** : CookOps ne calcule plus les quantités des fiches (lecture des quantités,
  rendements, sous-recettes, unités). Il envoie le plan du jour (fiche × portions prévues des voix du menu) à
  `POST /api/orders/build-list` et met en forme la réponse : par fournisseur (`qty_gross`, unité et code du
  produit Fiches), par plat (part de chaque fiche, `fiches[].qty_gross`), et « Da verificare » pour les lignes non
  résolues, avec leur raison et la quantité nécessaire quand Fiches la donne
  (`apps/core/services/service_order_list.py`). La dernière réponse de chaque plan est gardée en cache
  (45 jours) et resservie, datée, si Fiches ne répond pas ; sans réponse gardée, l'API répond 503.
  Les snapshots ne servent plus qu'à relier une voix de menu à sa fiche (id, sinon titre) et à sa catégorie.
- **Du besoin à la commande** (`POST /api/v1/servizio/order-proposal`, `apps/core/services/order_proposal.py`) :
  pour chaque produit Fiches de la liste, CookOps retrouve ses produits fournisseurs liés
  (`metadata.fiches_product_id`, celui du fournisseur Fiches en premier), le stock du site choisi
  (entrées − sorties, même règle que la page Stock, converti dans l'unité du besoin par `apps/core/units.py` ;
  une unité non convertible est signalée, jamais additionnée) et le colis (`pack_qty` + `pack_uom`).
  La page Comande montre besoin, stock et colis côte à côte ; la quantité à commander est saisie par le chef,
  proposée = besoin arrondi aux colis, **stock non déduit** (les consommations du service ne sont pas
  enregistrées entre deux inventaires). `packs_net_of_stock` est déjà calculé pour une future option
  d'organisation (restaurants qui enregistrent chaque entrée et sortie) ; il n'est pas utilisé aujourd'hui.
- **Commandes enregistrées** (`apps/purchasing`, `PurchaseOrder` / `PurchaseOrderLine`,
  `services/purchase_orders.py`) : une commande = un fournisseur × une date de livraison. Brouillon
  (`POST /api/v1/purchase-orders/drafts/`, un seul par site, fournisseur et jour : réenregistrer remplace ses
  lignes) puis « envoyée » (`/purchase-orders/<id>/mark-sent/`, figée ; un nouvel enregistrement crée une
  commande complémentaire). Seul un brouillon se supprime. Chaque ligne garde la quantité choisie (colis ou
  unité du besoin, et l'équivalent en kg/l), le besoin, le stock et le colis au moment de l'enregistrement ;
  produit fournisseur, colis et stock sont recalculés par le serveur, jamais repris du client. L'envoi au
  fournisseur reste manuel (copier, imprimer).
- **Commandé vs livré** (`GET /api/v1/purchase-orders/<id>/receipt-check/`, `services/order_receipt_check.py`) :
  lecture seule, rien n'est écrit. Bons de livraison du même fournisseur (lien CookOps de la commande), tous
  sites de l'organisation, de la veille à J+3 ; sélection possible (`?receipts=`). Lignes rapprochées comme
  facture ↔ BL (produit fournisseur, puis code, puis nom), quantités comparées dans l'unité de la commande
  (colis si le BL compte des pièces, sinon conversion kg/l puis colis). Tolérance 5 %. États : conforme, livré en
  partie, en trop, non livré, unités différentes ; lignes du BL absentes de la commande listées à part.
  Le chef enregistre seulement sa conclusion sur une commande envoyée (`POST /purchase-orders/<id>/receipt-outcome/`,
  `ok` / `issue` + note) et peut copier un texte de réclamation ; la comparaison elle-même n'est jamais stockée.
- **Lignes ajoutées à la main** (`source = manual`) : produit du catalogue CookOps (vérifié dans l'organisation) ou
  texte libre, dans une unité (kg, pc, colis…), jamais en colis calculés ni avec besoin/stock.
- **Réglage d'organisation** `orders_subtract_stock` (`Organization.settings`, `apps/core/org_settings.py`,
  `GET|PATCH /api/v1/organization/settings`, clés connues seulement) : si actif, la proposition = besoin − stock
  arrondi aux colis (`packs_net_of_stock`). Désactivé par défaut.

### 3.2 CookOps → Fiches (écritures ciblées, token de service)
Objectif : un food cost théorique qui suit les prix réels. CookOps n'écrit que deux choses dans Fiches, jamais de produit ni de fournisseur.
1. **Lien produit** (une fois par produit, `services/fiches_product_links.py`) : chaque produit vu sur les factures est rapproché d'un produit Fiches (suggestion par nom, confirmée par une personne). À la confirmation, CookOps écrit son code fournisseur dans Fiches s'il y manque : `POST /api/integration/supplier-product-codes` (Fiches n'écrase jamais un code existant).
2. **Prix d'achat** (à chaque facture validée, `services/fiches_price_sync.py`) : `POST /api/integration/supplier-prices`, une ligne par ligne de facture avec un `ref` stable. Fiches convertit les unités, ignore les rejeux et les factures plus anciennes, garde l'historique et signale les fortes variations.

Contrat détaillé côté Fiches : `docs/COOKOPS_INTEGRATION_CONTRACT.md` du dépôt `fiches-recettes`.

### 3.3 Traccia (application cuisine)
Depuis 12/2026 le backend de Traccia est **dans CookOps** (`apps.traccia`, API `/api/traccia/`) : lots, étiquettes,
températures, nettoyage, alertes et inventaire mobile partagent la même base et les mêmes sites. L'application
mobile Traccia (Expo) appelle CookOps. Détails et bascule : `traccia_merge.md`.

---

## 4) État des fonctionnalités (12/2026)

En service : catalogue fournisseurs et produits achetés ; import des factures et BL (Drive, e-mail dédié,
extraction et contrôles, un document par contenu) ; prix d'achat envoyés vers Fiches ; stock théorique ; inventaire
(comptage sur téléphone, clôture, valeur au dernier prix d'achat, consommation par catégorie) ; commandes ;
HACCP (températures, nettoyage, huiles, étiquettes) ; équipe et téléphone de cuisine ; sauvegarde nocturne.
Pas encore : ventes POS, exports compta, transferts entre sites. Les plans en cours sont dans les documents
du projet claude.ai.

---

## 5) Règles de compatibilité / versioning

- API : `/api/v1/...`
- Enveloppes : `schema_version` obligatoire
- Breaking change : version majeure
- Ajout de champs : minor/patch

---

## 6) Conventions techniques

- Dates : ISO 8601 UTC (`...Z`)
- Quantités : `{ value: number, unit: "kg|g|l|ml|cl|pc" }`
- Idempotency : header `Idempotency-Key` sur endpoints bulk.
- Audit : toute importation crée un `integration_import_batch`.
- Interface sur téléphone (≤ 760 px) : aucune page plus large que l'écran ; les longues listes utilisent la
  classe `.table-cards` (une ligne = une carte, cellules nommées par `data-label`, `.card-title`,
  `.card-select`, `.card-hide`, `.card-wide`), sans composant dédié. Appliquée à Produits achetés, Stock,
  registre des lots, documents d'Achats.

---

## 7) Sécurité (à intégrer tôt, sans complexité)
- Token auth (API key par site) + RBAC minimal.
- Logs d’audit sur endpoints integration.
