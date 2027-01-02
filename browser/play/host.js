// Parallax Play host. Loads the shared Blood rules, steps them at a fixed
// 120 Hz and copies State into flat arrays the view can interpolate.
// PLAY.md sections 7 to 9 describe every offset used here.
import {Figures,closeUp} from './figures.js';
import {Far} from './far.js';
import {EXTRA as ROW_FLOATS,EXTRAS,Rows} from './rows.js';
const VERSION=2,OBJECT=56,EVENT=32,OBJECTS=72,EVENTS=7240,EXTRA=8264;
// A project's own code keeps up to 64 KiB behind the State of the rules.
export const MAX_STATE=327680;
export const GAME_DUMP=65536+16;
const MIN_STATE=EXTRA+64,LIMIT=128,CAPACITY=32,QUEUE=128;
export const RATE=120;
// play.gate_cue flags. A module without px_gate keeps its original markers.
export const GATE_CLOSED=1,GATE_READY=2,GATE_COLLECT=8,GATE_NOTICE=256;
// Bytes a won level hands to the next. Only the rules know what they mean.
export const CARRY=128;
// What each large world adds behind them, see play/roam.blood.
export const KEPT=13352;
const EYE=64,HIT_WORDS=2+CAPACITY*5,WAKE_BYTES=64*4,DROPS=32,SPRAY_BYTES=DROPS*8*4;
export const MAGIC=0x31475850;
export const PLAYING=0,WON=1,LOST=2;
export const DASH=1,ACTION=2,JUMP=4;
// Events that start or end a sound file, and name no built-in sound.
export const SOUND_AT=22,SOUND_END=24;
export const HIDDEN=1,ACTIVE=2,HURT=4,MOVING=8,ATTACKING=16;
export const EVENT_NAMES=[null,'dash','collect','hit','defeat','press','win','lose','shoot','jump','land',
  'open','checkpoint','key','power','spawn','spark','message','push','respawn',null,null,'sound_at','sound','sound_end',null,'buy'];
export const ROLES=['scenery','player','pickup','goal','hazard','enemy','wall','door','key','switch',
  'checkpoint','spawner','turret','power','crate','zone','shot','platform','ally'];
const columns=['id','role','motion','link','radius','speed','range','angle','period','value','health','flags','scale','lift','tint'];
export const SETTINGS=['control','speed','accel','dash_speed','dash_ticks','dash_cooldown','jump','gravity','attack',
  'shot','shot_speed','shot_range','shot_cooldown','shot_damage','health','invulnerable','lives','time_limit','time_wins',
  'win','target_score','bound_x','bound_z','bound_cx','bound_cz','combo','camera','camera_height','camera_distance',
  'camera_yaw','camera_fov','camera_lag','ground','ground_style','accent','sky_top','sky_horizon','fog','music','tempo','light','ground_hurts','soundtrack','dark','held','wake_strength','impact_spray','rain'];
const extras=['lives','keys','defeated','enemies','timeLeft','streak','message','messageTick','checkpoint','animation',
  'buttons','lastHitTick','goalOpen','requiredLeft','shield','haste'];

// The numbers of the player, which rules may change during play.
const LIVE=26;

function check(ok,message){if(!ok)throw new Error('Parallax play: '+message);}

// The payload is the only source of rules and layout. Read it once for
// presentation. The runtime does its own validation and has the last word.
export function readPayload(bytes){
  check(bytes instanceof Uint8Array&&bytes.length>=24&&bytes.length<=65536&&bytes.length%4===0,'invalid payload size');
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length);
  let at=0;
  const word=()=>{const v=view.getInt32(at,true);at+=4;return v;};
  check(word()===MAGIC,'payload is not a version 1 game');
  // Version 2 ends with the hash of the large world that it was packed with.
  const version=word();let world=version===2;
  // Version 3 always has room for that hash, and then tables of optional systems.
  const more=version===3;
  check(version===1||world||more,'payload is not a version 1 game');
  const [objects,components,rules,slots]=[word(),word(),word(),word()];
  check([objects,components,rules,slots].every(n=>n>=0)&&objects<=LIMIT&&components<=objects&&rules<=64&&slots<=24&&
    (more?(n=>bytes.length>n)(4*(6+48+slots*2+objects*6+components*15+rules*7)+32):
    bytes.length===4*(6+48+slots*2+objects*6+components*15+rules*7)+(world?32:0)),'payload is truncated or damaged');
  const row=n=>Array.from({length:n},word);
  const values=row(48),settings=Object.fromEntries(SETTINGS.map((k,i)=>[k,values[i]]));
  check(settings.rain>=0&&settings.rain<=100,'rain must be 0 to 100 percent');
  const extents=Array.from({length:slots},()=>row(2).map(v=>v/10000));
  const placements=Array.from({length:objects},()=>{
    const [x,z,height,yaw,slot,id]=row(6);
    return {x,z,height,yaw,slot,id};
  });
  const parts=new Map();
  for(let i=0;i<components;i++){
    const r=row(15),c=Object.fromEntries(columns.map((k,j)=>[k,r[j]]));
    c.roleName=ROLES[c.role];
    check(c.roleName,'unknown role in the payload');
    parts.set(c.id,c);
  }
  const authored=Array.from({length:rules},()=>row(7)),systems=new Map();
  if(more){
    world=row(8).some(n=>n);
    const size=bytes.length/4;
    for(let left=word();left>0;left--){
      check(at/4+3<=size,'payload is truncated or damaged');
      const [kind,count,width]=row(3);
      check(kind>0&&count>0&&width>0&&width<=32&&count<=512&&at/4+count*width<=size,'payload is truncated or damaged');
      systems.set(kind,Array.from({length:count},()=>row(width)));
    }
    check(at===bytes.length&&systems.size,'payload is truncated or damaged');
  }
  return {world,values,settings,extents,placements,components:parts,rules:authored,systems};
}

export function initPlay(bytes){
  check((bytes instanceof ArrayBuffer||bytes instanceof Uint8Array)&&bytes.byteLength>0&&bytes.byteLength<=4194304,
    'expected a game module');
  const module=new WebAssembly.Module(bytes);
  check(!WebAssembly.Module.imports(module).length,'modules cannot import services');
  return ()=>{
    const api=new WebAssembly.Instance(module).exports;
    api.__wasm_call_ctors?.();
    return api;
  };
}

// Where a saved run stands, without opening it.
export function stand(state){
  const d=new DataView(state.buffer,state.byteOffset,state.byteLength);
  const extra=name=>d.getUint32(EXTRA+4*extras.indexOf(name),true);
  return {tick:d.getUint32(0,true),checkpoint:extra('checkpoint'),timeLeft:extra('timeLeft')};
}

function connect(open,levels,world){
  const api=open(),names=[['blood_alloc',2],['blood_free',2],['px_abi',1],['px_start',4],['px_tick',4],['px_load',5],['px_digest',2],['px_setting',2],['px_has_points',2],['px_look',7],['px_gaze',4],['px_gaze_turn',8],['px_gaze_watch',4],['px_view',11],['px_shade_size',0],['px_shade_model',8],['px_shade',6],['px_held',7],['px_sounds',3],['px_shine',11]];
  if(levels)names.push(['px_carry',2],['px_enter',5],['px_resume',6]);
  if(world)names.push(['px_tick_in',5],['px_land_size',0],['px_land_open',5],['px_land_close',1],['px_land_put',5],['px_land_wanted',3],['px_land_trim',2]);
  for(const [name,arity] of names)check(typeof api[name]==='function'&&api[name].length===arity,'invalid export '+name);
  check(api.memory?.buffer instanceof ArrayBuffer,'missing memory');
  const size=api.px_abi(1);
  check(api.px_abi(0)===VERSION&&api.px_abi(2)===OBJECT&&api.px_abi(3)===EVENT&&[8,16].includes(api.px_abi(4))&&
    size>=MIN_STATE&&size<=MAX_STATE&&size%8===0,'incompatible game module');
  return {api,size};
}

// One tick of object rows. Two of these swap places every tick, so drawing
// between ticks never allocates.
function table(){
  const f=()=>new Float64Array(LIMIT),u=()=>new Uint32Array(LIMIT);
  return {count:0,tick:0,x:f(),y:f(),z:f(),yaw:f(),scale:f(),id:u(),kind:u(),flags:u(),source:u()};
}

