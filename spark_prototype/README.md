# Spark Money · prototipo dell'algoritmo

Spark Money categorizza da sola le spese di un conto corrente e calcola i numeri della
dashboard: saldo disponibile, spese fisse, budget per categoria, risparmio.

Questo prototipo in Python fa due cose:

| | Cosa fa | Dati |
|---|---|---|
| **Simulazione** (`run.py`) | mostra come si comporta l'algoritmo in una banca con 1.000 clienti e come calano i costi mese dopo mese | finti, generati dal codice |
| **Analisi reale** (`run_real.py`) | applica l'algoritmo al tuo estratto conto Revolut e misura quanto ci azzecca | i tuoi movimenti, solo sul tuo computer |

Tutte e due si usano dalla **dashboard**, una pagina web che gira in locale.

---

## Avvio rapido

Serve Python 3.10 o più recente (provato con 3.13).

```bash
cd spark_prototype
pip install -r requirements.txt
python dashboard.py
```

Si apre `http://127.0.0.1:8765` nel browser. Da lì:

1. **Carica i file**: trascina l'export CSV di Revolut nel primo riquadro.
2. **Esegui**: premi «Analizza estratto». Facoltativo: attiva OpenStreetMap e/o un LLM per i
   negozi che il sistema non riconosce.
3. **Guarda i risultati**: spesa per categoria (clicca per le sottocategorie), chi ha deciso
   ogni pagamento, uscite ed entrate per mese, negozi ancora da verificare, Excel da scaricare.

La scheda «Simulazione» lancia `run.py` con il numero di utenti che scegli.
Per chiudere la dashboard: `Ctrl+C` nel terminale.

> Come esportare da Revolut: app › Conto › Estratto conto › formato Excel/CSV, periodo a scelta.

---

## Dove vanno i file

```
spark_prototype/
├── input/                     ← I TUOI FILE (vedi input/LEGGIMI.txt)
│   ├── <export Revolut>.csv          obbligatorio, uno solo
│   ├── etichette_compilate.xlsx      facoltativo, per misurare l'accuratezza
│   ├── llm_answers.json              facoltativo, solo da terminale: risposte «LLM» scritte a mano (meglio le correzioni)
│   ├── correzioni.json               le tue correzioni dalla dashboard («Correggi le categorie»)
│   └── archivio/                     i CSV vecchi, spostati qui dalla dashboard
├── output/                    ← lo scrivono gli script, non serve toccarlo
│   ├── simulazione/                  risultati di run.py (dati finti)
│   └── reale/                        risultati di run_real.py (DATI PERSONALI)
├── .env                       ← chiavi API e impostazioni (creato da te o dalla dashboard)
├── .env.example                      modello del .env
├── dashboard.py / .html       interfaccia grafica
├── run.py                     simulazione
├── run_real.py                analisi dell'estratto conto
├── spark/                     cuore dell'algoritmo (cascata, regole, LLM, impostazioni)
└── real/                      parte per i dati veri (lettore Revolut, categorie, OpenStreetMap)
```

`input/`, `output/reale/` e `.env` sono nel `.gitignore`: **non finiscono mai su GitHub.**

---

## L'idea: una cascata, dal livello più economico al più costoso

Ogni transazione si ferma al primo livello che sa rispondere. I livelli gratuiti risolvono
quasi tutto; il modello a pagamento vede solo quello che resta, una volta per negozio.

### Nella simulazione (come sarebbe in banca)

| # | Livello | Come funziona | Costo |
|---|---|---|---|
| 1 | Correzione utente | l'utente ha già corretto quell'esercente | zero |
| 2 | Dizionario catene | lista curata di marchi (Despar, Netflix, Glovo...) | zero |
| 3 | Cache esercenti | esercenti già risolti una volta, per tutti i clienti | zero |
| 4 | Regole bonifici/SDD | causale (AFFITTO...) e creditore dell'addebito diretto | zero |
| 5 | MCC | codice categoria del circuito, quando non è ambiguo | zero |
| 6 | Modello ML | regressione logistica su n-grammi del nome + MCC | millisecondi di CPU |
| 7 | LLM, di notte | solo esercenti che nessuno ha saputo risolvere | a pagamento, una volta per esercente |

