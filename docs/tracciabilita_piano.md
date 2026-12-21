# Tracciabilità dei prodotti sensibili — piano di lavoro

Stato al 22/12/2026. Decisioni prese con lo chef il 21–22/12/2026. Documento di lavoro (italiano).
La procedura per la cucina è in `tracciabilita_guida.md`.

## 1. Obiettivo

Poter rispondere in pochi minuti, per un prodotto sensibile, a tre domande:

1. **Richiamo** (RappelConso, fornitore, DDPP): «abbiamo ricevuto il lotto X? quando, da chi? dove è finito?»
2. **Indagine** (intossicazione, reclamo): «quali lotti erano in uso il giorno D?»
3. **Controllo**: mostrare il registro dei lotti, le foto delle etichette, le date.

Non si cerca il collegamento piatto ↔ lotto: in ristorante non è realistico e non è richiesto.
Il collegamento è **lotto ↔ periodo di utilizzo**, dato dalle etichette interne.

## 2. Decisioni

| Tema | Decisione |
|---|---|
| Perimetro | Pesce, crostacei, molluschi; carni e pollame (anche macinate); latticini freschi, uova, formaggi a latte crudo; gli stessi prodotti surgelati; i prodotti congelati in casa. Il resto è coperto dalle fatture. Verdure surgelate: facoltative. |
| Foto | **Al ricevimento**, da Traccia (Capture), una sola persona. Non più al prelievo né su WhatsApp. |
| Canale | Traccia → **CookOps direttamente**. Drive resta solo come import occasionale (foto fatte fuori da Traccia). |
| Utilizzo | L'**etichetta interna** (apertura, sottovuoto, congelazione, decongelazione) porta il lotto di origine, proposto da Traccia (il più vecchio aperto preselezionato, FIFO). |
| Congelazione in casa | L'etichetta FREEZE crea un **lotto interno** e registra la **temperatura di fine ciclo** dell'abbattitore, annotata a mano. Fuori norma → non conformità. |
| Riconciliazione etichette ↔ fatture | **Si abbandona.** Il «passo indietro» (fornitore) è già coperto dalle fatture in Acquisti; il collegamento al fornitore si fa dal nome letto sull'etichetta. |
| Molluschi vivi | Data «terminato» obbligatoria: l'etichetta sanitaria va tenuta 60 giorni dopo. |
| Fine di un lotto | Non obbligatoria (tranne molluschi). Il periodo di utilizzo si chiude al primo di: «terminato» (casella facoltativa «ultimi pezzi» alla stampa), lotto più recente dello stesso prodotto scelto (FIFO), DLC. Un lotto aperto troppo a lungo è l'errore nella direzione sicura. |
| Lotti scaduti | Non più proposti dal giorno dopo la DLC (ora di Parigi); visibili da «altri lotti» con avviso; usati comunque → non conformità. DDM: sempre proposti, con avviso dopo la data (salvo regola diversa del PMS). |

Da confermare nel PMS (non verificato su testo in questa sessione): durata di conservazione dei dati per le
altre categorie, soglia e tempi dell'abbattitore, durata massima dei prodotti congelati in casa.

## 3. Cosa esiste già

- **Traccia, Capture** (`traccia/mobile/src/screens/CaptureScreen.tsx`): foto in serie, inviate a
  `CaptureLabelView` (`backend/apps/traccia/views.py`), che le carica **su Drive** e crea un `Asset` senza lotto.
- **Import Drive** in CookOps (`DriveAssetImportView`, `services/drive_importer.py`): scarica fino a 80 foto
  e le fa leggere all'AI **dentro la richiesta** → oltre i 120 s di gunicorn, worker ucciso
  (log Railway 21/12/2026 22:21, «WORKER TIMEOUT»). Il pulsante oggi non funziona.
- **Lettura AI** (`services/claude_extractor.py`): prodotto, fornitore, lotto, DLC, data di produzione,
  conservazione, allergeni, peso. **Mancano**: bollo sanitario (ovale «FR xx.xxx.xxx CE»), paese d'origine,
  zona FAO e metodo per il pesce, distinzione DLC / DDM, categoria.
- **Lotti** (`traccia.models.Lot`): stato `DRAFT` → validato → `ACTIVE`; `origin_lots` (lotti derivati).
  Traccia propone solo i lotti `ACTIVE`: oggi un lotto non validato in ufficio non si può scegliere.
