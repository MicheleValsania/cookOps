# Guida — tracciabilità delle derrate con Traccia e CookOps

Per: chi riceve la merce, chi gestisce il magazzino, i cuochi, il responsabile (chef, qualità, ufficio).
Vale per un ristorante singolo o per un centro di ristorazione con più punti vendita.
Versione del 23/12/2026, da rileggere. Versione francese: `tracabilite_guide.md`. L'allegato A descrive un caso
concreto (Les Tournels), l'allegato B i parametri da fissare nel PMS e dove si impostano.

> **Stato delle funzioni.** Le parti segnate **[oggi]** funzionano quando le PR di dicembre 2026 sono in linea
> (cookOps #102–#108, traccia #25); quelle segnate **[in arrivo]** sono previste dal piano di lavoro
> (`tracciabilita_piano.md`) e non sono ancora nelle app.
>
> **Non è un PMS.** Elenchi, durate, soglie e temperature citati qui sono **parametri da fissare nel Plan
> de Maîtrise Sanitaire** dell'esercizio, sulla base del GBPH applicabile e dell'analisi dei rischi.
> Dove la guida indica un valore, è un esempio da confermare.

## 1. A cosa serve

In caso di **richiamo** di un lotto, di **reclamo** o di **intossicazione**, o durante un **controllo**,
l'esercizio deve poter ricostruire in pochi minuti:

- **da chi** ha ricevuto un prodotto, quando, con quale lotto e con quali documenti;
- **dove** è andato (punto vendita, preparazioni) e **in quale periodo** poteva essere in uso;
- che cosa ne è stato fatto (usato, trasformato, eliminato, restituito).

Non si pretende di collegare ogni singolo piatto a un lotto: si ricostruiscono le **finestre di possibile
utilizzo**. In caso di dubbio si include, non si esclude.

## 2. Principi

1. **Tutte le derrate** sono tracciate dai documenti (bolle di consegna, fatture: fornitore, prodotto,
   quantità, date, riferimenti). I **prodotti sensibili** hanno in più una tracciabilità rafforzata per lotto.
2. **Una foto per lotto al ricevimento**, leggibile; più immagini se l'etichetta non sta in una.
3. Il **lotto di origine** segue il prodotto attraverso le etichette interne e le trasformazioni; nei centri
   multisito l'etichetta dice anche **in quale punto vendita** il lotto è stato usato.
4. **Si registra ciò che si osserva.** Il registro distingue ciò che è stato visto (foto, etichetta, conferma)
   da ciò che è dedotto (prodotto riconosciuto, periodo di probabile utilizzo). Un'etichetta stampata non
   prova da sola l'utilizzo.
5. **Nessuna correzione silenziosa**: ogni correzione indica chi, quando, prima/dopo e perché.
6. **Rotazione FEFO**: si usa prima ciò che scade prima; a parità di scadenza, il più vecchio (FIFO).
7. **Semplice in cucina, completo nel registro**: un gesto al ricevimento, un tocco all'etichetta interna;
   i controlli li fa il responsabile.

Ruoli delle app: **Traccia** sul telefono/tablet in cucina e al ricevimento (foto, etichette, controlli);
**CookOps** per registro, supervisione, documenti e richiami; **Fiches Recettes** per ricette, ingredienti e
processi.

## 3. Quali prodotti (da configurare)

L'elenco dei **prodotti sensibili** è un parametro dell'esercizio, motivato dall'analisi dei rischi. In CookOps
si sceglie per **categoria d'acquisto** (Traçabilité › Contrôle des réceptions; predefinite: carni, pesce,
latticini freschi) e, prodotto per prodotto, con il segno **«traçabilité»** del prodotto fornitore **[oggi]**.
Base suggerita:

- pesce, crostacei, molluschi (i **molluschi bivalvi vivi** hanno regole proprie, sezione 8);
- carni e pollame, comprese le carni macinate;
- latticini freschi, uova, formaggi a latte crudo;
- gli stessi prodotti **surgelati** (i surgelati mescolano pesce e patatine: meglio segnarli uno per uno; a Les Tournels solo carni e pesce surgelati);
- tutto ciò che l'esercizio **congela** o **sottovuota** in proprio;
- se pertinenti: vegetali pronti al consumo (IV gamma), germogli, preparazioni refrigerate acquistate.

Per gli altri prodotti (scatolame, secco, ortofrutta non pronta, pane…) bastano i documenti.

## 4. I momenti e chi li fa