Tre scelte tengono bassi i costi:

1. **Il costo è per esercente, non per transazione.** La risposta dell'LLM finisce in cache e
   vale per tutti i clienti. Triplicando gli utenti (da 1.000 a 3.000) gli esercenti mandati
   all'LLM restano quasi gli stessi (114 contro 119 nel primo mese) e dopo pochi mesi scendono
   quasi a zero.
2. **A lotti, di notte.** Una richiesta classifica 50 esercenti. Nessuno si accorge se una spesa
   strana viene categorizzata qualche ora dopo.
3. **Il sistema impara gratis.** Le correzioni degli utenti diventano regole personali; quando
   3 utenti correggono lo stesso esercente allo stesso modo, la correzione vale per tutti.
   Il modello ML si riaddestra ogni mese.

### Sul tuo estratto conto

Un estratto Revolut ha meno informazioni di una banca: niente codice MCC, niente storico di
altri clienti. Per questo il modello ML non c'è, l'MCC si usa solo se il file lo contiene, e
al loro posto ci sono altri livelli:

| # | Livello | Esempio | Costo |
|---|---|---|---|
| 1 | Correzione utente | per te un negozio va in «Svago» e non in «Ristoranti e bar» | zero |
| 2 | Dizionario catene | DM DROGERIE → Benessere personale › Drogheria e cosmesi | zero |
| 3 | Parole chiave | un nome con TABACCHERIA, TABACCHI o ESTANCO è per forza una tabaccheria; lo stesso per FARMACIA, PIZZERIA, GELATERIA, PANIFICIO, GYM, BARBERSHOP... in italiano, tedesco e spagnolo | zero |
| 3b | Nome simile | «Rossi Mario» è lo stesso negozio di «ROSSI MARIO TABACCHI» | zero |
| 3c | MCC | solo se il CSV ha una colonna `mcc`: 5812 → Ristorante, 5993 → Tabaccheria | zero |
| 4 | OpenStreetMap | il nome compare sulla mappa come `amenity=bar` → Ristoranti e bar | zero, facoltativo |
| 5 | Regole bonifici | affitto, investimenti, bonifici a persone | zero |
| 6 | LLM | Gemini o Claude, solo per i negozi rimasti | centesimi, facoltativo |
| | Da verificare | quello che nessuno ha saputo dire | |

Le parole chiave valgono in ordine: «BAR TABACCHI» è una tabaccheria, «GELATERIA BAR» una
gelateria, «SUSHIBAR» un ristorante. I nomi riconosciuti vengono ricordati in
`output/reale/negozi_conosciuti.json`, così i gemelli funzionano anche sugli estratti successivi.

Il «nome simile» eredita la categoria da un nome più completo già riconosciuto dalle parole
chiave, da OpenStreetMap o dall'LLM, ma solo se in comune c'è una parola distintiva: «Bar» o
«Tabacchi» da soli non bastano. Così l'LLM (o una parola chiave) capisce il nome completo e il
nome simile lo estende alle versioni abbreviate dello stesso negozio.

Cosa aggiunge ogni livello, su un estratto reale di 14 mesi (425 pagamenti con carta
etichettati a mano), senza LLM:

| Livelli attivi | Categorizzati da soli | Di questi, giusti | Giusti sul totale | Correzioni in 14 mesi |
|---|---|---|---|---|
| Dizionario catene e regole | 49% | 100% | 49% | 24 |
| + parole chiave | 67% | 100% | 67% | 10 |
| + nome simile | 85% | 100% | 85% | 8 |
| + OpenStreetMap | 86% | 100% | 86% | 7 |

Con il codice MCC (simulato sui negozi rimasti, con il codice che avrebbero con buona
probabilità) si arriva a **98% giusti sul totale e 3 correzioni**, con MCC e LLM al 99%: vedi sotto.