- **Etichette** (#84, #85, #93): tipi `VACUUM`, `FREEZE`, `THAW`, `OPENING`, `TAKEAWAY`; il modello può
  creare un lotto di produzione (`LJDP-AAMMGG-NN`) collegato ai lotti di origine; le origini sono già
  stampate («Origine : …», browser e ZPL).
- **Traccia, Etichette** (`LabelsScreen.tsx`): scelta del lotto di origine possibile, ma «senza lotto» è il
  valore predefinito e serve una ricerca digitata. Un solo lotto di origine per stampa.
- **Non conformità** (`NonConformityWorkspace`) e **registro etichette** in CookOps.
- **Pagina di riconciliazione** (`TraceabilityReconciliationWorkspace`, #96): da togliere (passo 7).

Da chiarire nel passo 1: esistono due modelli `Lot` (`apps/traccia` e `apps/inventory`) e due percorsi
foto → lotto (asset Traccia / documento `label_capture` di CookOps). Il piano usa `traccia.Lot`.

## 4. Passi (una PR ciascuno, in quest'ordine)

### 1. La foto crea il lotto subito
- Capture invia la foto a CookOps (senza Drive): documento `label_capture` + lotto creato subito,
  con foto, sito, data, autore. Stato utilizzabile da Traccia subito (non più bloccato dalla validazione).
- La lettura AI avviene **in background** e completa il lotto (prodotto, fornitore, lotto, DLC/DDM,
  origine, bollo, categoria). L'ufficio corregge dopo, non prima.
- Schema di estrazione: aggiungere bollo sanitario, paese d'origine, zona FAO / metodo, tipo di data
  (DLC / DDM), categoria del perimetro.
- Regola in cucina: **una foto per lotto** (più colli con lo stesso numero di lotto = una foto; nel
  dubbio, una foto per collo). Quindi due foto dello stesso lotto (stesso sito, fornitore e numero di
  lotto) devono dare **un solo lotto** con due foto, non due lotti. Oggi la creazione dei lotti unisce
  già un lotto con lo stesso numero del fornitore (`traccia/views.py`, intorno alla riga 1110): da
  riusare e verificare.
- Verificare: una foto → lotto proponibile in Traccia in meno di un minuto; foto illeggibile → lotto con
  foto e campi vuoti, segnalato nel registro; due foto dello stesso lotto → un lotto.

### 2. Import Drive senza timeout
- L'import crea i documenti e risponde subito; la lettura AI passa dalla stessa coda del passo 1.
- Verificare: 80 foto → risposta in pochi secondi, letture completate dopo.

### 3. Traccia propone il lotto di origine
- Il modello di etichetta è legato a un prodotto acquistato o a una categoria del perimetro.
- Alla stampa: elenco dei soli lotti aperti di quel prodotto/categoria, con foto; **il più vecchio
  preselezionato**; un tocco per sceglierne un altro; più lotti possibili (es. terrina).
- Modelli sensibili: il lotto non è facoltativo; senza lotto si stampa «lotto non registrato» e il
  registro lo segnala da completare.
- Modelli non sensibili: nessuna sezione lotto.
- Casella **«ultimi pezzi di questo lotto»** (facoltativa; per i molluschi richiesta): registra
  «terminato» alla stampa.
- **Scadenza** — un **filtro al momento della richiesta**, non un processo programmato:
  - DLC: proposto fino al giorno della DLC compreso (data locale di Parigi, come in #94), poi nascosto;
  - «altri lotti»: mostra anche scaduti e chiusi, con avviso; conferma di un lotto con DLC superata →
    non conformità (il filtro fa anche da controllo DLC: spesso sarà una data letta male);
  - DLC mancante: scadenza di riserva per categoria dalla data di ricevimento (valori dello chef, es.
    pesce fresco 5 giorni), lotto segnalato da correggere;
  - DDM: sempre proposto, avviso «DDM superata» (regola da confermare nel PMS);
  - lotto trasformato (sottovuoto, congelato in casa): il lotto fresco scade, il lotto interno prosegue
    con la sua DLC secondaria e viene proposto al suo posto (nessuna regola in più).
- Avvisi «lotti che scadono domani ancora aperti» (processo programmato): utile contro gli sprechi,
  rimandato.

### 4. Etichetta FREEZE e abbattitore
- Campo «temperatura a fine ciclo» (e ora di inizio, facoltativa) alla stampa FREEZE, inserito a mano.
- Soglia nel modello (predefinita −18 °C, da confermare nel PMS); fuori soglia → non conformità.
- Registro dei cicli di abbattimento in CookOps (dalle etichette FREEZE).
- `THAW`: il lotto di origine proposto è il lotto interno del congelato.

### 5. Registro dei lotti (CookOps › Tracciabilità)
- Una riga per lotto: ricevuto il, fornitore, prodotto, categoria, lotto, DLC/DDM, origine, bollo, foto,
  etichette interne collegate, stato (aperto / terminato).
- Ricerca per lotto, bollo, prodotto, fornitore, periodo. «Lotti in uso il giorno D».
- Periodo di utilizzo **calcolato** (non uno stato aggiornato da un processo): dalla prima etichetta
  interna (o dal ricevimento) al primo di «terminato», lotto più recente dello stesso prodotto, DLC.
- «Terminato»: obbligatorio per i molluschi (scadenza dei 60 giorni calcolata; sacchi aperti da qualche
  giorno segnalati), facoltativo per il resto.
- Più avanti: l'inventario potrebbe chiudere i lotti che non risultano più in stock (idea, non nel piano).
- Surgelati: età dei lotti aperti (segnale oltre una soglia).
- Esportazione PDF per un controllo.

### 6. Pulizia dati e conservazione
- Durata di conservazione per categoria (dal PMS); eliminazione o archiviazione automatica delle foto
  scadute (non prima dei 60 giorni per i molluschi).

### 7. Togliere la riconciliazione etichette ↔ fatture
- Pagina `#traceability-reconciliation`, pulsanti «Ouvrir le rapprochement», decisioni
  (`/integration/reconciliation-decisions/`) e colonne del Report che le leggono.
- Non riguarda la pagina «Rapprochements» bolle ↔ fatture degli Acquisti.

### 8. Guida e formazione
- Aggiornare `tracciabilita_guida.md` a ogni passo (stato «disponibile»); versione francese per la cucina.

## 5. Domande aperte
- Conservazione: quanto tenere foto e registro per le categorie diverse dai molluschi?
- Abbattitore: soglia, tempo massimo del ciclo, durata massima dei congelati (PMS).
- Giorni di riposo di chi riceve: chi fa le foto, e con quale telefono/accesso?
- Verdure surgelate nel perimetro: sì o no?
