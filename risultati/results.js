/* FARO: results are calculated by the server, never from hardcoded rankings. */
const $=id=>document.getElementById(id);
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const fmt=(n,d=2)=>Number(n).toLocaleString('it-IT',{maximumFractionDigits:d});
const eur=(n,d=2)=>n==null?'Da verificare':fmt(n,d)+' €';
const day=s=>s?new Date(s.slice(0,10)+'T12:00:00').toLocaleDateString('it-IT',{day:'numeric',month:'short',year:'numeric'}):'—';
const tasks={text_to_image:'Immagini da testo',image_edit:'Modifica immagini',image_to_image:'Da un’immagine',any_image:'Tutte le operazioni immagini',text_to_video:'Video da testo',image_to_video:'Anima un’immagine',video_edit:'Modifica video',video_to_video:'Modifica video',any_video:'Tutte le operazioni video'};
const priority={quality:'Qualità',cost:'Risparmio',control:'Controllo',balanced:'Equilibrio'};
const levelText={basic:'Basic',medium:'Medium',advanced:'Advanced'};
const units={credits:'crediti',credit:'crediti',generations:'generazioni',images:'immagini',videos:'video',seconds:'secondi',tokens:'token',image:'immagini',video:'video',output_image:'immagine',output_video:'video',second:'secondo',request:'richiesta'};
const sourceNames={openrouter_price:'OpenRouter',runway_price:'Runway',fal_price:'fal.ai',replicate_price:'Replicate',artificial_analysis:'Artificial Analysis'};
const statuses={control_not_verified:'Controllo non verificato',alternative_configuration:'Configurazione diversa',unranked_option:'Dati non sufficienti per il confronto',provisional_comparison:'Confronto provvisorio'};
const warningMap=[
  [/conditional estimate/i,'Stima da tariffe pubbliche; costo finale e disponibilità possono variare.'],
  [/indicative list price/i,'Prezzo di listino indicativo, convertito in euro. IVA e costi di checkout non verificati.'],
  [/application advertises/i,'L’app dichiara questa funzione; accesso al modello nel piano non verificato.'],
  [/one-time free/i,'Crediti di prova una tantum, non un piano gratuito mensile.'],
  [/monthly generation count/i,'I crediti non equivalgono a generazioni: volume mensile non verificato.'],
  [/lowest priced observed/i,'Piano mensile meno costoso tra quelli con crediti documentati; capacità non verificata.'],
  [/specific control|control score|control capability/i,'Controllo specifico non verificato: nessun punteggio assegnato.'],
  [/quality refers/i,'Qualità riferita al modello associato, non alla qualità dell’intera applicazione o del piano.'],
  [/no mapped advertised/i,'Nessun benchmark aggiornato associato al modello per questa operazione.'],
  [/snapshot is stale/i,'Informazione sulle funzionalità non aggiornata.'],
  [/no verified current list/i,'Prezzo corrente entro il budget non verificato.'],
  [/named model association|public named-variant/i,'Corrispondenza per variante nominale; checkpoint e impostazioni identiche non verificati.'],
  [/default output size/i,'Dimensione di output non definita: prezzo mostrato, non confrontato.'],
  [/different audio/i,'Impostazione audio diversa: stima separata.'],
  [/one quality source/i,'Attualmente una fonte qualità e una fonte utilizzo; certificazione multi-fonte non ancora disponibile.'],
  [/weights, horizons/i,'Pesi, validità temporale e scenari di confronto sono una metodologia sperimentale, da validare.'],
  [/image-to-image approximated/i,'Per la trasformazione da immagine si usa il benchmark di modifica immagini.'],
  [/video-to-video benchmark/i,'Per la trasformazione da video si usa il benchmark di modifica video.'],
  [/separate task lists/i,'Operazioni diverse sono confrontate separatamente.'],
  [/exchange rate reference/i,'Cambio valutario scaduto o indisponibile: costi in USD non inseriti nella classifica di prezzo.']
];
function warning(s){return warningMap.find(([r])=>r.test(s))?.[1]||s}
function link(text,url,cls='source-link'){
  try{const u=new URL(url);if(u.protocol!=='https:')return null;const a=el('a',cls,text);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a}catch{return null}
}
function action(text,href){const a=el('a','action');a.href=href;a.append(el('span','action-label',text));hover(a);return a}
function externalAction(text,href){const a=link('',href,'action');if(a){a.append(el('span','action-label',text+' ↗'));hover(a)}return a}
function hover(a){if(matchMedia('(hover:hover) and (pointer:fine)').matches&&!matchMedia('(prefers-reduced-motion:reduce)').matches)a.addEventListener('pointermove',e=>{const r=a.getBoundingClientRect();a.style.setProperty('--action-x',e.clientX-r.left+'px');a.style.setProperty('--action-y',e.clientY-r.top+'px')})}
function icon(emoji){const i=el('span','emoji-tile');i.setAttribute('aria-hidden','true');if(window.faroAppleEmoji)window.faroAppleEmoji(i,emoji);else i.textContent=emoji;return i}
function piece(emoji,label,value){const p=el('div','brief-piece');const t=el('div','piece-text');t.append(el('small','',label),el('strong','',value));p.append(icon(emoji),t);return p}
function budgetLabel(b){const value=b.level==='advanced'?b.api_budget:b.monthly_budget;return value==='unlimited'?'Senza limite':value==='free'?'Solo gratuiti':eur(value)+(b.level==='advanced'?' / chiamata':' / mese')}
function showBrief(b){
  $('level-label').hidden=false;$('level-label').textContent='Il tuo profilo '+levelText[b.level];
  $('intro-copy').textContent=b.level==='basic'?'Le applicazioni adatte al tuo progetto, con i prezzi a colpo d’occhio.':b.level==='medium'?'Confronta applicazioni, piani, qualità dei modelli e utilizzo.':'Confronta modelli, provider e costi API per una generazione.';
  const strip=$('brief-strip');strip.replaceChildren(piece(b.format==='image'?'🖼️':'🎬','Operazione',tasks[b.task]||b.task),piece('💳','Budget',budgetLabel(b)),piece('🎯','Priorità',priority[b.priority]));
  const edit=el('a','brief-edit','Modifica ↗');edit.href='../brief/?edit=1';strip.append(edit);strip.hidden=false;
}
function state(title,text,url,label,retry=false){const s=$('result-state');s.replaceChildren(icon(retry?'🔄':'🧭'),el('h2','',title),el('p','',text));if(retry){const a=el('button','action');a.append(el('span','action-label','Riprova'));a.addEventListener('click',load);hover(a);s.append(a)}else if(url)s.append(action(label,url));s.hidden=false;$('result-content').hidden=true}
function detailRow(label,value){const r=el('div','detail-row');r.append(el('span','',label),el('strong','',String(value??'Non disponibile')));return r}
function details(label){const d=el('details','card-details'),body=el('div','detail-data');d.append(el('summary','',label),body);return [d,body]}
function metric(label,score,desc){const m=el('div','metric');m.append(el('small','',label),el('strong','',score==null?'—':fmt(score,0)+'/100'),el('em','',desc));if(score!=null){const bar=el('div','metric-bar'),i=el('i');i.style.width=Math.max(0,Math.min(100,Number(score)))+'%';bar.append(i);m.append(bar)}return m}
function price(item,l){
  if(l==='basic')return [item.free?(item.one_time_trial?'Prova gratuita':'0 €'):eur(item.monthly_price_eur_estimate),item.free?'':item.monthly_price_eur_estimate==null?'':'/ mese',item.plan||'Piano da verificare'];
  if(l==='medium')return [eur(item.price_eur),item.price_eur==null?'':'/ mese',item.plan?.plan||'Piano da verificare'];
  return [eur(item.price_eur,4),item.price_eur==null?'':'/ chiamata',item.usd_estimate!=null?fmt(item.usd_estimate,6)+' USD · stima di listino':'Tariffa non verificata'];
}
function allowance(p){const a=p?.allowance;if(!a||a.quantity==null)return 'Crediti non specificati';return fmt(a.quantity)+' '+(units[a.unit]||a.unit||'crediti')+(a.period==='month'?' / mese':a.period==='one_time'?' una tantum':'')}
function scenario(s){if(!s)return 'Scenario non documentato';return [s.outputs!=null?fmt(s.outputs)+' immagine':null,s.seconds!=null?fmt(s.seconds)+' s':null,s.resolution?(s.resolution==='provider_default'?'risoluzione predefinita':s.resolution):null,s.inputs!=null?fmt(s.inputs)+' input':null,s.audio!=null?'audio: '+(s.audio===true?'sì':s.audio===false?'no':s.audio):null].filter(Boolean).join(' · ')}
function card(i,l,first=false,alternative=false){
  const c=el('article','result-card'+(first?' is-first':''));const head=el('div','card-head'),id=el('div','card-identity');
  const name=i.name||'Modello';const initial=name.split(/\s+/).slice(0,2).map(s=>s[0]).join('').toUpperCase();
  id.append(el('h3','',name),el('small','',l==='advanced'?(sourceNames[i.source]||i.provider||i.source||'Provider API'):(i.plan?.plan||i.plan||'Applicazione web')));
  head.append(el('span','app-tile',initial),id);c.append(head);
  const [amount,unit,meta]=price(i,l);const p=el('div','card-price',amount);if(unit)p.append(el('span','',unit));c.append(el('div','card-price-label',l==='advanced'?'Costo stimato':i.one_time_trial?'Prova':'Prezzo del piano'),p,el('div','card-price-meta',l==='medium'?(i.plan?.allowance?.period==='one_time'?'Prova una tantum · ':'')+allowance(i.plan):meta));
  if(l==='basic'){
    c.append(el('p','card-note',i.one_time_trial?'Prova una tantum, non un rinnovo mensile.':alternative?'Opzione da verificare prima di scegliere.':'Verifica l’accesso alla funzione nel piano.'));
  }else{
    const metrics=el('div','metric-grid');
    metrics.append(metric('Qualità del modello',i.quality?.score,i.quality?'Percentile Arena · '+i.quality.rank+' / '+i.quality.cohort_size:'Benchmark non disponibile'),metric('Utilizzo del modello',i.usage?.score,i.usage?'OpenRouter · '+(i.usage.displayed_count||'posizione '+i.usage.rank):'Dati non disponibili'));
    c.append(metrics);
    if(l==='advanced')c.append(el('p','card-context',scenario(i.scenario)));
    else if(i.quality_model)c.append(el('p','card-context','Modello di riferimento: '+i.quality_model));
    if(i.score_interval?.coverage!=null)c.append(el('p','coverage-note','Copertura dei criteri: '+fmt(i.score_interval.coverage*100,0)+'%'+(i.score_interval.missing?.length?' · dati parziali':'')));
    if(alternative)c.append(el('p','card-note',statuses[i.result_status]||'Opzione non classificata'));
    else if(i.ordering_uncertain)c.append(el('p','card-note','Ordine indicativo: i punteggi possibili si sovrappongono.'));
    const [d,b]=details(l==='advanced'?'Dati tecnici e fonti':'Dettagli e fonti');
    if(l==='advanced'){
      b.append(detailRow('Provider',i.provider),detailRow('ID modello',i.upstream_id),detailRow('Scenario',scenario(i.scenario)),detailRow('Tariffa rilevata',day(i.observed_at)));
      for(const x of i.billing_components||[])b.append(detailRow(x.key+(x.variant?' · '+x.variant:''),fmt(x.usd,6)+' USD / '+(units[x.unit]||x.unit)));
      for(const q of i.other_provider_quotes||[]){const a=link((sourceNames[q.source]||q.provider||'Altro provider')+' · '+eur(q.price_eur,4),q.price_source);if(a)b.append(a)}
    }else if(i.plan){
      b.append(detailRow('Piano',i.plan.plan),detailRow('Prezzo originale',i.plan.original_amount+' '+i.plan.currency),detailRow('Crediti',allowance(i.plan)),detailRow('Prezzo rilevato',day(i.plan.date)));
      if(i.other_observed_plans?.length){b.append(el('strong','','Altri piani osservati'));for(const p of i.other_observed_plans){const a=link(p.plan+' · '+eur(p.eur_estimate)+' / mese',p.url);if(a)b.append(a)}}
    }
    if(i.quality){
      b.append(detailRow('Rating Arena',fmt(i.quality.raw_rating,1)),detailRow('Voti',fmt(i.quality.votes,0)),detailRow('Benchmark aggiornato',day(i.quality.date)));const a=link('Fonte qualità · Arena (CC BY 4.0)',i.quality.url);if(a)b.append(a);
    }
    if(i.usage){b.append(detailRow('Finestra di utilizzo',day(i.usage.window_start)+' – '+day(i.usage.window_end)));const a=link('Fonte utilizzo · OpenRouter',i.usage.url);if(a)b.append(a)}
    if(i.score_interval)b.append(detailRow('Intervallo indicativo',fmt(i.score_interval.lower,1)+'–'+fmt(i.score_interval.upper,1)+' / 100'));
    if(i.warnings?.length){const ul=el('ul');for(const s of [...new Set(i.warnings.map(warning))])ul.append(el('li','',s));b.append(ul)}
    c.append(d);
  }
  const actions=el('div','card-actions');
  const main=externalAction(l==='advanced'?'Vedi tariffa':'Scopri l’app',l==='advanced'?i.price_source:i.website);if(main)actions.append(main);
  const src=link(l==='advanced'?'Fonte qualità ↗':'Fonte prezzo ↗',l==='advanced'?i.quality?.url:l==='basic'?i.source:i.plan?.url||i.app_source);if(src)actions.append(src);c.append(actions);return c;
}
function grid(items,l,alt=false){const g=el('div','result-grid'+(l==='basic'?'':' technical'));const wrapper=el('div');wrapper.append(g);let count=0;const limit=l==='basic'?6:4;function batch(){for(const i of items.slice(count,count+limit)){g.append(card(i,l,!alt&&count===0,alt));count++}if(count>=items.length)more.remove();else btn.textContent='Mostra altre '+Math.min(limit,items.length-count)+' opzioni'}const more=el('div','cards-more'),btn=el('button','more-btn');btn.type='button';btn.addEventListener('click',batch);more.append(btn);wrapper.append(more);batch();return wrapper}
function render(data){
  const b=data.brief,l=b.level,content=$('result-content');content.replaceChildren();showBrief(b);
  const ranked=data.groups.reduce((n,g)=>n+g.ranked_count,0),alts=data.groups.reduce((n,g)=>n+g.alternative_count,0);
  const overview=el('div','result-overview'),copy=el('div','overview-copy'),snapshot=el('div','snapshot-note');
  copy.append(el('strong','',ranked?ranked+' '+(l==='advanced'?'configurazioni confrontabili':'applicazioni confrontabili'):'Nessun confronto verificabile'),el('small','',alts?alts+' '+(alts===1?'opzione da approfondire':'opzioni da approfondire'):'Risultati filtrati secondo il tuo brief'));
  snapshot.append(el('span','status-dot'),document.createTextNode('Dati del catalogo'+(data.data_snapshot?.created_on?' · '+day(data.data_snapshot.created_on):'')),el('div','','Analisi del '+day(data.as_of)));overview.append(copy,snapshot);content.append(overview);
  for(const g of data.groups){
    const sec=el('section','result-group'),head=el('div','group-head');head.append(el('h2','',tasks[g.task]||g.task),el('p','',g.ranked_count?'Confronto indicativo':'Non ci sono dati sufficienti per una classifica'));sec.append(head);
    if(g.recommendations.length)sec.append(grid(g.recommendations,l));
    else sec.append(el('p','section-note',g.alternatives.length?'Puoi esplorare le opzioni disponibili, ma FARO non può ancora ordinarle con affidabilità.':'Nessuna opzione verificata per questi requisiti. Prova a modificare il brief.'));
    if(g.alternatives.length){const d=el('details','extra-list');d.append(el('summary','',g.alternatives.length+' altre '+(g.alternatives.length===1?'opzione da valutare':'opzioni da valutare')));d.append(grid(g.alternatives,l,true));if(!g.recommendations.length)d.open=true;sec.append(d)}
    content.append(sec);
  }
  const m=el('details','methodology'),md=el('div','detail-data');m.append(el('summary','','Come vengono calcolati i risultati'),md);md.append(el('p','','FARO confronta solo dati disponibili per la stessa operazione. Il costo è indicativo; l’accesso alla funzione e i crediti effettivi vanno verificati.'));
  if(l!=='basic'&&data.weights){md.append(el('p','','Pesi sperimentali del brief: qualità '+fmt(data.weights.quality*100,0)+'%, costo '+fmt(data.weights.cost*100,0)+'%, utilizzo '+fmt(data.weights.usage*100,0)+'%. I dati mancanti non diventano zero.'))}
  const ul=el('ul');for(const s of data.warnings||[])ul.append(el('li','',warning(s)));md.append(ul);content.append(m);
  $('result-state').hidden=true;content.hidden=false;
}
let brief;try{brief=JSON.parse(sessionStorage.getItem('faro.brief.v1')||'null')}catch{}
async function load(){
  if(!brief||!levelText[brief.level]||!tasks[brief.task]){state('Partiamo dal tuo brief.','Rispondi alle domande per ricevere consigli personalizzati.','../brief/','Inizia il brief');return}
  showBrief(brief);const s=$('result-state');s.replaceChildren(el('span','loader'),el('h2','','Stiamo analizzando il tuo brief.'),el('p','','Confrontiamo i risultati con i dati del catalogo FARO.'));s.hidden=false;$('result-content').hidden=true;
  const endpoint=location.hostname==='flaviogiannini12.github.io'?'https://faro-thesis.vercel.app/api/recommend':'../api/recommend';
  try{
    const res=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(brief),cache:'no-store',signal:AbortSignal.timeout(30000)});
    if(res.status===400){state('Rivediamo il tuo brief.','Alcune risposte non sono valide. Puoi modificarle senza ricominciare.','../brief/?edit=1','Modifica il brief');return}
    if(!res.ok)throw Error('server error');const data=await res.json();if(!Array.isArray(data.groups)||data.brief?.level!==brief.level)throw Error('invalid response');render(data);
  }catch{state('Non siamo riusciti a caricare i risultati.','Il motore di FARO non è raggiungibile in questo momento. Le tue risposte sono ancora salvate.',null,null,true)}
}
document.querySelectorAll('.action').forEach(hover);load();
