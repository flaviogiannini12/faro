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
