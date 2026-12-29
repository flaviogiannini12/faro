document.documentElement.classList.add('js');
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
if ('IntersectionObserver' in window && !reduce) {
  const observer = new IntersectionObserver(entries => entries.forEach(entry => {
    if (entry.isIntersecting) { entry.target.classList.add('visible'); observer.unobserve(entry.target); }
  }), {threshold: 0.1});
  document.querySelectorAll('.reveal').forEach(el => observer.observe(el));
} else document.querySelectorAll('.reveal').forEach(el => el.classList.add('visible'));
if (!reduce && matchMedia('(hover: hover) and (pointer: fine)').matches) {
  document.querySelectorAll('.action').forEach(button => {
    let frame;
    button.addEventListener('pointermove', e => {
      cancelAnimationFrame(frame);
      const rect = button.getBoundingClientRect();
      frame = requestAnimationFrame(() => {button.style.setProperty('--action-x', (e.clientX-rect.left)+'px');button.style.setProperty('--action-y', (e.clientY-rect.top)+'px');});
    });
    button.addEventListener('pointerleave', () => {cancelAnimationFrame(frame);button.style.removeProperty('--action-x');button.style.removeProperty('--action-y');});
  });
}
const menu = document.querySelector('.menu-toggle'), links = document.querySelector('.nav-links');
function closeMenu(){links.classList.remove('open');menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-label','Apri menu');}
menu.addEventListener('click',()=>{if(links.classList.contains('open'))closeMenu();else{links.classList.add('open');menu.setAttribute('aria-expanded','true');menu.setAttribute('aria-label','Chiudi menu');}});
links.querySelectorAll('a').forEach(link=>link.addEventListener('click',closeMenu));
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu();});
document.addEventListener('click',e=>{if(!e.target.closest('.navigation'))closeMenu();});
const options = [
  {label:'Il tuo brief',caption:'Cosa vuoi realizzare?',title:'Cominciamo da te.',rows:[['▧','Immagini'],['▷','Video']],foot:'Il tuo progetto, le tue esigenze.',button:'Avanti →'},
  {label:'Il confronto',caption:'Le tue alternative',title:'Guarda oltre il nome.',rows:[['◫','Qualità dei risultati'],['€','Costi e piani disponibili']],foot:'Informazioni da confrontare.',button:'Esplora →'},
  {label:'La tua scelta',caption:'Il livello di dettaglio',title:'Scegli come approfondire.',rows:[['○','Risultati essenziali'],['≋','Dettagli e confronto tecnico']],foot:'Decidi con consapevolezza.',button:'Risultati →'}
];
const tabs = [...document.querySelectorAll('.step')], panel = document.getElementById('step-panel'), body = document.getElementById('preview-body');
function selectStep(index, focus=false){
  const item=options[index];
  tabs.forEach((tab,i)=>{tab.classList.toggle('is-active',i===index);tab.setAttribute('aria-selected',String(i===index));tab.tabIndex=i===index?0:-1;});
  if(focus)tabs[index].focus();
  panel.setAttribute('aria-labelledby',tabs[index].id);
  document.getElementById('preview-label').textContent=item.label;
  body.innerHTML='<p class="window-caption">'+item.caption+'</p><strong class="window-title">'+item.title+'</strong><div class="window-options">'+item.rows.map((row,i)=>'<div class="window-option '+(!i?'selected':'')+'"><span class="option-glyph">'+row[0]+'</span>'+row[1]+'<span class="'+(!i?'option-tick':'empty-dot')+'">'+(!i?'✓':'')+'</span></div>').join('')+'</div><div class="window-footer"><span>'+item.foot+'</span><span class="window-button">'+item.button+'</span></div>';
  if(!reduce){body.style.animation='none';void body.offsetWidth;body.style.animation='';}
}
tabs.forEach((tab,i)=>{tab.addEventListener('click',()=>selectStep(i));tab.addEventListener('keydown',e=>{let next=i;if(e.key==='ArrowDown'||e.key==='ArrowRight')next=(i+1)%tabs.length;else if(e.key==='ArrowUp'||e.key==='ArrowLeft')next=(i+tabs.length-1)%tabs.length;else if(e.key==='Home')next=0;else if(e.key==='End')next=tabs.length-1;else return;e.preventDefault();selectStep(next,true);});});

// The brief currently ends in an explanatory notice, not AI recommendations.
const homeUrl = new URL(location.href);
if(homeUrl.searchParams.get('brief')==='development'){
  const notice=document.createElement('div');notice.className='brief-notice';notice.setAttribute('role','status');
  notice.innerHTML='<span class="notice-symbol" aria-hidden="true">🚧</span><div><strong>Ancora in fase di sviluppo</strong><p>Il brief è completato. I risultati delle AI saranno disponibili prossimamente.</p></div><button type="button" aria-label="Chiudi avviso">×</button>';
  document.body.append(notice);
  window.faroAppleEmoji(notice.querySelector('.notice-symbol'),'🚧');
  const close=()=>notice.remove();
  notice.querySelector('button').addEventListener('click',close);
  homeUrl.searchParams.delete('brief');history.replaceState(null,'',homeUrl.pathname+homeUrl.search+homeUrl.hash);
}