| Momento | Chi | Cosa | Dove |
|---|---|---|---|
| Ricevimento | addetto al ricevimento | controllo, foto della bolla, foto di ogni lotto sensibile, decontaminazione | Traccia › Réception **[oggi]** |
| Controllo del ricevimento | responsabile | bolle ↔ lotti: foto mancanti e altre eccezioni | CookOps › Traçabilité › Contrôle des réceptions **[oggi]** |
| Distribuzione ai punti (multisito) | magazzino centrale | nessuna registrazione in più: il punto risulta dall'etichetta | — |
| Apertura, sottovuoto, congelazione, decongelazione | cuoco | etichetta interna con lotto di origine | Traccia › Étiquettes **[oggi]** |
| Fine del ciclo di congelazione | cuoco | temperatura al cuore | Traccia › Étiquettes **[oggi]** |
| Fine lotto, eliminazione | cuoco / responsabile | «ultimi pezzi», «terminato» | Traccia / CookOps **[oggi]** |
| Controllo quotidiano, richiami | responsabile | registro, anomalie, richiamo, esportazione | CookOps › Traçabilité › Registre des lots **[oggi]** |

---

## 5. Al ricevimento

Per ogni consegna, **in quest'ordine**, da **Traccia › Réception** **[oggi]**:

1. **Controllo**: conformità alla bolla, integrità degli imballi, date, **temperature** dei prodotti
   refrigerati e surgelati, secondo il PMS. Un problema (temperatura fuori norma, imballo rotto, prodotto
   rifiutato) si registra come **non conformità** (oggi in CookOps › HACCP; dalla schermata del ricevimento
   **[in arrivo]**).
2. **Foto della bolla** di consegna (tutte le pagine): diventa un documento degli Acquisti di CookOps, letto
   come un documento caricato in ufficio.
3. **Foto delle etichette** dei prodotti sensibili, **una per lotto**. Devono leggersi **prodotto**, **lotto**,
   **data** (DLC «à consommer jusqu'au» o DDM «de préférence avant»), **fornitore** e, se presente, il **bollo
   sanitario** (ovale «FR xx.xxx.xxx CE»). Foto nitida, etichetta intera, senza riflessi; più foto se serve.
   Le foto della stessa sessione sono collegate a quella consegna.
4. **Decontaminazione** del fresco (togliere cartoni e imballi esterni) **dopo** le foto: spesso il lotto è
   scritto solo sul cartone.
5. Rimessa a temperatura (celle, freezer).

Senza rete le foto restano nel telefono e partono da sole quando la rete torna, **con l'ora in cui sono state
scattate** **[oggi]**.

Il lotto esiste subito; la lettura dell'app riempie fornitore, lotto, data, tipo di data (DLC/DDM), peso, bollo
e, se lo riconosce, il prodotto. Ciò che manca resta **«da verificare»** **[oggi]**.

- **Più colli con lo stesso numero di lotto**: una foto sola.
- **Stesso prodotto, lotti diversi**: una foto per lotto.
- **Nel dubbio** (lotto non visibile senza aprire): una foto per collo. Due foto dello stesso lotto (stesso
  numero, data e fornitore) danno un solo lotto con due foto **[oggi]**.
- **Surgelati**: foto dell'**esterno del cartone**, nessuna decontaminazione; controllo della temperatura e
  rimessa in freezer senza attese.
- **Molluschi vivi**: foto dell'etichetta sanitaria **e** conservazione dell'originale (sezione 8).
- **Fattura**: arriva spesso dopo (settimanale, mensile); si carica negli Acquisti come oggi e si collega alla
  bolla.

**Lotto non leggibile o assente sull'etichetta**: se il prodotto è identificabile (fornitore, prodotto,
data, documento), la foto di ciò che c'è crea comunque il lotto, segnato «da verificare»; il responsabile lo
completa. Se **provenienza o identità non sono verificabili**, il prodotto si **isola** (non si usa): in
CookOps il lotto si **blocca** **[oggi]**.

## 6. Distribuzione ai punti vendita (centri multisito)

Se tutta la merce arriva in un **ricevimento centrale** e viene poi distribuita ai punti vendita:

- In CookOps › Traçabilité › **Approvisionnement des points de vente** si indica, per ogni punto, **da quali
  siti è rifornito** (il ricevimento centrale; una cucina che prepara per gli altri) **[oggi]**.
- **Tutti i lotti nascono al ricevimento centrale** (sezione 5). I punti vendita non fotografano la merce che
  ricevono dal centrale.
- **La distribuzione non si registra a parte.** Il punto vendita risulta dall'**etichetta interna**: quando
  un cuoco stampa un'etichetta nel suo punto con un lotto di origine, il registro sa che quel lotto è stato
  usato **lì, da quel momento** **[oggi]**.
