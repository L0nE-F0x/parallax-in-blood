// The player page. It loads one project object, owns the frame loop and moves
// between title, play and result screens. The rules stay in play.wasm.
import {initPlay,readPayload,stand,ACTION,PLAYING,SOUND_AT,SOUND_END,WON} from './host.js';
import {moment,MOST,Run} from './levels.js';
import {View} from './view.js';
import {openPlayGPU} from './webgpu.js';
import {inspectPixel} from './pick.js';
import {inspectVisibility} from '../regions/visibility.js';
import {openWorld} from './world.js';
import {countdown,entitle,UI,result} from './ui.js';
import {Input} from './input.js';
import {Sound} from './sound.js';
import {Ears} from './ears.js';
import {Binding,cueWord,soundWords} from './controls.js';
import {Pace} from './pace.js';
import {startTick,sample,summarize} from './motion.js';
import {format,ripe,vault,verifyResume,verifyCard,verifyPair} from './save.js';
import {player,readPlan,readRun} from './plan.js';
import {diagnostics} from '../engine/ui.js';

const project=window.parallax,$=id=>document.getElementById(id),SEED=1;
// One scene, or the levels in order. `saved` is the run in the store, `point` the
// place a loss goes back to, and `ahead` the next level while its card waits.
const stages=project?.levels??[project];
let run,game,view,ui,input,sound,ears,store,pace,monitor,mode='boot',previous=0,saved=null,lost=false,closed=false,helpFrom='menu',controlsFrom='menu',lastSecond=0,shown=null,before=null;
let stage=0,seed=0,point=null,ahead=null,unsavedLevel=false;
// Why the save is not touched yet: 'run', it is an older one, or 'level', the
// player began this level again. Empty when every save may replace it.
let kept='',recovering=null,displayRevision=0,rendered=null,replayTier=null;

