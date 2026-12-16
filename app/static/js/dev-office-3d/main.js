import * as T from '../../vendor/three/three.module.js';
import {kit} from './objects.js';
import {createPresenceFeed} from '../dev-presence-live.js';
import {landscape,sailboat,drone} from './landscape.js';
import {ocean} from './ocean.js';
import {farm} from './farm.js';
import {agroFlight} from './agro-flight.js';
import {office} from './office.js';
import {airfield} from './airfield.js';
import {makePeople} from './people.js';
import {icon} from './icons.js';
import {placeNames} from './places.js';

const $=id=>document.getElementById(id), canvas=$('map');
const clamp=(v,min,max)=>Math.max(min,Math.min(max,v)),rad=Math.PI/180;
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
const scene=new T.Scene(),camera=new T.OrthographicCamera(-80,80,40,-40,.5,620);
let renderer;
try{
  renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance'});
}catch(e){
  $('loading').textContent='A maquete precisa de aceleração gráfica. Abra o painel em um navegador com WebGL habilitado.';
  $('loading').append($('world').querySelector('.return'));
  throw e;
}
renderer.outputEncoding=T.sRGBEncoding;
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
renderer.shadowMap.autoUpdate=false;
renderer.shadowMap.needsUpdate=true;
scene.add(new T.HemisphereLight(0xe4f4ff,0xb9d8ed,.64));
const sun=new T.DirectionalLight(0xffefd7,.91);sun.position.set(-64,83,36);
sun.castShadow=true;
Object.assign(sun.shadow.camera,{left:-89,right:89,bottom:-76,top:76,near:1,far:242});
sun.shadow.camera.updateProjectionMatrix();
const resolution=renderer.capabilities.maxTextureSize>=4096&&devicePixelRatio>1?3072:2048;
sun.shadow.mapSize.set(resolution,resolution);sun.shadow.normalBias=.035;sun.shadow.bias=-.000105;
scene.add(sun);scene.add(sun.target);
const g=kit(scene), coasts=landscape(scene,g);
const water=ocean(scene,coasts);
office(g);
airfield(g);
g.flush();
const west=new T.Group();west.position.x=-5;scene.add(west);
const fg=kit(west);farm(fg);fg.flush();
const animate=[water,agroFlight(west),sailboat(scene,-7,30,1.22,-1.1),sailboat(scene,30,-31,1.15,.9),sailboat(scene,-28,-15,.87,-.6),
  drone(scene,41,3,0),drone(scene,52,-2,1),drone(scene,59,8,2)];