Tutti questi livelli sono gratuiti, e nessuno ha sbagliato: ogni pagamento categorizzato in
automatico corrisponde all'etichetta. Quello che manca al 100% è «da verificare»: negozi con
nomi che non dicono niente.

Limite da dire chiaramente: le parole chiave sono state scritte dopo aver visto questo
estratto. Sono parole generiche (TABACCHERIA, PIZZERIA, FARMACIA...), ma il 100% è di sicuro
ottimistico, e il «nome simile» poggia su pochi negozi. La prova vera è far girare lo script
sull'export di un'altra persona: se lì le parole chiave restano intorno al 90%, il risultato
regge.

---

## Categorie e sottocategorie

Ogni movimento ha una categoria principale e una sottocategoria. L'elenco completo, le catene e
le parole chiave sono in `real/brands.py`.

| Categoria | Sottocategorie |
|---|---|
| Spesa alimentare | Supermercato, Alimentari e minimarket, Panetteria e pasticceria, Macelleria e gastronomia, Mercato |
| Ristoranti e bar | Bar e caffè, Ristorante e pizzeria, Fast food e street food, Consegne a domicilio, Gelateria, Pub e cocktail bar |
| Svago e uscite | Discoteche e serate, Biglietti ed eventi, Cinema, musei e spettacoli, Viaggi e alloggi, Videogiochi |
| Trasporti | Mezzi pubblici, Treni e bus, Voli, Taxi e ride sharing, Bici e monopattini, Carburante, Parcheggi e pedaggi |
| Shopping | Abbigliamento e scarpe, Online e marketplace, Usato, Elettronica, Casa e fai da te, Articoli sportivi, Libri e giornali, Altri negozi |
| Benessere personale | Palestra e sport, Drogheria e cosmesi, Barbiere ed estetica, Farmacia, Integratori, Ottica |
| Tabacchi e giochi | Tabaccheria, Scommesse e lotterie |
| Abbonamenti | Streaming video, Musica, Telefonia, Cloud e software, Canone e commissioni |
| Casa e bollette | Affitto, Bollette |
| Trasferimenti | Bonifici e ricariche |
| Risparmio e investimenti | Investimenti |
| Altro | Autoscuola e pratiche auto, Servizi, Wallet e intermediari (Alipay, WeChat Pay: spesa vera, negozio sconosciuto) |

---

## Codice MCC (se il CSV ce l'ha)

L'export di Revolut non contiene l'MCC, ma altri export sì. Se il CSV ha una colonna chiamata
`mcc`, `MCC code`, `codice MCC` o `merchant category code`, lo script la usa da solo:

- il report lo dice subito: «Codice MCC presente in N pagamenti con carta su M»;
- il livello MCC viene dopo parole chiave e nome simile: decide i negozi che il nome non
  spiega, con categoria e sottocategoria (tabella `MCC` in `real/brands.py`);
- i codici generici (5999 vendita varia, 7299 servizi vari, 7999 svago, 6012 servizi
  finanziari...) non decidono niente, ma vengono passati all'LLM come indizio;
- i codici ambigui (5813: bar, pub **e** discoteche) vanno all'LLM insieme al nome; la tabella
  decide solo se l'LLM risponde «NON SO» o se l'LLM non è attivo;
- all'LLM arriva il codice con il suo significato («MCC 5993 (cigar stores, tobacconists)»),
  perché un modello non conosce a memoria tutti i codici: in una prova non sapeva cos'è 5993;
- la cache delle risposte LLM distingue «nome» da «nome + MCC»: un negozio chiesto senza
  codice viene richiesto quando il codice diventa noto;
- ogni negozio prende il suo MCC più frequente, e un nome abbreviato può ereditarlo dal nome
  completo (nome simile).

Senza la colonna non cambia niente: il livello viene saltato.

