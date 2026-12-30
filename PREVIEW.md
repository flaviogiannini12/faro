# FARO — risultati personalizzati
Il brief passa alla pagina `risultati/` tramite sessionStorage. La pagina invia
solo le risposte selezionate alla funzione Python `POST /api/recommend`, che
valida il brief, calcola le raccomandazioni su una copia temporanea del database
SQLite reale e restituisce i risultati differenziati per livello. Nessun costo
di generazione viene sostenuto. La risposta non è una lista fissa o un file demo.

Il frontend mostra piani mensili per Basic/Medium, i modelli e le tariffe a
chiamata per Advanced. Dati mancanti e opzioni non classificabili vengono
separati dai confronti provvisori. Le risposte del brief sono modificabili
senza ricominciare.

## Preview
```bash
PYTHONPATH=collector python -m unittest discover -s collector/tests -q
python prepare_preview.py /tmp/faro-preview
python serve_preview.py /tmp/faro-preview --port 8091
```
Aprire http://127.0.0.1:8091/. La directory di staging contiene solo asset
pubblici in `public/` e una copia compressa del DB inclusa esclusivamente nella
funzione server. Non pubblicare il file SQLite come asset statico.

La preview Vercel utilizza lo snapshot reale locale al momento del deploy.
Per aggiornare i dati occorre aggiornare il DB dal collector, rigenerare lo
staging e ridistribuirlo; l'aggiornamento automatico e il DB condiviso persistente
non sono ancora configurati. Nessun dato del brief viene scritto nel catalogo.
Le fonti e la metodologia incomplete sono indicate nei risultati.
