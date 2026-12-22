# Guida — tracciabilità delle derrate con Traccia e CookOps

Per: chi riceve la merce, chi gestisce il magazzino, i cuochi, il responsabile (chef, qualità, ufficio).
Vale per un ristorante singolo o per un centro di ristorazione con più punti vendita.
Versione del 22/12/2026, bozza da rileggere. L'allegato A descrive un caso concreto (Les Tournels).

> **Stato delle funzioni.** Le parti segnate **[oggi]** funzionano già; quelle segnate **[in arrivo]** sono
> previste dal piano di lavoro (`tracciabilita_piano.md`) e non sono ancora nelle app.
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
4. **Si registra ciò che si osserva.** L'app distingue ciò che è stato visto (foto, conferma) da ciò che
   è dedotto (periodo di probabile utilizzo). Un'etichetta stampata non prova da sola l'utilizzo.
5. **Nessuna correzione silenziosa**: ogni correzione indica chi, quando, prima/dopo e perché.
6. **Rotazione FEFO**: si usa prima ciò che scade prima; a parità di scadenza, il più vecchio (FIFO).
7. **Semplice in cucina, completo nel registro**: un gesto al ricevimento, un tocco all'etichetta interna;
   i controlli li fa il responsabile.

Ruoli delle app: **Traccia** sul telefono/tablet in cucina e al ricevimento (foto, etichette, controlli);
**CookOps** per registro, supervisione, documenti e richiami; **Fiches Recettes** per ricette, ingredienti e
processi.

## 3. Quali prodotti (da configurare)

L'elenco dei **prodotti sensibili** è un parametro dell'esercizio, motivato dall'analisi dei rischi
**[in arrivo: elenco configurabile]**. Base suggerita:

- pesce, crostacei, molluschi (i **molluschi bivalvi vivi** hanno regole proprie, sezione 7);
- carni e pollame, comprese le carni macinate;
- latticini freschi, uova, formaggi a latte crudo;
- gli stessi prodotti **surgelati**;
- tutto ciò che l'esercizio **congela** o **sottovuota** in proprio;
- se pertinenti: vegetali pronti al consumo (IV gamma), germogli, preparazioni refrigerate acquistate.

Per gli altri prodotti (scatolame, secco, ortofrutta non pronta, pane…) bastano i documenti.

## 4. I momenti e chi li fa

| Momento | Chi | Cosa | Dove |
|---|---|---|---|
| Ricevimento | addetto al ricevimento | controllo, foto della bolla, foto di ogni lotto sensibile, decontaminazione | Traccia |
| Controllo del ricevimento | responsabile | bolle ↔ lotti: foto mancanti e altre eccezioni | CookOps **[in arrivo]** |
| Distribuzione ai punti (multisito) | magazzino centrale | nessuna registrazione in più: il punto risulta dall'etichetta | — |
| Apertura, sottovuoto, congelazione, decongelazione | cuoco | etichetta interna con lotto di origine | Traccia › Etichette |
| Fine lotto, eliminazione | cuoco / responsabile | conferma | Traccia / CookOps **[in arrivo]** |
| Controllo quotidiano, richiami | responsabile | anomalie, registro, esportazione | CookOps › Tracciabilità **[in arrivo]** |

---

## 5. Al ricevimento

Per ogni consegna, **in quest'ordine**:

1. **Controllo**: conformità alla bolla, integrità degli imballi, date, **temperature** dei prodotti
   refrigerati e surgelati, secondo il PMS. Un problema (temperatura fuori norma, imballo rotto, prodotto
   rifiutato) si registra subito come **non conformità** in Traccia **[in arrivo]**.
2. **Foto della bolla** di consegna in Traccia (tutte le pagine): va negli Acquisti di CookOps, come un
   documento caricato in ufficio **[in arrivo]**.
3. **Foto delle etichette** dei prodotti sensibili, **una per lotto**, in **Traccia › Capture** **[oggi]**.
   Devono leggersi **prodotto**, **lotto**, **data** (DLC o DDM), **fornitore** e, se presente, il **bollo
   sanitario** (ovale «FR xx.xxx.xxx CE» o equivalente). Foto nitida, etichetta intera, senza riflessi; più
   foto se serve. Le foto fatte subito dopo la bolla vengono collegate a quella consegna **[in arrivo]**.
4. **Decontaminazione** del fresco (togliere cartoni e imballi esterni) **dopo** le foto: spesso il lotto è
   scritto solo sul cartone.
5. Rimessa a temperatura (celle, freezer).

Il lotto compare in Traccia subito; i dati vengono letti dall'app e restano **«da verificare»** finché sono
incerti **[in arrivo]**.

- **Più colli con lo stesso numero di lotto**: una foto sola.
- **Stesso prodotto, lotti diversi**: una foto per lotto.
- **Nel dubbio** (lotto non visibile senza aprire): una foto per collo. Due foto dello stesso lotto danno
  comunque un solo lotto nel registro **[in arrivo]**.
