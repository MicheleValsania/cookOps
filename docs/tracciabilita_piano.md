# Tracciabilità delle derrate — piano di lavoro

Stato al 22/12/2026. Decisioni con lo chef del 21–22/12/2026, integrate con la revisione
«tracciabilita_revisione_GBPH» (22/12/2026). Documento di lavoro (italiano).
Procedura per gli utenti: `tracciabilita_guida.md` (generale, con il caso Les Tournels in allegato).

## 1. Obiettivo

Ricostruire in pochi minuti, per un lotto: fornitore e documenti, punti vendita raggiunti, preparazioni,
periodi di possibile utilizzo, esito. Valido per un ristorante singolo e per centri multisito.
Il collegamento è **lotto ↔ periodo e luogo di utilizzo**, non lotto ↔ piatto. In caso di dubbio si include.

Principio: **semplificare la raccolta senza diminuire l'affidabilità** (un gesto al ricevimento, un tocco
all'etichetta interna; i controlli al responsabile).

## 2. Decisioni

| Tema | Decisione |
|---|---|
| Documenti | Tutte le derrate tracciate dai documenti (bolle **e** fatture; fornitore, prodotto, quantità, date, riferimenti). Non si presume che le fatture bastino: il registro collega bolla e lotto quando possibile. |
| Prodotti sensibili | **Elenco configurabile** per esercizio, motivato dall'analisi dei rischi (base: pesce/molluschi, carni, latticini freschi e uova, gli stessi surgelati, congelati/sottovuoto in proprio; se pertinenti IV gamma, germogli, preparazioni refrigerate). |
| Ricevimento | Sequenza: controllo (conformità, temperature) → **foto della bolla** → **foto delle etichette** dei sensibili (una per lotto) → decontaminazione (togliere i cartoni) del fresco. Surgelati: foto dell'esterno del cartone, nessuna decontaminazione. Non conformità registrate subito. Tutto da **Traccia**, inviato **a CookOps** (Drive solo come import occasionale). |
| Multisito | **Siti distinti: un sito di ricevimento e i siti punto vendita** (deciso il 22/12); un punto può essere rifornito da più siti (es. preparazioni di un'altra cucina). **Tutti i lotti passano dal ricevimento centrale.** Nessun trasferimento registrato: il punto vendita e il periodo di utilizzo risultano dalle **etichette interne** stampate nel punto. Ogni punto vede i lotti del centrale. Sensibili usati senza etichetta: in un richiamo si considerano tutti i punti che li ricevono. |
| Utilizzo | L'etichetta interna porta i lotti di origine (più lotti possibili), proposti in ordine **FEFO** (FIFO a parità di scadenza) tra quelli del ricevimento (centrale, nei multisito); l'operatore conferma il lotto fisico. |
| Fine lotto | **Nessuna chiusura automatica** per selezione di un lotto più recente: l'app chiede di verificare. Chiusura per conferma («ultimi pezzi», «terminato»), esiti distinti: consumato, eliminato, restituito. |
| DLC | Oltre DLC il lotto **è bloccato**: non proposto, non utilizzabile, nessun bypass. Correzione di una DLC letta male solo dal responsabile, con prova e storico. |
| DDM | Proposto con avviso; verifica di integrità e conservazione. Non equiparata alla DLC. |
| Lotto mancante | Identificabile → lotto **provvisorio** con prova, da regolarizzare. Identità/provenienza non verificabili → prodotto **isolato**. Non si stampa «senza lotto» per un prodotto sensibile. |
| Molluschi bivalvi vivi | Etichetta sanitaria **originale** conservata ≥ 60 giorni (853/2004, all. III, sez. VII, cap. VII), per prudenza dalla fine del sacco; la foto è prova aggiuntiva. «Terminato» obbligatorio. |
| Congelazione | Lotto interno collegato all'origine; prodotto, data, inizio/fine ciclo, temperatura al cuore, durata, conservazione; fuori norma → non conformità. |
| Decongelazione | Lotto congelato collegato; inizio, modalità, nuova data limite validata. |
| Dati | Osservati e dedotti distinti; storico di ogni correzione (chi, quando, fonte, prima/dopo, motivo). Nessuna quantità residua inventata. |
| Controllo del ricevimento | Sostituisce la riconciliazione manuale etichette ↔ fatture (pagina #96). Per ogni **consegna** (sito, fornitore, giorno): righe sensibili della bolla ↔ lotti fotografati, collegate **in automatico**; il responsabile vede solo le eccezioni: **foto mancante**, foto senza riga, abbinamento dubbio. La fattura si collega dopo, tramite la bolla. |
| Continuità | Procedura cartacea/offline e reinserimento con data originale. |

Parametri da fissare nel PMS di ogni esercizio (non nel codice): elenco sensibili, durate di conservazione,
soglie e tempi di congelazione, durate dei congelati e dei decongelati.

## 3. Cosa esiste già (verificato nel codice il 21–22/12/2026)

- **Traccia**: nessuna funzione per fotografare una bolla (le bolle si caricano oggi da CookOps › Acquisti).
- **Traccia › Capture** (`traccia/mobile/src/screens/CaptureScreen.tsx`) → `CaptureLabelView`
  (`backend/apps/traccia/views.py`): foto caricata **su Drive**, `Asset` senza lotto.
- **Import Drive** (`DriveAssetImportView`, `services/drive_importer.py`): fino a 80 foto lette dall'AI dentro
  la richiesta → oltre i 120 s di gunicorn (log Railway 21/12 22:21, «WORKER TIMEOUT»). Non funziona.
- **Lettura AI** (`services/claude_extractor.py`): prodotto, fornitore, lotto, DLC, produzione, conservazione,
  allergeni, peso. **Mancano**: bollo sanitario, paese d'origine, zona FAO / metodo, tipo di data (DLC/DDM),
  categoria, livello di certezza per campo.
- **Lotti** (`traccia.models.Lot`): `DRAFT` → validato → `ACTIVE`, `TRANSFORMED`, `CONSUMED`, `DISCARDED`;
  `origin_lots`; **un lotto appartiene a un solo sito**. Traccia propone solo lotti `ACTIVE`.
  La creazione unisce già un lotto con lo stesso numero del fornitore (`views.py`, ~riga 1110).
- **Etichette** (#84, #85, #93): tipi `VACUUM`, `FREEZE`, `THAW`, `OPENING`, `TAKEAWAY`; lotto di produzione
  collegato alle origini; origini stampate (browser e ZPL). **La stampa rifiuta un lotto di origine di un altro
  sito** (`traccia/labels.py`, `origin_lot_other_site`).
- **Traccia › Etichette** (`LabelsScreen.tsx`): più lotti di origine (`origin_lot_ids`), facoltativi; coda persistente
  senza rete. Con cookOps #99 e traccia #23: lotti caricati subito in ordine FEFO, scaduti esclusi e rifiutati alla
  stampa, primo lotto proposto se il modello è legato a un prodotto.
- **Non conformità** (`NonConformityWorkspace`), **registro etichette**, report lotti CSV/PDF
  (`LotReportCsvView`, `LotReportPdfView`).
- Esistono **due modelli `Lot`** (`apps/traccia`, `apps/inventory`) e `StockPoint` / `InventorySector`.

## 4. Passi

### 0. Matrice requisiti (prima di scrivere codice)
- **Fatta il 22/12/2026: `tracciabilita_matrice.md`** (scoperte, matrice per area, mappatura degli stati,
  ordine dei primi lavori).
- **Modello multisito — deciso il 22/12/2026**: `Site` distinti. Un **sito di ricevimento** (a Les Tournels
  il sito contabile centrale: acquisti, documenti, foto dei lotti) e i **siti punto vendita** (etichette).
  Conseguenze da progettare (migrazione da approvare):
  - ogni punto vendita indica i siti da cui è **rifornito** — **più di uno**: relazione «rifornito da»
    tra `Site` della stessa organizzazione (molti-a-molti). A Les Tournels: tutti i punti riforniti dal sito
    centrale (merce acquistata); i punti che ricevono preparazioni anche da **Jardin des Pins** (eccezione
    del 22/12: dalla sua cucina escono prodotti lavorati per gli altri punti, etichettati a Jardin des Pins);
  - `origin_lot_other_site` (`traccia/labels.py`): ammettere un lotto di origine del proprio sito **o di un
    sito che lo rifornisce**; sempre rifiutato tra organizzazioni o da siti non collegati;
  - ricerca dei lotti in Traccia (`ActiveLotSearchView`, oggi per `site_code`): lotti del punto + dei siti
    che lo riforniscono;
  - **destinazione facoltativa** all'etichetta di un prodotto lavorato (es. a Jardin des Pins): scelta tra i
    siti riforniti da quello che stampa; registrata come dato osservato. In assenza di destinazione e di
    etichetta al punto, nel richiamo si considerano tutti i punti riforniti da quel sito;
  - il lotto di produzione (sottovuoto, congelato) nasce nel **punto vendita** dove si stampa l'etichetta;
  - il registro mostra per ogni lotto del centrale i punti vendita che l'hanno usato.
  Un ristorante singolo resta un solo sito, senza `supplied_by`.
- Mappare gli stati richiesti su `LotStatus` esistente (aggiungere al massimo «da verificare» e «bloccato»),
  senza duplicare entità; chiarire il ruolo di `inventory.Lot`.
- Verificare isolamento multi-tenant e autorizzazioni (chi corregge una DLC, chi chiude un lotto).

### 1. Ricevimento da Traccia: bolla ed etichette
- **Nuova funzione in Traccia: foto della bolla** → documento `goods_receipt` negli Acquisti del sito di
  ricevimento (stesso percorso dei documenti caricati in CookOps: lettura AI, revisione, registrazione).
  Più pagine per bolla. Verificare che la lettura delle bolle accetti foto (non solo PDF).
- Le foto delle etichette fatte subito dopo la bolla sono raggruppate nella stessa **consegna** (stesso sito,
  pochi minuti; fornitore confermato dalla lettura).
- Non conformità del ricevimento (temperatura, imballo, rifiuto) dalla stessa schermata.
- Capture → CookOps (senza Drive): documento + lotto subito, con foto, sito, autore, ora.
- Lettura AI **in background**; campi incerti «da verificare»; schema esteso (sezione 3).
- Due foto dello stesso lotto → un lotto con due foto.
- Lotto provvisorio (identificabile, dati incompleti) e prodotto isolato.
- Test: foto → lotto proponibile in < 1 min; foto illeggibile; due foto stesso lotto; origine sconosciuta.
- **Stato.** Backend fatto (`apps/traccia/reception.py`, senza migrazione):
  - `POST /api/traccia/reception/delivery-notes` (pagine → un PDF `goods_receipt`) e `POST /api/traccia/reception/labels`
    (foto → documento `label_capture` + lotto `DRAFT` subito, con codice interno); `GET /api/traccia/reception/delivery`
    per il riepilogo della consegna;
  - consegna = `delivery_id` scelto dal telefono; reinvio dalla coda riconosciuto (`client_ref`);
  - lettura in background (2 thread), ripresa dal cron orario (`read_reception_documents`); dopo la lettura il lotto
    è `ACTIVE` con fornitore, lotto, DLC, peso e prodotto (solo se un unico prodotto dei modelli d'etichetta
    corrisponde); `to_check` elenca lotto o DLC mancanti; lettura fallita → resta `DRAFT`;
  - due foto dello stesso lotto (stesso numero, DLC e fornitore) → un lotto con due foto;
  - la convalida in ufficio aggiorna lo stesso lotto.
  Restano: schermata in Traccia (coda persistente su file), non conformità del ricevimento, isolamento (`BLOCKED`,
  migrazione da approvare).

### 2. Controllo del ricevimento (sostituisce la pagina di riconciliazione)
- Vista per consegna: righe della bolla (categorie di prodotto degli Acquisti, #90: quelle sensibili secondo
  l'elenco configurato) ↔ lotti fotografati.
- Collegamento **automatico** riga ↔ lotto: fornitore, prodotto, numero di lotto se presente in bolla, peso/
  quantità; riusa la logica di confronto di `lib/reconciliation.ts` / `lib/documents.ts` (#96, #97).
- Eccezioni per il responsabile: **riga sensibile senza foto** (foto da recuperare se il prodotto è ancora in
  stock, altrimenti non conformità), **foto senza riga** (documento mancante o prodotto non riconosciuto),
  **abbinamento dubbio** (conferma con un tocco). Correzioni nello storico.
- Fattura: collegata alla bolla quando arriva (spesso settimanale o mensile), non alle foto.
- Rimozione della vecchia pagina `#traceability-reconciliation`, dei pulsanti «Ouvrir le rapprochement», delle
  decisioni di riconciliazione e delle colonne del Report che le leggono, quando la nuova vista è in uso.
  Non riguarda «Rapprochements» bolle ↔ fatture degli Acquisti.
- Test: consegna completa; riga sensibile senza foto; foto senza riga; due righe dello stesso prodotto e un
  lotto; fattura arrivata dopo.
- **Stato.** Fatto senza migrazione (`apps/traccia/reception_check.py`, vista «Contrôle des réceptions» in
  Traçabilité):
  - consegna = `delivery_id` del telefono; bolla registrata altrimenti = consegna a sé; lotti fotografati fuori
    consegna (import Drive) → bolla dello stesso giorno e fornitore;
  - righe sensibili = flag «traçabilité» del prodotto fornitore o categoria dell'impostazione
    `traceability_sensitive_categories` (predefinite: viande, poissons, BOF; modificabile dalla vista);
  - collegamento automatico: numero di lotto, prodotto tramite i modelli d'etichetta, nome (due parole in comune),
    DLC, peso; eccezioni: foto mancante, foto senza riga, collegamento da confermare, lotto incompleto, bolla
    mancante o non registrata; due righe dello stesso prodotto coperte da un lotto; fattura tramite la bolla;
  - decisioni sul lotto (`ai_payload.reception_check`) e sulla bolla (`GoodsReceipt.metadata.reception_check`),
    più `AuditLog`.
  Resta: togliere la vecchia pagina di riconciliazione, le sue decisioni e le colonne del Report, dopo la prova
  con dati reali.

### 3. Import Drive senza timeout
- Risposta immediata; lettura nella stessa coda del passo 1. Test: 80 foto.
- **Stato.** Fatto, senza migrazione:
  - `POST /api/v1/integration/drive-assets/import/` risponde subito (202, `batch_id`); lo scaricamento da Drive gira
    in background (`services/background.py`, un import per sito alla volta);
  - ogni foto entra nella coda di lettura del passo 1 (`metadata.auto_read`), ripresa dal cron orario
    `read_reception_documents`;
  - `GET /api/v1/integration/import-batches/<id>/`: stato, avanzamento, riepilogo o errore Drive; la pagina lo segue.
  Il comando `sync_drive_assets` (cron) resta com'era: lì nessuno aspetta.

### 4. Punti vendita dalle etichette (multisito)
- Nessun trasferimento registrato: il registro ricava punto e periodo di utilizzo dalle etichette interne
  (dalla prima all'ultima etichetta nel punto; per prudenza fino a «terminato» o DLC).
- I punti vedono i lotti del ricevimento centrale (secondo il modello scelto al passo 0).
- «Ultimi pezzi» vale per il punto; «terminato» globale al ricevimento centrale.
- Test: lotto usato in due punti; chiuso in uno solo; sensibile senza etichetta → tutti i punti nel richiamo.
- **Stato.** Fatto senza migrazione (`apps/traccia/supply.py`, `lot_usage.py`):
  - «rifornito da» in `Site.supplied_by` (M1), letto e scritto dall'impostazione `traceability_supply` ({punto: [siti]}),
    controllata (siti della stessa organizzazione, mai sé stesso); pannello «Rifornimento dei punti vendita» in
    Traçabilité. La relazione tra `Site` è `Site.supplied_by` (M1, 23/12/2026);
  - ricerca lotti di Traccia: lotti del punto + dei siti che lo riforniscono, con sito d'origine (`site_code`, `site_name`);
  - stampa (telefono e sessioni CookOps): lotto di origine del punto o di un sito che lo rifornisce, altrimenti
    `origin_lot_other_site`; destinazione facoltativa (`destination_site_code`, solo siti riforniti); «ultimi pezzi»
    (`last_pieces_lot_ids`, solo tra le origini) nel payload dell'etichetta;
  - `GET /api/v1/haccp/lots/<id>/usage/?site=`: punti osservati (prima/ultima etichetta, copie, lotti prodotti,
    «ultimi pezzi», destinazioni, fine dedotta) e punti possibili senza etichetta (tutti i punti riforniti).
  «Terminato» globale: passo 5.

### 5. Lotto di origine all'etichetta
- Modello legato a prodotto o categoria; proposta dei lotti del ricevimento, FEFO preselezionato, conferma.
- Più lotti di origine; «ultimi pezzi»; richiesta di verifica sul lotto più vecchio ancora aperto.
- DLC: filtro al momento della richiesta (data locale, come #94); oltre DLC non proponibile né selezionabile;
  correzione DLC dal responsabile con storico. DDM: avviso. DLC assente: lotto «da verificare».
- Lotto assente: foto immediata → provvisorio; altrimenti isolamento. Niente stampa senza lotto per i sensibili.
- Test: lotti sovrapposti; DLC errata da OCR; DLC realmente superata; DDM superata; multi-lotto.
- **Stato.** Backend fatto senza migrazione (`apps/traccia/lot_rules.py`, `lot_actions.py`; dati in `Lot.ai_payload`
  fino all'approvazione di M2, M3, M6 in `tracciabilita_migrazione.md`):
  - lettura AI: `date_kind` (DLC/DDM, solo se stampato; sconosciuto = DLC), bollo sanitario, paese, zona FAO, metodo;
  - DLC superata: rifiutata (come prima). DDM superata: proposta con `best_before_passed`, stampa con avviso.
    Lotto bloccato: mai proposto, `origin_lot_blocked` alla stampa;
  - avviso `older_lot_open` quando esiste un lotto dello stesso prodotto che viene prima (FEFO), ancora utilizzabile e
    senza «ultimi pezzi» nel punto; nessuna chiusura automatica;
  - prodotto tracciato (modello legato a un prodotto fornitore con flag o categoria sensibile) senza lotto:
    `origin_lot_required` (non per le sessioni solo pianificate in CookOps);
  - «terminato» globale: `POST /api/traccia/lots/<id>/close` (telefono) e `POST /api/v1/haccp/lots/<id>/close/`, esiti
    consumato / eliminato / restituito; riapertura con motivo (`/reopen/`);
  - correzione della data (`/date/`: data, tipo, motivo obbligatorio, prova) e blocco/sblocco (`/block/`) riservati al
    responsabile (admin, manager, chef); storico in `ai_payload.corrections` + `AuditLog`; DLC assente → `to_check`.
  Restano: schermate (Traccia: avvisi, «ultimi pezzi», «terminato»; CookOps: registro, passo 7).

### 6. Congelazione e decongelazione
- FREEZE: inizio/fine ciclo, temperatura al cuore (inserimento manuale), soglie dal PMS → non conformità.
- THAW: lotto congelato, inizio, modalità, data limite validata.
- Registro dei cicli. Test: congelazione e decongelazione, fuori soglia.
- **Stato.** Fatto senza migrazione (`apps/traccia/freeze.py`; ciclo in colonne di `LabelPrintJob` da M7, 23/12/2026):
  - etichetta FREEZE stampata → ciclo aperto all'ora di preparazione; fine ciclo con temperatura a cuore scritta a mano
    (telefono: `GET /api/traccia/labels/freeze-cycles`, `POST /api/traccia/labels/jobs/<id>/freeze-cycle`; CookOps:
    `POST /api/v1/haccp/freeze-cycles/<id>/`);
  - soglie dall'impostazione `traceability_freeze_limits` (predefinite: cuore ≤ −18 °C, durata non controllata);
    fuori soglia → non conformità sui lotti (prodotto e origini), con l'azione immediata;
  - etichetta THAW: inizio, modalità (frigorifero, cottura diretta, altro), lotti congelati d'origine, data limite
    (calcolata dal modello);
  - registro `GET /api/v1/haccp/freeze-cycles/` e pannello «Registre congélation et décongélation» in Traçabilité.
  Resta: schermata di fine ciclo in Traccia.

### 7. Registro, richiamo, non conformità
- Registro dei lotti (osservato / dedotto), ricerca per lotto, bollo, prodotto, fornitore, periodo, punto.
- Richiamo: punti, periodi, preparazioni; blocco; esito documentato. «Lotti in uso il giorno D».
- Non conformità: gravità, isolamento, azione, responsabile, verifica, chiusura.
- Storico delle correzioni. Esportazione PDF/CSV. Molluschi: scadenza dei 60 giorni.
- Test: richiamo con lotto usato in più punti e trasformato; ripristino da copia di sicurezza.
- **Stato.** Fatto senza migrazione (`apps/traccia/lot_register.py`, pagina «Registre des lots» in Traçabilité):
  - registro dei lotti della rete del sito (propri, dei siti che lo riforniscono e di quelli riforniti): osservato
    (fornitore, lotto, bollo, origine, zona FAO, prodotto in etichetta, quantità) e dedotto (prodotto, categoria, punti)
    separati; ricerca per lotto, fornitore, bollo, prodotto; filtri periodo, punto, stato; esportazione CSV;
  - richiamo (`GET /api/v1/haccp/lots/<id>/recall/`): lotti d'origine, lotti prodotti (a catena), punti osservati con
    periodo e punti possibili senza etichetta, preparazioni, non conformità collegate;
  - avvio del richiamo (`POST …/recall/`, responsabile): blocca il lotto e i lotti prodotti, apre una non conformità
    con gravità (minore, maggiore, critica) e l'elenco dei lotti (`metadata.lot_ids`, fino a M4);
  - «lotti in uso il giorno D» (`GET /api/v1/haccp/lots-in-use/`): etichettati quel giorno (osservato) o aperti e nella
    data (dedotto);
  - molluschi bivalvi vivi: parole dell'impostazione `traceability_live_shellfish_keywords` o segno sul lotto;
    «etichetta da conservare fino al» = fine del sacco (o data) + 60 giorni; filtro dedicato;
  - azioni sul lotto dalla pagina: terminato, riapertura, blocco, correzione della data, molluschi, richiamo.
  Il ripristino da copia di sicurezza è descritto in `backup_restore.md` (nessun codice nuovo).

### 8. Continuità e conservazione
- Inserimento differito con data/ora originali (registro cartaceo, etichette manuali).
- Durate di conservazione per categoria dalla configurazione; archiviazione; esportazione leggibile.
- **Stato.** Fatto senza migrazione:
  - ricevimento: il telefono invia `captured_at` (ora della foto, conservata nella coda senza rete); il lotto è
    ricevuto quel giorno, il documento porta `late_entry` e `entered_at`; un'ora futura o oltre 30 giorni non è
    accettata (resta in `captured_at_claimed`);
  - etichette: `produced_at` fino a 7 giorni prima (come prima) + `late_entry_reason`; oltre un'ora di ritardo o con
    motivo, il payload porta `late_entry` (ora d'inserimento, motivo);
  - conservazione: impostazione `traceability_retention` (mesi dopo la data del lotto, predefinito 6; mesi dopo il
    ricevimento senza data, predefinito 60 — **valori da verificare nel PMS**); il registro mostra «da conservare
    fino al» (mai prima dei 60 giorni dei molluschi vivi) e lo esporta nel CSV. Nessuna cancellazione automatica:
    l'archivio è l'esportazione CSV/PDF e la copia di sicurezza (`backup_restore.md`).
  Resta: invio di `captured_at` da Traccia (coda della schermata Ricevimento).

### 9. Guida e formazione
- Aggiornare `tracciabilita_guida.md` a ogni passo; versione francese; documentazione PMS.
- **Stato.** Guida aggiornata al 23/12/2026 (passi 1–8, segni [oggi] / [in arrivo]); versione francese
  `tracabilite_guide.md`; allegato B: parametri del PMS e dove si impostano. Resta: rilettura dello chef,
  formazione dell'addetto al ricevimento e dei cuochi prima della stagione.

Regola per tutti i passi: **nessuna modifica al database di produzione né migrazione senza approvazione**;
ogni PR descrive impatti e migrazioni.

## 5. Decisioni del 23/12/2026 (prima domande aperte)

| Tema | Decisione | Dove si applica |
|---|---|---|
| Correzione di una DLC | Proprietario, admin e manager (come nel codice), con prova e storico | nessuna modifica |
| «Terminato» dal telefono | Anche gli operatori (come nel codice); resta registrato chi l'ha fatto | nessuna modifica |
| Blocco e riapertura di un lotto | Proprietario, admin e manager (come nel codice) | nessuna modifica |
| Categorie sensibili (Les Tournels) | Carni, pesce e molluschi, latticini freschi e uova; dei **surgelati acquistati solo carni e pesce** (precisato il 24/12: niente patatine né verdure surgelate). Non sensibili: IV gamma e germogli, preparazioni refrigerate acquistate | `traceability_sensitive_categories` = `["viande", "poissons", "bof"]` (il predefinito, senza `surgeles`); i surgelati di carne e pesce segnati uno per uno «traçabilité» nella scheda del prodotto acquistato. Traçabilité › Paramètres de traçabilité |
| Congelazione in proprio | Da +10 °C a ≤ −18 °C al cuore **in 3 ore** (pratica dello chef, da scrivere nel PMS; nessuna fonte ufficiale trovata con una durata fissa: il GBPH rinvia alle prestazioni dell'attrezzatura) | `traceability_freeze_limits` = `{"core_temp_max_c": -18, "max_cycle_minutes": 180}`: Traçabilité › Paramètres de traçabilité |
| Conservazione del registro | Come nel codice: 6 mesi dopo la data, 60 mesi senza data | nessuna modifica |
| Riposo dell'addetto al ricevimento | **Un sostituto fisso**, formato, con il telefono di cucina e il suo PIN | squadra e PIN in CookOps › Équipe; formazione prima della stagione |

Attenzione: un prodotto è sensibile se la sua **categoria** in «Produits achetés» è tra quelle sensibili. Un
prodotto senza categoria non è controllato al ricevimento: assegnare le categorie (in blocco, #90) prima della
stagione.

## 6. Domande aperte
- Modello multisito: deciso (passo 0); resta da progettare la migrazione (M1).
- Durate dei modelli d'etichetta (aperto, sottovuoto, congelato, decongelato): da fissare nel PMS e nei modelli.
