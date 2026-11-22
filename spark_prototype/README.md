# Spark Money · prototipo dell'algoritmo

## Dove va cosa (guida rapida)

```
spark_prototype/
├── input/                  ← I TUOI FILE VANNO QUI (vedi input/LEGGIMI.txt)
│   ├── estratto_revolut.csv       obbligatorio: export CSV di Revolut (uno solo)
│   ├── etichette_compilate.xlsx   opzionale: per misurare l'accuratezza
│   └── llm_answers.json           opzionale: risposte LLM per negozi sconosciuti
├── output/                 ← generato dagli script, non toccare a mano
│   ├── simulazione/               risultati di run.py (dati finti)
│   └── reale/                     risultati di run_real.py (DATI PERSONALI)
├── dashboard.py            ← interfaccia grafica: python dashboard.py
├── dashboard.html          pagina della dashboard
├── .env                    ← la tua chiave API (non va su git, vedi .env.example)
├── run.py                  simulazione con 1.000 utenti finti
├── run_real.py             analisi del tuo estratto conto
├── spark/                  codice dell'algoritmo (cascata, regole, grafico)
└── real/                   lettore CSV Revolut + dizionario marchi
```

**Il modo più semplice: la dashboard.**

```bash
python dashboard.py      # si apre http://127.0.0.1:8765 nel browser
```

Carichi i file trascinandoli, premi un bottone, vedi i risultati e scarichi gli Excel.
Gira solo sul tuo computer (ascolta su 127.0.0.1). Per chiuderla: Ctrl+C nel terminale.

Stesso flusso da terminale:
1. Copia l'export Revolut in `input/` → `python run_real.py`
2. Apri `output/reale/etichette.xlsx`, compila la colonna F, salvalo come
   `input/etichette_compilate.xlsx`
3. Rilancia `python run_real.py`: trova le etichette da solo e stampa l'accuratezza.


Prototipo in Python della categorizzazione automatica delle transazioni e dei numeri
della dashboard (saldo disponibile, budget, spese fisse, risparmio, momenti).
Tutti i dati sono **sintetici**: niente dati di clienti veri.

## Come si avvia

```bash
pip install numpy scipy scikit-learn matplotlib
python run.py                  # 1.000 utenti finti, 4 mesi, circa 5 secondi
python run.py --users 3000     # simulazione più grande
```

Risultati in `output/simulazione/`:
- `risultato_console.txt` il report completo
- `cascata.png` il grafico per il documento
- `simulazione_mensile.csv` i numeri mese per mese
- `giulia_transazioni.csv` le transazioni dell'utente della dashboard, con categoria e livello

## L'idea: una cascata, dal livello più economico al più costoso

Ogni transazione si ferma al primo livello che sa rispondere:

| # | Livello | Come funziona | Costo |
|---|---------|---------------|-------|
| 1 | Correzione utente | L'utente ha già corretto quell'esercente | zero |
| 2 | Dizionario catene | Lista curata di marchi (Despar, Netflix, Glovo...) | zero |
| 3 | Cache esercenti | Esercenti già risolti una volta, per tutti i clienti | zero |
| 4 | Regole bonifici/SDD | Causale (AFFITTO...) e creditore dell'addebito diretto | zero |
| 5 | MCC | Codice categoria del circuito, quando non è ambiguo | zero |
| 6 | Modello ML | Regressione logistica su n-grammi del nome + MCC | millisecondi di CPU |
| 7 | LLM, di notte | Solo esercenti che nessuno ha saputo risolvere | a pagamento, ma una volta per esercente |

Tre scelte tengono bassi i costi:

1. **Il costo è per esercente, non per transazione.** Il risultato dell'LLM finisce nella
   cache e vale per tutti i clienti. Nella simulazione triplicare gli utenti (da 1.000 a 3.000)
   non cambia quasi il numero di esercenti mandati all'LLM (114 contro 119 nel primo mese),
   e il numero scende quasi a zero dopo pochi mesi.
2. **A lotti, di notte.** Una richiesta classifica 50 esercenti. Nessuno si accorge se una spesa
   strana viene categorizzata qualche ora dopo.
