import {Guest,initGuest} from '../guest/host.js';
import {display} from '../host/display.js';
import {diagnostics,progressStore,screen,text} from '../engine/ui.js';
import {input} from '../host/controls.js';
import {objects} from '../host/objects.js';
import {Soundtrack} from '../arcade/audio.js';
import {vale} from './world.js';
import {LevelStream} from '../host/levels.js';

const catalog=window.parallax, $=id=>document.getElementById(id);
const monitor=diagnostics($('debug'),'BLOOD WASM'),map=$('map').getContext('2d');
let data,custom,spec,profile,save,sound,stream,session;
const hasNext=()=>stream&&stream.current+1<stream.levels.length;
let view,renderer,controls,game,mode='boot',previous=0,nowTime=0,lastDraw=0,closed=false,until=0,hurt=0;
function transition(next){
  mode=next;screen(next);controls?.clear();lastDraw=0;
  text('best',profile?.best?'Best   '+profile.best.toLocaleString('en-US')+'    ·    '+profile.wins+' wins':'');
}
function card(next,eyebrow,headline,paragraph,button){
  transition(next);text('heading',eyebrow);text('result',headline);text('copy',paragraph);text('resume',button);
}
function pause(){
  if(mode==='play'){
    sound.pause(true);card('paused','Game paused','Take a breath',game.score+' points    ·    '+Math.floor(game.time)+' s','Resume');
  }else if(mode==='paused')accept();
}
function home(){stream?.cancel();sound.stop();game.restart();transition('menu');}
function accept(){
  if(mode==='boot'||closed)return;
  if(mode==='won'&&hasNext()){stream.select(stream.current+1);return;}
  stream?.cancel();
  sound.unlock();
  if(mode==='paused'){sound.pause(false);transition('play');}
  else if(mode!=='play'){
    game.restart();until=hurt=0;text('toast','');sound.start();transition('play');
  }
  previous=performance.now();
}
function back(){
  if(stream&&stream.pending>=0){stream.cancel();return;}
  if(mode==='play'||mode==='paused')pause();else if(mode!=='boot')home();
}
function mute(){
  if(!sound)return;
  profile.muted=!profile.muted;
  sound.mute(profile.muted);save();
  $('sound').setAttribute('aria-pressed',String(!profile.muted));
}
function help(){
  stream?.cancel();
  sound.unlock();sound.play('click');
  card('help','How to play',custom?(spec.title??data.name):'Bring back the light',
    custom?(spec.instructions??'Move with WASD or the arrow keys. Space activates dash and E activates your secondary action.'):
      'Gather all the golden fireflies. Light the shrine under the red gate, then return to the turquoise circle.\n\nMove with WASD or the arrows. Dash through pink wisps with Space to banish them. Three hits end the run.',
    'Start playing');
}
function minimap(){
  map.clearRect(0,0,296,216);
  function dot(x,z,r,color){
    map.fillStyle=color;map.beginPath();map.arc(148+11.7*x,108+11.7*z,r,0,2*Math.PI);map.fill();
  }
  for(const o of game.objects){
    if(o.flags&1)continue;
    const color={firefly:'#ffdb68',shrine:game.phase===1?'#fff1ab':'#ef8a44',rock:'#427079',wisp:'#fb448c'}[o.kind];
    if(color)dot(o.x,o.z,o.kind==='rock'?10:7,color);
  }
  if(game.phase===2){const s=game.initial.find(a=>a.kind==='player');dot(s.x,s.z,14,'#38e3cf');}
  const p=game.objects.find(o=>o.kind==='player');
  dot(p.x,p.z,11,'#081c37');dot(p.x,p.z,8,'white');
}
function hud(events){
  text('hearts','♥'.repeat(Math.min(game.health,6)));
  text('points',game.score.toLocaleString('en-US'));
  const goal=custom?(spec.goal??data.name):['Gather the fireflies','Light the shrine','Return to the circle'][game.phase];
  text('goal',goal);
  text('meter',game.collected+' / '+game.total+'   ·   '+Math.floor(game.time)+'s');
  $('refill').style.transform='scaleX('+Math.max(0,1-game.cooldown/1.25)+')';
  if(!custom)minimap();
  for(const event of events){
    const fx={dash:'slide',hit:'crash',collect:'coin',light:'shield',win:'stage',lose:'crash',banish:'block',8:'coin',9:'click'}[event.type];
    if(fx)sound.play(fx);
    if(event.type==='hit')hurt=nowTime+.24;
    const label={banish:'Wisp banished',light:'Shrine lit',hit:custom?'Missed!':'A wisp caught you',8:'Return!'}[event.type];
    if(label){text('toast',label);until=nowTime+.88;}
  }
  if(nowTime>until)text('toast','');
  if(game.status!=='playing'){
    const win=game.status==='won';
    profile.best=Math.max(profile.best,game.score);if(win)profile.wins++;save();sound.stop();
    card(game.status,win?'Run complete':'Try again',
      win?(custom?'You did it':'The vale awakens'):(custom?'Round over':'The light faded'),
      game.score+' points   ·   '+game.time.toFixed(1)+' s\nBest   '+profile.best,win?(hasNext()?'Next level  →':'Play again'):'Try again');
  }
}
function fit(surface){
  const w=Math.max(innerWidth,1),h=Math.max(innerHeight,1);
  surface.resize(w,h,Math.min(devicePixelRatio,1.75,Math.sqrt(2304000/(w*h))));
}
function resize(){
  if(!renderer||closed)return;
  fit(renderer);
  text('device','Parallax   /   '+renderer.label);
}
function frame(now){
  if(closed)return;
  try{
    const dt=previous?Math.min(.12,Math.max(0,(now-previous)/1000)):0;previous=now;
    const held=controls.poll();
    if(mode!=='paused')nowTime+=dt;
    const events=[];
    if(mode==='play'){
      game.step(dt,held);
      events.push(...game.events.splice(0));hud(events);
    }
    $('flash').style.opacity=nowTime<hurt?'.49':'0';
    if(mode==='play'||now-lastDraw>=32||!lastDraw){
      const elapsed=lastDraw?Math.min((now-lastDraw)/1000,.12):dt;lastDraw=now;
      const camera=view.draw(mode==='help'?'menu':mode,nowTime,elapsed,innerWidth/Math.max(1,innerHeight),events,game);
      const stats=renderer.render(view.scene,camera);
      if(stats)globalThis.__pxObserve?.({stats,tick:game.tick,score:game.score,health:game.health,
        phase:game.phase,collected:game.collected,total:game.total,level:stream?stream.current+1:1,
        actorCount:game.objects.length,actors:game.objects.slice(0,24).map(({id,kindId,x,y,z,flags})=>
          ({id,kind:kindId,x,y,z,flags}))});
      if(stats)monitor.frame(now,stats,game.tick,renderer.label,stream?stream.detail():
        custom?'Guest ABI v1':'30 joints   ·   5 clips');
    }
    requestAnimationFrame(frame);
  }catch(err){fail(err);}
}
function dispose(){
  if(closed)return;
  closed=true;
  if(stream){stream.dispose();$('levels')?.remove();}else session?.dispose();
  controls?.dispose();monitor.dispose();
}
function fail(error){
  if(closed)return;
  dispose();transition('boot');text('load','Could not start. '+error.message.slice(0,220));
  console.error(error);
}
// Both ordinary exports and campaigns build exactly one guest per stage.
// A campaign gets a detached renderer until its first complete draw.
async function prepare(project,load=fetch,pulse){
  const s={data:project,dispose(){
    s.sound?.stop();s.sound?.context?.close().catch(()=>{});
    const gl=s.renderer?.gl;
    s.renderer?.dispose();s.view?.dispose();s.game?.dispose();
    if(pulse)gl?.getExtension('WEBGL_lose_context')?.loseContext();
  }};
  try{
    const wasm=await load(project.wasm);
    if(!wasm.ok)throw new Error('Missing game module');
    s.game=new Guest(initGuest(await wasm.arrayBuffer()),project.instances,1);
    if(pulse)await pulse();
    s.view=await (project.mode==='custom'?objects(project,load):vale(project,s.game,load));
    if(pulse)await pulse();
    const canvas=pulse?$('view').cloneNode(false):$('view');
    s.renderer=await display(canvas,project.backend,{
      lost(){if(s===session&&mode==='play')pause();},
      ready(){if(s===session)resize();},
      fail(error){if(s===session)fail(error);else s.error=error;}
    });
    if(pulse){
      fit(s.renderer);
      const camera=s.view.draw('menu',0,0,innerWidth/Math.max(1,innerHeight),[],s.game);
      await s.renderer.warm(s.view.scene,pulse);
      fit(s.renderer);
      const stats=s.renderer.render(s.view.scene,camera);
      if(s.error||!stats?.calls||s.renderer.gl?.getError())
        throw s.error??new Error('Level could not render');
    }
    s.storage=progressStore('parallax.guest.'+project.name+'.v1',{best:0,wins:0,muted:false});
    if(sound)s.storage.profile.muted=sound.muted;
    s.sound=new Soundtrack(s.storage.profile.muted,project.music,load);
    return s;
  }catch(error){s.dispose();throw error;}
}