Prova con MCC plausibili assegnati ai negozi rimasti da verificare: i giusti sul totale passano
dall'85% al 98%, le correzioni da 8 a 3; con MCC e LLM (gpt-oss-120b su Groq) al **99%**,
con tutti i pagamenti categorizzati. L'unico errore rimasto viene da un codice inventato per
la prova: un'associazione sportiva a cui era stato dato 5813 (bar) invece del più probabile
7997 (club sportivi). È una stima: con gli MCC veri va rimisurato.

## Città del negozio (contesto per l'LLM)

Nei dati di una banca ogni pagamento con carta porta nome, città e paese dell'esercente
(ISO 8583, campo 43) oltre all'MCC. L'export Revolut no. Lo script usa la città quando c'è:

- colonna `city` / `città` / `merchant city` (e `country` / `paese`) nel CSV;
- altrimenti una città scritta nella descrizione («Palestra Sole Bolzano», «Bar Roma Bz»), che
  il nome pulito perde;
- all'LLM arriva come `in Bolzano, IT`, insieme a nome e MCC: esce solo il dato del negozio,
  non del cliente;
- la cache distingue «nome» da «nome | città»: un negozio chiesto senza città viene richiesto
  quando la città diventa nota.

Un export Revolut ha la città solo dove compare nella descrizione: pochi pagamenti.

## Misurare l'accuratezza

1. Dopo il primo giro, apri `output/reale/etichette.xlsx` (si scarica anche dalla dashboard).
2. Nella colonna F scegli dal menu la categoria giusta di ogni negozio. Bastano quelli con più
   pagamenti, sono in cima.
3. Salvalo come `input/etichette_compilate.xlsx` (o caricalo nel secondo riquadro della dashboard).
4. Rilancia: il report dice quanti pagamenti categorizza da solo, quanti giusti, per livello,
   quali errori fa e quante correzioni servirebbero mese per mese.

---

## Negozi sconosciuti: OpenStreetMap (gratis, senza chiave)

Attiva «Cerca i negozi sconosciuti su OpenStreetMap» nella dashboard, o da terminale
`python run_real.py --osm`.

- Scarica **una volta** l'elenco pubblico di bar, ristoranti, negozi, palestre... delle città in
  `OSM_CITIES` (nel `.env` o dal campo nella dashboard, default `Alto Adige`) e lo tiene in
  `output/reale/osm/` per 30 giorni.
- Il confronto con i tuoi movimenti avviene **sul tuo computer**: a OpenStreetMap arriva solo il
  nome della città.
- Abbina solo nomi identici («Da Gino» = «Da Gino») o che iniziano uguale («Weinstube» =
  «Weinstubenhaus»), e solo se tutti i locali con quel nome sono dello stesso tipo. Niente
  somiglianze vaghe: «Rossis» non è «Rossi».
- Aiuta poco sui pagamenti POS intestati alla ragione sociale, che sulla mappa non c'è.
- I server gratuiti a volte sono occupati: una città che va in timeout (succede con Milano)
  viene saltata con un avviso. Riprova più tardi.

## Negozi sconosciuti: LLM (Gemini, Claude o modello aperto, facoltativo)

1. Crea una chiave: Gemini su https://aistudio.google.com/apikey, oppure Anthropic.
2. Nella dashboard scegli il provider, incolla la chiave e premi «Salva chiave».
   In alternativa copia `.env.example` come `.env` e compilalo.
3. Attiva «Usa un LLM per i negozi che non riconosce» e premi Analizza.
   Da terminale: `python run_real.py --llm gemini` (oppure `claude`, o `auto` = quello del `.env`).

Come funziona:

- vengono inviati **solo i nomi** dei negozi che nessun livello gratuito ha riconosciuto,
  50 per richiesta. Niente importi, IBAN o nomi di persone;
- la risposta è vincolata da uno schema JSON: può essere solo una delle sottocategorie oppure
  «NON SO» quando dal nome non si capisce (meglio nessuna risposta che una sbagliata);
- le risposte restano in `output/reale/risposte_llm_cache.json`: un negozio non si paga due
  volte. Le tue risposte in `input/llm_answers.json` hanno sempre la precedenza.

