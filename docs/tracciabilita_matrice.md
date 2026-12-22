# Tracciabilità — matrice requisiti / implementazione / lacune (passo 0)

Stato al 22/12/2026, letto nel codice di `cookOps` (backend e frontend) e `traccia` (app mobile) su `main`.
Requisiti: `tracciabilita_piano.md` (sezione 2) e `tracciabilita_guida.md`. «Passo» rimanda al piano.
Legenda stato: ✅ c'è · 🟡 in parte · ❌ manca · ⚠️ c'è ma non funziona come richiesto.

## 1. Scoperte che cambiano il piano

1. **Il lotto di origine da Traccia funziona, ma non viene proposto.** *(Corretto: una prima versione di questa
   matrice, letta su una copia locale non aggiornata di `traccia`, diceva che Traccia inviava `lot_id`.)*
   `LabelsScreen.tsx` invia `origin_lot_ids`, con **più lotti** selezionabili; il lotto di produzione nasce con le
   origini e «Origine : …» viene stampato. Mancava la **proposta**: i lotti comparivano solo dopo una ricerca digitata,
   in ordine di ricevimento decrescente, scaduti compresi. → correzione rapida fatta: cookOps #99, traccia #23
   (vedi scoperta 5).
2. **Il lotto nasce solo alla validazione in ufficio.** Percorso attuale: Traccia Capture → **Drive**
   (`CaptureLabelView`) → import Drive in CookOps (documento `label_capture` + lettura AI) → convalida in CookOps
   (`_sync_validated_label_capture_to_traccia`, `integration/api/v1/views.py`) → `HaccpTraceabilityValidationUpsertView`
   crea il `traccia.Lot` già `ACTIVE`. Con l'import Drive in timeout, oggi **non nasce nessun lotto**. Lo stato
   `DRAFT` e `LotValidateView` non sono usati da questo percorso.
3. **Due lotti per la stessa merce.** La registrazione di una bolla crea un `inventory.Lot` per riga
   (`integration/api/v1/views.py`, ~riga 1240), e `GoodsReceiptLine` ha già `supplier_lot_code` e `dlc_date`. Le foto
   creano `traccia.Lot`. Il **controllo del ricevimento** (passo 2) è il collegamento tra i due: proposta **collegare**
   (`traccia.Lot` → riga di bolla / `inventory.Lot`), **non fondere** i modelli.
4. **Le categorie di acquisto non definiscono i sensibili.** Categorie: épicerie, viande, poissons, légumes, BOF, glaces,
   surgelés, boissons, entretien, emballages (`lib/categories.ts`). «Surgelés» mescola pesce e frites; nessuna categoria
   per i **molluschi bivalvi**. → serve un attributo **«sensibile»** (e «mollusco vivo») sul prodotto fornitore, con
   default per categoria.
5. **Ricerca lotti al contrario del FEFO.** `ActiveLotSearchView` ordinava per ricevimento più recente, senza filtro
   DLC né per prodotto del modello, su un solo sito. → cookOps #99: ordine FEFO, lotti scaduti esclusi, filtro
   `fiche_product`; la stampa rifiuta un'origine scaduta (`origin_lot_expired`). Traccia #23 carica subito i lotti e
   propone il primo se il modello ha un prodotto. **Resta**: i lotti convalidati in ufficio non hanno ancora il
   prodotto collegato (solo `product_guess`), quindi la preselezione scatterà dopo i passi 1–2; un solo sito.
6. **Ricerca dei siti per codice senza organizzazione.** 15 viste di `traccia/views.py` fanno
   `Site.objects.filter(code=...).first()`; il codice è unico **per organizzazione** (`uq_core_site_organization_code`).
   Nessuna fuga di dati (il ruolo è verificato), ma con un secondo cliente con lo stesso codice di sito la chiamata può
   prendere il sito sbagliato e rispondere 403. Da aggiungere a `tenancy_security.md`.

## 2. Matrice