- **Surgelati**: foto dell'**esterno del cartone**, nessuna decontaminazione; controllo della temperatura e
  rimessa in freezer senza attese.
- **Molluschi vivi**: foto dell'etichetta sanitaria **e** conservazione dell'originale (sezione 8).
- **Fattura**: arriva spesso dopo (settimanale, mensile); si carica negli Acquisti come oggi e si collega alla
  bolla.

**Lotto non leggibile o assente sull'etichetta**: se il prodotto è identificabile (fornitore, prodotto,
data, documento), registra il lotto come **provvisorio** con la foto di ciò che c'è e segnala al
responsabile **[in arrivo]**. Se **provenienza o identità non sono verificabili**, il prodotto si **isola**
(non si usa) fino a chiarimento.

## 6. Distribuzione ai punti vendita (centri multisito)

Se tutta la merce arriva in un **ricevimento centrale** e viene poi distribuita ai punti vendita:

- **Tutti i lotti nascono al ricevimento centrale** (sezione 5). I punti vendita non fotografano la merce che
  ricevono dal centrale.
- **La distribuzione non si registra a parte.** Il punto vendita risulta dall'**etichetta interna**: quando
  un cuoco stampa un'etichetta nel suo punto con un lotto di origine, il registro sa che quel lotto è stato
  usato **lì, da quel momento** **[in arrivo]**.
- Ogni punto vede i **lotti del ricevimento centrale** alle proprie etichette **[in arrivo]**.
- Un lotto può essere usato in più punti; «ultimi pezzi» in un punto vale per quel punto.
- **Prodotti sensibili usati in un punto senza etichetta interna**: il registro non sa dove sono andati;
  in caso di richiamo si considerano **tutti i punti** che li ricevono abitualmente. Se succede spesso,
  conviene prevedere per quei prodotti un'etichetta («Ouvert») al punto vendita.

**Preparazioni di una cucina per altri punti vendita.** Se una cucina prepara prodotti destinati ad altri
punti (es. una cucina principale che rifornisce snack o bar):

- l'etichetta si stampa **nella cucina che prepara**, con i lotti di origine; il prodotto riceve il **lotto
  interno** di quella cucina;
- alla stampa si può indicare la **destinazione** (il punto vendita) **[in arrivo]**: facoltativo, ma è il
  modo più semplice per sapere dove va;
- se il punto che riceve fa a sua volta un'etichetta (es. «Décongelé»), sceglie come origine il lotto
  interno della cucina che ha preparato **[in arrivo]**;
- senza destinazione né etichetta al punto, in caso di richiamo si considerano tutti i punti riforniti da
  quella cucina.

Per un ristorante singolo questa sezione non si applica.

## 7. All'utilizzo — etichette interne

Le etichette interne si fanno da **Traccia › Etichette** **[oggi]**. Per i prodotti sensibili l'etichetta
porta il **lotto di origine**:

1. Scegli il modello (es. «Sous vide», «Ouvert», «Congelé», «Décongelé»).
2. Traccia propone i **lotti disponibili di quel prodotto** (nei centri multisito: quelli del ricevimento
   centrale), con la foto, il primo in ordine
   **FEFO già selezionato** **[in arrivo]**.
   - **Controlla che sia il lotto che hai in mano** e conferma. È un altro? Tocca quello giusto.
   - Più prodotti sensibili nella stessa preparazione (es. terrina): selezionali tutti.
   - Stai prendendo gli **ultimi pezzi**? Spunta **«ultimi pezzi»** **[in arrivo]**.
3. L'etichetta stampata riporta l'origine («Origine : …») **[oggi]**.

**Il lotto non c'è nell'elenco** (foto dimenticata al ricevimento): non stampare senza lotto.
Se il prodotto è identificabile, fai **ora** la foto della sua etichetta (diventa lotto provvisorio) e
continua; altrimenti **isola** il prodotto e avvisa il responsabile **[in arrivo]**.

### Date limite

- **DLC superata**: il lotto **non viene proposto e non si può usare** **[in arrivo]**. Il prodotto si isola,
  si elimina e si registra la non conformità.
- **DLC letta male** dall'app (succede): solo il responsabile la **corregge**, con la foto come prova; la
  correzione resta nello storico **[in arrivo]**. Non esiste un modo per «forzare» l'uso.
- **DDM superata** (molti surgelati, prodotti secchi): il lotto resta proposto con l'avviso «DDM superata»;
  si verificano integrità e conservazione prima dell'uso. Non è una DLC.

### Fine del lotto

- Quando un lotto è finito nel tuo punto, spunta **«ultimi pezzi»** all'ultima etichetta, oppure segnalo
  **«terminato»** **[in arrivo]**.
