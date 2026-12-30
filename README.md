# FARO
Landing del progetto di tesi FARO, orientamento agli strumenti di AI generativa per immagini e video. Frontend in HTML, CSS e JavaScript, con un motore di raccomandazione Python server-side. Il percorso dal brief ai risultati è operativo nella preview desktop.

GitHub Pages: https://flaviogiannini12.github.io/faro/

Il percorso /brief/ è un questionario progressivo con risposte predefinite e percorsi Basic, Medium e Advanced, differenziato per immagini e video. Il pulsante finale apre /risultati/ e invia le risposte al motore di raccomandazione, che usa uno snapshot del database effettivo. I risultati si differenziano per livello; la pagina mostra fonti, dati mancanti e prezzi indicativi. Preview completa: https://faro-thesis.vercel.app/ . Il database non è ancora sincronizzato automaticamente con il collector.

Le emoji Apple del prototipo accademico non commerciale sono richiamate dal CDN di emoji-datasource-apple (v16.0.0), con fallback alle emoji native. Artwork © Apple Inc.; non licenziato per uso commerciale. Fonte: https://github.com/iamcal/emoji-data#image-sources

Il brief usa slider per budget, generazioni mensili e durata della clip, con conferma esplicita per evitare avanzamenti involontari. Media illustrativi: foto "Mountain lake" di Aleksandra Boguslawska, CC0 (https://commons.wikimedia.org/wiki/File:Mountain_lake_(Unsplash).jpg); video "Woolly mammoth" generato con Sora da OpenAI (https://cdn.openai.com/sora/videos/wooly-mammoth.mp4), anteprima statica FLUX, riprodotto senza audio con anteprima in loop dei primi 8 secondi.

## Media nella landing
La vetrina nel telefono ruota 20 demo di immagini e video generati con AI (10+10), in ordine mescolato memorizzato localmente senza ripetizioni fino a esaurimento del ciclo. I video sono riprodotti in silenzio; con movimento ridotto vengono selezionate solo immagini. I file sono richiamati dai CDN dei fornitori, non ripubblicati da FARO, e mantengono le risoluzioni originali disponibili (non tutti in 4K).

- Foto: esempi FLUX 3 Image e FLUX.2 di Black Forest Labs: https://docs.us.bfl.ai/flux_3/flux3_image_generate e https://docs.us.bfl.ai/flux_2/flux2_text_to_image.
- Clip: demo originali Sora 2024 di OpenAI, pubblicate originariamente su https://openai.com/sora/ e richiamate dal CDN ufficiale https://cdn.openai.com/sora/videos/. Riferimento: https://openai.com/index/video-generation-models-as-world-simulators/.
- Modello grafico del telefono: proporzioni basate sulle specifiche iPhone 18 Pro, Apple (71,9 × 150 mm; display 1206 × 2622), https://www.apple.com/iphone-18-pro/specs/.