const LIGHT_START=41,FLASH=48,THUNDER=25;
const PARTICLE_BURST=34,BURST_FLOATS=72*10,OWN_EFFECT=9,EFFECT_FLOATS=96*10;
const REMOVE_SCENERY=39,RESTORE_SCENERY=40,SCENERY_WORDS=128*3,ACTOR_WORDS=512;
export const STREAMING=1;
export class Game{
  #story=0;#storyBytes=0;#thunder=false;hasStory=false;
  #bursts=0;#burstBytes=0;#burstView=null;#sourceView=null;#active=0;
  #effects=0;#effectBytes=0;#effectView=null;#flying=0;
  #trace=0;#titleRow=null;#boxView=null;boxes=null;
  #wake=0;#wakeBytes=0;#wakeView=null;#sprayView=null;#pool=null;#beds=null;
  #rows=0;#rowView=null;rows=null; // what systems draw, see rows.js
  #open;#api;#own=false;#size=0;#state=0;#input=0;#payload;#carried;#gift=0;#ear=0;#buffer;#f64;#u32;#pending=0;#latched=0;#eye=0;#eyed=0;#bits=0;#worlds;#land=null;
  // `carried` is for a game with several levels: 128 bytes, all 0 in the first.
  // `worlds` has the large world of each payload that needs one, see world.js.
  constructor(open,payload,seed=1,carried=null,worlds=null){
    this.#worlds=worlds;this.#open=open;this.#payload=payload;this.#carried=carried;
    this.info=readPayload(payload);
    this.now=table();this.before=table();this.wake=new Float32Array(64);
    // Events since the page last drained them. Fixed rows, reused every frame.
    this.spray=new Float32Array(DROPS*8);this.drops=0;
    this.events=Array.from({length:QUEUE},()=>({x:0,y:0,z:0,id:0,code:0}));
    this.eventCount=0;
    this.pose={x:0,y:0,z:0,yaw:0,scale:1};
    this.eye={rise:0,high:0,away:1,yaw:0};this.turns=false;this.yaw=0;
    this.restart(seed);
  }
  #airOf=null;#airWords=null;
  #guide=0;#weather=0;#rigs=null;#figures=null;#lines=[];
  // The characters of the page, slot by slot. Their feet follow every tick from now on.
  cast(rigs){this.#rigs=rigs;if(this.#api){this.#dress();this.#pace(true);}}
  #dress(){this.#figures=Figures.open(this.#api,this.#input,this.#payload.length,this.#rigs);this.#figures?.words(this.#lines);}
  // The messages of this level in the language of the page.
  lines(list){this.#lines=list;this.#figures?.words(list);}
  // How the player is drawn in this picture, before anybody asks for what it holds.
  draws(id=0,x=0,y=0,z=0,yaw=0,tall=0){if(this.#api)this.#figures?.draws(id,x,y,z,yaw,tall);}
  // Where a thing is that somebody has in hand, null for any other.
  held(id,part=this.part){return this.#api?this.#figures?.thing(id,part)??null:null;}
  close(id,place,tall,ask){return this.#api?closeUp(this.#api,this.#figures?.stage,id,place,tall,this.part,ask):null;}
  #pace(reset){this.#figures?.tick(this.#state,this.#land?.handle??0n,reset);}
  // Behind a menu nothing happens, but who stands there still breathes.
  rest(ticks){if(this.#api)for(let i=Math.min(ticks,12);i>0;i--)this.#pace(false);}
  // Models with fewer triangles for the distance, made between the pictures. See far.js.
  far(models,put){return this.#api?new Far(this.#api,models,put):null;}
  figureSheet(slot){return this.#api?this.#figures?.sheet(slot)??null:null;}
  figure(id,x,y,z,yaw,tall,part=this.part){return this.#api?this.#figures?.pose(id,x,y,z,yaw,tall,part)??null:null;}
  #connect(){
    this.#guide=this.#weather=0;
    const {api,size}=connect(this.#open,!!this.#carried,!!this.#worlds?.size);
    this.#rows=0;this.#rowView=null;
    this.#land=null;this.#api=api;this.#size=size;this.#own=api.px_dump?api.px_abi(5)===2:size>65536;this.#buffer=null;this.#ear=0;
    this.#trace=0;this.#wake=this.#wakeBytes=0;this.#wakeView=this.#sprayView=null;
    this.#bursts=this.#burstBytes=this.#active=0;this.#burstView=this.#sourceView=null;
    this.#story=this.#storyBytes=0;
    this.#effects=this.#effectBytes=this.#flying=0;this.#effectView=null;
    this.#prepareEffects(this.info,this.#payload);
    // Older rules see rain as a nonzero reserved word and reject the whole
    // payload. Probe the light before starting a level for a useful error.
    if(this.info.settings.rain)this.#look(this.info);
    this.#state=api.blood_alloc(size,16);this.#gift=this.#carried?api.blood_alloc(CARRY,16):0;
    check(this.#state>0&&this.#state%8===0&&(!this.#carried||this.#gift>0),'the module ran out of memory');
    // The camera that the player turns: 8 doubles, the 48 settings, then 6 doubles for the hand.
    this.#eye=api.blood_alloc(EYE+192+48,16);
    check(this.#eye>0,'the module ran out of memory');
    this.#place();this.#dress();this.#hang();
  }
  #prepareEffects(info,payload){
    const api=this.#api;
    const story=info.rules.some(r=>r[3]>=LIGHT_START&&r[3]<=FLASH);
    if(story&&!this.#story){
      check(api.px_story_size&&api.px_story_tick?.length===3&&api.px_story_frame?.length===11&&
        api.px_story_flash&&api.px_light,'Story lighting needs a newer player. Rebuild the game module.');
      const n=api.px_story_size();
      check(n>0&&n<=4096&&n%4===0,'invalid story lighting history size');
      this.#story=api.blood_alloc(n,16);this.#storyBytes=n;
      check(this.#story>0&&this.#story%16===0,'no room for story lighting history');
    }
    this.hasStory=story;
    if(info.rules.some(r=>r[3]===PARTICLE_BURST&&r[5]>=OWN_EFFECT)){
      check(api.px_effect_size&&api.px_effect_open&&api.px_effect_tick&&api.px_effect_rows&&api.px_effect_counts,
        'Your own effects need a newer player. Rebuild the game module.');
      const n=api.px_effect_size();
      check(n>0&&n<=8192&&n%8===0,'invalid effect history size');
      if(!this.#effects){
        this.#effects=api.blood_alloc(n+EFFECT_FLOATS*4,16);this.#effectBytes=n;
        check(this.#effects>0&&this.#effects%16===0,'no room for effects');
        new Uint8Array(api.memory.buffer,this.#effects,n).fill(0);
      }
      const size=payload.length,at=api.blood_alloc(size,16);
      check(at>0,'no room for effects');
      new Uint8Array(api.memory.buffer,at,size).set(payload);
      const some=api.px_effect_open(this.#effects,at,size);
      api.blood_free(at,size);
      check(some===1,'the effects of this level are missing');
    }else if(this.#effects){api.blood_free(this.#effects,this.#effectBytes+EFFECT_FLOATS*4);this.#effects=0;this.#flying=0;this.#effectView=null;}
    if(!this.#bursts&&info.rules.some(r=>r[3]===PARTICLE_BURST&&r[5]<OWN_EFFECT)){
      check(api.px_burst_size&&api.px_burst_tick&&api.px_burst_rows,
        'Particle burst needs a newer player. Rebuild the game module.');
      const n=api.px_burst_size();
      check(n>0&&n<=4096&&n%(api.px_burst_sources?8:4)===0,'invalid particle history size');
      this.#bursts=api.blood_alloc(n+BURST_FLOATS*4,16);this.#burstBytes=n;
      check(this.#bursts>0&&this.#bursts%16===0,'no room for particle history');
    }
  }
  #shade=0;#shadeSize=0;#hung=null;gone=new Map();
  // The still models of the page by slot, so that what covers the camera can go
  // away as one: {wide, deep, pieces()}, see squares/veil.blood. The shapes are read once.
  backdrop(models){
    const api=this.#api;
    if(!api)return;
    for(const [slot,{wide,deep,pieces}] of models)for(const {vertices,indices} of pieces()){
      const n=vertices.byteLength,at=api.blood_alloc(n+indices.byteLength,16);
      check(at>0,'no room for the shape of a model');
      new Float32Array(api.memory.buffer,at,vertices.length).set(vertices);
      new Uint32Array(api.memory.buffer,at+n,indices.length).set(indices);
      const done=api.px_shade_model(this.#shade,slot,wide,deep,at,vertices.length,at+n,indices.length);
      api.blood_free(at,n+indices.byteLength);
      check(done===1,'invalid model in slot '+slot);
    }
    this.#hung=new Uint8Array(api.memory.buffer,this.#shade,this.#shadeSize).slice();
  }
  #hang(){
    const api=this.#api,n=this.#shadeSize=api.px_shade_size();
    this.#shade=api.blood_alloc(n+18*8+64*4,16);this.gone.clear();
    check(this.#shade>0,'the module ran out of memory');
    new Uint8Array(api.memory.buffer,this.#shade,n).fill(0);
    if(this.#hung)this.#put(this.#shade,this.#hung);
  }
  // Before each picture: 18 numbers as in backdrop_look. `gone` gets steps by ID.
  shade(view){
    this.gone.clear();
    if(!this.#api)return;
    const api=this.#api,at=this.#shade+this.#shadeSize;
    new Float64Array(api.memory.buffer,at,18).set(view);
    const n=api.px_shade(this.#shade,this.#state,at,18,at+144,64),rows=new Uint32Array(api.memory.buffer,at+144,n*2);
    for(let i=0;i<n;i++)this.gone.set(rows[i*2],rows[i*2+1]);
  }
  #place(){
    const api=this.#api,bytes=this.#payload;
    this.#input=api.blood_alloc(bytes.length,16);
    check(this.#input>0,'the module ran out of memory');
    this.#put(this.#input,bytes);
    this.#settle();
  }
  // Announce the squares of the large world. They come later, one by one.
  #settle(){
    const api=this.#api,world=this.#worlds?.get(this.#payload);
    if(this.#land){api.px_land_close(this.#land.handle);api.blood_free(this.#land.at,this.#land.size);this.#land=null;}
    if(!this.info.world)return;
    check(world,'this level needs its large world');
    const acts=this.info.systems.has(STREAMING);
    const project=acts||this.info.rules.some(r=>r[3]===REMOVE_SCENERY||r[3]===RESTORE_SCENERY);
    if(acts)check(api.px_land_actors?.length===3,'Rebuild play.wasm to use the streaming system.');
    if(project)check(api.px_land_removals?.length===3,'Rebuild play.wasm to use remove_scenery.');
    const offset=api.px_land_size(),size=offset+(project?4*(SCENERY_WORDS+ACTOR_WORDS):0);
    const at=api.blood_alloc(size,16),n=world.index.length,index=api.blood_alloc(n,16);
    check(at>0&&index>0,'the module ran out of memory');
    new Uint8Array(api.memory.buffer,at,size).fill(0);this.#put(index,world.index);
    const handle=api.px_land_open(at,index,n,this.#input,this.#payload.length);
    api.blood_free(index,n);
    check(handle!==0n,'the large world is not the one this game was packed with. Export the game again');
    const snapshot=project?{data:null,count:0,actors:null}:null;
    this.#land={hills:!!api.px_land_hills?.(handle),acts,world,handle,at,size,asked:new Set(),arrived:[],failed:0,spent:0,snapshot};
  }
  // Borrowed until the next game call. Copy only count triples, in order
  // (packed square, stable placement ID, authored rule index).
  removals(){
    const l=this.#land,rows=l?.snapshot;
    if(!rows)return null;
    const api=this.#api,at=l.at+l.size-4*(SCENERY_WORDS+ACTOR_WORDS);
    const n=api.px_land_removals(this.#state,at,SCENERY_WORDS);
    check(n>=0&&n<=SCENERY_WORDS/3,'Invalid number of streamed removals.');
    if(l.acts)check(api.px_land_actors(this.#state,at+4*SCENERY_WORDS,ACTOR_WORDS)===1,'The rules know nothing about the things in the squares.');
    if(rows.data?.buffer!==api.memory.buffer){
      rows.data=new Uint32Array(api.memory.buffer,at,SCENERY_WORDS);
      rows.actors=l.acts?new Uint32Array(api.memory.buffer,at+4*SCENERY_WORDS,ACTOR_WORDS):null;
    }
    rows.count=n;
    return rows;
  }
  // The layer that draws the world has loaded a square, which saves asking for it.
  feed(row,data,world){if(this.#land?.world===world)this.#land.arrived.push([row,data]);}
  #take(){
    const api=this.#api,l=this.#land;
    for(const [row,data] of l.arrived){
      const at=api.blood_alloc(data.length,16);
      check(at>0,'the module ran out of memory');
      this.#put(at,data);
      const code=api.px_land_put(l.handle,l.at,row,at,data.length);
      api.blood_free(at,data.length);l.asked.delete(row);
      check(code===0,'a part of the world is damaged. Export the game again');
    }
    l.arrived.length=0;
  }
  // Get the squares that a tick was missing. True when they are here at once.
  #ask(){
    const api=this.#api,l=this.#land,at=api.blood_alloc(256,16),n=api.px_land_wanted(l.handle,at,64);
    const rows=new Uint32Array(api.memory.buffer,at,n).slice();
    api.blood_free(at,256);
    check(n||!l.world.squares,'the rules wait for nothing');
    if(l.world.squares){
      for(const row of rows)l.arrived.push([row,l.world.squares[row]]);
      this.#take();return true;
    }
    check(l.failed<8,'a part of the world could not be loaded. Check the connection');
    for(const row of rows)if(!l.asked.has(row)){
      l.asked.add(row);
      l.world.region(row).then(data=>{l.failed=0;l.arrived.push([row,data]);},()=>setTimeout(()=>{l.failed++;l.asked.delete(row);},1000));
    }
    return false;
  }
  // Look where a run starts to look. `turns` says whether the player turns this camera.
  #gaze(){
    const {memory,px_gaze}=this.#api;
    new Int32Array(memory.buffer,this.#eye+EYE,48).set(this.info.values);
    this.turns=px_gaze(this.#eye,this.#state,this.#eye+EYE,48)===1;this.#bits=0;this.#eyed=this.tick;
    this.#aimed();
  }
  #aimed(){this.yaw=new Float64Array(this.#api.memory.buffer,this.#eye,8)[3];}
  // The mouse and the right stick of one frame, as they come from Input.look.
  gaze({dx=0,dy=0,x=0,y=0}={},dt=0){
    if(!this.turns||!this.#api)return;
    this.#bits=this.#api.px_gaze_turn(this.#eye,this.#eye+EYE,48,dx,dy,x,y,dt);this.#aimed();
  }
  // Look where a recorded tick did.
  watch(buttons){if(this.turns&&this.#api.px_gaze_watch(this.#eye,this.#eye+EYE,48,buttons))this.#aimed();}
  // The held-model scratch row is free on the title. Copy the plan once,
  // then borrow six doubles per frame for the lens and offset from the hero.
  portrait(){
    const api=this.#api;
    if(!api?.px_portrait||!api.px_title_camera)return null;
    const at=this.#eye+EYE+192;
    check(api.px_portrait(this.#state,this.#input,this.#payload.length,at,6)===1,'invalid title portrait');
    const [yaw,lift,before,after,blocker,remaining]=new Float64Array(api.memory.buffer,at,6);
    check(Number.isFinite(yaw)&&Math.abs(yaw)<=4*Math.PI&&lift>=0&&lift<=1&&
      [before,after].every(n=>Number.isInteger(n)&&n>=0&&n<=72)&&
      [blocker,remaining].every(n=>Number.isInteger(n)&&n>=0&&n<=0xffffffff),'invalid title bounds');
    return Object.freeze({yaw,lift,before,after,blocker,remaining});
  }
  titleCamera(plan,aspect,sway){
    const api=this.#api,at=this.#eye+EYE+192;
    if(!plan||!api)return null;
    check(api.px_title_camera(plan.yaw,plan.lift,aspect,sway,at,6)===1,'invalid title camera');
    if(this.#titleRow?.buffer!==api.memory.buffer)this.#titleRow=new Float64Array(api.memory.buffer,at,6);
    return this.#titleRow;
  }
  // The camera behind a player with feet at x y z: how far above them it looks,
  // and from there its height, distance and yaw.
  camera(x,y,z,tall,wide){
    // After a trap the last picture stands.
    if(!this.#api)return this.eye;
    const ticks=Math.max(0,this.tick-this.#eyed);this.#eyed=this.tick;
    this.#api.px_view(this.#eye,this.#state,this.#eye+EYE,48,x,y,z,tall,wide,ticks,this.#land?.handle??0n);
    const v=new Float64Array(this.#api.memory.buffer,this.#eye,8),e=this.eye;
    e.rise=v[4];e.high=v[5];e.away=v[6];e.yaw=v[7];e.tilt=v[1];
    return e;
  }
  // The model held in view: its place, yaw, pitch and size for an eye at x y z.
  hand(x,y,z,part){
    if(!this.#api)return null;
    const at=this.#eye+EYE+192;
    this.#api.px_held(this.#eye,this.#state,at,x,y,z,part);
    return new Float64Array(this.#api.memory.buffer,at,6);
  }
  #put(at,bytes){new Uint8Array(this.#api.memory.buffer,at,bytes.length).set(bytes);}
  #views(){
    // Wasm may grow memory and detach old views.
    const {buffer}=this.#api.memory;
    if(buffer===this.#buffer)return;
    check(this.#state+this.#size<=buffer.byteLength,'invalid memory window');
    this.#buffer=buffer;
    this.#f64=new Float64Array(buffer,this.#state,this.#size>>3);
    this.#u32=new Uint32Array(buffer,this.#state,this.#size>>2);
  }
  // The previous Game and any remembered worlds arrive after 128 bytes.
  #level=1;
  #luggage(){
    const c=this.#carried,api=this.#api;
    if(!c)return 0;
    if(c.length===CARRY){this.#put(this.#gift,c);return 0;}
    check(api.px_enter_with&&api.px_resume_with,'Rebuild play.wasm to carry changes of a world.');
    const at=api.blood_alloc(c.length,16);
    check(at>0,'the module ran out of memory');
    this.#put(at,c);
    return at;
  }
  restart(seed=this.seed){
    check(this.#payload,'game is closed');
    if(!this.#api)this.#connect();
    this.#views();this.#u32.fill(0);
    const api=this.#api,extra_=this.#luggage();
    const ok=(extra_?api.px_enter_with(this.#state,this.#input,this.#payload.length,seed>>>0,extra_,this.#carried.length,this.#level):
      this.#carried?api.px_enter(this.#state,this.#input,this.#payload.length,seed>>>0,this.#gift):
      api.px_start(this.#state,this.#input,this.#payload.length,seed>>>0))===1;
    if(extra_)api.blood_free(extra_,this.#carried.length);
    if(!ok){this.#api=null;check(false,'the rules rejected this scene');}
    this.seed=seed>>>0;this.#pending=this.#latched=0;this.#whole=false;this.#choosing=false;this.eventCount=0;
    this.#read(0);this.eventCount=0;this.#read(0);
    this.settings=this.info.settings;this.learn();this.#gaze();this.#surface(true);
    this.waiting=!!this.#land;this.stand();this.rose=false;
    return this;
  }
  // How high the land is at a place, 0 without hills.
  low(x,z){const l=this.#land;return l?.hills?this.#api.px_land_high(l.handle,x,z):0;}
  // Tick 0 of a game on land with a shape waits for the squares below its things.
  // Then everything stands there. False while one of them is missing.
  stand(){
    if(!this.waiting)return true;
    const api=this.#api,l=this.#land;
    if(!api||!l)return true;
    this.#take();
    let code;
    do code=api.px_stand?.(this.#state,l.handle)??0;while(code===2&&this.#ask());
    if(code===2)return false;
    this.waiting=false;
    if(code){this.rose=true;this.eventCount=0;this.#read(0);this.eventCount=0;this.#read(0);this.#surface(true);}
    return true;
  }
  // Preflight the payload without running project code for an unearned level.
  accepts(payload){
    const api=this.#api,at=api.blood_alloc(payload.length,16);
    check(at>0,'the module ran out of memory');
    try{
      this.#put(at,payload);
      return api.px_level_ok(at,payload.length)===1;
    }finally{api.blood_free(at,payload.length);}
  }
  // Tick 0 of another level with what `carry` gave after the last one.
  enter(payload,carried,seed=this.seed,level=1,save=null){
    check(this.#carried&&carried?.length>=CARRY,'this game has one level');
    this.#level=level;
    if(this.#own)check((level===1)===(carried.length===CARRY),'missing progress from the previous level');
    if(payload!==this.#payload){
      const info=readPayload(payload);
      if(this.#api&&info.settings.rain)this.#look(info);
      if(this.#api)this.#prepareEffects(info,payload);
      this.info=info;
      if(this.#api)this.#api.blood_free(this.#input,this.#payload.length);
      this.#payload=payload;
      if(this.#api){this.#place();this.#figures?.enter(this.#input,this.#payload.length);}
    }
    this.#carried=carried;
    if(save!==null){
      if(!this.#api)this.#connect();
      return this.load(save);
    }
    return this.restart(seed);
  }
  // What a won level hands to the next one, all 0 in any other state.
  carry(){
    const api=this.#api;
    check(this.#carried&&api,'this game has one level');
    check(api.px_carry(this.#state,this.#gift)===1,'the rules gave nothing for the next level');
    const own=new Uint8Array(api.memory.buffer,this.#gift,CARRY).slice(),old=this.#carried.subarray(CARRY);
    if(!this.#own&&!old.length&&!this.info.systems.has(STREAMING))return own;
    // What happened to large worlds goes along, for the levels that share them.
    const most=old.length+KEPT+(this.#own?GAME_DUMP:0),at=api.blood_alloc(old.length+most+8,16);
    check(at>0,'the module ran out of memory');
    this.#put(at,old);
    const room=at+(old.length+7&~7),n=api.px_kept(this.#state,at,old.length,room,most);
    check(n>=0&&n<=most&&(!this.#own||n>=16),'the next level could not receive the game state');
    const out=new Uint8Array(CARRY+n);
    out.set(own);out.set(new Uint8Array(api.memory.buffer,room,n),CARRY);
    api.blood_free(at,old.length+most+8);
    return out;
  }
  #read(expected){
    this.#views();
    const u=this.#u32,f=this.#f64,t=this.before;
    this.before=this.now;this.now=t;
    const count=u[7],signals=u[8];
    check(u[1]<=2&&count<=LIMIT&&signals<=CAPACITY&&(expected<0||u[0]===expected),'invalid state header');
    this.tick=t.tick=u[0];this.status=u[1];this.health=u[2];this.score=u[3];this.collected=u[4];this.total=u[5];this.phase=u[6];
    this.cooldown=f[6];this.dash=f[7];this.invulnerable=f[8];
    const previousCheckpoint=this.checkpoint;
    for(let i=0;i<16;i++)this[extras[i]]=u[EXTRA/4+i];
    t.count=count;
    for(let i=0,a=OBJECTS/8,b=OBJECTS/4+10;i<count;i++,a+=7,b+=14){
      const x=f[a],y=f[a+1],z=f[a+2],yaw=f[a+3],scale=f[a+4];
      // These comparisons also reject NaN and infinity.
      if(!(Math.abs(x)<1e5&&Math.abs(y)<1e5&&Math.abs(z)<1e5&&Math.abs(yaw)<1e6&&scale>=0&&scale<=1e4))
        check(false,'object '+i+' left the world');
      t.x[i]=x;t.y[i]=y;t.z[i]=z;t.yaw[i]=yaw;t.scale[i]=scale;
      t.id[i]=u[b];t.kind[i]=u[b+1];t.flags[i]=u[b+2];t.source[i]=u[b+3];
    }
    // A full tick can omit the sound event. The checkpoint ID in the
    // simulation still changes. An event also covers returning to the
    // same flag after another flag in this tick.
    let reached=this.checkpoint!==0&&this.checkpoint!==previousCheckpoint;
    for(let i=0,a=EVENTS/8,b=EVENTS/4+6;i<signals;i++,a+=4,b+=8){
      const code=u[b+1];
      if(code===12)reached=true;
      if(this.eventCount>=QUEUE)continue;
      const e=this.events[this.eventCount++];
      e.x=f[a];e.y=f[a+1];e.z=f[a+2];e.id=u[b];e.code=code;
    }
    // The rules own the target. Only old modules lack the query.
    this.guide=this.#api.px_guide?.(this.#state)??null;
    this.gate=this.#api.px_gate?.(this.#state,expected>0?this.gate:0)??0;
    this.#extras();
    return reached;
  }
  #extras(){
    const api=this.#api;
    if(!this.info.systems.size||!api.px_extras){this.rows=null;return;}
    if(!this.#rows){
      this.#rows=api.blood_alloc(ROW_FLOATS*EXTRAS*4,16);
      check(this.#rows>0,'the module ran out of memory');
    }
    const n=this.#land&&api.px_extras_in?api.px_extras_in(this.#state,this.#land.handle,this.#rows,ROW_FLOATS*EXTRAS):api.px_extras(this.#state,this.#rows,ROW_FLOATS*EXTRAS);
    check(n<=EXTRAS,'too many rows to draw');
    if(this.#rowView?.buffer!==api.memory.buffer)this.#rowView=new Float32Array(api.memory.buffer,this.#rows,ROW_FLOATS*EXTRAS);
    if(n||this.rows)(this.rows??=new Rows()).take(this.#rowView,n,this.now);
    this.#views();
  }
  // Borrowed until the next Wasm call. Read only the first count rows.
  particles(calm){
    if(!this.#active||!this.#api)return null;
    const api=this.#api,at=this.#bursts+this.#burstBytes;
    const n=api.px_burst_rows(this.#bursts,calm?1:0,at,BURST_FLOATS);
    check(n>=0&&n<=72,'invalid particle count');
    if(this.#burstView?.data.buffer!==api.memory.buffer)
      this.#burstView={count:0,data:new Float32Array(api.memory.buffer,at,BURST_FLOATS)};
    this.#burstView.count=n;
    return this.#burstView;
  }
  // The author's own effects, in the same rows. Borrowed until the next Wasm call.
  flights(calm){
    if(!this.#flying||!this.#api)return null;
    const api=this.#api,at=this.#effects+this.#effectBytes,n=api.px_effect_rows(this.#effects,calm?1:0,at,EFFECT_FLOATS);
    check(n>=0&&n<=96,'invalid particle count');
    if(this.#effectView?.data.buffer!==api.memory.buffer)
      this.#effectView={count:0,data:new Float32Array(api.memory.buffer,at,EFFECT_FLOATS)};
    this.#effectView.count=n;
    return this.#effectView;
  }
  // The same numbers as `effects` in bin/play inspect, or null in a game without any.
  effectCounts(){
    if(!this.#effects||!this.#api)return null;
    const api=this.#api,at=this.#effects+this.#effectBytes;
    check(api.px_effect_counts(this.#effects,at,7)===1,'invalid effect counts');
    const [active,added,particles,dropped,asked_in_all,dropped_in_all,cleared]=new Uint32Array(api.memory.buffer,at,7);
    return {active,added,particles,dropped,asked_in_all,dropped_in_all,cleared};
  }
  // Reuses the particle scratch area after the renderer copied the rows.
  // The result is borrowed until the next Wasm call. Older modules return
  // undefined so their existing spark treatment stays available.
  emissions(){
    const api=this.#api;
    if(!api?.px_burst_sources)return undefined;
    if(!this.#bursts)return null;
    const at=this.#bursts+this.#burstBytes;
    check(api.px_burst_sources(this.#bursts,at,32)===1,'invalid particle source history');
    if(this.#sourceView?.buffer!==api.memory.buffer)
      this.#sourceView=new Float64Array(api.memory.buffer,at,32);
    return this.#sourceView;
  }
  // A seek can reconstruct a live emission from the last 88 successful
  // ticks, including the frame on which a door disappeared. No save bytes.
  get boxSupport(){return this.#api?.px_burst_boxes?.length===3;}
  watchBoxes(on){
    this.boxes=on&&this.boxSupport?{rows:new Float32Array(88*100),ticks:new Uint32Array(88)}:null;
    this.#boxView=null;
  }
  // The optional visual trail follows successful ticks only.
  #surface(reset){
    this.#pace(reset);
    // One frame can consume up to 30 ticks. Hold a delayed cue until the
    // sound mixer drains it. A reset never replays the old level's thunder.
    if(reset)this.#thunder=false;
    if(this.hasStory&&this.#api.px_story_tick(this.#story,this.#state,reset?1:0)===THUNDER)this.#thunder=true;
    if(this.boxes&&reset)this.boxes.ticks.fill(0);
    if(this.#effects)this.#flying=this.#api.px_effect_tick(this.#effects,this.#state,reset?1:0);
    if(this.#bursts){
      this.#active=this.#api.px_burst_tick(this.#bursts,this.#state,reset?1:0);
      check(this.#active>=0&&this.#active<=3,'invalid burst count');
      if(this.boxes&&this.#active&&!this.#land){
        const api=this.#api,at=this.#bursts+this.#burstBytes,k=this.tick%88;
        check(api.px_burst_boxes(this.#state,at,100)===1,'invalid particle obstacles');
        if(this.#boxView?.buffer!==api.memory.buffer)this.#boxView=new Float32Array(api.memory.buffer,at,100);
        this.boxes.rows.set(this.#boxView,k*100);
        this.boxes.ticks[k]=this.tick;
      }
    }
    if(reset)this.wake.fill(0);
    if(this.drops)this.spray.fill(0);
    this.drops=0;
    const api=this.#api;
    if(this.info.world||this.settings.ground_style!==4||this.settings.ground_hurts||
       !api.px_wake_size||!api.px_wake)return;
    if(!this.#wake){
      const n=api.px_wake_size();
      check(n>0&&n<=8192&&n%4===0,'invalid water history size');
      this.#wake=api.blood_alloc(n+WAKE_BYTES+SPRAY_BYTES,16);this.#wakeBytes=n;
      check(this.#wake>0&&this.#wake%16===0,'no room for water history');
      reset=true;
    }
    const ptr=this.#wake+this.#wakeBytes;
    const {wake_strength=0,impact_spray=0}=this.settings;
    check(api.px_wake(this.#wake,this.#state,ptr,64,reset?1:0,wake_strength,impact_spray)===1,'invalid water history');
    if(this.#wakeView?.buffer!==api.memory.buffer)this.#wakeView=new Float32Array(api.memory.buffer,ptr,64);
    this.wake.set(this.#wakeView);
    if(this.wake[59]>0&&api.px_spray){
      const at=ptr+WAKE_BYTES;
      const n=api.px_spray(this.#wake,at,DROPS*8,impact_spray);
      check(n>=0&&n<=DROPS,'invalid spray count');
      if(this.#sprayView?.buffer!==api.memory.buffer)this.#sprayView=new Float32Array(api.memory.buffer,at,DROPS*8);
      // The allocator can reuse a block. Never copy the unwritten tail.
      for(let i=0;i<n*8;i++)this.spray[i]=this.#sprayView[i];
      this.spray.fill(0,n*8);
      this.drops=n;
    }
  }
  // The hollows of the ground at this tick, for the section bed of look.glsl. null without any.
  beds(){
    const api=this.#api;
    if(!api.px_beds)return null;
    const b=this.#beds??={at:0,tick:-1,rows:null};
    if(b.tick===this.tick)return b.rows;
    b.at||=api.blood_alloc(800,16);
    check(b.at>0,'no room for the ground');
    b.rows=(this.#land&&api.px_beds_in?api.px_beds_in(this.#state,this.#land.handle,b.at,200):api.px_beds(this.#state,b.at,200))?new Float32Array(api.memory.buffer,b.at,200).slice():null;
    b.tick=this.tick;
    return b.rows;
  }
  // The surface of the basins at this tick, rows of play/pool_mesh.blood.
  // null for a module that knows none.
  pool(){
    const api=this.#api;
    if(!api.px_pool)return null;
    const p=this.#pool??={at:0,room:0,count:0,tick:-1,rows:null};
    if(p.tick===this.tick&&p.rows.buffer===api.memory.buffer)return p;
    for(;;){
      p.count=api.px_pool(this.#state,p.at||16,p.room*44);
      check(p.count>=0&&p.count<=6144,'invalid water surface');
      if(p.count<=p.room)break;
      if(p.at)api.blood_free(p.at,p.room*176);
      p.room=Math.min(6144,p.count+256);
      p.at=api.blood_alloc(p.room*176,16);
      check(p.at>0,'no room for a water surface');
    }
    p.rows=new Float32Array(api.memory.buffer,p.at,p.count*44);
    p.tick=this.tick;
    return p;
  }
  // Opt-in only. Copy details before the next tick or any memory growth.
  observeHits(){
    if(!this.#api.px_observe)return;
    this.#trace||=this.#api.blood_alloc(HIT_WORDS*4,16);
    check(this.#trace>0,'no room for an impact trace');
    this.hitLog().fill(0);
  }
  hitLog(){
    return this.#trace?new Int32Array(this.#api.memory.buffer,this.#trace,HIT_WORDS):null;
  }
  totals(){
    const total=this.#api.px_damage_total;
    return total?{damage_taken:total(this.#state,0)>>>0,deaths:total(this.#state,1)>>>0}:null;
  }
  #observed(x,z,buttons){
    return this.#api.px_observe(this.#state,x|0,z|0,buttons>>>0,this.#land?.handle??0n,this.#trace,HIT_WORDS);
  }
  // Exactly one tick with integer controls. Replays call this directly. False while
  // a square of the large world is missing. Then nothing has changed.
  advance(x,z,buttons){
    check(this.#api,'restart required');
    let reached;
    try{
      const l=this.#land;
      let code;
      if(!this.stand())return false;
      if(!l)code=this.#trace?this.#observed(x,z,buttons):this.#api.px_tick(this.#state,x|0,z|0,buttons>>>0);
      else{
        this.#take();
        do code=this.#trace?this.#observed(x,z,buttons):this.#api.px_tick_in(this.#state,x|0,z|0,buttons>>>0,l.handle);while(code===2&&this.#ask());
        if(code===2)return false;
        if(++l.spent%RATE===0)this.#api.px_land_trim(l.handle,96);
      }
      check(code===1,'the rules rejected a tick');
      this.#whole=false;reached=this.#read(this.tick+1);this.#surface(false);
    }catch(error){
      // A trap leaves the instance unusable. The next restart opens a new one.
      if(this.#api?.px_remaining?.value===0){
        error=new Error('Game code exceeded the browser step limit at tick '+(this.tick+1)+'. Check loops in game.tick.');
        error.overBudget=true;
      }
      this.#api=null;error.rules=true;
      throw error;
    }
    // Storage belongs to the page. A failed write is not a rules trap.
    if(reached&&this.status===PLAYING)this.onCheckpoint?.();
    return true;
  }
  // Crossing a menu or losing focus cancels buffered actions without
  // changing the simulation clock or the pose behind the menu.
  releaseButtons(){this.#latched=0;}
  // A tap or a one-frame gamepad press can be shorter than one tick.
  step(dt,x,z,held,tapped=0){
    this.#latched|=held|tapped;
    if(this.status!==PLAYING||!(dt>0))return 0;
    this.#pending+=Math.min(dt,.25)*RATE;
    let ticks=0;
    while(this.#pending+1e-6>=1&&this.status===PLAYING){
      // Time that passes while a part of the world loads does not count.
      if(!this.advance(x,z,held|this.#latched|this.#bits)){this.#pending=1;break;}
      this.#latched=0;this.#pending=Math.max(0,this.#pending-1);ticks++;
    }
    return ticks;
  }
  // Snapping to the latest pose is a drawing decision. It adds no time
  // to the game, even if the next frame is shorter than one tick.
  #whole=false;
  get part(){return this.#whole?1:Math.min(1,this.#pending);}
  settle(whole=false){this.#pending=0;this.#latched=0;this.#whole=whole;}
  // The same for a row of `rows`, which may be object `object` of the table.
  posed(i,object=-1){return this.rows.pose(i,1-this.part,object);}
  // The pose row of a figure that a system draws.
  stroll(i,cast,slot,height){return this.rows.figure(i,1-this.part,cast,slot,height);}
  // Position of row i between the last two ticks. Rows that were reused,
  // revealed or moved over 2 m snap instead of sliding across the level.
  sample(i,out=this.pose){
    const a=this.before,b=this.now;
    out.x=b.x[i];out.y=b.y[i];out.z=b.z[i];out.yaw=b.yaw[i];out.scale=b.scale[i];
    if(i<a.count&&a.id[i]===b.id[i]&&!(a.flags[i]&HIDDEN)&&b.tick===a.tick+1){
      const dx=a.x[i]-out.x,dy=a.y[i]-out.y,dz=a.z[i]-out.z;
      if(dx*dx+dy*dy+dz*dz<4){
        const back=1-this.part;
        out.x+=dx*back;out.y+=dy*back;out.z+=dz*back;out.scale+=(a.scale[i]-out.scale)*back;
        const turn=a.yaw[i]-out.yaw;
        out.yaw+=(turn-Math.round(turn/(2*Math.PI))*2*Math.PI)*back;
      }
    }
    return out;
  }
  find(id){const t=this.now;for(let i=0;i<t.count;i++)if(t.id[i]===id)return i;return -1;}
  // The same bytes as on the desktop: only the systems that the game uses.
  save(){
    this.#views();
    const api=this.#api;
    if(!api.px_dump)return new Uint8Array(this.#buffer,this.#state,this.#size).slice();
    const n=api.px_dump_size(this.#state),at=api.blood_alloc(n,16);
    check(at>0&&api.px_dump(this.#state,at,n)===n,'the module ran out of memory');
    const out=new Uint8Array(api.memory.buffer,at,n).slice();
    api.blood_free(at,n);
    return out;
  }
  load(bytes){
    if(!this.#api)this.restart();
    if(!(bytes instanceof Uint8Array)||!bytes.length||(this.#api.px_dump?bytes.length>this.#size:bytes.length!==this.#size))return false;
    const api=this.#api,at=api.blood_alloc(bytes.length,16);
    check(at>0,'the module ran out of memory');
    this.#put(at,bytes);
    const extra_=this.#luggage(),length=this.#carried?.length??0;
    let ok=false;
    try{
      if(extra_&&this.#own){
        // A migrated Game can grow. The module writes its new carry only
        // after it has checked the saved world and both packed values.
        const room=length+GAME_DUMP,got=api.blood_alloc(room,16);
        check(got>0,'the module ran out of memory');
        try{
          const n=api.px_resume_with(this.#state,at,bytes.length,this.#input,this.#payload.length,extra_,length,this.#level,got,room);
          if(n>=CARRY+16&&n<=room){
            this.#carried=new Uint8Array(api.memory.buffer,got,n).slice();ok=true;
          }
        }finally{api.blood_free(got,room);}
      }else{
        ok=(extra_?api.px_resume_with(this.#state,at,bytes.length,this.#input,this.#payload.length,extra_,length):
          this.#carried?api.px_resume(this.#state,at,bytes.length,this.#input,this.#payload.length,this.#gift):
          api.px_load(this.#state,at,bytes.length,this.#input,this.#payload.length))===1;
      }
    }finally{
      if(extra_)api.blood_free(extra_,length);
      api.blood_free(at,bytes.length);
    }
    if(!ok)return false;
    this.waiting=false;this.#choosing=false;this.settle();this.#read(-1);this.#read(-1);
    this.eventCount=0;this.seed=this.#u32[9];
    this.settings=this.info.settings;this.learn();this.#gaze();this.#surface(true);
    return true;
  }
  // Optional, so a saved project using an older code module still plays.
  // Keep branch selection in Blood. Game texts are bounded printable ASCII
  // so the returned byte interval also indexes this string.
  guidance(line){
    if(line?.[0]!=='['||line.length>80||!this.#api?.px_guidance)return line;
    const api=this.#api;
    if(!this.#guide){
      this.#guide=api.blood_alloc(80,16);
      check(this.#guide>0,'no room for objective text');
    }
    const bytes=new Uint8Array(api.memory.buffer,this.#guide,80);
    for(let i=0;i<line.length;i++){
      const code=line.charCodeAt(i);if(code>125)return line;
      bytes[i]=code;
    }
    const span=api.px_guidance(this.#state,this.#guide,line.length),begin=span>>>8,end=span&255;
    return begin>0&&begin<end&&end<=line.length?line.slice(begin,end):line;
  }
  get inventoryShortage(){return this.#api.px_inventory_shortage?.(this.#state)??0;}
  get inventoryMask(){return this.#api.px_inventory?.(this.#state,4)??0;}
  get inventory(){return [0,1,2,3].map(i=>this.#api.px_inventory?.(this.#state,i)??0);}
  // The shop underfoot as a placement ID, whether the bag has offers, and the
  // offers of either (0 is the bag). An older module knows none of them.
  get shop(){return this.#api?.px_shop?.(this.#state)??0;}
  get bag(){return !!this.#api?.px_bag?.(this.#state);}
  // One bounded read from Blood for an entire list, including the same
  // labels, prices, descriptions and stock as the native players.
  choicePage(place,texts=[],alternate=false){
    if(!this.#api?.px_choices)return null;
    const cap=8192;
    check(Array.isArray(texts)&&texts.length<=100&&texts.every(t=>typeof t==='string'&&t.length<=200&&!/[^ -}]/.test(t)),'invalid choice text');
    const input=new TextEncoder().encode(texts.join('\n'));
    check(input.length<=cap,'too much choice text');
    return this.#with(2*cap,(at,api)=>{
      new Uint8Array(api.memory.buffer,at,input.length).set(input);
      const n=api.px_choices(this.#state,place,alternate?1:0,at,input.length,at+cap,cap);
      check(n>0&&n<=cap,'the rules rejected these choice labels');
      const lines=new TextDecoder().decode(new Uint8Array(api.memory.buffer,at+cap,n)).split('\n');
      check(lines.length>=4&&lines.length<=4+31*5&&(lines.length-4)%5===0,'incomplete choice list');
      const [heading,purse,close,other]=lines,offers=[];
      for(let i=4;i<lines.length;i+=5){
        const fields=lines[i].split(' ').map(Number);
        const [number,state,slot,price,missing,text,once]=fields;
        check(fields.length===7&&fields.every(Number.isInteger)&&number>=1&&number<=31&&state>=0&&state<=4&&
          slot>=-1&&slot<4&&price>=0&&price<=9999&&missing>=0&&missing<=price&&text>=6&&text<=31&&(once===0||once===1),
          'invalid choice row');
        offers.push({number,state,slot,price,missing,text,once:!!once,words:lines.slice(i+1,i+5)});
      }
      return {heading,purse,close,other,offers};
    });
  }
  offers(place){
    const word=(k,field)=>this.#api.px_offer(this.#state,place,k,field);
    return Array.from({length:this.#api?.px_offer?word(0,0):0},(_,k)=>({number:word(k,1),state:word(k,2),slot:word(k,3)-1,price:word(k,4),missing:word(k,5),text:word(k,6),once:!!word(k,7)}));
  }
  // Take an offer: one tick with the choice and one without, so that the same
  // thing can be bought again. False while a part of the world is missing: then
  // the same call comes again.
  pick(number){
    if(!this.#choosing&&!this.advance(0,0,number<<3|this.#bits))return false;
    this.#choosing=true;
    if(this.status===PLAYING&&!this.advance(0,0,this.#bits))return false;
    this.#choosing=false;this.settle(true);
    return true;
  }
  #choosing=false;
  // Bring `settings` up to date with the rules. True when something changed.
  learn(){
    let now=null;
    for(let i=0;i<LIVE;i++){
      const name=SETTINGS[i],value=this.#api.px_setting(this.#state,i);
      if(value!==this.settings[name])(now??={...this.settings})[name]=value;
    }
    if(now)this.settings=now;
    return !!now;
  }
  // Only the rules know which settings were deliberately carried. Merely
  // comparing against defaults misses inherited values equal to a default.
  levelEntry(){
    check(this.tick===0,'level entry requires tick zero');
    check(this.#api.px_changed,'rebuild play.wasm to inspect inherited settings');
    const mask=this.#api.px_changed(this.#state),settings={};
    for(let k=0;k<LIVE;k++)if(mask&(1<<k))settings[SETTINGS[k]]=this.settings[SETTINGS[k]];
    return {health:this.health,lives:this.lives,settings,...(this.inventoryMask?{inventory:this.inventory}:{})};
  }
  // Older modules have no reliable way to distinguish a rule from expiry.
  get lossCode(){
    return this.status===LOST?['','damage','time','scripted'][this.#api.px_loss_reason?.(this.#state)]??'':'';
  }
  lossReason(texts){
    switch(this.lossCode){
      case 'damage':return texts?.[35]?.trim()||'No health left.';
      case 'time':return texts?.[36]?.trim()||'Time ran out.';
      default:return '';
    }
  }
  digest(){
    const half=i=>(this.#api.px_digest(this.#state,i)>>>0).toString(16).padStart(8,'0');
    return half(1)+half(0);
  }
  // The light of this scene: 12 rows for shaders/look.glsl, two for the air and one for the tone.
  // What the author made of sun, haze and tone, 8 words. Modules from before
  // atmosphere rows have none.
  #air(){
    const api=this.#api;
    if(!api.px_aired||!api.px_atmosphere)return null;
    if(this.#airOf===this.#payload)return this.#airWords;
    const n=this.#payload.length,at=api.blood_alloc(32+n,16);
    check(at>0,'the module ran out of memory');
    new Uint8Array(api.memory.buffer,at+32,n).set(this.#payload);
    const ok=api.px_atmosphere(at,8,at+32,n)===1,words=new Int32Array(api.memory.buffer,at,8).slice();
    api.blood_free(at,32+n);
    this.#airOf=this.#payload;
    return this.#airWords=ok?words:null;
  }
  // Pictures of the creator on the ground, 8 numbers for each layer.
  soils(){
    const api=this.#api,n=this.#payload.length;
    if(!api.px_soils)return new Float32Array(0);
    const at=api.blood_alloc(128+n,16);
    check(at>0,'the module ran out of memory');
    new Uint8Array(api.memory.buffer,at+128,n).set(this.#payload);
    const rows=new Float32Array(api.memory.buffer,at,8*api.px_soils(at,32,at+128,n)).slice();
    api.blood_free(at,128+n);
    return rows;
  }
  look(options){return this.#look(this.info,options);}
  #look(info,{exposure=0,sun=6,cover=0}={}){
    const api=this.#api,at=api.blood_alloc(432,16);
    check(at>0,'the module ran out of memory');
    const air=this.#air();
    new Int32Array(api.memory.buffer,at+240,48).set(info.values);
    let ok=api.px_look(at,60,at+240,48,exposure,sun,cover)===1;
    if(ok&&air){new Int32Array(api.memory.buffer,at+240,8).set(air);ok=api.px_aired(at,60,at+240,8)===1;}
    const rows=new Float32Array(api.memory.buffer,at,60).slice();
    api.blood_free(at,432);
    check(ok&&rows.every(Number.isFinite),'the scene has no light');
    check(!info.settings.rain||rows[59]>0,'the game module predates rain. Rebuild it with this kit');
    return rows;
  }
  // 64 floats, 48 settings and seven cue words. Reuse one allocation
  // across frames and let Blood validate the ranges and sample the tick.
  takeThunder(){
    const heard=this.#thunder;
    this.#thunder=false;
    return heard?THUNDER:0;
  }
  storyLight(calm=false){
    if(!this.hasStory)return null;
    const api=this.#api,word=i=>api.px_light(this.#state,i);
    return {from:word(0),to:word(1),share:word(2),flash:api.px_story_flash(this.#story,calm?1:0)};
  }
  get weatherSupport(){return this.#api.px_weather?.length===10;}
  weather(words,out,{exposure=0,sun=6,cover=0}={},calm=false){
    if((!this.hasStory&&!this.weatherSupport)||words.length!==7||out.length!==64||
      ![exposure,sun,cover].every(Number.isSafeInteger)||Math.abs(exposure)>20||sun<0||sun>10||cover<0||cover>10||
      words.some(n=>!Number.isInteger(n)||n<0||n>2147483647))return false;
    const api=this.#api,at=this.#weather||=api.blood_alloc(476,16);
    if(!(at>0))return false;
    new Int32Array(api.memory.buffer,at+256,48).set(this.info.values);
    new Int32Array(api.memory.buffer,at+448,7).set(words);
    const ok=this.hasStory?api.px_story_frame(this.#story,at,64,at+256,48,exposure,sun,cover,at+448,7,calm?1:0):
      api.px_weather(at,64,at+256,48,exposure,sun,cover,at+448,7,this.tick);
    if(ok!==1)return false;
    const air=this.#air();
    if(air){new Int32Array(api.memory.buffer,at+256,8).set(air);if(api.px_aired(at,60,at+256,8)!==1)return false;}
    out.set(new Float32Array(api.memory.buffer,at,64));
    return out.every(Number.isFinite)&&out[63]>=(this.hasStory&&words[1]===0?0:1)&&out[63]<=3;
  }
  // The lights that objects carry, written into `out` in the order of
  // shaders/look.glsl. `rows` has 11 whole numbers for each and `poses` where
  // its bearer is. Returns how many shine.
  get spotSupport(){return this.#api.px_shine_spot?.length===12;}
  shine(out,rows,poses,n,focus,seconds,calm,spot=null){
    if(spot)spot.slot=0;
    if(!n)return 0;
    check(Number.isInteger(n)&&n>0&&(!spot||n<=256)&&rows.length>=n*11&&poses.length>=n*5,'invalid light count');
    const api=this.#api,bytes=spot?832:768,room=(bytes+n*44+4)&~7,all=room+n*40;
    const at=api.blood_alloc(all,16);
    check(at>0,'the module ran out of memory');
    try{
      new Int32Array(api.memory.buffer,at+bytes,n*11).set(rows.subarray(0,n*11));
      new Float64Array(api.memory.buffer,at+room,n*5).set(poses.subarray(0,n*5));
      const result=spot?api.px_shine_spot(at,208,at+bytes,n*11,at+room,n*5,focus[0],focus[1],focus[2],seconds,calm?1:0,spot.id):
        api.px_shine(at,192,at+bytes,n*11,at+room,n*5,focus[0],focus[1],focus[2],seconds,calm?1:0);
      const count=result&255,slot=result>>>8;
      check(count<=16&&slot<=(spot?count:0),'invalid light budget');
      out.set(new Float32Array(api.memory.buffer,at,count*12));
      if(spot&&slot){
        spot.matrix.set(new Float32Array(api.memory.buffer,at+768,16));
        check(spot.matrix.every(Number.isFinite),'invalid spotlight projection');
        spot.slot=slot;
      }
      return count;
    }finally{api.blood_free(at,all);}
  }
  // False when nothing in this scene gives points and winning does not need them.
  get points(){return this.#api.px_has_points(this.#input,this.#payload.length)===1;}
  // Whether the project brings code of its own. It is asked for after a fault too, when the module is gone.
  get ownCode(){return this.#own;}
  get available(){return !!this.#api;}
  get carried(){return this.#carried;}
  // The music and the loops that should sound now, 17 numbers. PLAY.md section 15.
  get heard(){
    const api=this.#api;
    this.#ear||=api.blood_alloc(68,16);
    check(this.#ear>0&&api.px_sounds(this.#state,this.#ear,17)===1,'the rules named no sounds');
    return new Int32Array(api.memory.buffer,this.#ear,17);
  }
  // How the scene sounds, see playweb/ears.blood. An older module has no room.
  #with(bytes,run){
    const api=this.#api,at=api.blood_alloc(bytes,16);
    check(at>0,'out of memory');
    try{return run(at,api);}finally{api.blood_free(at,bytes);}
  }
  get #roomy(){return this.#api?.px_room?.length===4;}
  get room(){
    return this.#roomy?this.#with(36,(at,api)=>{check(api.px_room(this.#input,this.#payload.length,at,9)===1,'invalid room');return [...new Int32Array(api.memory.buffer,at,9)];}):[0,0,0,0,0,0,0,35,15];
  }
  behind(x,y,z){return this.#roomy?this.#api.px_behind(this.#state,this.#land?.handle??0n,x,y,z):0;}
  brook(){return this.#roomy?this.#with(32,(at,api)=>{api.px_brook(this.#state,at,4);return [...new Float64Array(api.memory.buffer,at,4)];}):[0,0,0,0];}
  airs(room,rain,night,cloud,seconds){
    return this.#with(64,(at,api)=>{
      new Int32Array(api.memory.buffer,at,9).set(room);
      check(api.px_airs(at,9,rain,night,cloud,seconds,at+40,3)===1,'invalid room');
      return [...new Float64Array(api.memory.buffer,at+40,3)];
    });
  }
  bed(kind){
    const size=this.#api.px_bed(kind,0,0);
    return this.#with(size,(at,api)=>{api.px_bed(kind,at,size);return new Uint8Array(api.memory.buffer,at,size).slice();});
  }
  // The answer of a space to a click: [left, right], or null for none.
  echo(space,rate){
    const n=this.#roomy?this.#api.px_echo(space,rate,0,0):0;
    return n?this.#with(n*8,(at,api)=>{
      api.px_echo(space,rate,at,2*n);
      const v=new Float32Array(api.memory.buffer,at,2*n);
      return [0,1].map(side=>Float32Array.from({length:n},(_,i)=>v[2*i+side]));
    }):null;
  }
  get stateSize(){return this.#size;}
  dispose(){
    if(this.#api){
      this.#api.blood_free(this.#state,this.#size);
      this.#api.blood_free(this.#input,this.#payload.length);
      if(this.#gift)this.#api.blood_free(this.#gift,CARRY);
      if(this.#trace)this.#api.blood_free(this.#trace,HIT_WORDS*4);
      this.watchBoxes(false);
      if(this.#bursts)this.#api.blood_free(this.#bursts,this.#burstBytes+BURST_FLOATS*4);
      if(this.#effects)this.#api.blood_free(this.#effects,this.#effectBytes+EFFECT_FLOATS*4);
      if(this.#wake)this.#api.blood_free(this.#wake,this.#wakeBytes+WAKE_BYTES+SPRAY_BYTES);
      if(this.#pool?.at)this.#api.blood_free(this.#pool.at,this.#pool.room*176);
      if(this.#ear)this.#api.blood_free(this.#ear,68);
      if(this.#guide)this.#api.blood_free(this.#guide,80);
      if(this.#weather)this.#api.blood_free(this.#weather,476);
      if(this.#story)this.#api.blood_free(this.#story,this.#storyBytes);
      if(this.#rows)this.#api.blood_free(this.#rows,ROW_FLOATS*EXTRAS*4);
      this.#api.blood_free(this.#eye,EYE+192+48);
      if(this.#land){this.#api.px_land_close(this.#land.handle);this.#api.blood_free(this.#land.at,this.#land.size);}
    }
    this.#api=this.#land=this.#payload=this.#carried=this.#buffer=this.#f64=this.#u32=this.#titleRow=null;
  }
}

// Turn a stick (right, back) into the integer world axes the rules take.
// PLAY.md "Controls and camera": limit, turn by the camera, then round.
// `yaw` is that of a camera which the player turned, see Game.yaw.
export function aim(right,back,settings,out={x:0,z:0},yaw=settings.camera_yaw*Math.PI/180){
  const n=Math.max(1,Math.hypot(right,back));
  right/=n;back/=n;
  const a=settings.control===0?yaw:0,c=Math.cos(a),s=Math.sin(a);
  out.x=Math.round(100*(right*c+back*s))|0;
  out.z=Math.round(100*(back*c-right*s))|0;
  return out;
}