- Usare un lotto più recente **non** chiude da solo il precedente: l'app chiede di **verificare** se il
  vecchio è finito, eliminato o ancora presente **[in arrivo]**.
- Eliminazione e restituzione al fornitore si registrano come esiti distinti.

### Congelazione in proprio (abbattitore / cella di surgelazione)

Secondo la procedura validata nel PMS:

1. Prodotto adatto alla congelazione (fresco, ben entro la DLC).
2. A fine ciclo, misura la **temperatura al cuore**.
3. Stampa l'etichetta **«Congelé»** e registra **inizio e fine del ciclo** e **temperatura** **[in arrivo]**.
4. L'etichetta riceve un **lotto interno** collegato al lotto di origine **[oggi]**, con la data limite del
   PMS.
5. Temperatura o durata fuori dai valori del PMS: Traccia lo segnala e si apre una non conformità
   **[in arrivo]**.

### Decongelazione

Stampa l'etichetta **«Décongelé»** scegliendo il lotto congelato (interno o del fornitore); registra
**inizio** della decongelazione e modalità (es. in cella positiva); la nuova data limite è quella validata
nel PMS **[in arrivo]**.

## 8. Molluschi bivalvi vivi

- Si **conserva l'etichetta sanitaria originale** di ogni sacco o cassetta per almeno **60 giorni** (reg.
  CE 853/2004, all. III, sez. VII, cap. VII; per prudenza dalla **fine del sacco**). La foto del ricevimento
  è una prova in più, **non sostituisce** l'originale.
- A fine sacco, segna **«terminato»** (obbligatorio): l'app calcola fino a quando conservare l'etichetta
  **[in arrivo]**. I sacchi ancora aperti dopo qualche giorno sono segnalati al responsabile.

## 9. Controllo — il responsabile

In **CookOps › Tracciabilità** **[in arrivo]**:

- **Controllo del ricevimento**, consegna per consegna: le righe sensibili della bolla sono collegate **in
  automatico** ai lotti fotografati; restano da guardare solo le eccezioni:
  - **foto mancante** (riga sensibile senza lotto): recuperare la foto se il prodotto è ancora in stock,
    altrimenti non conformità;
  - **foto senza riga** (documento mancante o prodotto non riconosciuto): verificare;
  - **abbinamento dubbio** (es. due righe dello stesso prodotto, un lotto): confermare con un tocco.
- **Ogni giorno**: dati da verificare (letture incerte, foto illeggibili da rifare), lotti provvisori,
  lotti da chiudere, non conformità aperte.
- **Registro dei lotti**: ricevimento, documenti, punti vendita e periodi (dalle etichette), trasformazioni, esiti;
  dati **osservati** e **dedotti** distinti.
- **Richiamo**: cerca lotto, bollo, prodotto o fornitore → punti vendita, periodi e preparazioni
  coinvolti. Poi: blocco dei prodotti, valutazione, comunicazioni dovute (autorità, clienti se necessario),
  esito documentato.
- **«Lotti in uso il giorno D»** per un'indagine o un reclamo.
- **Non conformità**: gravità, isolamento, azione, responsabile, verifica e chiusura.
- **Esportazione** del registro (PDF/CSV) per un controllo.
- **Prova di richiamo mensile** (consigliata): scegliere un lotto e ricostruirne il percorso; obiettivo
  interno cinque minuti.

## 10. Senza rete o senza app

Se Traccia non è utilizzabile (rete assente, guasto): **registro cartaceo** del ricevimento,
**etichette manuali** con lotto di origine scritto a mano, foto con il telefono da caricare dopo.
Appena possibile si riportano i dati nelle app **con la data e l'ora originali** **[in arrivo]**.

## 11. Conservazione dei dati

Durate per categoria, accessi, copie di sicurezza e ripristino sono definiti nel PMS e nella configurazione
dell'esercizio. Minimo noto: etichette dei molluschi vivi, 60 giorni (sezione 8). Le altre durate non vanno
fissate a caso: verificarle sul GBPH e con il consulente.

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
| Distribuzione | dal magazzino centrale ai punti; il punto risulta dall'etichetta interna (sezione 6) |
| Preparazioni per altri punti | dalla cucina di **Jardin des Pins**: etichetta stampata a Jardin des Pins, destinazione indicata alla stampa (sezione 6) |
| Etichette interne | stampate in cucina con Traccia, modelli programmati in CookOps |
| Congelazione in proprio | sì, con abbattitore; temperatura di fine ciclo annotata a mano finora |
| Metodo 2026 da abbandonare | foto al prelievo dallo stock centrale su un gruppo WhatsApp |
| Da definire nel PMS | elenco prodotti sensibili (verdure surgelate?), durate di conservazione, soglie e tempi dell'abbattitore, durate dei congelati |