- Ogni punto vede alle proprie etichette i **lotti dei siti che lo riforniscono**, con il nome del sito
  **[oggi]**.
- Un lotto può essere usato in più punti; **«ultimi pezzi»** in un punto vale per quel punto, **«terminato»**
  vale ovunque.
- **Prodotti sensibili usati in un punto senza etichetta interna**: il registro non sa dove sono andati;
  in caso di richiamo si considerano **tutti i punti** riforniti da quel sito (il registro li mostra come
  «possibili»). Se succede spesso, conviene prevedere per quei prodotti un'etichetta («Ouvert») al punto.

**Preparazioni di una cucina per altri punti vendita.** Se una cucina prepara prodotti destinati ad altri
punti (es. una cucina principale che rifornisce snack o bar):

- l'etichetta si stampa **nella cucina che prepara**, con i lotti di origine; il prodotto riceve il **lotto
  interno** di quella cucina **[oggi]**;
- la cucina dev'essere indicata tra i siti che riforniscono il punto (sopra);
- alla stampa si potrà indicare la **destinazione** (il punto vendita): il server la registra già, la scelta
  sul telefono è **[in arrivo]**;
- se il punto che riceve fa a sua volta un'etichetta (es. «Décongelé»), sceglie come origine il lotto
  interno della cucina che ha preparato **[oggi]**;
- senza destinazione né etichetta al punto, in caso di richiamo si considerano tutti i punti riforniti da
  quella cucina.

Per un ristorante singolo questa sezione non si applica: un solo sito, nessun rifornimento da configurare.

## 7. All'utilizzo — etichette interne

Le etichette interne si fanno da **Traccia › Étiquettes** **[oggi]**. Per i prodotti sensibili l'etichetta
porta il **lotto di origine**:

1. Scegli il modello (es. «Sous vide», «Ouvert», «Congelé», «Décongelé»).
2. Traccia propone i **lotti disponibili** (nei centri multisito: anche quelli dei siti che riforniscono il
   punto), in ordine **FEFO**; se il modello è legato a un prodotto, il primo è **già selezionato**.
   - **Controlla che sia il lotto che hai in mano** e conferma. È un altro? Toglilo e tocca quello giusto.
   - Più prodotti sensibili nella stessa preparazione (es. terrina): selezionali tutti.
   - Stai prendendo gli **ultimi pezzi** di un lotto in questo punto? Tocca **«Derniers morceaux ici»**.
3. L'etichetta stampata riporta l'origine («Origine : …»).

Dopo la stampa Traccia può mostrare un **avviso**: «lotto più vecchio ancora aperto per questo prodotto»
(verifica che non ne resti prima di aprire il nuovo) o «DDM superata».

**Il lotto non c'è nell'elenco** (foto dimenticata al ricevimento): non stampare senza lotto. Per un prodotto
tracciato (modello legato a un prodotto sensibile) **Traccia rifiuta** l'etichetta senza lotto **[oggi]**.
Se il prodotto è identificabile, fai **ora** la foto della sua etichetta da Réception (diventa un lotto) e
continua; altrimenti **isola** il prodotto e avvisa il responsabile.

**Etichetta fatta dopo** (registro cartaceo, etichetta a mano, telefono senza rete): scegli l'ora reale di
preparazione (fino a 7 giorni prima) e scrivi il motivo; il registro conserva l'ora originale e quella
d'inserimento **[oggi]**.

### Date limite

- **DLC superata**: il lotto **non viene proposto e non si può usare** **[oggi]**. Il prodotto si isola,
  si elimina e si registra la non conformità.
- **DLC letta male** dall'app (succede): solo il responsabile la **corregge** in CookOps (Registre des lots ›
  lotto › Corriger la date), con il motivo e la prova; la correzione resta nello storico **[oggi]**. Non
  esiste un modo per «forzare» l'uso.
- **DDM superata** (molti surgelati, prodotti secchi): il lotto resta proposto con l'avviso «DDM dépassée»;
  si verificano integrità e conservazione prima dell'uso. Non è una DLC **[oggi]**.
- **Data assente**: il lotto è «da verificare»; il responsabile la completa.

### Fine del lotto

- Quando un lotto è finito nel tuo punto, tocca **«Derniers morceaux ici»** all'ultima etichetta.
- Quando non ne resta **da nessuna parte**: **«Lot terminé partout»** (due tocchi) in Traccia, o «Terminé» in
  CookOps **[oggi]**.