### Ricevimento (passi 1–3)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Foto etichetta da Traccia | 🟡 | `CaptureScreen.tsx` → `CaptureLabelView` | va su Drive, crea un `Asset` senza lotto |
| Foto → CookOps senza Drive, lotto subito | ❌ | — | nuovo percorso (passo 1) |
| Foto della bolla da Traccia | ❌ | bolle solo da CookOps › Acquisti | nuova funzione; la lettura AI accetta immagini (`claude_extractor.py`: jpeg/png/gif/webp), **un file per documento** → bolla su più pagine da raggruppare |
| Raggruppare bolla + etichette in una consegna | ❌ | — | passo 1 |
| Lettura AI in background | ❌ | import Drive legge dentro la richiesta (timeout 120 s) | coda (passi 1, 3) |
| Campi: lotto, DLC, fornitore, prodotto | ✅ | `_build_schema_hint` | — |
| Campi: bollo sanitario, origine, zona FAO, DLC/DDM, certezza | ❌ | — | estendere lo schema |
| Due foto stesso lotto → un lotto | 🟡 | unione per numero fornitore in `ReconcileIdenticalLotsView`; nel percorso attuale unione per documento sorgente | regola unica nel nuovo percorso |
| Lotto provvisorio / prodotto isolato | ❌ | `LotStatus`: DRAFT, ACTIVE, TRANSFORMED, CONSUMED, DISCARDED | aggiungere «da verificare» / «bloccato» (vedi §3) |
| Non conformità al ricevimento | 🟡 | `NonConformitySource.RECEPTION` esiste | nessun legame al lotto o alla consegna; nessuna gravità; non creabile da Traccia al ricevimento |
| Import Drive | ⚠️ | `DriveAssetImportView` | timeout (passo 3) |