| Provider | Modello di default | Variabile per cambiarlo |
|---|---|---|
| Google Gemini | `gemini-3.5-flash-lite` (economico, ragionamento basso) | `GEMINI_MODEL` |
| Anthropic Claude | `claude-opus-5-5` | `SPARK_LLM_MODEL` |
| Modello aperto | `openai/gpt-oss-120b` su Groq | `OPEN_LLM_MODEL`, `OPEN_LLM_URL` |

### Modello aperto (Groq oggi, server della banca domani)

Il provider «Modello aperto» parla l'API compatibile OpenAI: la stessa di Groq, OpenRouter,
vLLM, Ollama, llama.cpp. Per provarlo gratis:

1. crea una chiave su https://console.groq.com/keys (inizia con `gsk_`);
2. dashboard › «Modello aperto» › incolla la chiave › «Salva chiave»;
3. attiva l'LLM e premi Analizza (da terminale: `python run_real.py --llm aperto`).

Default: `openai/gpt-oss-120b` su Groq. In banca basta cambiare `OPEN_LLM_URL` con l'indirizzo
del server interno (senza chiave). Se il piano gratuito risponde «troppe richieste» (429), lo
script aspetta il tempo indicato dal server e riprova.

Misura sui 41 negozi etichettati:

| | Negozi giusti | Sbagliati | NON SO | Pagamenti giusti |
|---|---|---|---|---|
| Modello piccolo in locale (qwen3:8b, Mac M4) | 28 | 10 | 3 | 58% |
| gpt-oss-120b su Groq, da solo | 29 | 5 | 7 | 65% |
| Livelli gratuiti dello script | | | | 84% |

Nella cascata il modello vede solo i 45 negozi rimasti: risponde per 9 (tutti plausibili,
5 su 5 giusti tra quelli etichettati) e dice «NON SO» agli altri. Giusti sul totale: da 84% a
85%. Non sbaglia, ma aggiunge poco: i negozi rimasti hanno nomi che nessun modello può capire
senza altre informazioni (MCC, importi tipici, orari, ricerca sul web).

Attenzione: nel piano gratuito di Gemini, Google può usare i dati inviati per migliorare i suoi
prodotti. Con la fatturazione attiva no.

`llm_answers.json` scritto a mano ha questa forma:

```json
{"answers": {"DA GINO": "Ristoranti e bar > Ristorante e pizzeria", "ROSSI": "Shopping"}}
```

---

## Privacy

- Tutto gira in locale. La dashboard ascolta solo su `127.0.0.1`, quindi non è raggiungibile da
  altri computer.
- Senza OpenStreetMap e senza LLM non esce niente dal computer.
- Con OpenStreetMap esce solo il nome della città. Con l'LLM escono solo i nomi dei negozi
  sconosciuti.
- `input/`, `output/reale/` e `.env` contengono dati personali o chiavi: non vanno condivisi né
  allegati. Nei documenti della challenge vanno solo risultati aggregati.
- Nel modello per la banca: le farmacie (MCC 5912) restano senza dettaglio perché sono dati
  sanitari, e i «momenti» partono solo con consenso esplicito (`moments_opt_in`).

## Cosa è vero e cosa è simulato

- **Vero:** il codice della cascata, delle regole e dei calcoli, e l'analisi del tuo estratto.
- **Simulato:** clienti, esercenti e transazioni di `run.py`. Anche l'LLM della simulazione, di
  default, è un sostituto offline (`MockLLM`).
- **Le percentuali della simulazione non valgono come risultato:** sono alte perché i dati finti
  sono più puliti di quelli veri. L'accuratezza reale si misura sull'estratto con le etichette, e
  in banca con un pilota su transazioni anonimizzate. In banca si userebbe un modello ospitato
  in UE o installato in casa.

---

## Da terminale

