import {Run,initRunner,compileCourse} from '../runner/sim.js';
import {diagnostics,screen,text as put,progressStore} from '../engine/ui.js';
import {makeView} from './view.js';
import {Soundtrack} from './audio.js';

const $=id=>document.getElementById(id);
const pilots=['Kite','Echo','Nova'], districts=['Sunport','Ember Ridge','Neon Heights'];
const controls={ArrowLeft:'left',KeyA:'left',ArrowRight:'right',KeyD:'right',ArrowUp:'jump',KeyW:'jump',Space:'jump',ArrowDown:'slide',KeyS:'slide'};
const storeKey='parallax.runner.'+window.parallax.name+'.v1';
const number=n=>Math.floor(n).toLocaleString('en-US');
const monitor=diagnostics($('monitor'),'PARALLAX   /   Blood WASM');
const {profile,save}=progressStore(storeKey,{pilot:0,best:0,runs:0,meters:0,bank:0,muted:false});
profile.pilot%=3;
const audio=new Soundtrack(profile.muted);
let view,course,run,mode='boot',clock=0,last=0,selection=-1,paid=0,warned=0,area=0,until=0;
let touch=matchMedia('(pointer:coarse)').matches;
function sync(){
  $('record').disabled=mode!=='menu';
  put('best',number(profile.best));
  put('bank',number(mode==='run'?run.coins:profile.bank));
  put('num','0'+(profile.pilot+1));
  put('runner',pilots[profile.pilot].toUpperCase());
  Array.from($('dots').children).forEach((e,i)=>e.classList.toggle('selected',i===profile.pilot));
  $('audio').querySelector('use').setAttribute('href',profile.muted?'#silent':'#sound');
  $('audio').setAttribute('aria-pressed',String(!profile.muted));
}
function show(name){
  mode=name;needsFrame=true;
  screen(name);
  sync();
}
function select(dir){
  profile.pilot=(profile.pilot+dir+3)%3;
  selection=clock;needsFrame=true;save();sync();
}
function start(){
  run?.dispose();
  run=new Run(course,crypto.getRandomValues(new Uint32Array(1))[0]);
  paid=area=warned=until=0;
  last=performance.now();
  show('run');hud();
  audio.unlock();
  audio.start();
}
function bank(){
  if(!run)return;
  const record=run.score>profile.best;
  if(!run.counted){profile.runs++;run.counted=true;}
  profile.best=Math.max(profile.best,run.score);
  profile.meters=Math.max(profile.meters,Math.floor(run.distance));
  profile.bank+=run.coins-paid;
  paid=run.coins;
  save();
  return record;
}
function records(){
  put('rscore',number(profile.best));
  put('rlong',number(profile.meters)+' m');
  put('rcoins',number(profile.bank));
  put('rruns',number(profile.runs));
  const n=Math.floor(profile.meters/350)+1;
  const to=n*350;
  put('objective','Next stop  ·  '+districts[n%3]+'  /  '+number(to)+' m');
  $('routegoal').max=350;
  $('routegoal').value=profile.meters%350;
  show('records');
}
function summary(paused){
  const record=paused?false:bank();
  if(paused)audio.pause(true);else audio.stop();
  show(paused?'paused':'dead');
  put('summary',paused?districts[area%3]:record?'New high score':'Best  '+number(profile.best));
  put('title',paused?'Paused':'Run over');
  put('total',number(run.score));
  $('breakdown').innerHTML='<span>'+number(run.distance)+' m</span><span><i class="coin"></i>'+run.coins+'</span>';
  put('why',paused?'Longest run  ·  '+number(Math.max(run.distance,profile.meters))+' m':{
    gate:'Slide under the blue gates.',
    barrier:'Jump over the orange barriers.',
    train:'Change lanes to dodge the trains.'
  }[run.reason]);
  $('retry').querySelector('span').textContent=paused?'Resume':'Try again';
}
function pause(){if(mode==='run')summary(true);}
function resume(){
  last=performance.now();audio.unlock();audio.pause(false);show('run');
}
function home(){
  if(mode==='paused')bank();
  audio.stop();show('menu');
}
function announce(s){
  put('announcement',s);
  until=run.time+1.55;
}
function hint(){
  const {distance:d,speed:v}=run;
  const move=touch?'Swipe ':'';
  const r=run.rows.find(row=>row.distance>d);
  if(!r||r.section!=='Launch')return '';
  const remaining=(r.distance-d)/v;
  if(d<30)return touch?'Swipe to move':'←  →   Move     ↑  Jump     ↓  Slide';
  if(r.lane!==run.lane&&remaining<2.1){
    const dir=r.lane>run.lane?'right':'left';
    return touch?'Swipe '+dir:(dir==='right'?'→  Move right':'←  Move left');
  }
  if(remaining<1.55&&r.action==='jump'&&!run.jump)return remaining>.86?'Low barrier':move+'↑  Jump now';
  if(remaining<1.55&&r.action==='slide'&&!run.slide)return remaining>.83?'Low gate':move+'↓  Slide now';
  return '';
}
function hud(){
  const d=run.distance;
  const next=Math.floor(d/350);
  if(area!==next){
    area=next;
    announce(districts[next%3]);
    audio.play('stage');
  }
  put('district',districts[area%3]);
  put('metres',number(d)+' m');
  $('route').style.setProperty('--p',((d%350)/3.5)+'%');
  put('score',number(run.score));
  put('bank',number(run.coins));
  put('speed',Math.round(run.speed*3.6)+' km/h');
  for(const name of ['magnet','shield','double']){
    const e=$(name);
    e.style.display=run[name]?'table':'none';
    if(run[name])e.style.setProperty('--t',100*run[name]/(name==='shield'?12:8)+'%');
  }
  $('announcement').style.opacity=Math.min(1,Math.max(0,(until-run.time)*3));
  const tip=hint();
  put('tip',tip);
  $('tip').classList.toggle('now',tip.endsWith('now'));
}
function step(dt){
  if(mode!=='run')return;
  run.step(dt);
  for(const e of run.events){
    audio.play(e.type);
    view.emit(e,run.time);
    if(e.type==='block')announce('Shield saved you');
    if(e.type==='crash'||e.type==='block'){
      $('flash').animate([{background:e.type==='block'?'#74ffffa1':'#ff48199a'},{background:'transparent'}],310);
    }
  }
  run.events.length=0;
  const hazard=run.entities.find(e=>e.kind==='train'&&e.z< -5&&e.z> -5-run.speed*1.25&&e.x===run.lane*3);
  if(hazard&&hazard.distance>warned){audio.play('warn');warned=hazard.distance;}
  audio.speed(run.speed);
  hud();
  if(run.dead)summary(false);
}