- Usare un lotto più recente **non** chiude da solo il precedente: l'app avvisa e chiede di **verificare**.
- In CookOps l'esito si sceglie tra **consumato**, **eliminato**, **restituito**; un lotto chiuso per errore
  si riapre con un motivo **[oggi]**.

### Congelazione in proprio (abbattitore / cella di surgelazione)

Secondo la procedura validata nel PMS:

1. Prodotto adatto alla congelazione (fresco, ben entro la DLC).
2. Stampa l'etichetta **«Congelé»** con il lotto di origine all'ingresso in abbattitore: il ciclo si **apre**
   all'ora indicata; l'etichetta riceve un **lotto interno** collegato al lotto di origine **[oggi]**.
3. A fine ciclo, misura la **temperatura al cuore** e scrivila in Traccia › Étiquettes › «Congélations en
   cours» (o in CookOps › Traçabilité › Registre congélation et décongélation) **[oggi]**.
4. Temperatura (o durata, se il PMS la fissa) fuori soglia: si apre una **non conformità** sui lotti, con
   l'azione immediata scritta dal cuoco **[oggi]**.

### Decongelazione

Stampa l'etichetta **«Décongelé»** scegliendo il lotto congelato (interno o del fornitore) e la **modalità**
(chambre froide, cuisson directe, autre); la nuova data limite è quella del modello, validata nel PMS
**[oggi]**.

## 8. Molluschi bivalvi vivi

- Si **conserva l'etichetta sanitaria originale** di ogni sacco o cassetta per almeno **60 giorni** (reg.
  CE 853/2004, all. III, sez. VII, cap. VII; per prudenza dalla **fine del sacco**). La foto del ricevimento
  è una prova in più, **non sostituisce** l'originale.
- A fine sacco, segna **«terminato»** (obbligatorio). Il registro riconosce i molluschi dal nome (parole
  configurabili: huître, palourde, praire…) o da un segno sul lotto, e indica **fino a quando conservare
  l'etichetta**; il filtro «Étiquettes à garder» li elenca **[oggi]**. Avviso per i sacchi ancora aperti dopo
  qualche giorno **[in arrivo]**.

## 9. Controllo — il responsabile

In **CookOps › Traçabilité**:

- **Contrôle des réceptions** **[oggi]**, consegna per consegna: le righe sensibili della bolla sono collegate
  **in automatico** ai lotti fotografati; restano da guardare solo le eccezioni:
  - **foto mancante** (riga sensibile senza lotto): recuperare la foto se il prodotto è ancora in stock,
    altrimenti non conformità;
  - **foto senza riga** (documento mancante o prodotto non riconosciuto): verificare;
  - **collegamento da confermare** (es. due righe dello stesso prodotto, un lotto): un tocco.
- **Registre des lots** **[oggi]**: ricerca per lotto, fornitore, **bollo**, prodotto; filtri per periodo, punto
  vendita e stato (in corso, terminati, bloccati, da verificare, etichette da conservare). Per ogni lotto, dati
  **osservati** (etichetta) e **dedotti** (prodotto, punti) distinti, foto, storico delle correzioni,
  «da conservare fino al». **Esportazione CSV** per un controllo.
- **Richiamo** **[oggi]**: un clic sul lotto mostra lotti d'origine, lotti prodotti (sottovuoto, congelati…),
  **punti vendita con il periodo** (osservato) e punti **possibili** senza etichetta, preparazioni, non
  conformità. «Rappel» **blocca** il lotto e quelli prodotti e apre una **non conformità** con la gravità
  (minore, maggiore, critica). Poi: valutazione, comunicazioni dovute (autorità, clienti se necessario), esito
  documentato nella non conformità.
- **«Lots en cours un jour donné»** **[oggi]** per un'indagine o un reclamo: lotti etichettati quel giorno
  (osservato) o aperti e nella data (dedotto).
- **Registre congélation et décongélation** **[oggi]**: cicli, temperature, fuori soglia.
- **Non conformità** (CookOps › HACCP): azione, causa, correzione, verifica, chiusura **[oggi]**; gravità e
  lotti oggi si fissano con il richiamo, sulla scheda **[in arrivo]** (migrazione da approvare).
- **Ogni giorno**: dati da verificare (letture incerte, foto illeggibili da rifare), lotti da chiudere, non
  conformità aperte.
- **Prova di richiamo mensile** (consigliata): scegliere un lotto e ricostruirne il percorso; obiettivo
  interno cinque minuti.

## 10. Senza rete o senza app

