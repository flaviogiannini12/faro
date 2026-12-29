/* FARO: front-end brief. Values are selection criteria, not benchmark data. */
const choice=(value,label,icon,desc='')=>({value,label,icon,desc});
const levels=[
  choice('basic','Basic','🌱','Voglio sapere quali applicazioni usare e quanto costano.'),
  choice('medium','Medium','🧩','Voglio confrontare funzionalità, qualità e costi.'),
  choice('advanced','Advanced','⚙️','Voglio valutare modelli, parametri tecnici e API.')
];
const formats=[choice('image','Immagini','🖼️','Foto, illustrazioni e grafiche'),choice('video','Video','🎬','Clip e immagini in movimento')];
const imageTasks=[
  choice('text_to_image','Creare da zero','✨','Partendo da una descrizione'),
  choice('image_to_image','Partire da un’immagine','🪄','Rielaborare un’immagine esistente'),
  choice('image_edit','Modificare un’immagine','✏️','Cambiare o rimuovere elementi'),
  choice('any_image','Non ho ancora deciso','🤔','Voglio esplorare le possibilità')
];
const videoTasks=[
  choice('text_to_video','Creare da zero','✨','Partendo da una descrizione'),
  choice('image_to_video','Animare un’immagine','🖼️','Dare movimento a un’immagine'),
  choice('video_to_video','Modificare un video','✂️','Rielaborare una clip esistente'),
  choice('any_video','Non ho ancora deciso','🤔','Voglio esplorare le possibilità')
];
const monthly=[
  choice('free','Solo piani gratuiti','🆓'),
  choice('15','Fino a 15 €/mese','💶'),
  choice('30','Fino a 30 €/mese','💳'),
  choice('60','Fino a 60 €/mese','💼'),
  choice('unlimited','Nessun limite definito','🤷')
];
const apiImage=[
  choice('0.02','Fino a 0,02 €/chiamata','🪙'),
  choice('0.10','Fino a 0,10 €/chiamata','💶'),
  choice('0.50','Fino a 0,50 €/chiamata','💳'),
  choice('unlimited','Nessun limite definito','🤷')
];
const apiVideo=[
  choice('0.25','Fino a 0,25 €/chiamata','🪙'),
  choice('1','Fino a 1 €/chiamata','💶'),
  choice('3','Fino a 3 €/chiamata','💳'),
  choice('unlimited','Nessun limite definito','🤷')
];
const volume=[
  choice('under20','Meno di 20','🌱','Qualche contenuto ogni tanto'),
  choice('20to100','Da 20 a 100','📅','Un utilizzo regolare'),
  choice('over100','Più di 100','⚡','Un utilizzo intensivo'),
  choice('unknown','Non saprei ancora','🤷')
];
const controlsImage=[
  choice('prompt','Mi basta una descrizione','💬','Lascio che sia l’AI a interpretarla'),
  choice('reference','Usare riferimenti visivi','🖼️','Stile, soggetto o composizione'),
  choice('precise','Controllare dettagli specifici','🎯','Intervenire su aree, forme o elementi'),
  choice('unknown','Nessuna esigenza precisa','🤷')
];
const controlsVideo=[
  choice('prompt','Mi basta una descrizione','💬','Lascio che sia l’AI a interpretarla'),
  choice('reference','Usare riferimenti visivi','🖼️','Mantenere soggetti o stile'),
  choice('motion','Controllare il movimento','🎥','Camera, traiettorie o movimento dei soggetti'),
  choice('unknown','Nessuna esigenza precisa','🤷')
];
const technicalImage=[
  choice('standard','Risoluzione standard','📱','Per contenuti e visual digitali'),
  choice('high','Alta risoluzione','🔍','Output di almeno 2K, se disponibile'),
  choice('unknown','Non è un requisito','🤷')
];
const technicalVideo=[
  choice('short','Fino a 5 secondi','⏱️'),
  choice('medium','Da 6 a 10 secondi','🎞️'),
  choice('long','Oltre 10 secondi','🎬'),
  choice('unknown','Non è un requisito','🤷')
];
const priorities=[
  choice('quality','Qualità dei risultati','🏆','La resa visiva viene prima di tutto'),
  choice('cost','Risparmiare','💸','Preferisco contenere la spesa'),
  choice('control','Controllo sul risultato','🎯','Voglio ottenere ciò che immagino'),
  choice('balanced','Un buon equilibrio','⚖️','Valuta insieme questi aspetti')
];
const Q=(id,title,desc,options,summary)=>({id,title,desc,options,summary});
const stateFree=a=>a.level!=='advanced'&&a.monthly_budget==='free';
function questions(a){
  const advanced=a.level==='advanced', medium=a.level==='medium', video=a.format==='video';
  const q=[
    Q('level','Che tipo di risultato cerchi?','Scegli il livello di dettaglio che vuoi ottenere.',levels,'Livello'),
    Q('format','Cosa vuoi realizzare?','Scegli il tipo di contenuto su cui vuoi lavorare.',formats,'Contenuto'),
    Q('task',video?'Come vuoi creare il tuo video?':'Come vuoi creare la tua immagine?','Indica il modo in cui vuoi partire.',video?videoTasks:imageTasks,'Operazione'),
    advanced
      ? Q('api_budget','Quanto vuoi spendere per chiamata API?','Indica il limite per una generazione. Il costo può variare in base ai parametri di output.',video?apiVideo:apiImage,'Budget per chiamata')
      : Q('monthly_budget','Quanto vuoi spendere al mese?','Considera il costo del piano o dei crediti mensili.',monthly,'Budget mensile')
  ];
  if(medium)q.push(Q('volume','Quante generazioni pensi di fare al mese?','Conta anche i tentativi e le variazioni, non solo i risultati finali.',volume,'Generazioni mensili'));
  if(medium||advanced)q.push(Q('control','Quanto controllo vuoi sul risultato?','Scegli la funzione di cui hai più bisogno.',video?controlsVideo:controlsImage,'Controllo richiesto'));
  if(advanced)q.push(video
    ? Q('duration','Quanto deve durare una clip generata?','Considera una singola generazione, non il video montato.',technicalVideo,'Durata della clip')
    : Q('resolution','Che risoluzione ti serve?','Indica il requisito minimo del tuo output.',technicalImage,'Risoluzione'));
  q.push(Q('priority','Cosa conta di più per te?','A parità di requisiti, cosa vuoi privilegiare?',stateFree(a)?priorities.filter(o=>o.value!=='cost'):priorities,'Priorità'));
  return q;
}
const state={}, form=document.getElementById('brief-form'), progress=document.getElementById('progress-fill'), progressLabel=document.getElementById('progress-label'), track=document.querySelector('.progress-track');
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
let editing=null;
function h(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;}
function clean(){
  const qs=questions(state), valid=new Map(qs.map(q=>[q.id,q.options.map(o=>o.value)]));
  for(const key of Object.keys(state))if(!valid.has(key)||!valid.get(key).includes(state[key]))delete state[key];
}
function scrollFocus(el){
  requestAnimationFrame(()=>{el.focus({preventScroll:true});el.closest('.question-card,.brief-summary').scrollIntoView({behavior:reduce?'instant':'smooth',block:'start'});});
}
function answer(q,value){
  const previous=state[q.id];
  state[q.id]=value;
  if(previous&&previous!==value){
    if(q.id==='format'){delete state.task;delete state.control;delete state.api_budget;delete state.resolution;delete state.duration;}
    if(q.id==='level'&&(previous==='advanced'||value==='advanced')){delete state.api_budget;delete state.monthly_budget;}
  }
  clean();editing=null;render(true);
}
function row(q,opt){
  const card=h('article','question-card answered'), icon=window.faroAppleEmoji(h('span','answer-icon'),opt.icon), t=h('div','answer-text'), edit=h('button','edit-answer','Modifica');
  icon.setAttribute('aria-hidden','true');t.append(h('small','',q.summary),h('strong','',opt.label));edit.type='button';edit.setAttribute('aria-label','Modifica '+q.summary.toLowerCase());edit.addEventListener('click',()=>{editing=q.id;render(true);});card.append(icon,t,edit);return card;
}
function question(q,index,total){
  const card=h('section','question-card active'), kicker=h('div','question-kicker'), heading=h('h2','question-heading',q.title), description=h('p','question-description',q.desc);
  heading.id='question-'+q.id;heading.tabIndex=-1;card.setAttribute('aria-labelledby',heading.id);
  kicker.append(h('span'),document.createTextNode(state.level?'Domanda '+(index+1)+' di '+total:'Inizia il tuo brief'));
  const opts=h('div','choice-list'+(q.id==='level'?' levels-list':''));
  opts.setAttribute('role','group');opts.setAttribute('aria-label',q.title);
  for(const o of q.options){
    const button=h('button','choice'), icon=window.faroAppleEmoji(h('span','choice-icon'),o.icon), t=h('span','choice-text'), ind=h('span','choice-indicator');
    button.type='button';button.setAttribute('aria-pressed',String(state[q.id]===o.value));icon.setAttribute('aria-hidden','true');ind.setAttribute('aria-hidden','true');
    t.append(h('strong','',o.label));if(o.desc)t.append(h('small','',o.desc));button.append(icon,t,ind);button.addEventListener('click',()=>answer(q,o.value));opts.append(button);
  }
  card.append(kicker,heading,description,opts);
  if(editing){const cancel=h('button','cancel-edit','Annulla modifica');cancel.type='button';cancel.addEventListener('click',()=>{editing=null;render(true);});card.append(cancel);}
  return card;
}
function summary(){
  const card=h('section','brief-summary'), icon=window.faroAppleEmoji(h('span','summary-icon'),'✅'), heading=h('h2','summary-heading','Il tuo brief è pronto!'), p=h('p','','Puoi rivedere le tue risposte prima di scoprire le AI più adatte.'), btn=h('button','action');
  heading.tabIndex=-1;icon.setAttribute('aria-hidden','true');btn.type='button';btn.append(h('span','action-label','Scopri le AI migliori'));
  btn.addEventListener('click',()=>{location.href='../?brief=development';});
  if(!reduce&&matchMedia('(hover: hover) and (pointer: fine)').matches)btn.addEventListener('pointermove',e=>{const r=btn.getBoundingClientRect();btn.style.setProperty('--action-x',(e.clientX-r.left)+'px');btn.style.setProperty('--action-y',(e.clientY-r.top)+'px');});
  card.append(icon,heading,p,btn);return card;
}
function render(move=false){
  const qs=questions(state), unanswered=qs.find(q=>!state[q.id]), target=editing||unanswered?.id;
  const done=qs.filter(q=>state[q.id]).length, percent=state.level?Math.round(done/qs.length*100):0;
  progress.style.width=percent+'%';track.setAttribute('aria-valuenow',String(percent));
  progressLabel.textContent=!state.level?'Il tuo brief':done===qs.length?'Brief completato':done+' di '+qs.length+' risposte';
  form.replaceChildren();let focus;
  for(let i=0;i<qs.length;i++){
    const q=qs[i], selected=q.options.find(o=>o.value===state[q.id]);
    if(q.id===target){const card=question(q,i,qs.length);form.append(card);focus=card.querySelector('h2');break;}
    if(selected)form.append(row(q,selected));
    else break;
  }
  if(!target){const card=summary();form.append(card);focus=card.querySelector('h2');}
  if(move&&focus)scrollFocus(focus);
}
render();