function command(key){
  if(mode==='boot')return;
  if(key==='mute'){profile.muted=!profile.muted;audio.mute(profile.muted);sync();save();return;}
  if(key==='full'){
    if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
    else document.documentElement.requestFullscreen?.().catch(()=>{});
    return;
  }
  audio.unlock();
  if(mode==='run'){
    if(key==='back'||key==='pause')pause();
    else run.input(key);
    return;
  }
  audio.play('click');
  if(key==='back'||mode==='help'||mode==='records'){home();return;}
  if(mode==='menu'){
    if(key==='left'||key==='right')select(key==='left'?-1:1);
    else if(key==='records')records();
    else if(key==='guide')show('help');
    else if(key==='ok'||key==='jump')start();
  } else if(mode==='paused'&&['ok','jump','pause'].includes(key))resume();
  else if(mode==='dead'&&['ok','jump'].includes(key))start();
}
function bind(){
  if(!document.fullscreenEnabled)$('expand').remove();
  for(const [id,key] of Object.entries({record:'records',closeRecords:'back',prev:'left',next:'right',start:'ok',audio:'mute',expand:'full',close:'back',help:'guide',pausegame:'pause',retry:'ok',home:'back'})){
    $(id)?.addEventListener('click',()=>{command(key);$(id)?.blur();});
  }
  window.addEventListener('keydown',e=>{
    if(e.metaKey||e.altKey||e.ctrlKey)return;
    if((e.code==='Enter'||e.code==='Space')&&e.target.closest('button,a'))return;
    const key=controls[e.code]||{Enter:'ok',Escape:mode==='paused'?'pause':'back',KeyP:'pause',KeyM:'mute',KeyF:'full',KeyH:'guide',KeyR:'records'}[e.code];
    if(!key)return;
    e.preventDefault();
    if(!e.repeat){touch=false;command(key);}
  });
  let down=null;
  window.addEventListener('pointerdown',e=>{
    if(e.target.closest('a,button')||!e.isPrimary||e.button!==0)return;
    touch=e.pointerType!=='mouse';
    down={id:e.pointerId,x:e.clientX,y:e.clientY};
  });
  window.addEventListener('pointermove',e=>{
    if(e.pointerId!==down?.id)return;
    const x=e.clientX-down.x,y=e.clientY-down.y;
    if(Math.max(Math.abs(x),Math.abs(y))<Math.min(34,innerWidth*.055))return;
    down=null;
    if(Math.abs(x)>Math.abs(y))command(x<0?'left':'right');
    else if(mode==='run')command(y<0?'jump':'slide');
  });
  for(const name of ['pointerup','pointercancel'])window.addEventListener(name,e=>{if(e.pointerId===down?.id)down=null;});
  window.addEventListener('blur',pause);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();last=performance.now();});
  window.addEventListener('pagehide',()=>{if(mode==='run'||mode==='paused')bank();});
}
let held=[],lastDraw=0,needsFrame=true,padBlocked=false;
function pad(){
  if(padBlocked)return;
  let g;
  // An embedding page may deny gamepads while still allowing keyboard and touch.
  try{g=navigator.getGamepads?.()?.[0];}
  catch{padBlocked=true;held=[];return;}
  if(!g||g.mapping!=='standard'){held=[];return;}
  const pressed=i=>g.buttons[i]?.pressed;
  const next=[pressed(14)||g.axes[0]<-.56,pressed(15)||g.axes[0]>.56,pressed(12)||g.axes[1]<-.56,
    pressed(13)||g.axes[1]>.56||pressed(1),pressed(0),pressed(9),pressed(8)];
  next.forEach((on,i)=>{if(on&&!held[i])command(['left','right','jump','slide',mode==='run'?'jump':'ok','pause','back'][i]);});
  held=next;
}
function frame(now){
  if(mode==='boot')return;
  const dt=Math.max(0,Math.min(.12,(now-last)*.001));
  last=now;clock+=dt;
  pad();
  step(dt);
  // Menu animation runs at half the 60 Hz gameplay target.
  if(mode==='run'||needsFrame||now-lastDraw>=32){
    const stats=view.draw(mode,profile.pilot,run,clock,dt,clock-selection);
    if(stats)globalThis.__pxObserve?.({stats,tick:run?.tick??0,score:run?.score??0,
      lane:run?.lane,coins:run?.coins,distance:run?.distance,pilot:pilots[profile.pilot]});
    if(stats)monitor.frame(now,stats,run?.tick??0,view.renderer.label);
    needsFrame=false;lastDraw=now;
  }
  requestAnimationFrame(frame);
}
async function init(){
  const [response]=await Promise.all([fetch(window.parallax.wasm),document.fonts.load('italic 900 32px Barlow'),document.fonts.load('400 124px Anton')]);
  initRunner(await response.arrayBuffer());
  course=window.parallax.instances;
  compileCourse(course);
  view=await makeView($('view'),{pause,fail});
  window.addEventListener('pagehide',event=>{
    if(!event.persisted){audio.stop();run?.dispose();view.dispose();monitor.dispose();}
  });
  view.draw('menu',profile.pilot,null,0,0,1);
  bind();show('menu');
  last=performance.now();
  requestAnimationFrame(frame);
}
function fail(error){
  console.error(error);
  audio.stop();
  view?.dispose();
  mode=document.body.dataset.mode='boot';
  put('load','Parallax could not start. '+error.message.slice(0,260));
}
init().catch(fail);
