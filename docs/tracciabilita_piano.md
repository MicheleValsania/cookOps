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
| Foto | Una foto leggibile **per lotto** al ricevimento, da Traccia (Capture) inviata **a CookOps** (Drive solo come import occasionale). |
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
| Riconciliazione etichette ↔ fatture | **Abbandonata** come lavoro manuale (pagina #96). Il collegamento ai documenti si fa da fornitore, data e bolla. |
| Continuità | Procedura cartacea/offline e reinserimento con data originale. |

Parametri da fissare nel PMS di ogni esercizio (non nel codice): elenco sensibili, durate di conservazione,
soglie e tempi di congelazione, durate dei congelati e dei decongelati.

## 3. Cosa esiste già (verificato nel codice il 21–22/12/2026)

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
- **Traccia › Etichette** (`LabelsScreen.tsx`): un lotto di origine, facoltativo, ricerca digitata.
- **Non conformità** (`NonConformityWorkspace`), **registro etichette**, report lotti CSV/PDF
  (`LotReportCsvView`, `LotReportPdfView`).
- Esistono **due modelli `Lot`** (`apps/traccia`, `apps/inventory`) e `StockPoint` / `InventorySector`.

## 4. Passi

### 0. Matrice requisiti (prima di scrivere codice)
- Per ogni requisito della sezione 2: implementazione attuale (Traccia, CookOps, Fiches), lacuna, test.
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

### 1. La foto crea il lotto subito
- Capture → CookOps (senza Drive): documento + lotto subito, con foto, sito, autore, ora.
- Lettura AI **in background**; campi incerti «da verificare»; schema esteso (sezione 3).
- Due foto dello stesso lotto → un lotto con due foto.
- Lotto provvisorio (identificabile, dati incompleti) e prodotto isolato.
- Test: foto → lotto proponibile in < 1 min; foto illeggibile; due foto stesso lotto; origine sconosciuta.

### 2. Import Drive senza timeout
- Risposta immediata; lettura nella stessa coda del passo 1. Test: 80 foto.

### 3. Punti vendita dalle etichette (multisito)
- Nessun trasferimento registrato: il registro ricava punto e periodo di utilizzo dalle etichette interne
  (dalla prima all'ultima etichetta nel punto; per prudenza fino a «terminato» o DLC).
- I punti vedono i lotti del ricevimento centrale (secondo il modello scelto al passo 0).
- «Ultimi pezzi» vale per il punto; «terminato» globale al ricevimento centrale.
- Test: lotto usato in due punti; chiuso in uno solo; sensibile senza etichetta → tutti i punti nel richiamo.

### 4. Lotto di origine all'etichetta
- Modello legato a prodotto o categoria; proposta dei lotti del ricevimento, FEFO preselezionato, conferma.
- Più lotti di origine; «ultimi pezzi»; richiesta di verifica sul lotto più vecchio ancora aperto.
- DLC: filtro al momento della richiesta (data locale, come #94); oltre DLC non proponibile né selezionabile;
  correzione DLC dal responsabile con storico. DDM: avviso. DLC assente: lotto «da verificare».
- Lotto assente: foto immediata → provvisorio; altrimenti isolamento. Niente stampa senza lotto per i sensibili.
- Test: lotti sovrapposti; DLC errata da OCR; DLC realmente superata; DDM superata; multi-lotto.

### 5. Congelazione e decongelazione
- FREEZE: inizio/fine ciclo, temperatura al cuore (inserimento manuale), soglie dal PMS → non conformità.
- THAW: lotto congelato, inizio, modalità, data limite validata.
- Registro dei cicli. Test: congelazione e decongelazione, fuori soglia.

### 6. Registro, richiamo, non conformità
- Registro dei lotti (osservato / dedotto), ricerca per lotto, bollo, prodotto, fornitore, periodo, punto.
- Richiamo: punti, periodi, preparazioni; blocco; esito documentato. «Lotti in uso il giorno D».
- Non conformità: gravità, isolamento, azione, responsabile, verifica, chiusura.
- Storico delle correzioni. Esportazione PDF/CSV. Molluschi: scadenza dei 60 giorni.
- Test: richiamo con lotto usato in più punti e trasformato; ripristino da copia di sicurezza.

### 7. Continuità e conservazione
- Inserimento differito con data/ora originali (registro cartaceo, etichette manuali).
- Durate di conservazione per categoria dalla configurazione; archiviazione; esportazione leggibile.

### 8. Togliere la riconciliazione etichette ↔ fatture
- Pagina `#traceability-reconciliation`, «Ouvrir le rapprochement», decisioni di riconciliazione e colonne del
  Report che le leggono. Non riguarda «Rapprochements» bolle ↔ fatture degli Acquisti.

### 9. Guida e formazione
- Aggiornare `tracciabilita_guida.md` a ogni passo; versione francese; documentazione PMS.

Regola per tutti i passi: **nessuna modifica al database di produzione né migrazione senza approvazione**;
ogni PR descrive impatti e migrazioni.

## 5. Domande aperte
- Modello multisito: deciso (passo 0); resta da progettare la migrazione.
- Parametri PMS: elenco sensibili, conservazione, congelazione/decongelazione.
- Chi può correggere una DLC o chiudere un lotto (ruoli).
- Giorni di riposo dell'addetto al ricevimento: accessi e telefono.