3. **Il modello impara gratis.** Le correzioni degli utenti diventano regole personali; quando
   3 utenti correggono lo stesso esercente allo stesso modo, la correzione vale per tutti.
   Il modello ML si riaddestra ogni mese su tutto quello che è stato risolto.

Le cose che non hanno bisogno di ML restano regole semplici: spese ricorrenti (stesso
destinatario, circa ogni 30 giorni, importo simile, almeno 3 volte), aumento degli abbonamenti
(ultimo importo contro la mediana dei precedenti), saldo disponibile (saldo meno spese fisse
attese prima della prossima entrata), risparmio di fine mese (avanzo del budget, mai più di
quanto si può spostare in sicurezza).

## Privacy

- All'LLM arrivano solo **nome dell'esercente e MCC**: nessun nome di cliente, IBAN o importo.
- Le farmacie (MCC 5912) non hanno una categoria dettagliata: sono dati sanitari.
- I "momenti" partono solo con consenso esplicito (`moments_opt_in`).

## Cosa è vero e cosa è simulato

- **Vero:** il codice della cascata, delle regole e dei calcoli. Gira così com'è.
- **Simulato:** clienti, esercenti e transazioni. Anche l'LLM, di default, è un sostituto offline
  (`MockLLM`) che imita conoscenze generali sui nomi dei negozi.
- **Le percentuali di accuratezza non valgono come risultato.** Sono alte perché i dati
  finti sono più puliti di quelli veri. Il prototipo dimostra il meccanismo e l'andamento dei
  costi; l'accuratezza reale va misurata in un pilota con transazioni anonimizzate della banca.

## Provarlo sui propri movimenti (export Revolut)

```bash
python run_real.py          # legge il .csv che trova in input/
```

Legge l'export CSV di Revolut, categorizza ogni uscita e calcola spese fisse, entrate
ricorrenti, saldo disponibile, spesa media per categoria e ordini a domicilio. Gira tutto in
locale: con l'opzione di default non esce niente dal computer.

Differenze rispetto alla simulazione, perché un estratto conto ha meno dati di una banca:
- niente MCC e niente codice del negozio, quindi il livello MCC non c'è;
- niente modello ML: con i dati di una persona sola non ha da cosa imparare;
- il livello LLM usa le risposte in `input/llm_answers.json`, date guardando **solo il
  nome** del negozio (o il modello vero con `--llm claude`). Senza quel file, i negozi fuori
  dal dizionario restano «da verificare».

Per misurare l'accuratezza: compila `output/reale/etichette.xlsx` (colonna F, dal menu) con la
categoria giusta di ogni negozio, salvalo come `input/etichette_compilate.xlsx` e rilancia
`python run_real.py`.
Ti dice quanti pagamenti categorizza da solo, quanti giusti, per livello, e quante correzioni
servirebbero mese per mese.

**`input/` e `output/reale/` contengono dati personali: non condividetela e non mettetela negli allegati.**
Nei documenti della challenge vanno solo i risultati aggregati.

## Categorie e sottocategorie (dati veri)

Ogni movimento ha una categoria principale e una sottocategoria, per esempio
Benessere personale › Palestra e sport, Drogheria e cosmesi, Barbiere ed estetica,
Farmacia, Integratori. L'elenco completo è in `real/brands.py` (`TAXONOMY`).

La cascata sui dati veri:

| # | Livello | Esempio |
|---|---------|---------|
| 1 | Correzione utente | hai detto che Sisal per te è Svago |
| 2 | Dizionario catene | DM DROGERIE → Benessere personale › Drogheria |
| 3 | Parole chiave | qualsiasi nome con TABACCHERIA/TABACCHI/ESTANCO → Tabacchi › Tabaccheria; FARMACIA, PIZZERIA, GELATERIA, PANIFICIO, GYM, BARBERSHOP... anche in tedesco e spagnolo |
| 3b | Negozio gemello | «Rossi Mario» = «ROSSI MARIO TABACCHI» → stessa categoria |
| 4 | Regole bonifici | affitto, investimenti, bonifici |
| 5 | LLM | `input/llm_answers.json`, accetta "Categoria" o "Categoria > Sottocategoria" |