### Controllo del ricevimento (passo 2)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Righe di bolla con lotto, DLC, prodotto | ✅ | `GoodsReceiptLine` (`supplier_lot_code`, `dlc_date`, `supplier_product`) | — |
| Riga sensibile? | ❌ | solo `SupplierProduct.category` | attributo «sensibile» (scoperta 4) |
| Collegamento automatico riga ↔ lotto foto | ❌ | logica di confronto riusabile: `lib/reconciliation.ts`, `lib/documents.ts` (#96, #97) | lato server, per consegna |
| Eccezioni: foto mancante, foto senza riga, dubbio | ❌ | — | vista nuova |
| Fattura collegata alla bolla | 🟡 | `InvoiceLine.goods_receipt_line` esiste | da mostrare nel registro |
| Sostituire la pagina di riconciliazione | — | `TraceabilityReconciliationWorkspace` (#96), `/integration/reconciliation-decisions/` | rimozione a fine passo 2 |

### Multisito (passi 0, 4)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Sito di ricevimento + siti punto vendita | ✅ | `core.Site` per organizzazione | — |
| «Rifornito da» (più siti) | ❌ | — | relazione nuova (migrazione da approvare) |
| Lotto di origine di un sito che rifornisce | ⚠️ | `labels.py` rifiuta (`origin_lot_other_site`); `LabelPrintView` filtra `site=site` | estendere entrambi |
| Traccia propone i lotti dei siti che riforniscono | ❌ | `ActiveLotSearchView` un sito | estendere |
| Destinazione facoltativa all'etichetta | ❌ | — | campo sulla stampa |
| Punto e periodo di utilizzo dalle etichette | 🟡 | `LabelPrintJob` (sito, data, `origin_lots`) | calcolo nel registro |

### Etichette interne (passo 5)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Lotto di origine registrato e stampato | ✅ | backend (`origin_lots`, stampa browser/ZPL); Traccia invia `origin_lot_ids` | — |
| Più lotti di origine | ✅ | backend (lista); Traccia selezione multipla | — |
| Modello legato a un prodotto | ✅ | `LabelProfile.supplier_product`, `fiche_product` | filtro `fiche_product` nella ricerca (#99) |
| FEFO preselezionato | 🟡 | ordine FEFO e proposta del primo (#99, traccia #23) | lotti senza prodotto collegato: lista FEFO senza preselezione (scoperta 5) |
| Lotto obbligatorio per i sensibili | ❌ | facoltativo, «senza lotto» predefinito | regola per modello |
| DLC superata: non proponibile né utilizzabile | ✅ | filtro in ricerca e rifiuto in `labels.py` (`origin_lot_expired`, #99) | — |
| Correzione DLC con storico | 🟡 | `AuditLog` (catena di hash, `log_audit_event`, 38 chiamate) | evento dedicato, ruolo autorizzato |
| DDM con avviso | ❌ | nessun tipo di data | schema + interfaccia |
| «Ultimi pezzi» / terminato / esiti | 🟡 | stati CONSUMED, DISCARDED; nessuna azione in Traccia | azione e «restituito» |
| Verifica sul lotto più vecchio aperto | ❌ | — | passo 5 |
| Lotto di produzione | ✅ | `_new_production_lot` (`LJDP-AAMMGG-NN`) | — |

### Congelazione, decongelazione (passo 6)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Modelli FREEZE / THAW | ✅ | `LabelTemplateType` | — |
| Lotto interno collegato all'origine | ✅ | backend e Traccia (`origin_lot_ids`) | — |
| Ciclo: inizio/fine, temperatura al cuore | ❌ | `ControlKind` solo `oil` | campi alla stampa FREEZE o nuovo tipo di controllo; soglie dal PMS |
| Fuori norma → non conformità | 🟡 | NC esiste (`source=control`) | collegamento |
| Decongelazione: inizio, modalità | ❌ | — | campi alla stampa THAW |

### Registro, richiamo, non conformità (passo 7)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Registro dei lotti | 🟡 | `LotReportCsvView`, `LotReportPdfView`; registro etichette in CookOps | vista lotti con foto, documenti, punti, periodi |
| Osservato / dedotto | ❌ | — | nel registro |
| Ricerca per lotto, bollo, prodotto, fornitore, periodo | 🟡 | ricerca testo in `ActiveLotSearchView` (solo attivi) | ricerca storica |
| Richiamo (punti, periodi, preparazioni) | ❌ | genealogia `origin_lots` ✅ | vista richiamo |
| Non conformità complete | 🟡 | `NonConformity`: titolo, descrizione, azione immediata, causa, azione correttiva, chiusura, verifica | gravità, legame al lotto, isolamento |
| Storico delle correzioni | 🟡 | `AuditLog` | prima/dopo e motivo sui campi del lotto |
| Molluschi: «terminato» e 60 giorni | ❌ | nessuna categoria | scoperta 4 |
| Esportazione PDF/CSV | 🟡 | report lotti | estendere |

### Continuità, conservazione, sicurezza (passi 0, 8)

| Requisito | Stato | Dove | Lacuna |
|---|---|---|---|
| Lavoro senza rete | 🟡 | Etichette e inventario: **coda persistente** (`labelQueue.ts`, `inventoryQueue.ts`, AsyncStorage), invio al ritorno della rete. Capture: coda **in memoria** (persa se l'app si chiude) | coda persistente per le foto o procedura cartacea + inserimento differito |
| Inserimento con data originale | 🟡 | `produced_at` sulle stampe (≤ 7 giorni indietro) | ricevimento e foto differite |
| Durate di conservazione | ❌ | — | configurazione |
| Copie di sicurezza | ✅ | backup notturno su Drive (#87, `backup_restore.md`) | prova di ripristino nel test di richiamo |
| Isolamento multi-tenant | 🟡 | ruoli per sito ✅ | scoperta 6; `FicheProduct` senza organizzazione (nota #84) |
| Ruoli: chi corregge una DLC, chi chiude un lotto | ❌ | ruoli ADMIN, MANAGER, CHEF, OPERATOR, VIEWER | da decidere |

## 3. Stati del lotto: proposta di mappatura (senza nuovo modello)

| Stato richiesto | `traccia.LotStatus` | Nota |
|---|---|---|
| ricevuto, in uso | `ACTIVE` | «in uso» è dedotto dalle etichette, non uno stato |
| da verificare | `DRAFT` (oggi inutilizzato in questo percorso) | lettura incerta, provvisorio; **proponibile** in Traccia con avviso |
| bloccato | nuovo `BLOCKED` | DLC superata, isolato, richiamo |
| chiuso | `CONSUMED` | «terminato» |
| eliminato | `DISCARDED` | |
| restituito | nuovo `RETURNED` (o `DISCARDED` + esito) | da decidere |
| trasformato | `TRANSFORMED` | esistente |

`inventory.Lot` resta il lotto di stock (valorizzazione, inventari); il `traccia.Lot` della foto gli si collega.

## 4. Ordine proposto per i primi lavori

1. **Correzione rapida (Traccia + backend)** — fatta: ricerca lotti in ordine FEFO e senza lotti scaduti, filtro per
   prodotto, rifiuto di un'origine scaduta, proposta del primo lotto in Traccia (cookOps #99, traccia #23). Nessuna
   migrazione.
2. **Migrazione da approvare** (un solo pacchetto): «rifornito da» tra siti; stati `BLOCKED` / `RETURNED`; attributi
   «sensibile» e «mollusco vivo» sul prodotto fornitore; legame `traccia.Lot` → riga di bolla; legame NC → lotto.
3. Passo 1 (ricevimento da Traccia), poi passo 2 (controllo del ricevimento), poi gli altri.
