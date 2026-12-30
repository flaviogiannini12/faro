# FARO Collector — v0.1 (Arena)

Primo backend dati di FARO, prototipo di tesi IED. Questa versione importa **soltanto il dataset ufficiale di Arena**, con licenza CC BY 4.0, da Hugging Face. Non consulta Artificial Analysis, non fa scraping di Arena, non usa un LLM per interpretare i numeri e non modifica il frontend.

## Avvio locale

Python 3.12:

```bash
cd collector
python -m venv .venv
# attivare .venv secondo il proprio sistema operativo
python -m pip install -r requirements.txt
python collector.py
python -m unittest discover -s tests -v
```

L'importazione crea automaticamente `data/faro.sqlite` e `data/export/`, con CSV di tutte le osservazioni e CSV dei soli punteggi overall, riepilogo JSON e attribuzione. Non è previsto inserimento manuale.

`python collector.py --export-only` esporta l'ultima acquisizione riuscita; non contatta la fonte.

## Come funziona

1. Legge la revisione e la licenza del dataset; se la licenza cambia, interrompe il processo.
2. Scarica i cinque file Parquet `latest` alla revisione esatta.
3. Controlla schema, numeri, intervalli di confidenza, date, duplicati e presenza della categoria overall.
4. Registra snapshot, dati originali e provenienza nel database con una transazione unica. Il digest SHA-256 evita duplicati tra esecuzioni; uno snapshot più vecchio non sostituisce uno più nuovo.
5. Produce esportazioni CSV/JSON; se l'acquisizione fallisce, il precedente snapshot rimane attivo.

## Struttura dati

- `ingestion_runs`: storico esecuzioni ed errori.
- `snapshots`: fonte, revisione, link al file specifico, checksum, licenza, data effettiva di pubblicazione e acquisizione.
- `observations`: nome e organizzazione originali del modello, categoria, rating, intervallo, voti, posizione e data.
- `active_snapshots`: riferimento all'ultima acquisizione valida per ciascun compito.

I modelli mantengono le denominazioni originali della fonte. Gli ID sono chiavi **della fonte**, non identificatori canonici cross-provider. Non si presume che varianti Medium/Max, risoluzioni diverse o endpoint con nomi simili coincidano. Il matching tra fonti dovrà essere un passaggio separato e validato.

## Prima importazione reale verificata — 29 dicembre 2026

| Sezione | Righe (tutte le categorie) | Modelli overall | Data overall pubblicata |
|---|---:|---:|---|
| Text-to-Image | 779 | 90 | 2026-12-16 |
| Image Editing | 174 | 67 | 2026-12-16 |
| Text-to-Video | 53 | 53 | 2026-12-22 |
| Image-to-Video | 53 | 53 | 2026-12-22 |
| Video Editing | 14 | 14 | 2026-12-22 |
| **Totale** | **1.073** | **277 osservazioni task/model** | |

179 identità distinte (organizzazione + nome del modello) nell'insieme delle categorie, 171 nei soli record overall. Non equivalgono a 179 applicazioni o a 179 modelli già raccomandabili. 24 osservazioni di sottocategorie risalgono a date precedenti all'overall del relativo compito; le date sono conservate, senza fingere uniformità temporale. Verificato: due importazioni reali consecutive hanno prodotto 5 snapshot e 1.073 osservazioni, senza duplicati; integrità SQLite OK e 6 test superati.

## Collegamento cloud (fase successiva)

Non è stato creato un progetto Supabase e non è stata attivata una schedulazione. Il codice contiene un percorso PostgreSQL opzionale che **deve ancora essere testato su un database FARO dedicato**:

```bash
python -m pip install -r requirements-postgres.txt
# FARO_DATABASE_URL deve essere una credenziale server-side del database dedicato,
# configurata come secret (non in Git e non nel browser).
python collector.py --postgres
```

Lo schema privato `faro_collector` non è destinato alla lettura diretta dal frontend. Prima di attivare l'accesso, verificare permessi, connessione TLS e policy, configurare il job giornaliero e testare l'importazione su Supabase. Non usare il database di altri progetti. Per il motore di raccomandazione serviranno inoltre catalogo canonico, matching tra fonti, prezzi, diffusione e criteri validati. La versione attuale non genera raccomandazioni.

## Provenienza e licenza

