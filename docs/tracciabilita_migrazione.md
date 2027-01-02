# Tracciabilità — proposta di migrazioni (da approvare)

Stato al 23/12/2026. Documento di lavoro (italiano), collegato a `tracciabilita_piano.md`.

**Stato:**
- M2, M3 e M6 approvate il 22/12/2026 → `traccia/0004_lot_status_date_kind_closure` (una sola, come proposto).
- M1, M4, M5 e M7 approvate il 23/12/2026 → una migrazione ciascuna:
  - M1 `core/0011_site_supplied_by` (`Site.supplied_by`; l'impostazione `traceability_supply` si legge e si scrive
    da qui, la copia in `Organization.settings` resta). **Difetto (audit 02/01/2027, R1)**: la `0011` non eseguiva
    la copia dei dati; riparata da `core/0012_repair_site_supplied_by_copy`, che copia solo dove l'impostazione ha
    collegamenti e la relazione dell'organizzazione è ancora vuota (le scelte salvate dopo il rilascio restano),
    con un test sul vero passaggio dallo schema precedente;
  - M4 `traccia/0005_nonconformity_lots_severity` (`severity`, `responsible`, M2M `lots`, origine `traceability`
    per richiami e cicli fuori limite);
  - M5 `traccia/0006_lot_goods_receipt_line` (`Lot.goods_receipt_line`, scritta dal controllo delle ricezioni);
  - M7 `traccia/0007_labelprintjob_freeze_cycle` (`cycle_started_at`, `cycle_ended_at`, `core_temperature_c`).
  Tutte aggiuntive: colonne nullable o con default, dati copiati dal JSON, che resta. Ritorno indietro: le
  migrazioni inverse tolgono le colonne (M4 rimette l'origine `control`), il JSON è intatto.
- M8 e M9 non sono nel codice e restano da approvare.

Su Railway `run-web.sh` esegue `migrate` a ogni rilascio: una PR con
un file di migrazione cambierebbe il database di produzione al momento del merge. Per questo i passi 4–8 sono stati
fatti **senza migrazione** (dati in campi JSON esistenti) e le modifiche di schema sono raccolte qui. Ogni blocco si
approva da solo; dopo l'approvazione: una PR per blocco, con migrazione, copia dei dati JSON nei nuovi campi e test.

Prima di ogni migrazione: copia di sicurezza del database (`docs/backup_restore.md`) e prova su una copia locale.

## Riepilogo

| # | Modifica | Tabella | Tipo | Dati esistenti | Rischio |
|---|---|---|---|---|---|
| M1 | Siti «rifornito da» | nuova `core_site_supplied_by` (M2M) | aggiunta | copia da `Organization.settings.traceability_supply` | basso |
| M2 | Stati `BLOCKED`, `RETURNED` del lotto | `traccia_lot.status` (choices) | choices | nessuno (prima nessun lotto in questi stati) | basso |
| M3 | Tipo di data DLC/DDM | `traccia_lot.date_kind` | colonna, default `DLC` | da `ai_payload.date_kind` | basso |
| M4 | Non conformità ↔ lotti, gravità | `traccia_nonconformity` + M2M | colonne + M2M | da `metadata.lot_ids`, `metadata.severity` | basso |
| M5 | Lotto ↔ riga della bolla | `traccia_lot.goods_receipt_line` | FK nullable | da `ai_payload.reception_check.line_id` | basso |
| M6 | Chiusura del lotto | `traccia_lot.closed_at`, `closed_by`, `closure_outcome` | colonne nullable | da `ai_payload.closure` | basso |
| M7 | Ciclo di congelazione | `traccia_labelprintjob` (3 colonne) | colonne nullable | da `payload.freeze` | basso |
| M8 | Molluschi vivi: conservazione 60 giorni | `traccia_lot.keep_label_until` | colonna nullable | calcolata | basso |
| M9 | Data originale di un inserimento differito | `traccia_labelprintjob.entered_at` | colonna nullable | da `created_at` | basso |

Tutte le modifiche **aggiungono** colonne o tabelle (nullable o con default): nessuna colonna tolta o rinominata,
nessun blocco lungo delle tabelle (le tabelle dei lotti sono piccole). Il codice attuale continua a funzionare durante
il rilascio. Ritorno indietro: migrazione inversa generata da Django (le colonne aggiunte vengono tolte; i dati restano
nei campi JSON finché la copia non è verificata).

## M1 — Siti «rifornito da»

```python
class Site(models.Model):
    ...
    supplied_by = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="supplies")
```

- Oggi: `Organization.settings["traceability_supply"]` = `{punto: [siti che lo riforniscono]}` (`apps/traccia/supply.py`).
- Migrazione dati: per ogni organizzazione, copia della mappa nella relazione; poi `supply.py` legge la relazione e la
  chiave dell'impostazione viene tolta (seconda PR, dopo una settimana di prova).
- Vincoli: stessa organizzazione (controllo applicativo, come oggi), mai sé stesso.
- Impatti: `apps/traccia/supply.py` (3 funzioni), pannello CookOps. Nessun impatto su Traccia (riceve gli stessi dati).

## M2 — Stati del lotto `BLOCKED` e `RETURNED` — fatta (0004)

```python
class LotStatus(models.TextChoices):
    ...
    BLOCKED = "BLOCKED", "BLOCKED"     # isolato: identità o provenienza da verificare, richiamo, non conformità
    RETURNED = "RETURNED", "RETURNED"  # restituito al fornitore
```

- Solo `choices`: nessun cambiamento della colonna (`max_length=24` basta), ma Django genera comunque una migrazione.
- Oggi senza migrazione: il blocco è `ai_payload.block` (motivo, chi, quando) su un lotto che resta `ACTIVE`, escluso dalla
  ricerca e rifiutato alla stampa (`lot_blocked`); «restituito» è `DISCARDED` con `ai_payload.closure.outcome = "returned"`.
- Migrazione dati: `ACTIVE` con `ai_payload.block` attivo → `BLOCKED`; `DISCARDED` con esito `returned` → `RETURNED`.
- Impatti: ricerca lotti, stampa, registro, report CSV/PDF (filtri sullo stato), Traccia (nessuno: non propone lotti
  non `ACTIVE`).
- «Da verificare» resta un'informazione (`to_check`), non uno stato: un lotto da verificare può essere usato se la DLC
  è leggibile.

## M3 — Tipo di data (DLC / DDM) — fatta (0004)

```python
class LotDateKind(models.TextChoices):
    DLC = "DLC", "DLC"   # date limite de consommation: oltre, il lotto non si usa
    DDM = "DDM", "DDM"   # date de durabilité minimale: oltre, avviso e verifica

class Lot(models.Model):
    ...
    date_kind = models.CharField(max_length=8, choices=LotDateKind.choices, default=LotDateKind.DLC)
```

- Oggi: la lettura AI restituisce `date_kind` e lo salva in `ai_payload.date_kind`; la ricerca lo legge da lì.
- Il campo `dlc_date` resta il nome della data (anche se DDM), per non toccare Traccia e i report.
- Migrazione dati: `ai_payload.date_kind == "DDM"` → `DDM`; tutto il resto `DLC` (prudenza: una data sconosciuta blocca).

## M4 — Non conformità ↔ lotti, gravità

```python
class NonConformitySeverity(models.TextChoices):
    MINOR = "minor", "minor"
    MAJOR = "major", "major"
    CRITICAL = "critical", "critical"

class NonConformity(models.Model):
    ...
    severity = models.CharField(max_length=16, choices=NonConformitySeverity.choices, blank=True, default="")
    lots = models.ManyToManyField(Lot, blank=True, related_name="non_conformities")
    responsible = models.CharField(max_length=160, blank=True, default="")
```

- Nuova fonte `NonConformitySource.TRACEABILITY = "traceability"` (richiamo, lotto bloccato, ciclo fuori soglia).
  Oggi senza migrazione: fonte `control`/`reception` e `metadata.kind`.
- Oggi: `metadata.lot_ids`, `metadata.severity`, `metadata.responsible`.
- Migrazione dati: copia dei tre valori; i `metadata` restano.
- Impatti: `NonConformityWorkspace` (filtro per gravità, colonna lotti), registro dei lotti.

## M5 — Lotto ↔ riga della bolla

```python
class Lot(models.Model):
    ...
    goods_receipt_line = models.ForeignKey(
        "purchasing.GoodsReceiptLine", null=True, blank=True, on_delete=models.SET_NULL, related_name="kitchen_lots"
    )
```

- Oggi: il collegamento automatico è ricalcolato a ogni apertura del «Controllo dei ricevimenti»; la decisione del
  responsabile è in `ai_payload.reception_check.line_id`.
- Con la FK: collegamento salvato quando è sicuro o confermato; richiamo dal lotto alla bolla e alla fattura in una query.
- Dipendenza tra app (`traccia` → `purchasing`): da verificare l'ordine delle migrazioni; `SET_NULL` per non bloccare
  la cancellazione di una bolla.

## M6 — Chiusura del lotto — fatta (0004)

```python
class Lot(models.Model):
    ...
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.CharField(max_length=160, blank=True, default="")
    closure_note = models.TextField(blank=True, default="")
```

- Oggi: `ai_payload.closure` (`outcome`, `at`, `by`, `note`), stato `CONSUMED` o `DISCARDED`.
- Esito: non serve una colonna `closure_outcome`, lo dice lo stato (`CONSUMED`, `DISCARDED`, `RETURNED`).
- Come è stata fatta (vale per M2, M3, M6): colonne aggiunte, copia dei dati da `ai_payload` nella stessa migrazione
  (senza cambiare `updated_at`), il codice legge solo le colonne. `ai_payload.closure` e `ai_payload.date_kind` si
  scrivono ancora, come copia, finché le colonne non sono verificate in produzione; `ai_payload.block` resta il
  dettaglio (motivo, chi, quando) dello stato `BLOCKED`. Si blocca solo un lotto `ACTIVE`. Un lotto bloccato riletto o
  convalidato di nuovo resta bloccato; i suoi avvisi di scadenza restano (è ancora in cella, isolato).
- Ritorno indietro: `migrate traccia 0003` toglie le colonne e rimette `BLOCKED` → `ACTIVE`, `RETURNED` → `DISCARDED`.
- Serve per filtrare in SQL «lotti in uso il giorno D» senza leggere i JSON (oggi il calcolo è fatto in Python sui lotti
  del periodo: sufficiente per qualche migliaio di lotti per stagione).

## M7 — Ciclo di congelazione

```python
class LabelPrintJob(models.Model):
    ...
    cycle_started_at = models.DateTimeField(null=True, blank=True)
    cycle_ended_at = models.DateTimeField(null=True, blank=True)
    core_temperature_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
```

- Oggi: `payload.freeze` (`cycle_start`, `cycle_end`, `core_temp_c`, esito) e `payload.thaw` (lotto congelato, inizio,
  modalità, data limite). Il registro dei cicli legge il payload.
- Con le colonne: registro e controlli in SQL. Decongelazione: resta nel payload (nessun filtro necessario).

## M8 — Molluschi bivalvi vivi: conservazione dell'etichetta

```python
class Lot(models.Model):
    ...
    keep_label_until = models.DateField(null=True, blank=True)  # fine del sacco + 60 giorni (853/2004)
```

- Oggi: calcolata al volo nel registro (`terminato` + 60 giorni) per i lotti della categoria configurata
  (`traceability_live_shellfish_categories`). Con la colonna: elenco «etichette da conservare» e avviso di scadenza.

## M9 — Inserimento differito

```python
class LabelPrintJob(models.Model):
    ...
    entered_at = models.DateTimeField(null=True, blank=True)  # quando è stato registrato, se diverso da produced_at
```

- Oggi: `produced_at` è la data originale (fino a 7 giorni prima); `created_at` è l'ora di inserimento; `payload.late_entry`
  con motivo. `created_at` basta: M9 è facoltativa, da fare solo se il registro deve mostrare i differiti senza JSON.

## Ordine proposto

1. **M2 + M3 + M6** (lotto: stati, tipo di data, chiusura) — insieme, una sola migrazione su `traccia_lot`.
2. **M1** (siti) — fatta il 23/12/2026.
3. **M4** (non conformità) e **M5** (bolla) — fatte il 23/12/2026.
4. **M7** — fatta il 23/12/2026. **M8, M9** — solo se il registro lo richiede.

Per approvare: indicare i blocchi (es. «approvo M2, M3, M6»). Ogni PR di migrazione indicherà: file di migrazione,
copia dei dati, prova su copia locale del database di produzione, tempo stimato, ritorno indietro.