function install(next,index){
  const first=!session;
  if(stream){
    $('view').replaceWith(next.renderer.canvas);
    text('levelNumber','Level '+(index+1)+' / '+stream.levels.length);
    document.body.dataset.level=String(index+1);
  }
  session=next;
  ({data,view,renderer,game,sound}=next);({profile,save}=next.storage);
  custom=data.mode==='custom';spec=data.presentation??{};
  nowTime=previous=until=hurt=0;
  text('toast','');
  document.body.dataset.game=data.mode;
  $('title').style.fontSize='';
  if(custom){
    document.title=(spec.title??data.name)+' · Parallax';
    const title=spec.title??data.name;
    $('title').textContent=title;
    const length=Math.max(...title.split(' ').map(s=>s.length));
    if(length>6)$('title').style.fontSize=Math.max(2.5,47/length)+'em';
    text('startWord','Play');text('kicker',spec.goal??'Blood guest');
    text('dashWord',spec.dash??'Dash');text('hint',spec.hint??'WASD   Move    ·    Space   Dash    ·    E   Action');
  }else{
    document.title='Lantern Vale · Parallax';
    const em=document.createElement('em');em.textContent='Vale';
    $('title').replaceChildren('Lantern',document.createElement('br'),em);
    text('startWord','Enter the vale');text('kicker','A spirit’s journey');
    text('dashWord','Dash');text('hint','WASD   Move    ·    Space   Dash');
  }
  $('sound').setAttribute('aria-pressed',String(!profile.muted));
  resize();transition('menu');
  if(first){requestAnimationFrame(frame);}
}

