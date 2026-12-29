/* AI showcase. These URLs are original publicly published provider demos,
 * not stock photography. Their source pages and artwork credits are in README.
 */
(() => {
  const bfl='https://cdn.sanity.io/images/2gpum2i6/production/';
  const sora='https://cdn.openai.com/sora/videos/';
  const image=(id,file,subject,pos='50% 50%')=>({id,kind:'image',src:bfl+file,subject,pos,provider:'Black Forest Labs · FLUX'});
  const clip=(id,file,subject,pos='50% 50%')=>({id,kind:'video',src:sora+file+'.mp4',subject,pos,provider:'OpenAI · Sora'});
  const images=[
    image('flux-portrait','98f466fde69d875943d47cc6238c401d09780537-1440x1152.png','Ritratto cinematografico','50% 48%'),
    image('flux-skin','e62db22fa2b77c59d28d02d71133623bf1153cdc-1920x1920.jpg','Ritratto iperrealistico','50% 42%'),
    image('flux-pandas','3e26933f5362d96aa85b68c3f9e19fb4f7d9835f-1800x1192.webp','Panda rossi nella foresta','52% 50%'),
    image('flux-alps','f030452346578c40318af32c8f3ecb91ee3adffc-1800x1192.webp','Montagne al tramonto'),
    image('flux-aurora','2b8d383e03ff2f79c010dbd75cfe0053ceb9dde2-1800x1192.webp','Aurora boreale'),
    image('flux-tokyo','85bbcd5e0b77baf9fd3c35d6551958cbd771ddd7-1800x1192.webp','Tokyo di notte'),
    image('flux-waterfall','b13254437dafd1a8b74e4e6f673a75031f54027b-1800x1192.webp','Cascata nel verde'),
    image('flux-clownfish','026cedbac59df79483d3440ff2aa2bf03434c2fc-1800x1192.webp','Pesci pagliaccio e corallo','48% 50%'),
    image('flux-autumn','b9702979b380c61fff69e0bb747a45f0578fd81d-1800x1192.webp','Lago in autunno','57% 50%'),
    image('flux-tree','4088463e10bb2a5d7591d30b26bdb5f8775d6167-1440x752.png','Paesaggio cinematografico con albero immaginario')
  ];
  const videos=[
    clip('sora-tokyo','tokyo-walk','Tokyo, ritratto urbano'),
    clip('sora-astronaut','mitten-astronaut','Astronauta in un deserto di sale','50% 50%'),
    clip('sora-mammoth','wooly-mammoth','Mammut nella neve'),
    clip('sora-bigsur','big-sur','Onde sulle scogliere di Big Sur'),
    clip('sora-pigeon','victoria-crowned-pigeon','Primo piano di un uccello coronato'),
    clip('sora-eye','closeup-of-womans-eye','Primo piano cinematografico di un occhio'),
    clip('sora-flower','flower-blooming','Fioritura in timelapse'),
    clip('sora-chameleon','chameleon','Camaleonte iperrealistico'),
    clip('sora-amalfi','amalfi-coast','Costiera Amalfitana'),
    clip('sora-coffee','ships-in-coffee','Navi in miniatura in una tazza di caffè')
  ];
  const gallery=document.getElementById('phone-gallery');
  if(!gallery)return;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const library=reduced?images:[...images,...videos], byId=new Map(library.map(x=>[x.id,x]));
  const key=reduced?'faro.hero.stills.v1':'faro.hero.deck.v1';
  let memory={queue:[],last:null}, generation=0, cleanup=()=>{};
  function shuffled(items){
    const deck=[...items];for(let i=deck.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[deck[i],deck[j]]=[deck[j],deck[i]];}return deck;
  }
  function next(){
    let saved=memory;
    try{const data=JSON.parse(localStorage.getItem(key)||'null');if(data&&Array.isArray(data.queue))saved=data;}catch{}
    let queue=saved.queue.filter(id=>byId.has(id));
    if(!queue.length){
      queue=shuffled(library.map(x=>x.id));
      if(queue.length>1&&queue[0]===saved.last)[queue[0],queue[1]]=[queue[1],queue[0]];
    }
    const selected=queue.shift(),state={queue,last:selected};memory=state;
    try{localStorage.setItem(key,JSON.stringify(state));}catch{}
    return byId.get(selected);
  }
  function loadImage(item,token,fail){
    const img=new Image();img.className='phone-media phone-still';img.alt='';img.decoding='async';img.fetchPriority='high';img.referrerPolicy='no-referrer';img.style.objectPosition=item.pos;
    img.addEventListener('load',()=>{if(token===generation){gallery.append(img);requestAnimationFrame(()=>img.classList.add('is-ready'));if(!gallery.querySelector('.phone-video.is-ready'))gallery.dataset.rendered=item.id;}} ,{once:true});
    img.addEventListener('error',()=>{if(token===generation&&fail)fail();},{once:true});
    img.src=item.src;
  }
  function setMedia(item){
    cleanup(); const token=++generation;gallery.replaceChildren();gallery.dataset.selected=item.id;gallery.dataset.kind=item.kind;gallery.dataset.provider=item.provider;gallery.title=item.subject+' — '+item.provider;
    const fallback=images.find(x=>x.id!==item.id)||images[0];
    if(item.kind==='image'){
      loadImage(item,token,()=>loadImage(fallback,token));cleanup=()=>{};return;
    }
    // A real AI-generated still gives an attractive first frame while the video loads.
    loadImage(fallback,token);
    const video=document.createElement('video');video.className='phone-media phone-video';video.muted=true;video.defaultMuted=true;video.autoplay=true;video.loop=true;video.playsInline=true;video.preload='auto';video.style.objectPosition=item.pos;video.setAttribute('muted','');video.setAttribute('playsinline','');
    let ready=false;
    const reveal=()=>{if(token!==generation||ready)return;ready=true;gallery.dataset.rendered=item.id;requestAnimationFrame(()=>video.classList.add('is-ready'));video.play().catch(()=>{video.remove();gallery.dataset.rendered=fallback.id;});};
    video.addEventListener('loadeddata',reveal,{once:true});video.addEventListener('error',()=>{if(token===generation)video.remove();},{once:true});
    gallery.append(video);video.src=item.src;video.load();
    cleanup=()=>{video.pause();video.removeAttribute('src');video.load();video.remove();};
  }
  setMedia(next());
  addEventListener('pageshow',e=>{if(e.persisted)setMedia(next());});
})();