Le parole chiave valgono in ordine: «BAR TABACCHI» è una tabaccheria, «GELATERIA BAR» una
gelateria. I nomi riconosciuti vengono ricordati in `output/reale/negozi_conosciuti.json`,
così i gemelli funzionano anche su estratti successivi.

## OpenStreetMap: negozi sconosciuti senza API e senza chiave

`python run_real.py --osm` (o l'interruttore nella dashboard) scarica una volta da
OpenStreetMap l'elenco pubblico di bar, ristoranti, negozi, palestre... delle città in
`OSM_CITIES` (nel `.env`, default `Alto Adige`) e lo salva in `output/reale/osm/` per 30 giorni.
Poi confronta i nomi del tuo estratto con quella lista **sul tuo computer**: a OpenStreetMap
arriva solo il nome della città.

- Abbina solo nomi identici («Da Gino» = «Da Gino») o che iniziano uguale («Weinstube» = «Weinstubenhaus»),
  e solo se tutti i locali con quel nome sono dello stesso tipo. Niente somiglianze vaghe:
  «Rossis» non è «Rossi».
- Il tipo di locale (`shop=tobacco`, `amenity=bar`...) diventa categoria e sottocategoria
  (tabella in `real/osm.py`).
- Viene dopo dizionario e parole chiave e prima dell'LLM: quello che trova OSM non si paga.
- Città molto grandi (Milano) a volte vanno in timeout sui server gratuiti: vengono saltate
  con un avviso, riprova più tardi.

## Usare un LLM per i negozi sconosciuti (opzionale): Gemini o Claude

1. `pip install google-genai` (per Gemini) oppure `pip install anthropic` (per Claude)
2. Chiave: nella dashboard scegli il provider, incolla la chiave e «Salva chiave».
   Oppure copia `.env.example` come `.env` e compilalo. Il `.env` resta solo sul tuo computer.
   Chiave Gemini: https://aistudio.google.com/apikey
3. Dashboard: attiva «Usa un LLM per i negozi che non riconosce» e premi Analizza.
   Da terminale: `python run_real.py --llm gemini` (o `claude`, o `auto` = quello del `.env`).

Modelli di default: `gemini-3.5-flash-lite` (economico, ragionamento basso) e
`claude-opus-5-5`. Si cambiano con `GEMINI_MODEL` e `SPARK_LLM_MODEL` nel `.env`.

Come funziona:
- arrivano ad Anthropic **solo i nomi** dei negozi che dizionario, parole chiave e gemelli non
  hanno riconosciuto, 50 per richiesta. Niente importi, IBAN o nomi di clienti;
- la risposta è vincolata da uno schema JSON: può essere solo una delle sottocategorie
  («Ristoranti e bar > Bar e caffè»...) oppure «NON SO», se dal nome non si capisce;
- le risposte finiscono in `output/reale/risposte_llm_cache.json`: un negozio non viene mai
  chiesto due volte. Le tue risposte in `input/llm_answers.json` hanno sempre la precedenza;
- modello di default `claude-opus-5-5`, cambiabile con `SPARK_LLM_MODEL` nel `.env`.

Anche `python run.py --llm claude` usa il modello vero sulla simulazione, ma con migliaia di
esercenti finti fa molte richieste: meglio non lanciarlo senza motivo.
In banca si userebbe un modello ospitato in UE o installato in casa.

## Struttura

```
run.py                 simulazione + demo di Giulia + report
spark/config.py        categorie, tabelle MCC, soglie
spark/normalize.py     "POS PAN.ROSSI M. 0291 BZ" -> "PAN ROSSI"
spark/categorizer.py   la cascata
spark/llm.py           LLM finto (default) e LLM vero (opzionale)
spark/insights.py      spese ricorrenti, saldo disponibile, budget, risparmio, momenti
spark/synthetic.py     generatore di esercenti e transazioni finte
spark/demo_user.py     Giulia, con gli stessi numeri della dashboard
spark/chart.py         il grafico
run_real.py            analisi dell'export Revolut
real/revolut.py        lettore del CSV Revolut
real/brands.py         dizionario dei marchi e categorie per i dati veri
```