function navigation(){
  const nav=document.createElement('nav');
  nav.id='levels';nav.setAttribute('aria-label','Choose level');
  const message=document.createElement('div');
  message.id='levelNote';message.setAttribute('role','status');
  const count=document.createElement('span');count.id='levelNumber';count.textContent='Levels';
  function choose(delta){
    const base=stream.pending>=0||stream.current<0?stream.selected:stream.current;
    stream.select((base+delta+stream.levels.length)%stream.levels.length);
  }
  function arrow(delta,label){
    const button=document.createElement('button');
    button.textContent=delta===1?'→':'←';
    button.title=label;button.setAttribute('aria-label',label);
    button.onclick=()=>{button.blur();choose(delta);};
    return button;
  }
  nav.append(arrow(-1,'Previous level'),count,arrow(1,'Next level'),message);
  document.body.append(nav);
  window.addEventListener('keydown',e=>{
    if(closed||e.altKey||e.metaKey||e.ctrlKey||e.repeat||!['boot','menu','won'].includes(mode))return;
    if(e.code==='ArrowLeft'||e.code==='ArrowRight')choose(e.code==='ArrowLeft'?-1:1);
    if(e.code==='Enter'&&mode==='boot'&&stream.pending<0&&!e.target.closest('button'))stream.select(stream.selected);
  });
  return note=>{
    message.textContent=note;
    if(mode==='boot')text('load',note||'Select a level or press Enter to retry.');
  };
}

async function start(){
  controls=input({toggle:pause,accept,back,mute,playing:()=>mode==='play'});
  for(const [id,fn] of Object.entries({start:accept,help,resume:accept,pause,quit:home,sound:mute})){
    $(id).onclick=()=>{if(!closed&&mode!=='boot')fn();$(id).blur();};
  }
  window.addEventListener('resize',resize);
  window.addEventListener('pagehide',e=>{if(!e.persisted)dispose();});
  if(catalog.levels){
    stream=new LevelStream(catalog.levels,{prepare,install,report:navigation()});
    const start=Number(new URLSearchParams(location.search).get('level'));
    stream.select(Number.isInteger(start)&&start>=1&&start<=stream.levels.length?start-1:0);
  }else{
    const first=await prepare(catalog);
    if(closed)first.dispose();else install(first);
  }
}
start().catch(fail);