- **Rete assente**: Traccia conserva foto ed etichette e le invia quando la rete torna, con l'ora originale
  **[oggi]**.
- **App inutilizzabile** (guasto): **registro cartaceo** del ricevimento, **etichette manuali** con lotto di
  origine scritto a mano, foto con il telefono da caricare dopo. Appena possibile si riportano i dati nelle app
  **con la data e l'ora originali** e il motivo (sezione 7) **[oggi]**.

## 11. Conservazione dei dati e accessi

- Il registro indica per ogni lotto **«da conservare fino al»**: data del lotto + N mesi, o ricevimento + M mesi
  senza data (impostazione dell'organizzazione; predefiniti 6 e 60 mesi, **da verificare nel PMS** con il
  consulente). Mai prima dei 60 giorni dei molluschi vivi **[oggi]**.
- **Nulla viene cancellato automaticamente.** L'archivio è l'esportazione CSV del registro (e i report lotti
  PDF/CSV) più le copie di sicurezza del database (`backup_restore.md`).
- Accessi: correggere una data, bloccare, riaprire, avviare un richiamo spetta al **responsabile** (ruoli
  admin, manager, chef); «terminato» e «ultimi pezzi» anche al cuoco.

## 12. Riferimenti da verificare sui testi in vigore

- GBPH del ristoratore (Ministère de l'Agriculture).
- Reg. CE 178/2002, artt. 18–19 (tracciabilità, ritiro e richiamo).
- Reg. CE 852/2004 (igiene, HACCP) e 853/2004 (prodotti di origine animale, molluschi).
- Reg. UE 931/2011 (informazioni di tracciabilità per alimenti di origine animale): verificarne il campo
  di applicazione per la ristorazione.
- Arrêté du 21 décembre 2009 e modifiche; instruction technique DGAL/SDSSA/2018-924 (flessibilità del PMS):
  verificarne la vigenza.
- Francia: indicazione dell'origine delle carni servite in ristorazione (décret 2002-1465 e modifiche).

---

## Allegato A — Configurazione: Les Tournels (stagione 2027)

| Parametro | Les Tournels |
|---|---|
| Ricevimento | **Centrale**, una persona (sostituta nei giorni di riposo) |
| Siti in CookOps | un **sito contabile centrale** (acquisti, documenti, foto dei lotti) e **quattro siti punto vendita** (etichette) |
| Punti vendita | ristorante-pizzeria, snack bar, lounge, crêperie-gelateria |
| Rifornimento (CookOps) | ogni punto rifornito dal sito centrale; i punti che ricevono preparazioni anche da **Jardin des Pins** |
| Distribuzione | dal magazzino centrale ai punti; il punto risulta dall'etichetta interna (sezione 6) |
| Preparazioni per altri punti | dalla cucina di **Jardin des Pins**: etichetta stampata a Jardin des Pins (sezione 6) |
| Etichette interne | stampate in cucina con Traccia, modelli programmati in CookOps |
| Congelazione in proprio | sì, con abbattitore; temperatura al cuore scritta in Traccia a fine ciclo |
| Metodo 2026 da abbandonare | foto al prelievo dallo stock centrale su un gruppo WhatsApp |
| Da definire nel PMS | elenco prodotti sensibili (verdure surgelate?), durate di conservazione, soglie e tempi dell'abbattitore, durate dei congelati |

## Allegato B — Parametri da fissare nel PMS e dove si impostano

| Parametro | Dove | Valore predefinito (esempio) |
|---|---|---|
| Categorie sensibili | Traçabilité › Contrôle des réceptions › categorie | carni, pesce, latticini freschi |
| Prodotti sensibili uno per uno | prodotto fornitore › «traçabilité» | — |
| Siti che riforniscono ogni punto | Traçabilité › Approvisionnement des points de vente | nessuno (ristorante singolo) |
| Durate dei modelli d'etichetta (aperto, sottovuoto, congelato, decongelato) | modelli d'etichetta in CookOps | per modello |
| Soglia di fine congelazione (temperatura al cuore, durata massima) | impostazione `traceability_freeze_limits` | ≤ −18 °C; durata non controllata |
| Parole dei molluschi vivi | impostazione `traceability_live_shellfish_keywords` | huître, palourde, praire, coque, moule vivante, bivalve |
| Conservazione del registro | impostazione `traceability_retention` | 6 mesi dopo la data; 60 mesi senza data |

Le impostazioni senza schermata si cambiano con `PATCH /api/v1/organization/settings` (ruolo admin); una
schermata è prevista con il resto della configurazione **[in arrivo]**.
