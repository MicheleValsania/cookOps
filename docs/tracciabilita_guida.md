# Guida — tracciabilità dei prodotti sensibili con Traccia e CookOps

Per: chi riceve la merce, i cuochi, lo chef e l'ufficio. Versione del 22/12/2026 (bozza da rileggere).

> Questa è la procedura prevista per la stagione 2027. Le parti segnate **[in arrivo]** non sono ancora
> nelle app: il piano di lavoro è in `tracciabilita_piano.md`. Le parti segnate **[oggi]** funzionano già.

## Perché lo facciamo

Se un fornitore richiama un lotto, o se un cliente si sente male, dobbiamo poter dire **in pochi minuti**:
abbiamo ricevuto quel lotto? quando? l'abbiamo usato, e in quali giorni?
Non serve sapere in quale piatto è finito ogni pezzo: basta sapere **quando** il lotto era in uso.

## Quali prodotti

Solo i prodotti sensibili, freschi o surgelati:

- **pesce, crostacei, molluschi** (ostriche, cozze, vongole…)
- **carni e pollame**, anche macinate
- **latticini freschi, uova, formaggi a latte crudo**
- **tutto ciò che congeliamo noi** con l'abbattitore

Scatolame, secco, ortofrutta, pane, frites: **niente foto**, basta la fattura.

## In tre momenti

| Quando | Chi | Cosa | Dove |
|---|---|---|---|
| Ricevimento | chi riceve | una foto dell'etichetta | Traccia › Capture |
| Apertura, sottovuoto, congelazione, decongelazione | il cuoco | l'etichetta interna, con il lotto di origine | Traccia › Etichette |
| Ogni giorno / su richiesta | chef, ufficio | controllo del registro | CookOps › Tracciabilità |

---

## 1. Al ricevimento — chi riceve la merce

Per **ogni lotto** di prodotto sensibile (una foto per numero di lotto), prima di metterlo in cella:

1. Apri **Traccia › Capture** **[oggi]**.
2. Fotografa l'**etichetta** del prodotto: si devono leggere **lotto**, **data** (DLC o DDM), **fornitore**
   e, se c'è, il **bollo sanitario** (l'ovale «FR xx.xxx.xxx CE»). Una foto nitida, etichetta intera,
   senza riflessi. Se l'etichetta è su due lati, due foto.
3. Fatto. Il lotto compare in Traccia dopo pochi secondi; i dati li legge l'app **[in arrivo]**.

**Surgelati**: fotografa l'etichetta **del cartone**. Dopo la foto il cartone si può buttare.
**Molluschi vivi**: fotografa l'**etichetta sanitaria** del sacco o della cassetta. Si tiene comunque l'etichetta
fino a fine sacco (vedi punto 3).
**Più colli con lo stesso numero di lotto**: una foto sola.
**Stesso prodotto, numeri di lotto diversi** (es. due cartoni di gamberi con lotti diversi): una foto per ciascun lotto.
**Nel dubbio** (numero di lotto non visibile senza aprire): fotografa ogni collo. Una foto in più non crea problemi.
**Giorno di riposo**: chi riceve al tuo posto fa la stessa cosa con lo stesso telefono o il proprio accesso.

> Non si fotografa più al prelievo e non si usa più il gruppo WhatsApp.

## 2. All'utilizzo — i cuochi

Le etichette interne si fanno come sempre da **Traccia › Etichette** **[oggi]**. Cambia una cosa:
per i prodotti sensibili l'etichetta porta il **lotto di origine**.

1. Scegli il modello (es. «Filet de daurade sous vide», «Décongelé», «Congelé»).
2. Traccia mostra i **lotti aperti di quel prodotto**, con la foto; il **più vecchio è già selezionato**
   **[in arrivo]**.
   - È quello che stai usando? **Conferma** e stampa.
   - È un altro? **Tocca la foto giusta**.
   - Usi due prodotti sensibili (es. terrina)? Selezionane due.
   - Stai prendendo gli **ultimi pezzi** del lotto? Spunta **«ultimi pezzi»** (facoltativo, aiuta il
     registro) **[in arrivo]**.
3. L'etichetta stampata riporta «Origine : …» **[oggi]**.

**I lotti scaduti non vengono proposti** **[in arrivo]**: dal giorno dopo la DLC il lotto sparisce
dall'elenco. Se il lotto che hai in mano non compare, tocca **«altri lotti»**: vedrai anche quelli scaduti,
con un avviso. **Un prodotto con DLC superata non si usa**: se confermi comunque un lotto scaduto, si apre
una non conformità. Spesso è solo una data letta male: avvisa l'ufficio.
I prodotti con **DDM** (molti surgelati) restano proposti anche dopo la data, con l'avviso «DDM superata».

**Se il lotto non c'è** (foto dimenticata al ricevimento): stampa lo stesso. L'etichetta riporterà
«lotto non registrato» e l'ufficio completerà il giorno dopo **[in arrivo]**. Non bloccare il servizio.

**Rispetta il FIFO**: si usa prima il lotto più vecchio. È quello che l'app propone. Quando scegli un lotto
più recente dello stesso prodotto, il precedente viene considerato finito.

### Congelazione con l'abbattitore

1. A fine ciclo, misura la **temperatura al cuore**.
2. Stampa l'etichetta **«Congelé»** e inserisci la **temperatura** letta **[in arrivo]**.
3. L'etichetta riceve un **lotto interno** (es. `LJDP-261222-01`) collegato al lotto fresco **[oggi]**.
4. Se la temperatura non è a norma, Traccia lo segnala e si apre una non conformità **[in arrivo]**.

### Decongelazione

Stampa l'etichetta **«Décongelé»**: il lotto proposto è quello del congelato (interno o del fornitore)
**[in arrivo]**.

## 3. Molluschi: fine sacco

Quando un sacco o una cassetta è **finito**, segna **«terminé»** sul lotto **[in arrivo]**: per i molluschi
è **obbligatorio** (alla stampa, casella «ultimi pezzi»; oppure dal registro). I sacchi ancora aperti dopo
qualche giorno sono segnalati all'ufficio.
L'etichetta sanitaria va **conservata 60 giorni** da quel giorno: la foto del ricevimento vale come copia,
la data di fine la registra l'app.

## 4. Controllo — chef e ufficio

In **CookOps › Tracciabilità** **[in arrivo]**:

- **Ogni giorno**: le foto illeggibili e le etichette «lotto non registrato» da completare.
- **Richiamo di un lotto**: cerca il numero di lotto o il bollo → ricevuto il, da chi, etichette interne
  stampate, ancora aperto o terminato.
- **«Lotti in uso il giorno D»**: per un'indagine o un reclamo.
- **Surgelati aperti da troppo tempo**: segnale da verificare in freezer.
- **Esportazione PDF** del registro per un controllo.

## Domande frequenti

**Devo fotografare anche le verdure surgelate?** Da decidere con lo chef (facoltativo).
**La foto è venuta male.** Rifalla subito; se il lotto è già creato, l'ufficio vedrà la foto da correggere.
**Ho stampato senza lotto per sbaglio.** Nessun problema: l'etichetta è segnalata e si completa dopo.
**Quanto tempo si tengono le foto?** Molluschi: almeno 60 giorni dopo la fine del sacco. Altri prodotti:
secondo il PMS (da definire).
