# Chefside – Orientamento strategico

*Dati interoperabili, competenza professionale e intelligenza esterna* · v0.2 · dicembre 2026 · documento di lavoro di Michele Valsania.

> Fonte: questo file. Le versioni Word si generano da qui, così le modifiche restano tracciate in Git.

## 1. Origine e missione

Chefside nasce dall’esperienza diretta della gestione di una cucina e dall’osservazione, maturata anche lavorando con Pennylane, della frammentazione dei dati nella ristorazione. Informazioni identiche o complementari vengono registrate in strumenti differenti, spesso incompatibili. Il risultato è una duplicazione del lavoro e una visione parziale dell’attività. La missione è ridurre questo spreco informativo, restituendo tempo, qualità del lavoro e consapevolezza decisionale al professionista.

## 2. Il dato come patrimonio operativo

Una fattura non è soltanto un documento contabile: contiene informazioni utili agli acquisti, allo stock, allo storico dei prezzi e al costo delle ricette. I dati raccolti durante la ricezione delle merci completano questa conoscenza con lotti e scadenze. Collegare questi elementi permette di trasformare una registrazione amministrativa in conoscenza operativa. La memoria gastronomica comprende inoltre ricette, versioni, rese, costi e storia delle decisioni.

La riforma francese della fatturazione elettronica rafforza questa direzione: dal 1° settembre 2026 tutte le imprese soggette a IVA devono poter ricevere fatture elettroniche tramite una piattaforma accreditata, nei formati strutturati Factur-X, UBL o CII; l’obbligo di emissione per PME e microimprese scatta il 1° settembre 2027. Le fatture fornitori arriveranno sempre più spesso come dati strutturati e non come documenti da interpretare con OCR: per CookOps è un’opportunità tecnica e commerciale da integrare nella roadmap.

## 3. Principi fondatori

Chefside deve essere utile anche in assenza di un modello di intelligenza artificiale. La qualità dei dati e la logica professionale precedono la loro interpretazione da parte dell’AI.
- Acquisire una volta, riutilizzare dove pertinente; evitare duplicazioni e riconciliazioni manuali.
- Normalizzare prodotti, unità, identificativi e riferimenti; preservare provenienza e storico.
- Mantenere responsabilità chiare per ciascun dato, anche quando viene condiviso tra applicazioni.
- Favorire interoperabilità e portabilità, senza imporre un unico fornitore AI.

## 4. Architettura modulare

Fiches-recettes gestisce ricette, rese, allergeni e costing; CookOps organizza acquisti, fatture e stock e configura i piani HACCP (pulizie, temperature, profili delle etichette); Traccia è l’applicazione mobile che esegue questi piani sul campo e raccoglie tracciabilità, registrazioni e alert. Questi sono perimetri funzionali di riferimento: le sovrapposizioni e la titolarità dei singoli dati devono essere definite durante l’integrazione. La sovrapposizione più concreta riguarda il catalogo prodotti e fornitori, presente sia in Fiches-recettes sia in CookOps: va scelta una fonte autorevole e un sistema di identificativi condivisi prima di estendere i flussi.

## 5. Tre livelli distinti

Il backend conserva le regole del mestiere e i calcoli riproducibili. Le API permettono l’integrazione applicativa; i server MCP espongono strumenti e contesto a client AI compatibili. Il livello interpretativo e agentico può rimanere esterno: analisi, pianificazione e orchestrazione di operazioni vengono svolte dal sistema scelto dall’utente.
- Livello applicativo: dati, validazioni, calcoli deterministici, procedure e autorizzazioni.
- Livello di interoperabilità: API, contratti dati, server MCP e documentazione degli strumenti.
- Livello agentico opzionale: un client esterno può combinare più MCP, anche di servizi non Chefside, per raggiungere obiettivi definiti dal professionista.

## 6. Scelta economica e tecnologica

L’orientamento è non sviluppare, in via prioritaria, un agente proprietario. Delegare l’orchestrazione a strumenti esterni riduce il lavoro di sviluppo e può trasferire i costi di inferenza al cliente o al suo provider. Rimangono costi di hosting, sicurezza e manutenzione, oltre alla dipendenza dalle capacità dei client. MCP non garantisce da solo interoperabilità semantica, autonomia, compatibilità universale o risparmio economico.

Questa scelta presuppone un cliente che dispone di un client AI e sa collegarlo ai server MCP: oggi è una minoranza dei ristoratori. Per tutti gli altri, Chefside deve offrire direttamente gli esiti più utili in forma deterministica (per esempio un audit settimanale integrato su prezzi, costi e tracciabilità), così che il valore non dipenda dall’uso dell’AI.

## 7. Esempio di utilizzo trasversale

Un agente esterno incaricato di preparare un audit settimanale potrebbe recuperare prezzi di acquisto, costi ricetta, giacenze e anomalie di tracciabilità; confrontare i risultati; proporre priorità e motivarle. Chefside fornisce i dati e gli strumenti autorizzati, non necessariamente il motore che decide la sequenza delle azioni. L’esempio descrive un obiettivo futuro, non una funzionalità già verificata.

## 8. Sicurezza e responsabilità

La sicurezza non può dipendere dalle istruzioni impartite al modello. Autenticazione, isolamento tra aziende, permessi, validazione, tracciamento delle operazioni e protezione dei dati devono essere garantiti dal backend. La condivisione con AI esterne richiede attenzione alla riservatezza e alle condizioni del provider.
- Privilegiare inizialmente strumenti in sola lettura e accesso limitato al necessario.
- Separare analisi, proposta e scrittura; richiedere approvazione umana per operazioni sensibili.
- Non consentire alterazioni arbitrarie di allergeni, DLC o registrazioni HACCP; mantenere i controlli professionali e sanitari indipendenti dall’AI.

## 9. Roadmap proposta

L’ordine seguente è una proposta di lavoro, non un impegno di calendario né un audit dello stato del codice.
- Consolidare le applicazioni e la qualità dei dati; definire identificativi, unità e fonti autorevoli, a partire dalla decisione sul catalogo prodotti e fornitori condiviso tra Fiches-recettes e CookOps.
- Ricevere le fatture elettroniche strutturate (Factur-X, UBL, CII) tramite piattaforma accreditata, riducendo il ricorso all’OCR.
- Offrire report deterministici integrati per chi non utilizza un client AI.
- Integrare i cataloghi e i flussi tra applicazioni, evitando sincronizzazioni incoerenti.
- Consolidare i MCP in lettura, documentarli e testarli con client compatibili.
- Validare sul campo con l’uso personale e un piccolo gruppo di ristoratori.
- Documentare missioni agentiche riutilizzabili: audit economico, monitoraggio prezzi, revisione HACCP.
- Valutare scritture circoscritte e autorizzate soltanto dopo la maturazione dei controlli.

## 10. Criteri di successo e questioni aperte

Misurare tempo di reinserimento evitato, qualità e completezza dei dati, affidabilità dei costi, facilità di consultazione, utilità delle decisioni e costo totale di esercizio, con alcuni indicatori misurati rispetto a un valore di partenza: minuti di lavoro per fattura, percentuale di righe di fattura collegate automaticamente al catalogo, scarto tra food cost teorico e reale. Restano da definire il cliente di riferimento, il modello economico e il primo problema da risolvere per lui; inoltre il modello di identità condivisa, le politiche di sincronizzazione, i confini tra moduli, i client supportati e le condizioni per eventuali azioni in scrittura.

**Principio guida: Chefside non deve necessariamente essere un’intelligenza artificiale per la ristorazione. Può essere l’infrastruttura che permette all’intelligenza artificiale di comprendere la ristorazione.**