const portrait=()=>innerWidth<.86*innerHeight;
const startingYaw=()=>portrait()?66:innerWidth/innerHeight>1.87?17:27;
const startingPitch=()=>portrait()?51:41;
const current={x:-2.5,z:0,yaw:startingYaw(),tilt:startingPitch(),zoom:1};
const target={...current};
let width,height,unit,running=!reduced,dirty=true,selected=null,view='all',angleSet=false,fit=true,clock=0;
const areas={
  all:[-2.5,0,153,52],farm:[-55,0,48,46],office:[0,0,43,38],air:[47,0,45,44]
};
const views=[...document.querySelectorAll('nav button')];
const tags=[['farm','Fazenda Agro','leaf',-54,-20,7],['office','Sede IJA','office',0,-17,6],['air','Pátio de voos','drone',47,-19,8]].map(([key,name,symbol,x,z,y])=>{
  const elem=document.createElement('button');elem.className='zone';elem.dataset.area=key;
  elem.innerHTML='<i>'+icon(symbol)+'</i>'+name;
  elem.onclick=()=>focus(key);
  $('screen').append(elem);return {elem,key,x,y,z};
});
const people=makePeople(follow,scene);
const drawNames=placeNames($('screen'));
const namesButton=$('locations'), nameLayer=$('screen').querySelector('.place-names');
const namesPref='oceanoAzul.presenca3d.locais';
let showLocations=true;
try{showLocations=localStorage.getItem(namesPref)!=='off';}catch{}
function syncNames() {
  namesButton.setAttribute('aria-pressed',String(showLocations));
  namesButton.title=showLocations?'Ocultar nomes dos locais':'Mostrar nomes dos locais';
  namesButton.firstElementChild.innerHTML=icon(showLocations?'pin':'pinOff');
  nameLayer.hidden=!showLocations;
  for(const {elem} of tags)elem.hidden=true;
  dirty=true;
}
namesButton.onclick=()=>{
  showLocations=!showLocations;
  syncNames();
  try{localStorage.setItem(namesPref,showLocations?'on':'off');}catch{}
};
syncNames();
function list(open){
  $('roster').setAttribute('aria-expanded',String(open));
  $('list').hidden=!open;
}
function markView(){views.forEach(n=>n.setAttribute('aria-pressed',String(n.dataset.view===view&&!selected)));}
function clearSelected(){
  selected=null;$('subject').hidden=true;
  $('subject').querySelector('b').textContent='';
  $('subject').querySelector('span').textContent='';
  $('subject').querySelector('canvas').getContext('2d').clearRect(0,0,32,36);
}
function follow(p) {
  if(!selected) lastView=view;
  list(false);selected=p;
  $('subject').hidden=false;
  target.zoom=Math.max(target.zoom,Math.min(5,innerWidth<600?4:3.8));
  target.tilt=43;
  target.x=p.pos.x;target.z=p.pos.z;
  hideHint();markView();dirty=true;
}
let lastView='all';
function focus(which,reset=false){
  clearSelected();list(false);view=which;fit=true;
  const [x,z]=areas[which];target.x=x;target.z=z;
  if(reset||!angleSet||which!=='all'){
    const yaw=which==='all'?startingYaw():which==='air'?22:which==='farm'?25:17;
    target.yaw+=((yaw-target.yaw)%360+540)%360-180;
    target.tilt=which==='all'?startingPitch():which==='office'?48:37;
    angleSet=false;
  }
  target.zoom=which==='all'?1:idealZoom(which);
  markView();hideHint();dirty=true;
}
function fitUnit(key,yaw,tilt){
  const [x,z,w,d]=areas[key],a=Math.abs(Math.cos(yaw*rad)),b=Math.abs(Math.sin(yaw*rad));
  const boundsX=(w*a+d*b),boundsY=(w*b+d*a)*Math.sin(tilt*rad)+6*Math.cos(tilt*rad);
  const availH=height-(width<671?188:height<500?96:142);
  return Math.max(.1,Math.min((width-(width<671?20:38))/boundsX,Math.max(height*.52,availH)/boundsY));
}
function idealZoom(which){return clamp(fitUnit(which,target.yaw,target.tilt)/fitUnit('all',target.yaw,target.tilt),1.24,5.9);}
function size(){
  width=canvas.clientWidth;height=canvas.clientHeight;
  renderer.setPixelRatio(Math.min(2,window.devicePixelRatio||1));renderer.setSize(width,height,false);
  if(view==='all'&&!selected&&!angleSet){target.yaw=startingYaw();target.tilt=startingPitch();}
  if(view!=='all'&&!selected&&fit)target.zoom=idealZoom(view);
  dirty=true;
}
function position() {
  const {x,z,yaw,tilt,zoom}=current;
  const angle=yaw*rad,pitch=tilt*rad;
  const base=fitUnit('all',yaw,tilt);
  unit=base*zoom;
  const lift=width<=670?-15:4;
  const w=width/2/unit,h=height/2/unit;
  Object.assign(camera,{left:-w,right:w,bottom:-h+lift/unit,top:h+lift/unit});
  camera.position.set(x+230*Math.sin(angle)*Math.cos(pitch),2+230*Math.sin(pitch),z+230*Math.cos(angle)*Math.cos(pitch));
  camera.lookAt(x,2,z);camera.updateProjectionMatrix();camera.updateMatrixWorld();
  $('north').setAttribute('transform','rotate('+(-yaw)+' 16 16)');
  $('zoom').textContent=Math.round(zoom*100)+'%';
  $('in').disabled=target.zoom>=7;$('out').disabled=target.zoom<=.721;
}
const v=new T.Vector3();
function project(x,y,z){v.set(x,y,z).project(camera);return [(v.x+1)*width/2,(1-v.y)*height/2];}
function updateLabels() {
  const blocks=[];
  if(showLocations)for(const {elem,key,x,y,z} of tags){
    const [px,py]=project(x,y,z),w=width<671?52:72;
    elem.hidden=px<w||px>width-w||py<100||py>height-80||current.zoom>1.84||Boolean(selected);
    if(elem.hidden)continue;
    elem.style.transform='translate3d('+px+'px,'+py+'px,0) translate(-50%,-100%)';
    blocks.push([px-w,px+w,py-32,py+12]);
  }
  people.display(project,unit,current.yaw*rad,width,height,selected,blocks);
  if(showLocations)drawNames(project,unit,current.zoom,width,height,blocks);
}
function hideHint(){$('hint').classList.add('gone');}
function rotate(amount){
  target.yaw+=amount;angleSet=true;hideHint();dirty=true;
  if(fit&&!selected&&view!=='all')target.zoom=idealZoom(view);
}
function zoomBy(factor){
  fit=false;target.zoom=clamp(target.zoom*factor,.72,7);hideHint();dirty=true;
}
function pause(){
  const title=running?'Pausar animações':'Retomar animações';
  $('play').innerHTML=icon(running?'pause':'play');$('play').title=title;
  $('play').setAttribute('aria-label',title);dirty=true;
}
$('play').onclick=()=>{running=!running;pause();};
$('left').onclick=()=>rotate(-30);$('right').onclick=()=>rotate(30);
$('reset').onclick=()=>focus('all',true);
$('out').onclick=()=>zoomBy(1/1.28);$('in').onclick=()=>zoomBy(1.28);
$('roster').onclick=()=>list($('list').hidden);
$('close').onclick=()=>list(false);$('unfollow').onclick=()=>focus(lastView,true);
for(const n of views)n.onclick=()=>focus(n.dataset.view,true);
let fallback=false;
function syncFull(){
  const full=!!document.fullscreenElement||fallback;
  const title=full?'Sair da tela cheia':'Tela cheia';
  $('full').title=title;$('full').setAttribute('aria-label',title);$('full').innerHTML=icon(full?'exit':'full');
  $('world').classList.toggle('clean',fallback);
  size();
}
$('full').onclick=async()=>{
  if(fallback){fallback=false;syncFull();return;}
  if(document.fullscreenElement){await document.exitFullscreen();return;}
  try{await $('world').requestFullscreen();}catch{fallback=true;list(false);syncFull();}
};
document.addEventListener('fullscreenchange',syncFull);
const points=new Map();
let pinch=null;
canvas.addEventListener('pointerdown',e=>{
  canvas.setPointerCapture(e.pointerId);
  points.set(e.pointerId,{x:e.clientX,y:e.clientY});
  canvas.classList.add('grab');hideHint();list(false);
});
canvas.addEventListener('contextmenu',e=>e.preventDefault());
canvas.addEventListener('pointermove',e=>{
  const before=points.get(e.pointerId);if(!before)return;
  const dx=e.clientX-before.x,dy=e.clientY-before.y;
  points.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if(points.size>=2){
    const [a,b]=points.values(),length=Math.hypot(a.x-b.x,a.y-b.y);
    if(pinch&&length) zoomBy(length/pinch);
    pinch=length;return;
  }
  if(e.shiftKey||e.buttons===2){
    clearSelected();markView();
    const s=Math.sin(current.yaw*rad),c=Math.cos(current.yaw*rad);
    const vertical=dy/Math.sin(current.tilt*rad);
    target.x=clamp(target.x-(c*dx+s*vertical)/unit,-74,71);
    target.z=clamp(target.z-(-s*dx+c*vertical)/unit,-28,28);dirty=true;
  }else{
    target.tilt=clamp(target.tilt+dy*.18,22,75);rotate(-dx*.31);
  }
});
function drop(e){points.delete(e.pointerId);pinch=null;if(!points.size)canvas.classList.remove('grab');}
canvas.addEventListener('lostpointercapture',drop);canvas.addEventListener('pointercancel',drop);
canvas.addEventListener('wheel',e=>{
  e.preventDefault();
  if(e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY))rotate((e.deltaX||e.deltaY)*.22);
  else zoomBy(Math.exp(clamp(-e.deltaY*(e.ctrlKey?.014:.0025),-.4,.4)));
},{passive:false});
window.addEventListener('keydown',e=>{
  const actions={ArrowLeft:()=>rotate(-15),ArrowRight:()=>rotate(15),ArrowUp:()=>zoomBy(1.16),ArrowDown:()=>zoomBy(1/1.16),'=':()=>zoomBy(1.2),'+':()=>zoomBy(1.2),'-':()=>zoomBy(1/1.2),'0':()=>focus('all',true),Escape:()=>{
    if(!$('list').hidden)list(false);
    else if(selected)focus(lastView,true);
    else if(fallback){fallback=false;syncFull();}
    else focus('all',true);
  }};
  if(!e.metaKey&&!e.ctrlKey&&Object.hasOwn(actions,e.key)){e.preventDefault();actions[e.key]();}
});
let previous=0,drawn=false;
function render(now) {
  requestAnimationFrame(render);
  if(document.hidden){previous=0;return;}
  if(drawn&&!dirty&&(!running||now-previous<31))return;
  const dt=previous?Math.min(.1,(now-previous)/1000):0;
  previous=now;if(running)clock+=dt;
  people.update(clock,selected);
  if(selected){target.x=selected.pos.x;target.z=selected.pos.z;}
  const f=reduced||!drawn?1:1-Math.exp(-Math.max(.001,dt)*(points.size?32:9));
  dirty=false;
  for(const prop of Object.keys(target)){
    const gap=target[prop]-current[prop];
    current[prop]+=f*gap;
    if(Math.abs(gap)<.001) current[prop]=target[prop];else dirty=true;
  }
  position();animate.forEach(fn=>fn(clock));updateLabels();
  renderer.render(scene,camera);
  if(!drawn){$('loading').hidden=true;drawn=true;}
}
const readTime=new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',timeStyle:'medium'});
let firstRead=true;
function showPresence(users,reset=false){
  people.sync(users,clock,reset||!running||firstRead);
  if(selected&&!selected.online)focus(lastView,true);
  $('onlineCount').textContent=reset?'— online':users.length+' online';
  $('listNotice').hidden=users.length>0;
  dirty=true;
}
const feed=createPresenceFeed({
  url:$('world').dataset.presenceUrl,
  intervalMs:15000,
  onData(data){
    showPresence(data.users.filter(user=>user.status==='online'));
    firstRead=false;
    $('listNotice').textContent='Ninguém online no momento.';
    $('observed').dateTime=data.observed_at;
    $('observed').textContent=readTime.format(new Date(data.observed_at));
    $('observed').hidden=false;
  },
  onState(state){
    const denied=state==='unauthorized';
    $('connection').dataset.state=state;
    $('status').textContent={connecting:'Conectando…',live:'Ao vivo · 15 s',offline:'Reconectando…',unauthorized:'Acesso interrompido'}[state];
    $('reauth').hidden=!denied;
    if(state==='offline'||denied){
      // A failed read is not a mass logout. Clear private data without animating exits.
      showPresence([],true);
      firstRead=true;
      $('observed').hidden=true;
      $('listNotice').textContent=denied?'Confira seu acesso ao painel.':'Presença indisponível. Tentando novamente…';
    }
  },
});
function syncVisibility(){
  previous=0;dirty=true;
  if(document.hidden)feed.stop();
  else feed.start();
}
window.addEventListener('resize',size);
document.addEventListener('visibilitychange',syncVisibility);
window.addEventListener('pagehide',()=>{
  feed.stop();
  showPresence([],true);
  firstRead=true;
  $('observed').hidden=true;
});
window.addEventListener('pageshow',syncVisibility);
size();pause();requestAnimationFrame(render);
syncVisibility();