function check(ok,message){if(!ok)throw new Error(message);}
async function bytes(uri,what){
  const response=await fetch(uri);
  check(response.ok,'The '+what+' is missing from this export.');
  return new Uint8Array(await response.arrayBuffer());
}
// Refuse a stale or damaged export here, with the reason, before any drawing.
function validate({placements,settings,lamps=[]},info){
  check(Array.isArray(project.assets)&&Array.isArray(placements),'This export has no models or placements.');
  check(!settings||settings.length===48&&settings.every((v,i)=>v===info.values[i]),'The settings do not match the rules. Export the game again.');
  const rows=new Map(info.placements.map(p=>[p.id,p]));
  check(placements.length===rows.size&&placements.every(p=>{const r=rows.get(p.id);return r&&r.slot===p.slot&&r.height===p.height;}),
    'The placements do not match the rules. Export the game again.');
  check(placements.every(p=>p.tint==null||/^#[0-9a-f]{6}$/i.test(p.tint)),'A tint is not a six-digit colour.');
  check(Array.isArray(lamps)&&lamps.length<=128&&lamps.every(r=>Array.isArray(r)&&r.length===11&&r.every(Number.isInteger)&&rows.has(r[0])),
    'A light is damaged. Export the game again.');
}

// One directly authored placement per ordinary game. A missing optional
// map leaves the original lamp active and provides a replay explanation.
function lampChoice(params){
  const raw=params.has('shadow_lamp')?params.get('shadow_lamp'):String(project.shadow_lamp??0);
  if(raw==='0')return null;
  const valid=/^[1-9][0-9]{0,9}$/.test(raw)&&Number(raw)<2147483647;
  const id=valid?Number(raw):0;
  const reject=reason=>({id,reason});
  if(!valid)return reject('Use an object ID from 1 to 2147483646 or 0 to disable.');
  if(run.several||project.land)return reject('Spotlight shadows support a single grid level.');
  if(!game.spotSupport)return reject('Rebuild with a game module supporting spotlight shadows.');
  const matches=project.lamps?.filter(row=>row[0]===id)??[];
  if(matches.length!==1||matches[0][8]<=0)return reject('Choose an object carrying one lamp with a cone.');
  const c=game.info.components.get(id);
  if((c?.flags&16)||c?.roleName==='shot'||c?.roleName==='zone')return reject('Choose a visible placement without spawned copies.');
  return {id,slot:0,matrix:new Float32Array(16)};
}

// Saved in the private export or overridden per launch. Bound inputs before
// packing as i32. The actual cue ranges belong to play.weather_valid.
function weatherChoice(params){
  const keys=['start','duration','light','rain','fog','dark','cover'];
  const reject=()=>({reason:'Use start,duration,light,rain,fog,dark,cover or off.'});
  let words;
  if(params.has('weather_transition')){
    const raw=params.get('weather_transition');
    if(raw==='off')return null;
    if(raw.length>32)return reject();
    const parts=raw.split(',');
    if(parts.length!==7||parts.some(x=>!/^(0|[1-9][0-9]*)$/.test(x)))return reject();
    words=parts.map(Number);
  }else{
    const cue=project.weather_transition;
    if(cue==null)return null;
    if(typeof cue!=='object'||Array.isArray(cue)||Object.keys(cue).length!==7)return reject();
    words=keys.map(k=>cue[k]);
  }
  if(run.several||project.land)return {reason:'Weather transitions support a single grid level.'};
  if(!game.weatherSupport)return {reason:'Rebuild with a game module supporting weather transitions.'};
  return {words,frame:new Float32Array(64),light:project.light};
}

// The card between levels stands over the same picture as the last win.
const change=(next,facts)=>{
  mode=next;shown=facts;ui.show(next,facts);view.enter(pose(next));
  input?.clear();game.releaseButtons();hush();
};
// The picture behind a screen.
const pose=mode=>mode==='next'?'won':mode==='shop'?'paused':mode==='controls'?controlsFrom:mode;
// The music is softer behind the title and softest behind a card. In a menu the
// game waits, and its effects, voices and loops with it.
function hush(){
  const title=mode==='menu'||mode==='ask'||mode==='help'&&helpFrom!=='paused'||mode==='controls'&&controlsFrom==='menu';
  sound.screen(mode==='play'?1:title?.81:.32,title||['help','paused','shop','stopped','controls'].includes(mode));
}
function resize(){
  if(!view||closed)return;
  displayRevision++;
  const w=Math.max(1,innerWidth),h=Math.max(1,innerHeight),ratio=pace.ratio(w,h,devicePixelRatio||1);
  const scale=view.stage.gl.presentation==='readback'?Math.min(ratio,Math.sqrt(2090000/(w*h))):ratio;
  view.aspect=w/h;view.stage.resize(w,h,scale);view.stage.retier(replayTier??pace.tier);ui.fit();
}
function write(record){
  if(!record)return;
  const warning=store.warning;
  if(store.write(record)){
    saved=record;kept='';unsavedLevel=false;
    if(warning)ui.tell('');
  }else ui.tell(store.warning,game.tick+360);
}
// There is one save. While `kept` it holds the run before this one. With levels
// that also covers a level begun again, and the start of a level is saved too.
function autosave(record){
  if(project.replay||game.status!==PLAYING||!run.several&&!game.tick)return;
  if(kept&&!(run.several?game.checkpoint:ripe(game,stand(saved.state))))return;
  write(record??run.record);
}
const until=()=>run.several?kept==='run'?'until this one reaches a checkpoint or level 2.':'until the next checkpoint.':
  stand(saved.state).checkpoint?'until the next checkpoint.':'until this one has lasted longer.';
const news=()=>kept==='level'?'The level from its start. Your last save is kept '+until():kept?'A new run. Your last one is kept '+until():'';
// What the player can do comes from the rules, which may change it at any tick.
function learn(news){input?.learn(game.settings);view.settings=game.settings;ui.learn(game.settings,news);}
// A run from its beginning has not shown the player anything yet.
function outset(from){run.start(from);ui.known.clear();}
// Everything on screen follows the level the run is in.
function arrive(){
  pausedChoice=null;
  const now=run.at.level-1;
  sound.quiet();
  if(stage===now)view.reset();
  else{stage=now;view.level(stages[now]);sound.level(game.settings,game.room);}
  ears.clear();
  if(run.several)ui.level(now+1,run.at.score);
  learn(false);
  ui.resetPopups();lastSecond=0;ahead=null;
}
// Another tab may have played on. Try the save, so the title only offers a
// Continue that works and leads to the newest run.
function look(){
  saved=store.read();
  if(!saved||!run.load(saved))refuse();
  else seed=game.seed;
}
let missedSave=false;
function menu(){
  if(mode==='next')saveCard();
  // Reading the slot clears the write warning. Preserve the outcome of
  // the last retry through title refreshes, even if both runs say level 2.
  if(mode==='next'||mode==='paused')missedSave=!!store.warning;
  look();outset(SEED);arrive();
  if(store.recordWarning)store.remember();else store.refresh();
  const notice=missedSave&&!lost?'Progress not saved. '+(saved?'Continue opens the last saved run.':'No saved run is available.'):'';
  ui.record(store.profile,saved&&(run.several?'Level '+saved.level+' of '+run.count:'From your last save'),lost,
    store.warning||[notice,store.recordWarning].filter(Boolean).join(' '));
  change('menu');
}
// A save that does not open never blocks a new game, but it may be hours of
// play. Keep its bytes, say so, and go on without it.
function refuse(){saved=null;lost=store.setAside()||lost;}
// Play from where the run stands now.
function go(continued=false){
  // Only a fresh, stationary start can afford the title camera's fly-in.
  const cut=continued||mode!=='menu'||game.settings.control===2;
  ui.tell(store.warning||news());arrive();change('play');previous=0;
  if(cut)view.blend=1;
}
function begin(from){
  sound.unlock();
  if(!from)outset(run.several?seed%MOST+1:SEED);
  else if(!run.load(from)){refuse();menu();return;}
  lost=false;missedSave=false;seed=game.seed;
  // A save at the very start of a game with levels is nothing to keep.
  if(!from||from===saved)unsavedLevel=false;
  if(!from)kept=saved&&(!run.several||saved.level>1||stand(saved.state).tick)?'run':'';
  else if(from===saved)kept='';
  point=from??run.record;
  if(run.several&&!from&&!kept)autosave();
  go(!!from);
}
// The level again as it was entered. The save may be further on, so it stays.
function again(){
  sound.unlock();
  if(mode==='play')autosave();
  run.again();
  if(!kept&&!unsavedLevel&&saved&&(saved.level!==run.at.level||stand(saved.state).tick))kept='level';
  go();
}
function proceed(){
  sound.unlock();sound.cue(20);
  saveCard();
  if(!ahead||!run.load(ahead))run.next();
  // Passing a level earns a new save even when the slot is full. A pause
  // can retry it. Restart must not treat the older slot as this level's checkpoint.
  kept='';unsavedLevel=!!ahead&&saved!==ahead;
  point=run.record;go();
}
function paused(){
  const note=!kept?'':kept==='level'?'Your last save is kept '+until():'This run is not saved yet. Your last one is kept '+until();
  change('paused',{note:store.warning||note});
}
function pause(){
  if(mode==='play'){autosave();paused();}
  else if(mode==='paused')accept();
  else if(mode==='help'||mode==='controls')back();
  else if(mode==='shop'&&!wanted){
    pausedChoice={place:selling,focus:ui.shop.cursor()};
    autosave();paused();
  }
}
function away(){if(mode==='play'||mode==='shop')pause();}
// The offers of the zone underfoot, or of the bag for 0. The game waits.
let selling=0,wanted=0,acted=0,pausedChoice=null;
function trade(place){
  if(mode!=='play'||game.status!==PLAYING||(place?game.shop!==place:!game.bag))return;
  sound.unlock();sound.cue(20);
  selling=place;wanted=0;change('shop',{place});
}
function leave(){if(mode==='shop'&&!wanted){sound.cue(20);change('play');previous=0;}}
function bag(){if(mode==='shop')leave();else trade(0);}
// The next picture buys, so that a mistake in the rules ends as in play.
function buy(number){if(mode==='shop'&&!wanted)wanted=number;}
function deal(){
  if(!game.pick(wanted))return;
  wanted=0;
  if(game.learn())learn(true);
  listen();ui.events();
  // The run may have ended, or the player may stand somewhere else now.
  if(game.status!==PLAYING||selling&&game.shop!==selling)change('play');
  else ui.wares(selling);
}
// Continue. Another tab may have played on since the title read the save, and
// going on from the older one would write over the newer.
function resume(){
  const had=saved;look();
  if(had&&!saved)menu();else begin(saved);
}
function accept(){
  sound.unlock();sound.cue(20);
  if(mode==='stopped')location.reload();
  else if(mode==='menu')resume();
  // Help shows Continue when there is a save, and means it.
  else if(mode==='help'){if(helpFrom==='paused')paused();else resume();}
  else if(mode==='paused'){
    const stay=pausedChoice;pausedChoice=null;
    if(stay&&(stay.place?game.shop===stay.place:game.bag))change('shop',stay);
    else change('play');
    previous=0;
  }
  else if(mode==='next')proceed();
  else if(mode==='ask')resume();
  else if(mode==='lost'&&run.several){if(shown.go)begin(point);else again();}
  else if(['won','lost','broken'].includes(mode))begin();
}
function restart(){
  if(run.several&&['play','paused','lost'].includes(mode))return again();
  if(mode==='play')autosave();
  if(['play','paused','won','lost','broken'].includes(mode))begin();
}
// A run that came far is not given up by one click on New game.
function fresh(){
  sound.unlock();sound.cue(20);
  if(run.several&&saved?.level>1)change('ask',{level:saved.level});else begin();
}
function home(){if(mode==='paused')autosave();sound.cue(20);menu();}
function back(){if(['help','won','lost','next','ask','broken'].includes(mode))menu();else if(mode==='paused')accept();else if(mode==='shop')leave();else if(mode==='controls')settled();}
// The keys and captions, from the title or the pause card and back to it.
function setKeys(){if(mode==='menu'||mode==='paused'){sound.unlock();sound.cue(20);controlsFrom=mode;change('controls',shown);}}
function settled(){if(mode==='controls'){sound.cue(20);const facts=shown;if(controlsFrom==='paused')change('paused',facts);else menu();ui.returned(controlsFrom);}}
function help(){sound.unlock();sound.cue(20);helpFrom=mode;change('help',{back:false,saved:!!saved});}
// Without its graphics the page is white, and a game must not run on it. The
// browser usually brings them back by itself. If not, only a new page helps.
function stopped(){if(mode==='stopped'||mode==='boot'||closed)return;away();before=[mode,shown];change('stopped');}
// Do not expose the restarted renderer while the streamed world is empty.
// Rebuild via the same bounded pump used for an exact replay, without ticking
// the game. A second context loss invalidates the first recovery.
let contextRevision=0;
async function returned(revision){
  view.stage.restore();view.layer?.contextRestored();resize();
  if(mode==='stopped')view.enter(pose(before[0]));
  await view.loaded(true,true);
  if(closed||revision!==contextRevision||view.stage.gl.isContextLost?.())return;
  if(mode==='stopped')change(...before);
  draw();previous=0;
}
function mute(){
  store.profile.muted=!store.profile.muted;
  if(!store.remember()&&mode==='play'&&!store.warning)ui.tell('Sound choice not saved. Check site storage.',game.tick+360);
  sound.mute(store.profile.muted);ui.sound(!store.profile.muted);
}
// Volumes from the pause menu, 0 to 10 for music, effects, voices and ambience.
const fade=values=>sound.fade(values.map(v=>v*v/100));
// Which of the four this game has at all, in any of its levels.
function heard(){
  const files=project.sounds??[],levels=run.parts.map(readPayload);
  return [levels.some(l=>l.settings.music||l.settings.soundtrack)||files.some(f=>f.kind==='music'),true,files.some(f=>f.kind==='voice'),
    levels.some(l=>l.systems.get(10)?.[0].slice(3,7).some(v=>v>0))];
}
// Contact can both reach a checkpoint and end the attempt. As in host_tick,
// keep the last playable point when the rules have already stopped.
function mark(){if(run.several&&game.status===PLAYING)point=run.record;}
// Save the start while the won level is still visible. Retry on leaving
// the card only if that exact record has not already been written.
function saveCard(){if(!project.replay&&ahead&&saved!==ahead)write(ahead);}
function pass(){ahead=run.ahead();saveCard();}
function finish(){
  const won=game.status===WON,{ticks,score}=run.total;
  if(won&&run.at.level<run.count){
    change('next',{score:game.score,time:result(game.tick),total:score,warning:store.warning});
    return;
  }
  if(!project.replay)store.refresh();
  // A lost run counts for the score. A time needs a win, and is that of all levels.
  const p=store.profile,broken={best:score>p.best,time:won&&(!p.bestTime||ticks<p.bestTime)};
  if(broken.best)p.best=score;
  if(broken.time)p.bestTime=ticks;
  if(won)p.wins++;
  if(!project.replay){
    store.remember();
    // With levels a loss ends the attempt and not the run. The save goes back to
    // the last checkpoint, since a pause may have saved the moment before the
    // end. A save from before the level was begun again is still a good place.
    if(!won&&run.several){if(kept==='level')point=saved;else if(!kept)write(point);}
    else if(!kept||run.several){
      // Finishing can free enough room to keep records after a quota failure.
      if(store.clear()&&store.recordWarning)store.remember();
      saved=null;
    }
  }
  const goes=!won&&run.several&&!!point&&(point.level!==run.at.level||stand(point.state).tick>0);
  const reason=game.lossReason(ui.words.say);
  change(won?'won':'lost',{score,time:result(ticks),profile:p,broken,reason,warning:store.warning||store.recordWarning,go:goes,left:goes&&game.settings.time_limit?countdown(stand(point.state).timeLeft):''});
}

// Left and right follow the screen, metres count from the player.
function side(x,y,z){
  const at=view.project(x,y,z);
  return {pan:at.visible?Math.max(-.8,Math.min(.8,(at.x-.5)*1.3)):0,metres:Math.hypot(x-view.px,y-view.py,z-view.pz)};
}
const row=i=>ears.spot(game.now.x[i],game.now.y[i],game.now.z[i],i),stays=(at,key)=>ears.spot(...at,key);
// Sounds for this frame's events.
let chain=0,chainTick=0;
const binding=new Binding();
// The same for who does not hear it, in words.
function hear(code,own,pan){
  const name=binding.captions&&cueWord(code,own);
  if(name)ui.captions.hear(ui.say(name),pan,game.tick);
}
function listen(){
  const thunder=game.takeThunder();
  if(thunder){sound.cue(thunder);hear(thunder,false,0);}
  for(let i=0;i<game.eventCount;i++){
    const e=game.events[i];
    if(e.code===2){chain=game.tick-chainTick<180?chain+1:0;chainTick=game.tick;}
    if(e.code>=SOUND_AT&&e.code<=SOUND_END){
      if(e.code===SOUND_END)sound.halt(e.id);else sound.play(e.id,e.code===SOUND_AT?{...ears.spot(e.x,e.y,e.z),at:[e.x,e.y,e.z]}:{});
      if(e.code!==SOUND_END&&binding.captions){
        const file=project.sounds?.find(s=>s.id===e.id);
        if(file&&file.kind!=='music')ui.captions.hear(soundWords(file.name),e.code===SOUND_AT?side(e.x,e.y,e.z).pan:0,game.tick);
      }
      continue;
    }
    const {pan}=side(e.x,e.y,e.z);
    sound.cue(e.code,pan,chain);
    if(binding.captions){const at=game.find(e.id);hear(e.code,at<0||game.info.components.get(game.now.source[at])?.role===1,pan);}
  }
  if(game.settings.time_limit&&!game.settings.time_wins){
    const left=Math.ceil(game.timeLeft/120);
    if(left!==lastSecond){lastSecond=left;if(left<=10&&left>0)sound.cue(21);}
  }
}
const report={};
function observe(stats){
  const t=game.now;
  report.backend=view.stage.canvas.dataset.backend;report.stats=stats;report.tick=game.tick;report.status=['playing','won','lost'][game.status];report.score=run.total.score;report.health=game.health;
  if(run.several)report.level=run.at.level;
  if(game.inventoryMask)report.inventory=game.inventory;else delete report.inventory;
  report.lives=game.lives;report.collected=game.collected;report.total=game.total;report.phase=game.phase;report.digest=game.digest();report.actorCount=t.count;
  report.actors=Array.from({length:Math.min(24,t.count)},(_,i)=>({id:t.id[i],kind:t.kind[i],x:t.x[i],y:t.y[i],z:t.z[i],flags:t.flags[i],
    spawnProgress:view.row.seen[i]?view.row.born[i]:null}));
  report.flyIn=mode==='play'&&view.blend<1;
  report.sound=sound.mixer?.heard??null;
  if(game.turns)report.yaw=game.yaw;
  globalThis.__pxObserve(report);
}
function draw(){
  const stats=view.draw();
  if(stats&&project.replay)rendered={displayRevision,game,tick:game.tick};
  if(stats&&globalThis.__pxObserve)observe(stats);
  return stats;
}
function frame(now){
  if(closed)return;
  requestAnimationFrame(frame);
  if(recovering)return;
  // The last picture stands behind the card. There is no game to draw.
  if(mode==='broken'||mode==='stopped'){input.poll();return;}
  try{
    const gap=previous?now-previous:0;previous=now;
    let dt=Math.min(.25,Math.max(0,gap/1000));
    // Play Again can return to a streamed first level before its ground
    // arrives. Only now can the project's code supply a playable entry
    // save. Capture tick zero before a turn, purchase or simulation step.
    if(mode==='play'&&run.several&&!point&&game.tick===0&&game.stand()&&game.status===PLAYING){
      point=run.record;
      if(!kept&&!project.replay)write(point);
    }
    const c=input.poll(),turning=mode==='play'&&game.turns,l=input.look?.();
    input.turns=turning;
    if(turning)game.gaze(l,dt);
    // Where the camera that the player turns points now. Others keep their setting.
    input.yaw=game.turns?game.yaw:undefined;
    // The action key where something is for sale opens the shop and nothing else.
    const acts=(c.held|c.tapped)&ACTION;
    if(mode==='play'&&acts&&!acted&&game.shop)trade(game.shop);
    acted=acts;
    // The last interval belonged to the open menu. A choice may hide
    // its own trigger. Never charge that interval to the resumed game.
    if(mode==='shop'&&wanted){deal();dt=0;}
    else if(mode==='play'){
      // A player may be moving before the fly-in has finished. Never wait to
      // show the actual play field, even on the very first simulation step.
      if(view.blend<1&&(c.x||c.z||c.held||c.tapped||turning&&(l.x||l.y||l.dx||l.dy)))view.blend=1;
      game.step(dt,c.x,c.z,c.held,c.tapped);
      input.tapped=0;
      if(game.learn())learn(true);
      listen();ui.events();
      if(game.status===WON&&!ahead&&run.at.level<run.count)pass();
    }
    // Paused pictures stand still. Every other screen stays alive.
    if(mode!=='paused'&&mode!=='shop')view.advance(mode==='play'?dt:Math.min(dt,.05));
    game.eventCount=0;
    if(!sound.held)sound.hear(game.heard,row,stays);
    sound.airs(ears.airs(view.look.rows));
    const stats=draw();
    if(mode==='play'||mode==='paused'||mode==='shop')ui.update(view);
    if(mode==='play'&&game.status!==PLAYING&&(game.status!==WON||run.at.level===run.count||ahead)&&(ending+=dt)>.55){ending=0;finish();}
    else if(mode!=='play')ending=0;
    sound.pump();
    if(stats){
      if(pace.sample(gap))resize();
      const {canvas,gl}=view.stage;
      const backend=gl.device?(gl.presentation==='readback'?'WebGPU copy':'WebGPU · '+gl.presentation):'WebGL 2';
      const detail=[canvas.width+' × '+canvas.height+(pace.average?'   '+pace.average.toFixed(1)+' ms':'')];
      if(stats.regions)detail.push(stats.scenery+(stats.cullMode==='gpu'?' GPU candidates':' visible')+'   ·   '+stats.regions+' regions');
      const profile=stats.profile;
      if(profile){
        const ms=profile.last?.sceneMs;
        detail.push(Number.isFinite(ms)?'GPU '+ms.toFixed(2)+' ms · tick '+profile.last.tick:'GPU '+(profile.supported?'pending':'timing unavailable'));
        const stream=view.layer?.stats;
        if(stream)detail.push('Scenery '+Math.ceil(stream.instanceBytes/1024)+' / '+Math.ceil(stream.instanceFullBytes/1024)+' KiB');
      }
      if(stats.effects)detail.push(stats.effects.particles+' particles'+(stats.effects.waves?'   ·   water active':''));
      if(canvas.dataset.fallback)detail.push(canvas.dataset.fallback.slice(0,60));
      monitor.frame(now,stats,game.tick,backend,detail.join('\n'));
    }
  }catch(error){fail(error);}
}
let ending=0;
// The rules or the project's own code gave up in the middle of a tick. Nothing
// is saved from there, and a new run opens a fresh module.
function broke(error){
  console.error(error);
  change('broken',{own:game.ownCode,saved:!!saved,overBudget:!!error.overBudget});
}
function fail(error){
  if(closed)return;
  if(error.rules&&(mode==='play'||mode==='shop')&&!project.replay)return broke(error);
  const running=mode!=='boot';
  closed=true;
  console.error(error);
  mode=document.body.dataset.mode='error';
  for(const id of ['menu','card'])$(id).hidden=true;
  $('load').removeAttribute('aria-live');
  $('load').textContent=(running?'The game stopped. Load the page again. ':'The game could not start. ')+String(error.message).slice(0,220);
  sound?.dispose();
}

// PLAY.md section 13. Everything moves by ticks here and never by wall time.
function previews(open,payload,worlds){
  const {steps,levels,seed:from=SEED}=project.replay,TICK=1/120;
  const parts=run.several?readRun({...(steps?{steps}:{}),levels,seed:from},run.count).parts:[readPlan({steps,seed:from})],controls=parts.map(player);
  let fresh=false,queue=Promise.resolve();
  const play=()=>{if(mode!=='play'){mode='play';ui.show('play');}view.enter('play',true);view.blend=1;};
  const start=()=>{outset(from);arrive();mark();};
  const forward=(to,timing)=>{
    const i=run.at.level-1;
    while(game.tick<to&&game.tick<parts[i].ticks&&game.status===PLAYING){
      const before=timing?performance.now():0;
      const c=controls[i](game.tick);
      game.watch(c.buttons);
      check(game.advance(c.x,c.z,c.buttons),'A replay square was unavailable. Reload this export.');
      if(timing)timing.rulesMs+=performance.now()-before;
      // Always the newest tick, or an earlier seek would move the camera.
      game.settle(true);
      if(game.learn())learn(true);
      for(let k=0;k<game.eventCount;k++)if(game.events[k].code===12)mark();
      ui.events();view.advance(TICK);game.eventCount=0;
    }
  };
  // Through the levels before this one. False when the run ends on the way.
  const reach=level=>{
    while(run.at.level<level){
      forward(Infinity);
      if(game.status!==WON)return false;
      run.next();arrive();mark();play();
    }
    return true;
  };
  const stops=()=>'The run '+(game.status===PLAYING?'stops':'is lost')+' in level '+run.at.level+' at tick '+game.tick;
  // Resolve after the browser has shown the frame. The timer covers hidden pages.
  const shown=()=>new Promise(done=>{const t=setTimeout(done,250);requestAnimationFrame(()=>requestAnimationFrame(()=>{clearTimeout(t);done();}));});
  // Match Desktop.drawn. Only model submissions in the main colour pass count.
  const drawn=stats=>({triangles:stats.modelTriangles,calls:stats.modelCalls,full_triangles:stats.fullTriangles});
  async function seek(at){
    if(recovering)await recovering;
    if(!run.several)check(at==='title'||at==='end'||Number.isInteger(at)&&at>=0,'seek takes a tick number, "title" or "end"');
    const to=run.several?moment(at,run.count):at==='title'||at==='end'?{}:{level:1,tick:at},ends=at==='end'||!!to.card;
    if(at==='title'||!fresh||to.level<run.at.level||to.level===run.at.level&&to.tick<game.tick)start();
    fresh=false;
    resize();
    if(at==='title'){
      mode='menu';ui.record({best:0,wins:0},null);ui.show('menu');view.enter('menu',true);
      // A still from the middle of the title camera's sway.
      for(let i=0;i<120;i++)view.advance(TICK);
    }else{
      play();
      check(reach(to.level??1),stops()+' and never reaches level '+to.level);
      forward(to.tick??Infinity);
      if(to.card)check(game.status===WON,stops()+', so level '+to.level+' has no card');
      if(at==='end'&&run.several)while(game.status===WON&&run.at.level<run.count){reach(run.at.level+1);forward(Infinity);}
      if(ends&&game.status!==PLAYING){
        Object.assign(store.profile,{best:0,wins:0,bestTime:0});finish();
        for(let i=0;i<130;i++)view.advance(TICK);
      }
    }
    game.settle(true);
    ui.update(view);
    await view.loaded(true);
    view.resetDetail();
    const stats=draw();
    check(stats,'The graphics device was lost');
    ui.update(view);
    await view.stage.gl.context?.flush?.();
    await shown();
    fresh=!ends&&at!=='title';
    return {at,...(run.several?{level:run.at.level}:{}),drawn:drawn(stats),...(stats.shadow_lamp?{shadow_lamp:stats.shadow_lamp}:{}),
      ...(stats.story_light?{story_light:stats.story_light}:{}),...(project.close_up?{close_up:stats.close_up}:{}),
      ...(stats.weather_transition?{weather_transition:stats.weather_transition}:{}),
      tick:game.tick,status:['playing','won','lost'][game.status],score:run.total.score,digest:game.digest()};
  }
  // Never seek, read pixels or drain the GPU in the measured loop. Region
  // preparation at the starting tick and the final screenshot are separate.
  async function motion(at,count){
    check(!run.several,'Choose one level to inspect motion.');
    const from=startTick(at,count,parts[0].ticks);
    // Each window starts from the plan, even when its first tick equals
    // the previous endpoint. Spray and the wave patch must start fresh.
    fresh=false;
    await seek(from);
    check(game.tick===from&&game.status===PLAYING,'The run ended before this window.');
    const stage=view.stage,{width,height}=stage.canvas,revision=displayRevision;
    const stable=()=>{
      check(!closed&&!recovering&&view.stage===stage&&!stage.gl.closed&&!stage.gl.isContextLost?.(),
        'Renderer changed during motion. Retry the window.');
      check(displayRevision===revision&&stage.canvas.width===width&&stage.canvas.height===height,
        'Display changed during motion. Retry at a fixed size.');
    };
    stable();
    stage.collectProfile(); // exclude results already available at the starting tick
    const rows=[],samples=[];
    let finalLamp,finalWeather,finalStory;
    let previous=null;
    const deadline=performance.now()+20000;
    for(let tick=from+2;tick<=at;tick+=2){
      await new Promise((resolve,reject)=>{
        const frame=requestAnimationFrame(()=>{clearTimeout(timer);resolve();});
        const timer=setTimeout(()=>{cancelAnimationFrame(frame);reject(Error('Motion timed out. Try fewer frames.'));},
          Math.max(1,Math.min(2500,deadline-performance.now())));
      });
      check(performance.now()<deadline,'Motion timed out. Try fewer frames.');
      stable();
      const begin=performance.now(),timing={intervalMs:previous===null?null:begin-previous,rulesMs:0};
      previous=begin;
      forward(tick,timing);
      check(game.tick===tick,'The run ended inside this window. Choose an earlier tick.');
      const before=performance.now();
      const stats=draw();
      check(stats,'The graphics device was lost.');
      timing.drawMs=performance.now()-before;
      finalLamp=stats.shadow_lamp;finalWeather=stats.weather_transition;finalStory=stats.story_light;
      ui.update(view);
      timing.cpuMs=performance.now()-begin;
      rows.push(sample(tick,stats,view.layer,timing));
      samples.push(...stage.collectProfile());
    }
    await stage.gl.context?.flush?.();
    await shown();
    stable();
    // One last nonblocking poll after presentation, outside the CPU window.
    samples.push(...stage.collectProfile());
    const motion={width,height,tier:stage.tier,...summarize(rows,samples)};
    return {at,tick:game.tick,status:['playing','won','lost'][game.status],score:run.total.score,digest:game.digest(),motion,drawn:drawn(stage.stats),...(finalLamp?{shadow_lamp:finalLamp}:{}),
      ...(finalStory?{story_light:finalStory}:{}),
      ...(finalWeather?{weather_transition:finalWeather}:{})};
  }
  const enqueue=work=>{
    const next=queue.then(work);
    queue=next.catch(()=>{fresh=false;});
    return next;
  };
  window.parallaxPlay=Object.freeze({
    seek:at=>enqueue(()=>seek(at)),
    pick:(x,y,target=0,shadow=false)=>enqueue(async()=>{
      const revision=displayRevision,stage=view.stage,tick=game.tick;
      const stale=()=>recovering||closed||revision!==rendered?.displayRevision||revision!==displayRevision||
        rendered.game!==game||rendered.tick!==game.tick||
        stage!==view.stage||tick!==game.tick||stage.gl.closed||stage.gl.isContextLost?.();
      check(!stale(),'Renderer changed. Retry after seeking.');
      const result=await inspectPixel(stage,x,y,target,tick,stale,shadow);
      check(!stale(),'Renderer changed during inspection. Retry after seeking.');
      if(result.supported)result.panels=ui.panelsAt(stage.canvas,result);
      return result;
    }),
    visibility:id=>enqueue(async()=>{
      check(!recovering&&!closed,'Renderer changed. Retry after seeking.');
      return inspectVisibility(view.layer,game.tick,id);
    }),
    ...(view.profile?{motion:(at,count)=>enqueue(()=>motion(at,count))}:{}),
    verifyPair({alternate,marks}){
      if(run.several)throw new Error('Compare one level at a time.');
      const other=readPlan(alternate);
      return verifyPair(open,payload,from,parts[0],other,player(parts[0]),player(other),marks,worlds[0]);
    },
    verifyResume(at){
      if(run.several)return verifyCard(open,payload,from,parts,parts.map(player),at?.card_after,worlds);
      return verifyResume(open,payload,from,parts[0].ticks,player(parts[0]),at,worlds[0]);
    }
  });
}

// How much of the models arrived, of the sizes that the export wrote down. The
// count goes by bytes, so it never stands still at a large model.
function arriving(){
  const used=new Set(stages.flatMap(s=>[...s.placements.map(p=>p.slot),...s.soils??[]])),note=$('load');
  const all=project.assets.reduce((sum,a)=>sum+(used.has(a.slot)&&!a.uri.startsWith('data:')&&a.bytes||0),0),mb=n=>Math.round(n/1e6);
  let got=0;
  const show=()=>{
    if(closed)return;
    const words=got<all?'Loading '+mb(got)+' of '+mb(all)+' MB':'Preparing the scene…';
    if(note.textContent!==words)note.textContent=words;
  };
  // A screen reader hears the start and a failure, not every step.
  note.setAttribute('aria-live','off');
  return async uri=>{
    const response=await fetch(uri);
    if(!all||!response.ok||!response.body)return response;
    return new Response(response.body.pipeThrough(new TransformStream({transform(part,out){got+=part.length;show();out.enqueue(part);}})));
  };
}

async function start(){
  check(project?.mode==='play','This page needs a Parallax Play project.');
  // The name of the game stands there while the rest arrives.
  if(!project.replay){entitle(project);$('menu').hidden=false;}
  const still=!!project.replay,params=new URLSearchParams(location.search);
  const requested=params.get('backend')??project.backend;
  let canvas=$('view'),usable=null;
  // The shaders take as long as the files, so both begin now. With a lamp that
  // throws a shadow they depend on the level data.
  const touch=matchMedia('(pointer:coarse)').matches,calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
  const warm=spot=>View.warm(canvas,{cinematic:project.look==='cinematic',plain:touch&&!still,keep:still,landed:stages.some(s=>s.land),spot});
  if(requested!=='webgpu'&&(params.get('shadow_lamp')??String(project.shadow_lamp??0))==='0')usable=warm(null);
  const [module,payload]=await Promise.all([bytes(project.wasm,'game module'),bytes(project.payload,'level data')]);
  if(still&&params.has('tier')){
    replayTier=['high','medium','low'].indexOf(params.get('tier'));
    check(replayTier>=0,'Replay tier must be high, medium or low.');
  }
  const low=still?replayTier===2:touch;
  const worlds=await Promise.all(stages.map(s=>s.land&&openWorld(s.land,{base:document.baseURI,low})));
  await Promise.all(worlds.map(async w=>{await w?.load();if(still)await w?.whole();}));
  const open=initPlay(module);
  run=new Run(open,payload,project.replay?.seed??SEED,worlds);game=run.game;
  check(stages.length===run.count,'The levels do not match the rules. Export the game again.');
  run.parts.forEach((part,i)=>validate(stages[i],readPayload(part)));
  if(still)document.body.dataset.still='1';
  if(touch)document.body.dataset.touch='1';
  // At low frame rates the next step can lose this attempt before the
  // player sees the flag. Keep the exact playable tick for both retries.
  if(!project.replay)game.onCheckpoint=()=>{mark();autosave(run.several?point:null);};
  store=vault(project.name,format(payload,run.count));pace=new Pace(touch&&!still);
  sound=new Sound(game.settings,{muted:store.profile.muted||still,sounds:project.sounds,cues:project.cues});
  ears=new Ears(game,side);sound.source={bed:kind=>game.bed(kind),echo:(space,rate)=>game.echo(space,rate)};sound.level(game.settings,game.room);
  ui=new UI(project,game,run.points,{start:fresh,again:()=>{if(mode==='ask')begin();else restart();},resumeSave:()=>{sound.unlock();resume();},buy,leave,bag,enter:()=>trade(game.shop),help,controls:setKeys,settled,binding,accept,restart,home,pause,mute,tick:()=>sound.cue(20),mix:{volumes:store.volumes,parts:heard(),fade:values=>{fade(values);store.keepVolumes(values);}}});fade(store.volumes);
  ui.sound(!store.profile.muted);
  const profile=params.get('profile')==='1';
  const spot=lampChoice(params);
  const options={cinematic:project.look==='cinematic',plain:touch&&!still,tier:replayTier??pace.tier,calm,keep:still,worlds,profile,spot,close:project.close_up??null,weather:weatherChoice(params)};
  function controls(){
    input=new Input(game.settings,{binding,asks:code=>mode==='controls'&&ui.controls.key(code),asksPad:i=>mode==='controls'&&ui.controls.pad(i),mode:()=>mode,keyboard:()=>{if(!document.body.dataset.keyboard){document.body.dataset.keyboard='1';ui.guidance();}view.blend=1;},pause,restart,mute,accept,back,away,bag,move:(d,side)=>ui.move(d,side),surface:canvas,
      zone:$('zone'),stick:$('stick'),buttons:{jump:$('jump'),dash:$('dash'),action:$('act')}});
    input.hooks.accept=()=>ui.press();
  }
  function replace(){
    const fresh=canvas.cloneNode(false);
    canvas.replaceWith(fresh);canvas=fresh;
  }
  function glReady(reason){
    canvas.dataset.backend='webgl2';canvas.dataset.presentation='direct';
    delete canvas.dataset.adapter;delete canvas.dataset.light;
    if(reason)canvas.dataset.fallback=String(reason).slice(0,320);
    canvas.addEventListener('webglcontextlost',e=>{contextRevision++;displayRevision++;e.preventDefault();view.layer?.contextLost();if(!still)stopped();});
    canvas.addEventListener('webglcontextrestored',()=>{
      const revision=contextRevision;
      const job=returned(revision).catch(error=>{if(revision===contextRevision)fail(error);});
      recovering=job;
      job.finally(()=>{if(recovering===job)recovering=null;});
    });
  }
  async function recover(error){
    if(!still)away();
    // Rebinding a canvas must not require plugging an existing pad back in.
    const connected=input?.pad;
    input?.dispose();replace();
    view.fallback(canvas);
    glReady(error.message);
    if(input){controls();input.pad=connected;input.clear();}
    resize();
    await view.loaded(true,true);
    draw();previous=0;
  }
  function onLost(error){
    if(closed||recovering)return;
    const job=recover(error).catch(fail);
    recovering=job;
    job.finally(()=>{if(recovering===job)recovering=null;});
  }
  if(requested==='webgpu'){
    // The models arrive while the graphics card prepares. A card that cannot do it leaves them to WebGL.
    let gpu,models=View.load(project,arriving());
    models.catch(()=>{});
    try{
      const cull=params.has('cull')?params.get('cull'):project.gpu_cull===true?'gpu':'off';
      const solids=params.has('contacts')?params.get('contacts')==='solids':project.gpu_contacts===true;
      gpu=await openPlayGPU(canvas,{profile,cinematic:options.cinematic,light:params.has('light')?params.get('light')!=='plain':project.gpu_light!==false,solids:solids&&game.boxSupport,spot:!!spot&&!spot.reason,cull:cull==='gpu'||cull==='camera',shadowCull:cull==='gpu',copy:params.get('present')==='readback',
        effects:!calm&&(params.has('effects')?params.get('effects')==='compute':project.gpu_effects===true),onLost});
      gpu.device.pushErrorScope('validation');
      const mine=models;models=undefined;
      view=await View.open(canvas,project,game,{...options,gpu,models:mine});
      view.stage.effectContacts=params.get('contacts')!=='off';
      if(view.stage.extras&&solids){
        game.watchBoxes(true);
        view.stage.effectBoxes=game.boxes;
      }
      const validation=await gpu.device.popErrorScope();
      if(validation||gpu.fault)throw gpu.fault??Error(validation.message);
      canvas.dataset.backend='webgpu';canvas.dataset.presentation=gpu.presentation;
      canvas.dataset.adapter=JSON.stringify(gpu.adapter);
      canvas.dataset.light=gpu.light?'gathered':gpu.lightFault??'plain';
      gpu.ready=true;
    }catch(error){
      game.watchBoxes(false);
      view?.dispose();view=null;gpu?.dispose();replace();
      try{view=await View.open(canvas,project,game,{...options,models,load:arriving()});}
      catch(other){
        if(!other.noWebGL)throw other;
        // Both paths failed at startup. A private replay can reopen with
        // different graphics settings without repeating a game-code error.
        canvas.dataset.unavailable=error.noSurface?'surface':'device';
        throw Error(other.message+' WebGPU failed first. '+String(error.message).slice(0,120));
      }
      glReady(error.message);
    }
  }else{
    const models=View.load(project,arriving());
    models.catch(()=>{});
    if(usable&&!usable()){replace();usable=null;}
    usable??=warm(spot);
    await models;
    if(!usable())replace();
    view=await View.open(canvas,project,game,{...options,models});
    glReady();
  }
  monitor=diagnostics($('debug'),'PARALLAX PLAY');
  window.addEventListener('resize',resize);
  // A single slow font must not hold back the game.
  await Promise.race([document.fonts.ready,new Promise(done=>setTimeout(done,2500))]);
  resize();
  await view.loaded();
  if(still){previews(open,payload,worlds);await window.parallaxPlay.seek('title');return;}
  // Keep touch controls available on hybrids even while giving keyboard guidance.
  controls();
  window.addEventListener('touchstart',()=>{
    document.body.dataset.touch='1';
    delete document.body.dataset.keyboard;
  },{passive:true});
  // The title has music too, from the first press anywhere.
  for(const e of ['pointerdown','pointerup','keydown'])window.addEventListener(e,()=>{if(!closed)sound.unlock();},{capture:true,passive:true});
  document.addEventListener('visibilitychange',()=>{sound.sleep(document.hidden);if(!document.hidden&&mode==='menu')menu();});
  // The title of a second window follows what the first one saves.
  window.addEventListener('storage',e=>{if(mode==='menu'&&store.owns(e.key))menu();});
  window.addEventListener('pagehide',()=>{
    if(ahead)saveCard();
    else if(mode==='play'||mode==='shop')autosave();
  });
  menu();
  if(view.stage.gl.isContextLost?.())stopped();
  requestAnimationFrame(frame);
  // The title stands. Now what makes it sharp.
  document.body.dataset.pictures='coming';
  view.sharpen(project,()=>closed).then(missing=>{document.body.dataset.pictures=missing?'soft':'sharp';}).catch(fail);
}
start().catch(fail);