```bash
# Simulazione
python run.py                      # 1.000 utenti finti, 4 mesi, circa 5 secondi
python run.py --users 3000         # più grande
python run.py --llm gemini         # LLM vero: molte richieste, usalo solo se serve

# Analisi reale
python run_real.py                 # usa il CSV in input/ e, se c'è, input/etichette_compilate.xlsx
python run_real.py altro.csv       # un CSV in un altro posto
python run_real.py --osm           # + OpenStreetMap
python run_real.py --llm gemini    # + LLM (gemini | claude | aperto | auto)
python run_real.py --labels file.xlsx
```

Risultati della simulazione in `output/simulazione/`: `risultato_console.txt` (report),
`cascata.png` (grafico), `simulazione_mensile.csv` (numeri per mese), `giulia_transazioni.csv`
(i movimenti di Giulia, l'utente della dashboard).

Risultati dell'analisi reale in `output/reale/`: `transazioni_categorizzate.xlsx` (ogni movimento
con categoria, sottocategoria e livello), `etichette.xlsx` (da compilare).

### Impostazioni nel `.env`

| Variabile | A cosa serve | Default |
|---|---|---|
| `LLM_PROVIDER` | `gemini`, `claude` o `aperto` | quello con la chiave |
| `OPEN_LLM_URL` | server compatibile OpenAI del modello aperto | `https://api.groq.com/openai/v1` |
| `OPEN_LLM_MODEL` | modello aperto | `openai/gpt-oss-120b` |
| `OPEN_LLM_API_KEY` | chiave del servizio (Groq...), non serve per un server interno | |
| `GEMINI_API_KEY` | chiave Google Gemini | |
| `ANTHROPIC_API_KEY` | chiave Anthropic | |
| `GEMINI_MODEL` | modello Gemini | `gemini-3.5-flash-lite` |
| `SPARK_LLM_MODEL` | modello Claude | `claude-opus-5-5` |
| `OSM_CITIES` | città per OpenStreetMap, separate da virgola | `Alto Adige` |

---

## Struttura del codice

```
run.py                 simulazione + demo di Giulia + report
run_real.py            analisi dell'export Revolut: cascata, report, Excel, accuratezza
dashboard.py           server locale della dashboard (solo libreria standard)
dashboard.html         la pagina della dashboard

spark/config.py        categorie, tabelle MCC, soglie della simulazione
spark/normalize.py     "POS PAN.ROSSI M. 0291 BZ" -> "PAN ROSSI"
spark/categorizer.py   la cascata della simulazione
spark/llm.py           LLM finto (MockLLM), Gemini e Claude
spark/env.py           lettura e scrittura del .env
spark/insights.py      spese ricorrenti, saldo disponibile, budget, risparmio, momenti
spark/synthetic.py     generatore di esercenti e transazioni finte
spark/demo_user.py     Giulia, con gli stessi numeri della dashboard
spark/chart.py         il grafico della cascata

real/revolut.py        lettore del CSV Revolut (italiano o inglese, virgola o punto e virgola)
real/brands.py         categorie e sottocategorie, dizionario catene, parole chiave
real/osm.py            download e confronto con OpenStreetMap
```

## Problemi comuni

| Messaggio | Cosa fare |
|---|---|
| «metti UN solo export Revolut .csv in input/» | lascia un solo CSV in `input/`; la dashboard sposta i vecchi in `input/archivio/` |
| «Non riconosco il formato del CSV» | il file non è un export Revolut: altre banche hanno colonne diverse |
| «Mancano librerie Python» nella dashboard | `pip install -r requirements.txt` |
| «La porta 8765 è occupata» | la dashboard è già aperta: vai su http://127.0.0.1:8765 |
| «La chiave ... non è valida» | ricontrolla la chiave nel `.env` o salvala di nuovo dalla dashboard |
| OpenStreetMap: «nessun server Overpass ha risposto» | i server gratuiti sono occupati, riprova tra qualche minuto |
| `CERTIFICATE_VERIFY_FAILED` | Python di python.org su Mac: `pip install certifi` (già in requirements) |
