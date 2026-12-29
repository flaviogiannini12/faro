document.documentElement.classList.add('js');
const header=document.querySelector('.site-header');
const menu=document.querySelector('.menu-button');
const nav=document.querySelector('.nav-links');
function closeMenu(){menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-label','Apri menu');nav.classList.remove('open')}
menu.addEventListener('click',()=>{if(menu.getAttribute('aria-expanded')==='true'){closeMenu()}else{menu.setAttribute('aria-expanded','true');menu.setAttribute('aria-label','Chiudi menu');nav.classList.add('open')}});
nav.querySelectorAll('a').forEach(a=>a.addEventListener('click',closeMenu));
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()});
document.addEventListener('click',e=>{if(!header.contains(e.target))closeMenu()});
const onScroll=()=>header.classList.toggle('scrolled',window.scrollY>24);addEventListener('scroll',onScroll,{passive:true});onScroll();
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
if(!reduced&&'IntersectionObserver' in window){
 const observer=new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting){entry.target.classList.add('visible');observer.unobserve(entry.target)}}},{threshold:.08});
 document.querySelectorAll('.reveal').forEach(node=>observer.observe(node));
}else document.querySelectorAll('.reveal').forEach(node=>node.classList.add('visible'));
const stage=document.querySelector('.product-stage');
if(!reduced&&matchMedia('(hover:hover) and (pointer:fine)').matches){
 stage.addEventListener('pointermove',e=>{const b=stage.getBoundingClientRect();stage.style.setProperty('--shift-x',((e.clientX-b.left)/b.width-.5)*12+'px');stage.style.setProperty('--shift-y',((e.clientY-b.top)/b.height-.5)*12+'px')});
 stage.addEventListener('pointerleave',()=>{stage.style.setProperty('--shift-x','0px');stage.style.setProperty('--shift-y','0px')});
}