Fonte: [Arena Leaderboard Dataset](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Importazione e riformattazione FARO; punteggi originali non modificati. La licenza del dataset è distinta dalla licenza dei singoli modelli. Nessuna affiliazione o approvazione implicita di Arena. Le esportazioni locali contengono l'URL esatto del file e la licenza per ogni record.

## Seconda fonte — Artificial Analysis (adattatore non attivo)

Il modulo `artificial_analysis.py` implementa l'API ufficiale gratuita documentata.
Non fa scraping e **non è abilitato per FARO**: i [termini della piattaforma dati](https://artificialanalysiscdn.com/legal/ProDataPlatformTerms.pdf)
richiedono consenso scritto preventivo per prodotti di benchmarking, comparazione
e selezione di modelli destinati a terzi. Il consenso deve coprire lo specifico
uso di FARO, inclusi incrocio e pubblicazione degli eventuali risultati.
La disponibilità di una chiave API non equivale a tale consenso.

| Benchmark | Endpoint (base: `https://artificialanalysis.ai/api/v2/media/`) |
| --- | --- |
| Testo → immagine | `text-to-image/models/free` |
| Modifica immagine | `image-editing/models/free` |
| Testo → video senza audio | `text-to-video/models/free` |
| Immagine → video senza audio | `image-to-video/models/free` |
| Testo → video con audio | `text-to-video-audio/models/free` |
| Immagine → video con audio | `image-to-video-audio/models/free` |

Campi documentati: identità e nome del modello e del produttore, slug, Elo,
intervallo/confidenza `ci_95` (anche nullo), tier. Non si presume che prezzo,
voti o data di rilascio siano disponibili in questi endpoint. I punteggi non
vengono confrontati direttamente con Arena: le scale sono indipendenti.

**Dopo avere ottenuto un'autorizzazione scritta adeguata**, conservare il documento
privatamente (mai in GitHub), configurare `AA_API_KEY` come variabile d'ambiente
segreta e avviare dalla directory collector:

```bash
python artificial_analysis.py --permission-file /percorso/privato/autorizzazione.pdf --confirm-authorized-scope
```

La conferma è responsabilità dell'operatore; l'hash del documento è solo un
riferimento di audit, non una verifica automatica dell'autorizzazione. L'import
si interrompe se manca la conferma, il documento o la chiave. Il database
`data/private/aa.sqlite` è distinto da Arena e ignorato da Git. Nessun dato
Artificial Analysis viene reso pubblico, fuso con Arena o esportato da questo
modulo; eventuali usi ulteriori richiedono un'autorizzazione di ambito adeguato.
Non è configurata alcuna esecuzione periodica. Gli snapshot sono atomici,
deduplicati per contenuto e versionati; la vista `aa_latest` conserva la provenienza,
la data di acquisizione e la distinzione audio/silent.

Test locali, senza rete e con dati interamente sintetici:

```bash
python -m unittest discover -s tests -v
```

## Catalogo centrale dei modelli (v1)

Il catalogo si trova nello stesso database del collector Arena. Non sostituisce
e non modifica i benchmark originali: assegna un ID FARO stabile a ogni
modello/variante osservato e conserva la relazione con ciascuna identità
originale del fornitore di dati. Una variante può avere più capacità (es.
text-to-image e image-edit), senza essere duplicata per ogni benchmark.

- `catalog_providers`: produttori (alias noti, non matching approssimativo).
- `catalog_models`: identità canoniche a livello di variante, con UUID stabile.
  Le varianti con qualità, risoluzione, versione, modalità o precisione
  differente restano distinte; le famiglie commerciali non sono ancora deduplicate.
- `catalog_sources`: registro delle fonti e attribuzioni, non prova dell'accesso.
- `catalog_source_models`: ID sorgente, etichetta originale, ID FARO e stato:
  `anchor` (identità Arena con osservazione overall), `confirmed` (collegamento
  verificato con evidenza), `unresolved` (mai usato come collegamento certo).
- `catalog_candidates`: proposte di corrispondenza, non risultati validati.
- `catalog_arena_observations`: scores Arena attivi con ID FARO se disponibile.
- `catalog_arena_current_models` e `catalog_arena_capabilities`: universo
  attualmente coperto dai benchmark overall e categorie realmente osservate.

Il collector aggiorna il catalogo automaticamente nella stessa transazione
degli snapshot. Per inizializzare un database Arena già esistente e generare
gli export locali con attribuzione:

```bash
python catalog.py
python -m unittest discover -s tests -v
```

Gli export sono in `data/catalog/` (escluso da Git). Il file degli ID sorgente
include anche i record non risolti. La vista delle osservazioni conserva tali
righe con `model_id=NULL`; non sono perse né considerate zero. Gli export
Arena non includono identità di altre fonti.

### Aggiungere una fonte e collegare modelli

I connettori futuri registrano una fonte con URL di attribuzione (verificando
licenza/permesse finalità), poi usano `register_source_model` con ID originale,
produttore e nome; `refresh_candidates` propone collegamenti per etichette
equivalenti. Da soli i nomi non dimostrano l'equivalenza di checkpoint, modalità,
qualità o impostazioni. `confirm_mapping` richiede evidenza della corrispondenza
e non sovrascrive un collegamento preesistente. Se la fonte contiene una variante
effettivamente nuova, `register_new_variant` richiede evidenza e crea il nuovo ID
stabile. Queste operazioni devono essere eseguite dal collector dopo verifica
dell'identità, non tramite inserimento manuale dei benchmark da parte dell'utente.

Artificial Analysis rimane separato e non abilitato; Design Arena è registrato
come fonte prevista, senza chiave né osservazioni reali. Nessun ranking combinato di
rating, costo o utilizzo è ancora eseguito. I punteggi per task, aggiornamento,
categorie e fonti rimangono distinti. PostgreSQL non è stato testato dal vivo.

## Catalogo commerciale (applicazioni, offerte, piani)

`applications.py` importa un manifest documentato di fatti pubblici
(`seeds/applications_2026-12-29.json`). Collega il catalogo delle applicazioni
agli ID FARO delle varianti e distingue il fornitore commerciale dal produttore
del modello. Google Gemini e Flow condividono un unico gruppo di fatturazione.

- `commercial_apps`, `commercial_app_tasks`: servizi e capacità osservate,
  stato (listato, da verificare, ritirato) e fonte.
- `commercial_app_offers`: offerte documentate, riferimenti ai modelli o
  candidati non verificati. `documented_name` significa corrispondenza del
  nome della variante, **non** equivalenza dell'impostazione di benchmark,
  disponibilità nel piano o conferma di accesso in Italia.
- `commercial_billing_groups`: abbonamenti condivisi, senza duplicare i costi.
- `commercial_price_runs`, `commercial_price_groups`, `commercial_monthly_plans`:
  storico del prezzo di fatturazione mensile osservato, valuta, limite,
  quantità/unità/periodo, regime fiscale quando noto, fonte, data e tipo
  di prezzo (esatto o a partire da). La vista `commercial_current_plans`
  restituisce l'ultima rilevazione parziale del gruppo; non mescola le
  righe di snapshot diversi. Non rappresenta prezzi garantiti a checkout.
- `commercial_api_pricing_sources`: registro delle fonti di costo API;
  i costi API sono ora importati dal modulo advanced.py, separati
  dagli abbonamenti.

```bash
python applications.py
python -m unittest discover -s tests -v
```

Dati iniziali: ricognizione di listini/documenti ufficiali del 29 dicembre
2026, prezzi USD pubblicati, IVA/checkout Italia non verificati. Niente
promozioni temporanee o equivalenti annuali spacciati per prezzi mensili.
I crediti una tantum, i crediti giornalieri e le ore GPU non sono crediti
mensili e non possono essere comparati numericamente senza conversioni
documentate e specifiche del servizio. Quantità ignote rimangono NULL.

I listini iniziali sono un seed verificato, **non un acquisitore automatico di
pagine web**. L'operatore FARO può sviluppare adattatori autorizzati che
producono il medesimo formato, validati con `ingest`; non è necessario che
l'utente inserisca manualmente i valori. Prima di attivare raccolta periodica
si devono verificare termini/diritti e canale machine-readable consentito per
ogni fonte. Non sono state effettuate richieste automatizzate ai listini
tramite il collector, né acquisti o chiamate generative. Le esportazioni sono
locali in `data/applications/`; nessuna classifica commerciale è ancora
calcolata. Compatibilità PostgreSQL predisposta, non collaudata su server.

## Prezzi Advanced, utilizzo e acquisizione periodica (29 dicembre 2026)

### 1. Listini API Advanced

`advanced.py` legge soltanto API GET pubbliche, documentate e con
autenticazione facoltativa; non effettua mai POST di generazione né acquisti.

- [Catalogo immagini OpenRouter](https://openrouter.ai/api/v1/images/models) e
  relativo endpoint `/api/v1/images/models/{author}/{slug}/endpoints`:
  rate per provider, unità, varianti, sfumature di fatturazione.
- [Catalogo video OpenRouter](https://openrouter.ai/api/v1/videos/models):
  tutti gli SKU restituiti dall'endpoint rappresentativo, non una promessa
  del costo effettivo di ogni provider.
- [Documentazione cataloghi](https://openrouter.ai/docs/api_reference/models)
  e [fatturazione video](https://www.openrouter.ai/docs/api_reference/videos).
- [Listino Runway](https://docs.dev.runwayml.com/guides/pricing/): rilevazione
  distinta del 29 dicembre, sia immagini sia video, con conversione
  dichiarata di un credito API = USD 0,01. Questa rilevazione non è un
  listino automatico e non include IVA o eventuali altre imposte.

Prezzi per immagine, token, secondo, riferimento, risoluzione e minimo
rimangono componenti distinti. Si conserva l'unità originale, anche quando
non è ancora normalizzata, e si convertono soltanto i centesimi o i crediti
in USD con Decimal. Per un video l'importo finale può dipendere da minimo
di durata, input, audio, risoluzione e provider. Mai mediare prezzi di
fornitori diversi. La funzione `estimate_runway` restituisce una stima
condizionale per le semplici tariffe di output già documentate, ad es.
`estimate_runway(db, "gen4.5", "video", None, 5)`. Nessun costo per
chiamata inventato per le tariffe a token o le combinazioni non risolte.

`api_price_snapshots`, `api_price_models`, `api_price_components` e
`api_price_active` separano storico e listino corrente. La vista
`api_price_current` mostra provenienza e link al catalogo FARO; i modelli
senza tariffe non sono pari a zero. Il catalogo dati non viene pubblicato
integralmente su GitHub: l'export è in `data/advanced/api_prices.csv`.

### 2. Utilizzo

[Image Model Rankings](https://openrouter.ai/rankings/image) &
[Video Model Rankings](https://openrouter.ai/rankings/video).
Fonte: OpenRouter, dati fino al 28 dicembre 2026, rilevati 29 dicembre
2026, licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Il seed contiene le prime 10 righe visibili per categoria; il valore
originale (per esempio 3.04M) e la sua conversione **approssimata** sono
conservati con finestra, metrica, rango e URL. Il totale di richieste
settimanali non è un conteggio di utenti, una quota di mercato mondiale
o una valutazione della qualità. Modelli fuori classifica: dati mancanti,
mai zero. Non sommare immagini a video o voti Arena a richieste.

Il [Data API](https://www.openrouter.ai/docs/cookbook/administration/data-api)
documenta `rankings-daily` per token, non richieste media. Non è stato
verificato un canale documentato per automatizzare la metrica media.
Replicate è una seconda fonte candidata:
[Get a model](https://replicate.com/docs/reference/http#get-a-model)
ritorna `run_count` cumulativo, richiede token e verifica dei diritti.
Non viene usato come secondo dato settimanale o media comparabile.
`usage_source_registry` registra queste limitazioni.

`python usage.py` importa il seed e produce `data/usage/openrouter_usage.csv`.
`usage_current` e `api_price_current` usano le identità del catalogo:
etichette corrispondenti generano candidati di mapping; non confermano
l'equivalenza del checkpoint o delle impostazioni. Nessun punteggio
combinato fino alla verifica dei mapping.

### 3. Scheduler locale

```bash
python refresh.py --dry-run
python refresh.py --once
python refresh.py --status
python refresh.py --watch
```

- `--once`: verifica qualità Arena e listini OpenRouter da fonti ufficiali,
  memorizza ogni esito in `refresh_jobs`, continua con la fonte successiva
  se una fallisce. Non altera gli snapshot attivi in caso di errori.
- `--watch`: ripete una volta ogni 24 ore **finché il processo resta acceso**.
  Nessun servizio cloud o processo permanente viene installato automaticamente.
  In Windows si può impostare l'Utilità di pianificazione con Python
  nella cartella collector, argomento `refresh.py --once`, trigger giornaliero.
  In Linux/macOS si può usare cron con directory e Python assoluti.
- `--only arena` / `--only openrouter_price`: collaudo singolo.
- `--status`: ultimo esito, ultimo successo e stato stale dopo 36 ore.
  I dati non automatici restano visualizzabili con la loro vera data.
- Il lock per file impedisce due refresh contemporanei sulla stessa
  SQLite; in caso di crash verificare che nessun processo sia in corso
  prima di eliminare un eventuale lock residuo.
- Artificial Analysis, Design Arena, uso OpenRouter e Replicate, piani
  mensili e listino Runway diretto rimangono esplicitamente bloccati per
  acquisizione automatica fino a verifica di accesso/permessi/canale.
  Nessuno scraping o dato sintetico. La persistenza cloud non è ancora
  implementata; lo scheduler è collaudato con SQLite locale.

Test: `python -m unittest discover -s tests -v`.

## Motore di raccomandazione v0.1 (30 dicembre 2026)

Il backend legge direttamente i valori del brief già esistente
(`level`, `format`, `task`, budget, volume/controllo/risoluzione/durata e
priorità). Non è ancora collegato alla CTA del frontend.

### Matching e limiti di identità

`matching.py` costruisce `comparison_model_links` dai cataloghi correnti.
L'evidenza è l'etichetta originale, il produttore, la categoria, l'URL della
rilevazione e una variante Arena osservata nel medesimo tipo di contenuto:
le traduzioni di etichette sono esplicite e circoscritte al produttore.
Non si usa fuzzy matching, similarità di stringhe, rimozione generalizzata
di suffissi, risoluzioni, specifiche audio o qualità, o versioni datate.
Il risultato ha lo scope `named_variant_only`; **non** promuove le identità
a `confirmed` nel catalogo originale e non afferma equivalenza di checkpoint,
configurazione o licenza del modello. Ad esempio GPT Image 2.6 Flare non
viene equiparato automaticamente a GPT-Image-2.6 Flare (Medium).

A fronte dei dati correnti: 53 associazioni nominali (29 esatte, 24 alias
espliciti) verso 39 modelli distinti, 96 identità di fonte irrisolte. Le
identità di fonte non sono tutte modelli unici: più fornitori e varianti
tariffarie possono riferirsi allo stesso modello. Lo scheduler esegue il
matching dopo le acquisizioni. Il motore lo ricostruisce anche per ogni
nuova richiesta. `matching.py` esporta link e irrisolti in
`data/recommendation/`. Non generare punteggi per collegamenti ambigui.

### Normalizzazione dei dati

| Metrica | Metodo | Limiti |
|---|---|---|
| Qualità | Percentile empirico del rating Arena overall da 0 a 100 per singolo task e snapshot; ex aequo con rango medio | Voti, rating originale, intervallo d'incertezza, rango e versione della fonte rimangono disponibili. Non è percentuale di qualità assoluta. Una sola fonte attiva |
| Costo | Filtraggio del costo mensile o del costo di una richiesta API nello scenario comune. Punteggio = 100 × (1 − costo / budget) se nel budget; a budget zero, costo zero = 100; senza limite, percentile inverso del costo nel gruppo confrontabile | Componenti non determinabili e prezzi “a partire da” non sono quote certe; niente confronto fra crediti di servizi diversi |
| Utilizzo | 100 × (N − rango + 1) / N dentro la top N pubblicata per formato e settimana | Richieste OpenRouter, non utenti, qualità o quota mondiale. Assenza dalla parte visibile = dato mancante |
| Controllo | Requisito esplicito, non punteggio inventato | Benchmark indipendente non disponibile; richieste di controllo specifico producono opzioni non classificate finché non verificate |

Le valute vengono convertite con il tasso di riferimento ECB EUR/USD
([serie EXR.D.USD.EUR.SP00.A](https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A)),
conservando valuta, fonte e data originali. Dal 29 dicembre 2026,
EUR 1 = USD 1,0662. `refresh.py` aggiorna il cambio con GET CSV
documentata, e conserva nel DB `fx_reference_rates`.
L'importo in EUR è indicativo, **non** il prezzo finale locale/IVA. Se il
riferimento supera 5 giorni non si convertono costi USD non nulli.
Soglie iniziali dichiarate (da approvare): 30 giorni per qualità/listini,
14 per utilizzo, 5 per cambio. La data `--as-of` è il riferimento di
freschezza, non ricostruisce retroattivamente vecchi snapshot.

### Logica della classifica provvisoria

| Priorità brief | Qualità | Costo | Utilizzo |
|---|---:|---:|---:|
| Qualità | 65% | 25% | 10% |
| Risparmio | 25% | 65% | 10% |
| Equilibrio | 45% | 45% | 10% |
| Controllo | 45% | 45% | 10% |

**Pesi ipotetici da validare con Luca**. Per controllo i pesi sono
solo di contesto: non viene fornita una classifica definitiva per
richieste di controllo non verificate. Nessun criterio “facilità” o
“sicurezza” è stato introdotto.

Le condizioni (formato, task, budget, scenario tecnico) precedono la
classificazione. Per ogni candidato con dati sufficienti, i valori mancanti
sono mantenuti NULL e producono un **intervallo di punteggio**:
limite inferiore = somma dei contributi misurati; limite superiore =
limite inferiore + 100 × peso non misurato. Il valore puntuale si
restituisce solo se tutti i criteri sono osservati. L'ordine provvisorio
usa il limite inferiore (criterio prudenziale documentato), poi la
copertura e un ID stabile; intervalli sovrapposti sono segnalati come
incerti, non rappresentano una certezza statistica. I candidati senza
qualità o costo confrontabile rimangono opzioni non classificate.
I punteggi Arena per task differenti non si aggregano in un'unica
classifica; `any_image`/`any_video` generano gruppi separati.
`image_to_image` usa il proxy dichiarato `image_edit`;
`video_to_video` usa `video_edit`.

- **Basic**: app, nome piano, costo mensile indicativo e link, eventuale
  gratuità una tantum. Non espone punteggi tecnici.
- **Medium**: app, piano e allowance originale, qualità del miglior
  modello nominalmente documentato per il task come evidenza di
  *applicazione*, non come qualità/accesso garantito del piano.
  Se l'utente indica un volume si preferisce il piano più economico
  con allowance mensile documentata fra quelli entro il budget, se
  esiste; non si deducono generazioni da crediti, token o GPU minuti.
  I dati di accesso del modello per piano non sono disponibili:
  tutte le proposte commerciali sono condizionali.
- **Advanced**: modello, offerente API, scenario, componenti prezzo,
  costo originale/convertito, fonti, benchmark, copertura e intervallo.
  Un'immagine a 1K (o 2K se richiesto), una clip 720p da 5/8/15 secondi
  per breve/media/lunga, con le durate supportate verificate. Nessun
  preventivo artificiale da token, megapixel, reference o SKUs non
  risolte. Non confrontare output di dimensioni indeterminate o
  impostazioni audio diverse; possono comparire come opzioni.
  Per lo stesso modello/scenario, seleziona l'offerta più economica
  fra quelle confrontabili, mantenendo le altre quotazioni e fonti;
  nessuna media fra provider. I costi sono stime di listino, non
  addebiti, e non garantiscono la disponibilità della chiamata.

### Esecuzione e test

```bash
python matching.py
python refresh.py --once --only ecb_fx --only matching
python recommendation.py --brief examples/brief_basic.json --as-of 2026-12-30
python recommendation.py --brief examples/brief_medium.json --as-of 2026-12-30
python recommendation.py --brief examples/brief_advanced.json --as-of 2026-12-30
python recommendation.py --brief examples/brief_advanced_video.json --as-of 2026-12-30
python -m unittest discover -s tests -v
```

Per esecuzioni correnti omettere `--as-of`. Lo scheduler locale è
predisposto ma non è un servizio cloud permanente. Il database SQLite e
gli export sono locali, non pubblicati su GitHub. Nessun dato o prezzo
simulato viene inserito nel DB reale; i test usano fixture separate.
Restano da attivare seconda fonte di qualità e utilizzo, dati di controllo,
verifica di accesso ai piani e import automatico listini mensili. Solo dopo
calibrazione e verifica collegare l'algoritmo al frontend.
