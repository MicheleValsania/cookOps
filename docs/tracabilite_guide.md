# Guide — traçabilité des denrées avec Traccia et CookOps

Pour : la personne qui réceptionne la marchandise, le magasin, les cuisiniers, le responsable (chef, qualité,
bureau). Valable pour un restaurant seul ou pour un établissement de restauration à plusieurs points de vente.
Version du 23/12/2026, à relire. Version italienne de référence : `tracciabilita_guida.md`. L'annexe A décrit un
cas concret (Les Tournels), l'annexe B les paramètres à fixer dans le PMS et où les régler.

> **État des fonctions.** Les parties marquées **[aujourd'hui]** fonctionnent quand les PR de décembre 2026 sont
> en ligne (cookOps #102–#108, traccia #25) ; celles marquées **[à venir]** sont prévues par le plan de travail
> (`tracciabilita_piano.md`) et ne sont pas encore dans les applications.
>
> **Ce n'est pas un PMS.** Listes, durées, seuils et températures cités ici sont des **paramètres à fixer dans
> le Plan de Maîtrise Sanitaire** de l'établissement, à partir du GBPH applicable et de l'analyse des dangers.
> Quand le guide donne une valeur, c'est un exemple à confirmer.

## 1. À quoi ça sert

En cas de **rappel** d'un lot, de **réclamation** ou d'**intoxication**, ou lors d'un **contrôle**,
l'établissement doit pouvoir retrouver en quelques minutes :

- **de qui** il a reçu un produit, quand, avec quel lot et quels documents ;
- **où** il est allé (point de vente, préparations) et **pendant quelle période** il a pu être utilisé ;
- ce qu'il est devenu (utilisé, transformé, jeté, retourné).

On ne cherche pas à relier chaque assiette à un lot : on reconstitue les **périodes d'utilisation possible**.
En cas de doute, on inclut, on n'exclut pas.

## 2. Principes

1. **Toutes les denrées** sont tracées par les documents (bons de livraison, factures : fournisseur, produit,
   quantité, dates, références). Les **produits sensibles** ont en plus une traçabilité renforcée par lot.
2. **Une photo par lot à la réception**, lisible ; plusieurs images si l'étiquette ne tient pas dans une seule.
3. Le **lot d'origine** suit le produit à travers les étiquettes internes et les transformations ; en
   multisite, l'étiquette dit aussi **dans quel point de vente** le lot a été utilisé.
4. **On enregistre ce qu'on observe.** Le registre sépare ce qui a été vu (photo, étiquette, confirmation) de ce
   qui est déduit (produit reconnu, période d'utilisation probable). Une étiquette imprimée ne prouve pas à elle
   seule l'utilisation.
5. **Aucune correction silencieuse** : chaque correction indique qui, quand, avant/après et pourquoi.
6. **Rotation FEFO** : on utilise d'abord ce qui périme d'abord ; à date égale, le plus ancien (FIFO).
7. **Simple en cuisine, complet dans le registre** : un geste à la réception, une touche à l'étiquette
   interne ; les contrôles, c'est le responsable.

Rôle des applications : **Traccia** sur le téléphone ou la tablette en cuisine et à la réception (photos,
étiquettes, contrôles) ; **CookOps** pour le registre, la supervision, les documents et les rappels ;
**Fiches Recettes** pour les recettes, les ingrédients et les procédés.

## 3. Quels produits (à configurer)

La liste des **produits sensibles** est un paramètre de l'établissement, justifié par l'analyse des dangers.
Dans CookOps on la choisit par **catégorie d'achat** (Traçabilité › Contrôle des réceptions ; par défaut :
viande, poissons, BOF) et, produit par produit, avec la case **« traçabilité »** du produit fournisseur
**[aujourd'hui]**. Base proposée :

- poissons, crustacés, coquillages (les **coquillages vivants** ont leurs propres règles, section 8) ;
- viandes et volailles, y compris viandes hachées ;
- produits laitiers frais, œufs, fromages au lait cru ;
- les mêmes produits **surgelés** (les surgelés mélangent poisson et frites : mieux vaut les marquer un par un) ;
- tout ce que l'établissement **congèle** ou **met sous vide** lui-même ;
- si pertinent : végétaux prêts à consommer (IVe gamme), graines germées, préparations réfrigérées achetées.

Pour les autres produits (conserves, épicerie sèche, fruits et légumes bruts, pain…), les documents suffisent.

## 4. Les moments et qui s'en charge

| Moment | Qui | Quoi | Où |
|---|---|---|---|
| Réception | réceptionnaire | contrôle, photo du bon, photo de chaque lot sensible, décartonnage | Traccia › Réception **[aujourd'hui]** |
| Contrôle des réceptions | responsable | bons ↔ lots : photos manquantes et autres écarts | CookOps › Traçabilité › Contrôle des réceptions **[aujourd'hui]** |
| Distribution aux points (multisite) | magasin central | rien de plus à saisir : le point ressort de l'étiquette | — |
| Ouverture, sous vide, congélation, décongélation | cuisinier | étiquette interne avec lot d'origine | Traccia › Étiquettes **[aujourd'hui]** |
| Fin du cycle de congélation | cuisinier | température à cœur | Traccia › Étiquettes **[aujourd'hui]** |
| Fin de lot, élimination | cuisinier / responsable | « derniers morceaux », « terminé » | Traccia / CookOps **[aujourd'hui]** |
| Contrôle quotidien, rappels | responsable | registre, anomalies, rappel, export | CookOps › Traçabilité › Registre des lots **[aujourd'hui]** |

---

## 5. À la réception

Pour chaque livraison, **dans cet ordre**, depuis **Traccia › Réception** **[aujourd'hui]** :

1. **Contrôle** : conformité au bon, état des emballages, dates, **températures** des produits réfrigérés et
   surgelés, selon le PMS. Un problème (température hors norme, emballage abîmé, produit refusé) s'enregistre
   comme **non-conformité** (aujourd'hui dans CookOps › HACCP ; depuis l'écran de réception **[à venir]**).
2. **Photo du bon de livraison** (toutes les pages) : il devient un document des Achats de CookOps, lu comme un
   document chargé au bureau.
3. **Photo des étiquettes** des produits sensibles, **une par lot**. On doit lire le **produit**, le **lot**, la
   **date** (DLC « à consommer jusqu'au » ou DDM « à consommer de préférence avant »), le **fournisseur** et,
   s'il y en a une, l'**estampille sanitaire** (ovale « FR xx.xxx.xxx CE »). Photo nette, étiquette entière,
   sans reflet ; plusieurs photos si besoin. Les photos d'une même session sont rattachées à la livraison.
4. **Décartonnage** des produits frais (retirer cartons et suremballages) **après** les photos : souvent le lot
   n'est écrit que sur le carton.
5. Mise au froid (chambres froides, congélateurs).

Sans réseau, les photos restent dans le téléphone et partent seules au retour du réseau, **avec l'heure où elles
ont été prises** **[aujourd'hui]**.

Le lot existe tout de suite ; la lecture de l'application remplit fournisseur, lot, date, type de date
(DLC/DDM), poids, estampille et, si elle le reconnaît, le produit. Ce qui manque reste **« à vérifier »**
**[aujourd'hui]**.

- **Plusieurs colis avec le même numéro de lot** : une seule photo.
- **Même produit, lots différents** : une photo par lot.
- **En cas de doute** (lot invisible sans ouvrir) : une photo par colis. Deux photos du même lot (même numéro,
  même date, même fournisseur) donnent un seul lot avec deux photos **[aujourd'hui]**.
- **Surgelés** : photo de l'**extérieur du carton**, pas de décartonnage ; contrôle de la température et retour
  au congélateur sans attendre.
- **Coquillages vivants** : photo de l'étiquette sanitaire **et** conservation de l'original (section 8).
- **Facture** : elle arrive souvent plus tard (hebdomadaire, mensuelle) ; on la charge dans les Achats comme
  aujourd'hui et elle se rattache au bon.

**Lot illisible ou absent de l'étiquette** : si le produit est identifiable (fournisseur, produit, date,
document), la photo de ce qu'il y a crée quand même le lot, marqué « à vérifier » ; le responsable le complète.
Si **l'origine ou l'identité ne sont pas vérifiables**, le produit est **isolé** (on ne l'utilise pas) : dans
CookOps le lot est **bloqué** **[aujourd'hui]**.

## 6. Distribution aux points de vente (multisite)

Si toute la marchandise arrive à une **réception centrale** puis est distribuée aux points de vente :

- Dans CookOps › Traçabilité › Paramètres de traçabilité › **Approvisionnement des points de vente**, on indique pour chaque point **par
  quels sites il est approvisionné** (la réception centrale ; une cuisine qui prépare pour les autres)
  **[aujourd'hui]**.
- **Tous les lots naissent à la réception centrale** (section 5). Les points de vente ne photographient pas la
  marchandise reçue du central.
- **La distribution ne se saisit pas à part.** Le point de vente ressort de l'**étiquette interne** : quand un
  cuisinier imprime dans son point une étiquette avec un lot d'origine, le registre sait que ce lot a été
  utilisé **là, à partir de ce moment** **[aujourd'hui]**.
- Chaque point voit sur ses étiquettes les **lots des sites qui l'approvisionnent**, avec le nom du site
  **[aujourd'hui]**.
- Un lot peut servir dans plusieurs points ; **« derniers morceaux »** dans un point vaut pour ce point,
  **« terminé »** vaut partout.
- **Produits sensibles utilisés dans un point sans étiquette interne** : le registre ne sait pas où ils sont
  allés ; en cas de rappel on considère **tous les points** approvisionnés par ce site (le registre les montre
  comme « possibles »). Si cela arrive souvent, prévoir pour ces produits une étiquette (« Ouvert ») au point.

**Préparations d'une cuisine pour d'autres points de vente.** Si une cuisine prépare des produits destinés à
d'autres points (par exemple une cuisine principale qui fournit le snack ou le bar) :

- l'étiquette s'imprime **dans la cuisine qui prépare**, avec les lots d'origine ; le produit reçoit le **lot
  interne** de cette cuisine **[aujourd'hui]** ;
- la cuisine doit figurer parmi les sites qui approvisionnent le point (ci-dessus) ;
- à l'impression on pourra indiquer la **destination** (le point de vente) : le serveur l'enregistre déjà, le
  choix sur le téléphone est **[à venir]** ;
- si le point qui reçoit fait à son tour une étiquette (par exemple « Décongelé »), il choisit comme origine le
  lot interne de la cuisine qui a préparé **[aujourd'hui]** ;
- sans destination ni étiquette au point, en cas de rappel on considère tous les points approvisionnés par
  cette cuisine.

Pour un restaurant seul cette section ne s'applique pas : un seul site, aucun approvisionnement à configurer.

## 7. À l'utilisation — étiquettes internes

Les étiquettes internes se font depuis **Traccia › Étiquettes** **[aujourd'hui]**. Pour les produits sensibles,
l'étiquette porte le **lot d'origine** :

1. Choisir le modèle (par exemple « Sous vide », « Ouvert », « Congelé », « Décongelé »).
2. Traccia propose les **lots disponibles** (en multisite : aussi ceux des sites qui approvisionnent le point),
   dans l'ordre **FEFO** ; si le modèle est lié à un produit, le premier est **déjà sélectionné**.
   - **Vérifier que c'est le lot qu'on a en main** et confirmer. C'en est un autre ? Le retirer et toucher le bon.
   - Plusieurs produits sensibles dans la même préparation (par exemple une terrine) : les sélectionner tous.
   - On prend les **derniers morceaux** d'un lot dans ce point ? Toucher **« Derniers morceaux ici »**.
3. L'étiquette imprimée indique l'origine (« Origine : … »).

Après l'impression Traccia peut afficher un **avertissement** : « lot plus ancien encore ouvert pour ce
produit » (vérifier qu'il n'en reste pas avant d'ouvrir le nouveau) ou « DDM dépassée ».

**Le lot n'est pas dans la liste** (photo oubliée à la réception) : ne pas imprimer sans lot. Pour un produit
tracé (modèle lié à un produit sensible), **Traccia refuse** l'étiquette sans lot **[aujourd'hui]**. Si le
produit est identifiable, faire **maintenant** la photo de son étiquette depuis Réception (elle devient un lot)
et continuer ; sinon **isoler** le produit et prévenir le responsable.

**Étiquette saisie après coup** (registre papier, étiquette manuscrite, téléphone sans réseau) : choisir l'heure
réelle de préparation (jusqu'à 7 jours avant) et écrire le motif ; le registre garde l'heure d'origine et celle
de la saisie **[aujourd'hui]**.

### Dates limites

- **DLC dépassée** : le lot **n'est pas proposé et ne peut pas être utilisé** **[aujourd'hui]**. Le produit est
  isolé, jeté, et la non-conformité est enregistrée.
- **DLC mal lue** par l'application (cela arrive) : seul le responsable la **corrige** dans CookOps (Registre des
  lots › lot › Corriger la date), avec le motif et la preuve ; la correction reste dans l'historique
  **[aujourd'hui]**. Il n'existe aucun moyen de « forcer » l'utilisation.
- **DDM dépassée** (beaucoup de surgelés, épicerie sèche) : le lot reste proposé avec l'avertissement « DDM
  dépassée » ; on vérifie l'emballage et la conservation avant d'utiliser. Ce n'est pas une DLC
  **[aujourd'hui]**.
- **Date absente** : le lot est « à vérifier » ; le responsable la complète.

### Fin du lot

- Quand un lot est fini dans votre point, toucher **« Derniers morceaux ici »** à la dernière étiquette.
- Quand il n'en reste **nulle part** : **« Lot terminé partout »** (deux touches) dans Traccia, ou « Terminé »
  dans CookOps **[aujourd'hui]**.
- Utiliser un lot plus récent **ne ferme pas** tout seul le précédent : l'application prévient et demande de
  **vérifier**.
- Dans CookOps on choisit l'issue : **consommé**, **jeté**, **retourné** ; un lot fermé par erreur se rouvre avec
  un motif **[aujourd'hui]**.

### Congélation sur place (cellule de refroidissement / surgélation)

Selon la procédure validée dans le PMS :

1. Produit apte à la congélation (frais, bien avant sa DLC).
2. Imprimer l'étiquette **« Congelé »** avec le lot d'origine à l'entrée en cellule : le cycle s'**ouvre** à
   l'heure indiquée ; l'étiquette reçoit un **lot interne** lié au lot d'origine **[aujourd'hui]**.
3. En fin de cycle, mesurer la **température à cœur** et la saisir dans Traccia › Étiquettes › « Congélations
   en cours » (ou dans CookOps › Traçabilité › Registre congélation et décongélation) **[aujourd'hui]**.
4. Température (ou durée, si le PMS la fixe) hors seuil : une **non-conformité** s'ouvre sur les lots, avec
   l'action immédiate écrite par le cuisinier **[aujourd'hui]**.

### Décongélation

Imprimer l'étiquette **« Décongelé »** en choisissant le lot congelé (interne ou du fournisseur) et le **mode**
(chambre froide, cuisson directe, autre) ; la nouvelle date limite est celle du modèle, validée dans le PMS
**[aujourd'hui]**.

## 8. Coquillages vivants (mollusques bivalves)

- On **conserve l'étiquette sanitaire d'origine** de chaque sac ou bourriche au moins **60 jours** (règl. CE
  853/2004, annexe III, section VII, chapitre VII ; par prudence à partir de la **fin du sac**). La photo de
  réception est une preuve de plus, elle **ne remplace pas** l'original.
- À la fin du sac, marquer **« terminé »** (obligatoire). Le registre reconnaît les coquillages à leur nom
  (mots configurables : huître, palourde, praire…) ou à une marque sur le lot, et indique **jusqu'à quand
  garder l'étiquette** ; le filtre « Étiquettes à garder » les liste **[aujourd'hui]**. Alerte pour les sacs
  encore ouverts après quelques jours **[à venir]**.

## 9. Contrôle — le responsable

Dans **CookOps › Traçabilité** :

- **Contrôle des réceptions** **[aujourd'hui]**, livraison par livraison : les lignes sensibles du bon sont
  reliées **automatiquement** aux lots photographiés ; il ne reste à regarder que les écarts :
  - **photo manquante** (ligne sensible sans lot) : refaire la photo si le produit est encore en stock, sinon
    non-conformité ;
  - **photo sans ligne** (document manquant ou produit non reconnu) : vérifier ;
  - **lien à confirmer** (par exemple deux lignes du même produit et un seul lot) : une touche.
- **Registre des lots** **[aujourd'hui]** : recherche par lot, fournisseur, **estampille**, produit ; filtres par
  période, point de vente et état (en cours, terminés, bloqués, à vérifier, étiquettes à garder). Pour chaque
  lot, données **observées** (étiquette) et **déduites** (produit, points) séparées, photos, historique des
  corrections, « à conserver jusqu'au ». **Export CSV** pour un contrôle.
- **Rappel** **[aujourd'hui]** : un clic sur le lot montre les lots d'origine, les lots produits (sous vide,
  congelés…), les **points de vente avec la période** (observé) et les points **possibles** sans étiquette, les
  préparations, les non-conformités. « Rappel » **bloque** le lot et ceux qui en sont issus et ouvre une
  **non-conformité** avec sa gravité (mineure, majeure, critique). Ensuite : évaluation, communications dues
  (autorités, clients si nécessaire), issue documentée dans la non-conformité.
- **« Lots en cours un jour donné »** **[aujourd'hui]** pour une enquête ou une réclamation : lots étiquetés ce
  jour-là (observé) ou ouverts et dans leur date (déduit).
- **Registre congélation et décongélation** **[aujourd'hui]** : cycles, températures, hors seuil.
- **Non-conformités** (CookOps › HACCP) : action, cause, correction, vérification, clôture **[aujourd'hui]** ;
  gravité et lots se fixent aujourd'hui avec le rappel, sur la fiche **[à venir]** (migration à approuver).
- **Chaque jour** : données à vérifier (lectures incertaines, photos illisibles à refaire), lots à fermer,
  non-conformités ouvertes.
- **Exercice de rappel mensuel** (conseillé) : choisir un lot et reconstituer son parcours ; objectif interne
  cinq minutes.

## 10. Sans réseau ou sans application

- **Pas de réseau** : Traccia garde photos et étiquettes et les envoie au retour du réseau, avec l'heure
  d'origine **[aujourd'hui]**.
- **Application inutilisable** (panne) : **registre papier** de réception, **étiquettes manuscrites** avec le
  lot d'origine écrit à la main, photos avec le téléphone à charger plus tard. Dès que possible, on reporte les
  données dans les applications **avec la date et l'heure d'origine** et le motif (section 7) **[aujourd'hui]**.

## 11. Conservation des données et accès

- Le registre indique pour chaque lot **« à conserver jusqu'au »** : date du lot + N mois, ou réception + M mois
  sans date (réglage de l'organisation ; par défaut 6 et 60 mois, **à vérifier dans le PMS** avec le
  consultant). Jamais avant les 60 jours des coquillages vivants **[aujourd'hui]**.
- **Rien n'est supprimé automatiquement.** L'archive, c'est l'export CSV du registre (et les rapports lots
  PDF/CSV) plus les sauvegardes de la base (`backup_restore.md`).
- Accès : corriger une date, bloquer, rouvrir, lancer un rappel revient au **responsable** (rôles admin,
  manager, chef) ; « terminé » et « derniers morceaux » aussi au cuisinier.

## 12. Références à vérifier dans les textes en vigueur

- GBPH du restaurateur (ministère de l'Agriculture).
- Règl. CE 178/2002, art. 18–19 (traçabilité, retrait et rappel).
- Règl. CE 852/2004 (hygiène, HACCP) et 853/2004 (produits d'origine animale, coquillages).
- Règl. UE 931/2011 (informations de traçabilité des denrées d'origine animale) : vérifier son champ
  d'application pour la restauration.
- Arrêté du 21 décembre 2009 modifié ; instruction technique DGAL/SDSSA/2018-924 (flexibilité du PMS) : vérifier
  qu'elle est en vigueur.
- France : indication de l'origine des viandes servies en restauration (décret 2002-1465 modifié).

---

## Annexe A — Configuration : Les Tournels (saison 2027)

| Paramètre | Les Tournels |
|---|---|
| Réception | **Centrale**, une personne (remplaçante les jours de repos) |
| Sites dans CookOps | un **site comptable central** (achats, documents, photos des lots) et **quatre sites points de vente** (étiquettes) |
| Points de vente | restaurant-pizzeria, snack-bar, lounge, crêperie-glacier |
| Approvisionnement (CookOps) | chaque point approvisionné par le site central ; les points qui reçoivent des préparations aussi par **Jardin des Pins** |
| Distribution | du magasin central aux points ; le point ressort de l'étiquette interne (section 6) |
| Préparations pour d'autres points | depuis la cuisine de **Jardin des Pins** : étiquette imprimée à Jardin des Pins (section 6) |
| Étiquettes internes | imprimées en cuisine avec Traccia, modèles programmés dans CookOps |
| Congélation sur place | oui, cellule de refroidissement ; température à cœur saisie dans Traccia en fin de cycle |
| Méthode 2026 abandonnée | photo au prélèvement dans le stock central sur un groupe WhatsApp |
| À définir dans le PMS | liste des produits sensibles (légumes surgelés ?), durées de conservation, seuils et temps de la cellule, durées des congelés |

## Annexe B — Paramètres à fixer dans le PMS et où les régler

| Paramètre | Où | Valeur par défaut (exemple) |
|---|---|---|
| Catégories sensibles | Traçabilité › Paramètres de traçabilité | viande, poissons, BOF |
| Produits sensibles un par un (ex. poisson et viande surgelés) | Achats › Produits achetés › colonne « Traçabilité » | — |
| Sites qui approvisionnent chaque point | Traçabilité › Paramètres de traçabilité (si plusieurs sites) | aucun (restaurant seul) |
| Durées des modèles d'étiquette (ouvert, sous vide, congelé, décongelé) | modèles d'étiquette dans CookOps | par modèle |
| Seuil de fin de congélation (température à cœur, durée maximale) | Traçabilité › Paramètres de traçabilité (entre −40 et 0 °C) | ≤ −18 °C ; durée non contrôlée |
| Mots des coquillages vivants | Traçabilité › Paramètres de traçabilité | huître, palourde, praire, coque, moule vivante, bivalve |
| Conservation du registre | Traçabilité › Paramètres de traçabilité (1 à 240 mois) | 6 mois après la date ; 60 mois sans date |

Les paramètres de traçabilité se modifient par les propriétaires et administrateurs (le serveur refuse les
autres rôles ; même règle pour `PATCH /api/v1/organization/settings`).
