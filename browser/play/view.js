// The picture of a game. `advance` moves everything visual by a time step and
// `draw` puts it on screen without changing anything, so a tool can step tick
// by tick and always get the same frame. Positions come from the rules only.
import {rgb,vertexData} from '../engine/scene.js';
import {loadSlot} from '../gallery/grid.js';
import {Cast} from '../skin/cast.js';
import {HIDDEN,ACTIVE,ATTACKING,HURT,PLAYING,WON,LOST,GATE_CLOSED,GATE_READY} from './host.js';
import {Batch,ROW,Stage} from './stage.js';
import {WebGPUStage} from './webgpu.js';
import {warm} from './world.js';
import {soilList} from './soils.js';
import {Effects,GLOW,DISC,RING,SPARK,FLARE,PUFF,BEAM,SHADE,SIGIL,ARCS,PADLOCK,STREAK,DUST,FLAKE} from './effects.js';
import {LIGHTS,LOOK_FLOATS,SHINING} from './programs.js';
import {breeze,sways,swayOf} from '../regions/sway.js';
import {COURT,MEADOW,NONE,WATER,look} from './look.js';
const FORMS=[STREAK,DUST,DISC,RING,GLOW,FLAKE]; // of a particle row, see play/effects.blood

const DOT=[.6,.9,1.3]; // dots of the picture that a far model may be off, by quality
const LIMIT=128,GHOSTS=24,FIXED=0x40000000,TAU=Math.PI*2,MELEE=3;
const clamp=(v,a=0,b=1)=>v<a?a:v>b?b:v;
const ease=t=>{t=clamp(t);return t*t*(3-2*t);};
const approach=(dt,rate)=>1-Math.exp(-dt*rate);
// The short way round between two directions.
const around=a=>a-Math.round(a/TAU)*TAU;
const white=[1,1,1],gold=[1.6,1.15,.35],red=[1.7,.28,.22],danger=[2.1,.32,.2],smoke=[.75,.73,.7];
const powers=[white,[1.6,.35,.5],[.35,.9,1.8],[1.7,1.3,.25],[1.2,.45,1.7],[1.8,.7,.2]];
// On pose 7: somebody only fell and may get up again, see play/acting.blood.
const FELL=32;
const isActor={player:1,enemy:1,ally:1},floats={pickup:1,key:1,power:1};
// These open where they stand in front of the player. What fights, hurts or can
// be picked up stays whole, or it would be a trap.
const opens={scenery:1,wall:1,door:1,platform:1,crate:1,goal:1,checkpoint:1,switch:1,spawner:1};

// A still model one metre tall with its foot at 0, in pieces of a few thousand
// triangles: eight numbers a corner, of which only the place matters.
// Whether the wind bends a model of the scene, see regions/sway.js. A small
// copy of its picture shows whether it has holes.
const pierced=new WeakMap();
function holesOf({map,holes,color}){
  if(!map||!holes)return false;
  if(!globalThis.OffscreenCanvas)return true;
  if(!pierced.has(map)){
    const w=Math.min(256,map.width),h=Math.min(256,map.height),pen=new OffscreenCanvas(w,h).getContext('2d',{willReadFrequently:true});
    let open=false;
    try{pen.drawImage(map,0,0,w,h);const {data}=pen.getImageData(0,0,w,h);for(let i=3;i<data.length&&!open;i+=4)open=data[i]<102;}catch{}
    pierced.set(map,open);
  }
  return pierced.get(map);
}
function leafyOf({bounds:{min,max,center},parts}){
  const size=max[1]-min[1];
  if(!(size>0))return false;
  return sways(parts.map(({geometry,material})=>{
    const {vertices:v,indices}=vertexData(geometry),out=new Float32Array(v.length/11*8);
    for(let i=0,o=0;i<v.length;i+=11,o+=8){
      out[o]=(v[i]-center[0])/size;out[o+1]=(v[i+1]-min[1])/size;out[o+2]=(v[i+2]-center[2])/size;
      out[o+3]=v[i+3];out[o+4]=v[i+4];out[o+5]=v[i+5];out[o+6]=v[i+9];out[o+7]=v[i+10];
    }
    return {vertices:out,indices,holes:holesOf(material)};
  }));
}
function shapeOf({bounds:{min,max,center},parts}){
  const size=max[1]-min[1];
  return {wide:Math.max(max[0]-center[0],1e-4*size)/size,deep:Math.max(max[2]-center[2],1e-4*size)/size,*pieces(){
    for(const {geometry:{p,i}} of parts){
      const most=i?.length??p.length/3;
      for(let first=0;first<most;first+=12288){
        const n=Math.min(12288,most-first),vertices=new Float32Array(n*8),indices=new Uint32Array(n);
        for(let k=0;k<n;k++){
          const j=(i?i[first+k]:first+k)*3,o=k*8;
          vertices[o]=(p[j]-center[0])/size;vertices[o+1]=(p[j+1]-min[1])/size;vertices[o+2]=(p[j+2]-center[2])/size;
          indices[k]=k;
        }
        yield {vertices,indices};
      }
    }
  }};
}

export class View{
  // Load every model before the first frame, for all levels. Nothing is
  // fetched later, so the next level is there at once.
  static async load(project,load=fetch){
    const slots=new Map(),opened=[];
    try{
      const stages=project.levels??[project],used=new Set(stages.flatMap(s=>[...s.placements.map(p=>p.slot),...s.soils??[]]));
      // All at once: the network and the picture decoders work side by side. A failure
      // waits for the others, so that everything that was opened is closed again.
      const wanted=project.assets.filter(asset=>used.has(asset.slot));
      const jobs=await Promise.allSettled(wanted.map(asset=>loadSlot(asset,load)));
      for(const {value} of jobs)if(value)opened.push(value);
      const failed=jobs.find(job=>job.status==='rejected');
      if(failed)throw failed.reason;
      for(const [i,asset] of wanted.entries()){
        // A model with a skeleton or clips also has a rig. The Cast poses it.
        const source=jobs[i].value;
        for(const part of source.children)part.material.textureGlow=asset.glow??0;
        slots.set(asset.slot,{bounds:source.bounds,rig:source.rig,parts:source.children,swap:source.dispose.swap,dispose(){source.dispose();}});
      }
      return slots;
    }catch(error){for(const s of opened)s.dispose();throw error;}
  }
  // The real pictures of models that came with small ones first. The game goes on
  // meanwhile, and gets one of them at a time. Returns how many could not be read.
  async sharpen(project,over=()=>false){
    const rows=project.assets.flatMap(({slot,sharp=[]})=>this.slots.has(slot)?sharp.map(row=>({slot,...row})):[]);
    let missing=0,turn=Promise.resolve();
    await Promise.all(rows.sort((a,b)=>a.bytes-b.bytes).map(async({slot,image,uri})=>{
      let map;
      try{
        const response=await fetch(uri);
        if(!response.ok)throw new Error(response.status);
        map=await createImageBitmap(await response.blob(),{premultiplyAlpha:'none',colorSpaceConversion:'none',imageOrientation:'none'});
      }catch(error){missing++;console.warn('A sharp picture of the model in slot '+slot+' did not come. '+error.message);return;}
      await(turn=turn.then(()=>new Promise(done=>requestAnimationFrame(done))));
      const model=this.slots.get(slot);
      if(over()||!model){map.close();return;}
      const old=model.swap(image,map);
      this.stage.sharpen(old,map);
      old.close();
    }));
    return missing+(over()?0:await this.layer?.sharpen()??0);
  }
  // Start the WebGL shaders of the game, which take as long as its models. The
  // answer says whether the canvas can still be used: a browser that has just
  // started may take the first context back.
  static warm(canvas,{keep=false,landed=false,spot=null,cinematic=false,plain=false}={}){
    const gl=Stage.warm(canvas,{keep,landed,spot:spot&&!spot.reason,cinematic,plain});
    if(gl&&landed)warm(gl,cinematic);
    return ()=>!gl?.isContextLost();
  }
  // `models` is the promise of load(), when it began before there was a canvas to draw on.
  static async open(canvas,project,game,{load=fetch,models,cinematic=false,plain=false,tier=0,calm=false,keep=false,worlds=[],gpu=null,profile=false,spot=null,weather=null,close=null}={}){
    const stages=project.levels??[project],slots=await(models??View.load(project,load));
    try{return new View(canvas,stages,game,slots,{cinematic,plain,tier,calm,keep,worlds,gpu,profile,spot,weather,close,inspect:!!project.replay});}
    catch(error){for(const s of slots.values())s.dispose();throw error;}
  }
  constructor(canvas,stages,game,slots,{cinematic=false,plain=false,tier,calm,keep,worlds=[],gpu=null,profile=false,inspect=false,spot=null,weather=null,close=null}){
    this.close=close;this.closeSeen=false;
    this.detail=new Map();this.lastDetail=new Map();
    this.worlds=new Map(stages.map((s,i)=>[s,worlds[i]]).filter(([,w])=>w));this.layer=null;
    this.game=game;this.slots=slots;this.models=[...slots.values()];this.calm=calm;
    const most=LIMIT+Math.max(...stages.map(s=>s.placements.length)),rigged=[...slots].filter(([,s])=>s.rig);
    this.cast=rigged.length?new Cast(most+rigged.length):null;
    for(const [slot,{rig}] of rigged)this.cast.add(slot,rig);
    this.inHand={};
    this.crowds=new Set(); // slots whose poses came from the figures
    game.cast?.(new Map(rigged.map(([slot,{rig}])=>[slot,rig])));
    this.profile=profile;
    this.spot=spot;this.weather=weather;
    const options={tier,keep,profile,cast:this.cast,landed:this.worlds.size>0,spot:spot&&!spot.reason?spot:null,cinematic,plain};
    this.stage=gpu?new WebGPUStage(canvas,options,gpu):new Stage(canvas,options);
    this.aspect=1.78;
    this.effects=new Effects();this.effects.low=(x,z)=>this.game.low(x,z);if(calm)this.effects.amount=.5;
    for(const s of this.models){
      const {min,max,center}=s.bounds,batch=new Batch(s.parts,most+GHOSTS);
      batch.root=[center[0],min[1],center[2],max[1]-min[1]];
      s.leafy=!s.rig&&leafyOf(s);
      s.batch=this.stage.add(batch);
      // Sidecar only in private replays. Keep integer IDs out of float geometry.
      if(inspect)s.batch.ids=new Uint32Array(s.batch.capacity*2);
      s.far=[];
      // How far a part of it may be from its foot, also when it raises its arms.
      s.reach=Math.hypot(Math.max(center[0]-min[0],max[0]-center[0]),max[1]-min[1],Math.max(center[2]-min[2],max[2]-center[2]))*(s.rig?1.3:1);
    }
    // What has the most triangles comes first. A replay waits, so that its pictures are always the same.
    const heavy=this.models.map(m=>[m,m.parts,m.rig]).sort((a,b)=>b[0].batch.triangles-a[0].batch.triangles);
    this.fewer=game.far?.(heavy,(m,level)=>this.#beside(m,level,inspect))??null;
    if(inspect)this.fewer?.step();
    const f=()=>new Float32Array(LIMIT);
    this.row={id:new Uint32Array(LIMIT),seen:new Uint8Array(LIMIT),speed:f(),phase:f(),lean:f(),roll:f(),squash:f(),bounce:f(),kick:f(),flash:f(),born:f(),open:f(),fall:f(),foe:new Uint32Array(LIMIT),clip:new Uint8Array(LIMIT),since:new Uint32Array(LIMIT)};
    this.ghosts=Array.from({length:GHOSTS},()=>({style:null,x:0,y:0,z:0,yaw:0,scale:1,age:0,life:0,kind:0}));
    this.pose={x:0,y:0,z:0,yaw:0,scale:1};
    this.eye=[0,0,0];this.target=[0,0,0];this.lamps=0;
    this.screen={x:0,y:0,visible:false};
    this.level(stages[0]);
    game.backdrop?.([...slots].filter(([,m])=>!m.rig).map(([slot,m])=>[slot,shapeOf(m)]));
  }
  // Another batch of a model, with fewer triangles.
  #beside(m,{off,parts},inspect){
    const batch=new Batch(parts,16);
    batch.fullTriangles=m.batch.triangles;
    batch.root=m.batch.root;batch.sway=m.batch.sway;batch.bearer=-1;
    if(inspect)batch.ids=new Uint32Array(batch.capacity*2);
    batch.unavailable=drawing=>{
      if(drawing)m.batch.append(batch);
      m.far=m.far.filter(f=>f.batch!==batch);
      this.resetDetail();this.fewer?.close();
    };
    if(this.stage.add(batch))m.far.push({off,batch});
  }
  // Keep only the preceding picture. A seek, restart or level change begins
  // with the same detail as the first picture of a new game.
  resetDetail(){this.detail.clear();this.lastDetail.clear();}
  // Wait for 10% more distance before taking a shorter list. Coming back,
  // always respect the original pixel limit. See play_thin.blood.
  #batch({model:m,slot},x,y,z,size,id){
    if(!id||!m.far.length||!(size>0))return m.batch;
    const e=this.eye,s=this.stage,near=Math.hypot(x-e[0],y-e[1],z-e[2])-m.reach*size;
    const most=near*DOT[s.tier]/(size*s.projection[5]*s.canvas.height*.5);
    const key=id*32+slot,was=this.lastDetail.get(key)??0;
    let level=0;
    for(const f of m.far){
      if(!(f.off*(level<was?1:1.1)<=most))break;
      level++;
    }
    if(!level)return m.batch;
    this.detail.set(key,level);
    return m.far[level-1].batch;
  }
  // Show the level the game is in. `stage` has its placements, tints and light.
  level(stage){
    const {game,slots}=this,{placements,components}=game.info,g=this.settings=game.settings;
    // Stable rule IDs are optional metadata. Never mistake a payload index
    // for an authored identity when an older export omits the sidecar.
    if(this.stage.extras){
      const ids=stage.ruleIds,n=game.info.rules.length;
      this.stage.effectTriggers=game.info.rules.map(rule=>({event:rule[0],subject:rule[1]}));
      this.stage.effectRuleIds=Array.isArray(ids)&&ids.length===n&&new Set(ids).size===n&&
        ids.every(id=>Number.isInteger(id)&&id>0&&id<2147483647)?ids:null;
    }
    const l=this.look=look(game.look(stage.light),g);
    this.lantern=l.night>.5?1:0;this.weatherReport=null;
    this.story=game.hasStory?{light:stage.light,words:new Int32Array(7),frame:new Float32Array(64)}:null;
    // Models that this level decides about, and the wind of its room.
    this.sways=game.info.systems?.get(11)??[];this.room=game.info.systems?.get(10)?.[0]??null;
    for(const [slot,m] of slots)for(const b of [m.batch,...m.far.map(f=>f.batch)])this.stage.bend(b,m.rig?0:swayOf(this.sways,slot,m.leafy)/100);
    // Dust, splashes and confetti in the colours of this level.
    this.dirt=l.soil.map(v=>v*.6+.22);this.wet=l.style===WATER?[.75,.95,1.05]:l.soil.map(v=>v/Math.max(.05,...l.soil)*2);
    this.party=[l.accent.map(v=>v+.1),[1,.75,.15],[1,.3,.42],[.35,.75,1],white];
    // One style per placement: what a State row with this source looks like.
    this.styles=new Map();this.hero=null;
    const tints=new Map(stage.placements.map(p=>[p.id,p.tint]));
    for(const p of placements){
      const c=components.get(p.id),model=slots.get(p.slot),tint=tints.get(p.id);
      if(!model)throw new Error('Placement '+p.id+' has no model in slot '+p.slot);
      const {min,max,center}=model.bounds,size=max[1]-min[1];
      if(!(size>0))throw new Error('The model in slot '+p.slot+' has no height');
      const role=c?.roleName??'scenery';
      this.styles.set(p.id,{id:p.id,role,slot:p.slot,model,component:c,height:p.height,unit:p.height/size,cx:center[0],cz:center[2],my:min[1],
        wide:Math.max(max[0]-min[0],max[2]-min[2])*.5*p.height/size,tint:tint?rgb(parseInt(tint.slice(1),16)):white,turn:p.yaw*Math.PI/180,
        ink:tint?rgb(parseInt(tint.slice(1),16)).map(v=>v*1.6+.12):role==='power'?powers[c.value]??gold:gold,
        tinted:!!tint,motion:c?.motion??0,template:!!(c&&c.flags&16)});
      // The camera, the contact shadow and the window need the size it plays at.
      if(role==='player'){const s=this.styles.get(p.id),k=(c.scale??100)/100;this.hero={...s,height:s.height*k,wide:s.wide*k};}
    }
    if(!this.hero)throw new Error('The game has no player');
    // Placements the runtime does not report still have to be drawn.
    const reported=new Set();
    for(let i=0;i<game.now.count;i++)reported.add(game.now.id[i]);
    this.fixed=placements.filter(p=>!reported.has(p.id)&&!['zone','shot'].includes(this.styles.get(p.id).role)&&!this.styles.get(p.id).template)
      .map(p=>({...p,yaw:p.yaw*Math.PI/180,style:this.styles.get(p.id),y:(components.get(p.id)?.lift??0)/10,scale:(components.get(p.id)?.scale??100)/100}));
    // The lights that objects carry, by placement. A copy shines like its original.
    this.carried=new Map();
    for(const row of stage.lamps??[])this.carried.set(row[0],[...this.carried.get(row[0])??[],row]);
    this.lampRows=new Int32Array(this.models[0].batch.capacity*88);this.lampPoses=new Float64Array(this.models[0].batch.capacity*40);
    this.stage.soils=soilList(game.soils(),slots);
    const o=this.stage.options,w=this.look.air;
    o.ground=g.ground_style!==NONE;o.grass=g.ground_style===MEADOW;o.air=true;
    this.stage.weather.set(w.subarray(0,4));this.stage.weatherInk.set(w.subarray(4));
    this.#shared();this.titlePlan=null;this.portrait=0;this.sway=0;
    // No edge of the field where the land goes on behind it, as surround_render.
    if(this.worlds.has(stage))this.stage.frame.fill(0,70,72);
    this.reset();
    this.#attach(this.worlds.get(stage));
  }
  // A device change must not reset the camera, clip transitions, particles,
  // game, or input timeline. Only replace resources owned by the display.
  fallback(canvas){
    this.game.watchBoxes(false);
    const old=this.stage;
    const next=new Stage(canvas,{profile:this.profile,tier:old.tier,keep:old.keep,cast:this.cast,landed:old.landed,spot:old.spot,cinematic:old.cinematic,plain:old.plain});
    next.soils=old.soils;next.frame.set(old.frame);next.weather.set(old.weather);next.weatherInk.set(old.weatherInk);
    Object.assign(next.options,old.options);
    // Reserve room for all originals before trying shorter lists again.
    for(const m of this.models)next.add(m.batch);
    for(const m of this.models)for(const {batch} of m.far)next.add(batch);
    this.stage=next;
    this.#attach(this.world);
    old.dispose();
  }
  #attach(world){
    this.layer?.dispose();
    this.world=world;
    this.layer=this.stage.land=world?.show(this.stage.gl,this.stage.cinematic)??null;
    if(world)this.layer.heard=(row,data)=>this.game.feed(row,data,world);
  }
  // Until the world around the player is here, or with `all` as far as one can see.
  async loaded(all=false,restoring=false){
    const l=this.layer;
    if(!l)return;
    for(const end=performance.now()+30000;!this.game.stand()&&performance.now()<end;)await new Promise(done=>setTimeout(done,8));
    if(this.game.rose){this.game.rose=false;this.reset();}
    for(let shown=-1,end=performance.now()+30000;this.layer===l&&!l.lost&&performance.now()<end;await new Promise(done=>setTimeout(done,8))){
      // Pump the existing region scheduler without rasterizing hundreds of
      // unpresented frames during an exact seek. The caller draws once ready.
      this.#camera(this.aspect);
      if(!l.update({x:this.target[0],z:this.target[2]}))throw new Error(l.problem);
      l.drawn=true;
      const c=l.count;
      if(!all&&l.near())return;
      if(all&&c&&!c.loading&&!c.arrived&&!c.modelsBusy&&!l.uploads.length){
        // A restored context has no prior frame to blend from. Let the next
        // draw ask Blood for the settled haze immediately, as at startup.
        if(restoring){l.drawn=false;return;}
        if(l.shown===shown)return;
      }
      shown=l.shown;
    }
    if(all&&this.layer===l&&!l.lost)
      throw new Error(l.problem||'The scenery did not finish loading in 30 seconds. Reload to retry.');
  }
  // Values that never change during a level.
  #shared(){
    const g=this.settings;
    this.inside=g.camera===4;
    this.reach=Math.max(3,Math.hypot(g.camera_height,g.camera_distance)/10);
    this.stage.frame.set(this.look.rows.subarray(4,40),36);
    // A camera that can look at the horizon needs ground up to there, as far_ground on the desktop.
    if(this.game.turns)this.stage.frame[67]=Math.max(240,.9*Math.max(g.bound_x,g.bound_z));
  }
  #portrait(){
    this.titlePlan=this.game.portrait();
    if(this.titlePlan){this.portrait=this.titlePlan.yaw;return;}
    // Older custom game modules predate the shared title camera.
    const g=this.game,i=g.find(this.hero.id),h=this.hero.height,p=g.sample(i,{});
    let best=0,score=-1e9;
    for(let k=0;k<16;k++){
      const a=k*TAU/16,dx=Math.sin(a),dz=Math.cos(a);
      // Prefer the sunny side, and the side the game is seen from.
      let clear=Math.cos(a-this.settings.camera_yaw*Math.PI/180)*.7+(dx*this.look.dir[0]+dz*this.look.dir[2])*1.3;
      for(let j=0;j<g.now.count;j++){
        const s=this.styles.get(g.now.source[j]);
        if(j===i||g.now.flags[j]&HIDDEN||!s)continue;
        const x=g.now.x[j]-p.x,z=g.now.z[j]-p.z,t=x*dx+z*dz,side=Math.abs(x*dz-z*dx),r=s.wide*g.now.scale[j];
        if(t>0&&t<h*3.4+r&&side<r+h*.75)clear-=6;
        // Something to look at behind the player is worth a little.
        if(t<-h&&t>-30&&side<14)clear+=.06*s.height;
      }
      if(clear>score){score=clear;best=a;}
    }
    this.portrait=best;
  }
  reset(){
    this.resetDetail();
    this.stage.effectEpoch=(this.stage.effectEpoch??0)+1;
    const r=this.row;
    this.time=0;this.paint=null;this.mode='menu';this.blend=1;this.finish=0;this.danger=0;
    this.turn=this.hold=this.swing=this.aimed=this.facing=0;
    this.cast?.clear();this.poseTick=this.game.tick;this.spare=this.idle=0;
    for(const k in r)r[k].fill(k==='born'?1:0);
    for(const g of this.ghosts)g.style=null;
    this.effects.reset();
    this.#track(0,true);
    // A late checkpoint can contain actors that spawned long ago. Only
    // instances revealed after this initial sample should grow into view.
    this.advance(0,true);
  }
  // `blend` counts from the title camera to the game camera.
  enter(mode,cut=false){
    if(mode==='menu')this.#portrait();
    if(mode==='play'&&this.mode==='menu')this.blend=cut||this.calm?1:0;
    if(mode!==this.mode&&(mode==='won'||mode==='lost'))this.finish=0;
    this.mode=mode;
  }
  #track(dt,snap){
    const g=this.settings,i=this.game.find(this.hero.id),p=this.game.sample(Math.max(0,i),this.pose);
    this.px=p.x;this.py=p.y;this.pz=p.z;this.pyaw=p.yaw;
    const behind=g.camera===1||this.game.turns,x=g.camera===0?g.bound_cx:p.x,z=behind?p.z:g.bound_cz,y=g.camera===0?0:p.y;
    const k=snap||g.camera_lag===0?1:approach(dt,100/g.camera_lag);
    if(snap||Math.abs(x-this.fx)+Math.abs(z-this.fz)>14){this.fx=x;this.fy=y;this.fz=z;return;}
    this.fx+=(x-this.fx)*k;this.fz+=(z-this.fz)*k;
    // Follow cameras take jumps slowly, or the whole level bounces.
    this.fy+=(y-this.fy)*(behind?k*.35:k);
    this.#room();
  }
  // The camera comes and goes with each step, and not only when somebody looks.
  #room(){if(this.game.turns)this.game.camera(this.fx,this.fy,this.fz,this.hero.height,this.back??1);}
  advance(dt,initial=false){
    const g=this.game,t=g.now,b=g.before,r=this.row,fx=this.effects;
    this.time+=dt;
    // Starting the run resets game time. Keep the last title pose through
    // that reset so the fly-in does not jump to the middle of the sway.
    if(this.mode==='menu'&&dt>0)this.sway=this.calm?0:Math.sin(this.time*.32);
    if(this.blend<1)this.blend=Math.min(1,this.blend+dt/1.1);
    if(this.mode==='won'||this.mode==='lost')this.finish+=dt;
    this.danger=Math.max(0,this.danger-dt*2.4);
    this.hold=Math.max(0,this.hold-dt);this.swing=Math.max(0,this.swing-dt*4.5);
    this.turn+=((this.hold>0?1:0)-this.turn)*approach(dt,this.hold>0?30:8);
    this.facing+=around(this.aimed-this.facing)*approach(dt,26);
    this.#events();
    this.#track(dt,false);
    const live=this.mode==='play',ticks=this.#ticks(dt,live);
    for(let i=0;i<t.count;i++){
      const id=t.id[i],flags=t.flags[i],hidden=flags&HIDDEN,style=this.styles.get(t.source[i]);
      if(!style)continue;
      if(r.id[i]!==id||hidden){
        r.since[i]=0;
        if(r.id[i]!==id||!hidden){r.speed[i]=r.phase[i]=r.lean[i]=r.roll[i]=r.squash[i]=r.bounce[i]=r.kick[i]=r.flash[i]=r.open[i]=r.fall[i]=0;}
        r.id[i]=id;r.seen[i]=0;
        if(hidden)continue;
      }
      if(!r.seen[i]){r.seen[i]=1;r.born[i]=initial||g.tick<3||style.role==='shot'?1:0;}
      if(r.born[i]<1)r.born[i]=Math.min(1,r.born[i]+dt*3.2);
      const h=style.height*t.scale[i],same=i<b.count&&b.id[i]===id&&t.tick===b.tick+1;
      const vx=same?(t.x[i]-b.x[i])*120:0,vz=same?(t.z[i]-b.z[i])*120:0,vy=same?(t.y[i]-b.y[i])*120:0;
      const speed=live?Math.min(40,Math.hypot(vx,vz)):0,anim=flags>>8&15;
      r.speed[i]+=(speed-r.speed[i])*approach(dt,14);
      // The flags stand still once the game is over. The flash must not.
      if(flags&HURT&&g.status===PLAYING)r.flash[i]=1;else r.flash[i]=Math.max(0,r.flash[i]-dt*7);
      r.kick[i]*=Math.exp(-dt*11);
      // A stiff spring carries every squash and stretch.
      const pull=-r.squash[i]*340-r.bounce[i]*19;
      r.bounce[i]+=pull*dt;r.squash[i]+=r.bounce[i]*dt;
      if(isActor[style.role]){
        const gait=clamp(r.speed[i]/2.2),stride=1.15*Math.max(.5,h*.5);
        r.phase[i]+=r.speed[i]*dt/stride*Math.PI;
        const turn=same?t.yaw[i]-b.yaw[i]:0,bank=clamp((turn-Math.round(turn/TAU)*TAU)*-9,-.22,.22);
        const lean=anim===2?.38:anim===3?-.24:.13*gait;
        r.lean[i]+=(lean-r.lean[i])*approach(dt,16);r.roll[i]+=(bank-r.roll[i])*approach(dt,10);
        if(anim===2&&live&&(this.time*60|0)%2===0)fx.emit(t.x[i],t.y[i]+h*.4,t.z[i],0,0,0,.24,h*.42,h*.2,this.look.accent,.34,GLOW);
        if(gait>.8&&live&&t.y[i]-g.low(t.x[i],t.z[i])<.05&&Math.sin(r.phase[i])*Math.sin(r.phase[i]-r.speed[i]*dt/stride*Math.PI)<0&&this.look.style!==COURT&&this.look.style!==NONE)
          fx.dust(t.x[i],t.y[i],t.z[i],1,this.dirt,h*.13,.5);
        // Defeated things already shrink in the rules, so only the player falls over.
        // Expiry still ends the simulation with the loss pose. Don't roll
        // an otherwise upright model over while showing the clock result.
        const timeout=style.role==='player'&&g.status===LOST&&g.lossCode==='time';
        const down=!timeout&&(anim===7||this.mode==='lost'&&style.role==='player');
        r.fall[i]=clamp(r.fall[i]+(down?dt*2.6:-dt*6));
        if(vy>1)r.squash[i]=Math.max(r.squash[i],Math.min(.16,vy*.02));
      }else if(style.role==='door'){
        // The rules sink the door. It only rattles here while it moves.
        r.open[i]=vy&&live?1:0;
      }else if(style.role==='switch'||style.role==='checkpoint'||style.role==='goal'){
        r.open[i]+=((flags&ACTIVE?1:0)-r.open[i])*approach(dt,9);
      }else if(style.role==='shot'&&live){
        fx.trail(t.x[i],t.y[i]+h*.5,t.z[i],h,this.#ink(i,style));
      }
      if(style.model.rig){
        const clip=anim>7?0:anim;
        if(clip===r.clip[i])r.since[i]+=ticks;else{r.clip[i]=clip;r.since[i]=0;}
        // A row that shrinks away or is not born yet still has a height.
        this.cast.pose(style.slot,id,clip,r.since[i],Math.round(speed*1000),Math.max(.01,h));
      }
    }
    for(const p of this.fixed)if(p.style.model.rig)this.cast.pose(p.style.slot,FIXED+p.id,0,this.idle,0,p.style.height*p.scale);
    this.cast?.end();
    for(const q of this.ghosts)if(q.style&&(q.age+=dt)>=q.life)q.style=null;
    if(this.mode==='won'&&!this.calm&&this.finish<4&&(this.finish*1.4|0)!==((this.finish-dt)*1.4|0))this.#celebrate();
    fx.advance(dt);
  }
  // Poses count game ticks, so a seek and a live run show the same limbs.
  // Outside play the rules stand still and real time counts.
  #ticks(dt,live){
    const {tick}=this.game,moved=Math.max(0,tick-this.poseTick);
    this.poseTick=tick;
    if(live&&moved){this.spare=0;this.idle+=moved;return moved;}
    if(live)return 0;
    this.spare+=dt*120;
    const n=Math.floor(this.spare+1e-6);
    this.spare-=n;this.idle+=n;this.game.rest?.(n);
    return moved+n;
  }
  #celebrate(){
    const a=this.effects.random()*TAU;
    this.effects.confetti(this.px+Math.cos(a)*1.6,this.py+.4,this.pz+Math.sin(a)*1.6,this.party);
  }
  #ghost(style,x,y,z,yaw,scale,kind,life){
    let slot=this.ghosts[0];
    for(const q of this.ghosts){if(!q.style){slot=q;break;}if(q.age>slot.age)slot=q;}
    slot.style=style;slot.x=x;slot.y=y;slot.z=z;slot.yaw=yaw;slot.scale=scale;slot.kind=kind;slot.age=0;slot.life=life;
  }
  #events(){
    const g=this.game,t=g.now,r=this.row,fx=this.effects,l=this.look;
    for(let n=0;n<g.eventCount;n++){
      const e=g.events[n],i=g.find(e.id),style=i>=0?this.styles.get(t.source[i]):null,h=style?style.height*t.scale[i]:1;
      const {x,y,z}=e;
      switch(e.code){
        case 1:fx.dust(x,y,z,8,this.dirt,.34,2.2);fx.ring(x,y,z,1.5,l.accent,.35);if(i>=0)r.bounce[i]-=1.6;break;
        case 2:case 13:case 14:{
          const c=style?.ink??gold;
          fx.burst(x,y+.2,z,e.code===2?12:20,c,{speed:3.4,up:3.6,size:.15});fx.ring(x,y,z,1.5,c,.42);fx.flash(x,y+.35,z,1.1,c);
          if(style&&t.flags[i]&HIDDEN)this.#ghost(style,t.x[i],t.y[i],t.z[i],t.yaw[i],t.scale[i],1,.3);
          if(e.code===14)for(let k=0;k<14;k++){const a=k*TAU/14;fx.emit(this.px+Math.cos(a)*.8,this.py+.2,this.pz+Math.sin(a)*.8,-Math.sin(a)*2,2.4,Math.cos(a)*2,.7,.14,.03,c,1,SPARK,1,0,0,1);}
          break;
        }
        case 3:
          if(!e.id&&this.settings.ground_hurts)this.#splash(x,z);
          fx.burst(x,y+.3,z,14,red,{speed:4.5,up:3,size:.16});fx.flash(x,y+.3,z,g.drops?.72:1.5,red,.22);
          fx.shake=Math.min(1,fx.shake+.75);this.danger=1;
          {const j=g.find(this.hero.id);if(j>=0){r.flash[j]=1;r.bounce[j]-=2.4;}}break;
        case 4:
          fx.burst(x,y+.2,z,18,style?.role==='enemy'?[1.7,.55,.3]:gold,{speed:4.6,up:4,size:.17});fx.dust(x,y,z,8,smoke,h*.4,2);
          fx.ring(x,Math.max(0,y-.4),z,h*1.4+.6,l.accent,.4);fx.shake=Math.min(1,fx.shake+.22);
          if(style&&t.flags[i]&HIDDEN)this.#ghost(style,t.x[i],t.y[i],t.z[i],t.yaw[i],t.scale[i],0,.55);
          break;
        case 5:fx.ring(x,y,z,1.8,l.accent,.5);fx.burst(x,y+.1,z,8,l.accent,{speed:2,up:2,size:.1});break;
        case 6:fx.ring(x,y,z,5,l.accent,.9);fx.flash(x,y+.6,z,3,l.accent,.35);this.#celebrate();break;
        case 7:fx.dust(x,y,z,14,[.22,.2,.26],.6,2.4);fx.ring(x,y,z,3.4,red,.8);break;
        case 8:
          if(e.id===this.hero.id)this.#aim(x,z);else this.#hostile(x,z);
          if(e.id===this.hero.id&&this.settings.attack===MELEE)this.#swipe();
          else{fx.flash(x,y,z,.7,e.id===this.hero.id?this.styles.get(this.settings.shot)?.ink??gold:danger,.1);if(i>=0){r.kick[i]=1;r.bounce[i]-=.7;}}
          break;
        case 9:fx.dust(x,y,z,6,this.dirt,.26,1.6);if(i>=0)r.bounce[i]+=1.8;break;
        case 10:fx.dust(x,y,z,8,this.dirt,.3,2.1);if(i>=0)r.bounce[i]-=2.6;break;
        case 11:fx.dust(x,0,z,14,this.dirt,.55,1.8);fx.ring(x,0,z,2.6,l.accent,.7);fx.shake=Math.min(1,fx.shake+.25);break;
        case 12:case 19:
          fx.ring(x,y,z,2.4,l.accent,.7);
          for(let k=0;k<16;k++){const a=k*TAU/16;fx.emit(x+Math.cos(a)*.7,y+.1,z+Math.sin(a)*.7,0,1.6+fx.random()*2,0,.9,.12,.02,l.accent,1,SPARK);}
          break;
        case 15:fx.dust(x,y,z,10,smoke,.45,1.6);fx.flash(x,y+.4,z,1.2,[1.2,.5,1.6],.25);break;
        case 16:fx.burst(x,y,z,7,gold,{speed:3.6,up:2,size:.1,life:.35});if(i>=0)r.flash[i]=1;break;
        case 18:fx.dust(x,y,z,2,this.dirt,.2,.7);break;
      }
    }
  }
  // The rules turn the player towards the target for one tick only, then the
  // walking direction takes over. Hold that look, or attacks leave sideways.
  #aim(x,z){
    const t=this.game.now,i=this.game.find(this.hero.id),s=this.settings;
    if(i<0)return;
    const px=t.x[i],pz=t.z[i];
    let to=t.yaw[i],near=1.5;
    if(s.attack===MELEE){
      near=this.hero.wide+1.4;
      for(let j=0;j<t.count;j++){
        const style=this.styles.get(t.source[j]);
        if(t.flags[j]&HIDDEN||!style||!['enemy','turret','spawner'].includes(style.role)||!(style.component?.health>0))continue;
        const d=Math.hypot(t.x[j]-px,t.z[j]-pz)-style.wide*t.scale[j],way=Math.atan2(t.x[j]-px,t.z[j]-pz);
        if(d<near&&(this.row.speed[i]<.3||Math.cos(way-t.yaw[i])>.45)){near=d;to=way;}
      }
    }else{
      if(Math.hypot(x-px,z-pz)>.05)to=Math.atan2(x-px,z-pz);
      // The shot itself knows best, unless it already hit something.
      for(let j=0;j<t.count;j++){
        const d=t.source[j]===s.shot&&!(t.flags[j]&HIDDEN)&&t.id[j]!==s.shot?Math.hypot(t.x[j]-x,t.z[j]-z):9;
        if(d<near){near=d;to=t.yaw[j];}
      }
    }
    if(this.turn<.05)this.facing=t.yaw[i];
    this.aimed=to;this.hold=.35;
  }
  // Remember which shots are not the player's. They must look dangerous.
  #hostile(x,z){
    const t=this.game.now;
    let near=1.5,row=-1;
    for(let j=0;j<t.count;j++)if(this.styles.get(t.source[j])?.role==='shot'&&!(t.flags[j]&HIDDEN)){
      const d=Math.hypot(t.x[j]-x,t.z[j]-z);
      if(d<near){near=d;row=j;}
    }
    if(row>=0)this.row.foe[row]=t.id[row];
  }
  // Red for shots at the player, unless the author chose a colour.
  #ink(i,style){
    const t=this.game.now;
    return !style.tinted&&(t.source[i]!==this.settings.shot||this.row.foe[i]===t.id[i])?danger:style.ink;
  }
  #swipe(){
    const fx=this.effects,c=this.look.accent,reach=this.hero.wide+.95,y=this.py+this.hero.height*.45;
    this.swing=1;
    for(let k=0;k<15;k++){
      const u=k/14,a=this.aimed+1.15-u*2.3,s=Math.sin(a),o=Math.cos(a);
      fx.emit(this.px+s*reach,y+.12*Math.sin(u*Math.PI),this.pz+o*reach,-o*3.2,0,s*3.2,.1+u*.14,.2+.3*Math.sin(u*Math.PI),.04,c,.9,GLOW);
      if(k%3===0)fx.emit(this.px+s*reach,y,this.pz+o*reach,s*1.5-o*4,1.2,o*1.5+s*4,.3,.09,.02,c,1,SPARK,1,0,4,2);
    }
  }
  // Falling onto ground that hurts: a splash in water, sparks from anything hot.
  #splash(x,z){
    const fx=this.effects,wet=this.look.style===WATER,c=this.wet;
    fx.burst(x,.1,z,34,c,{speed:3.2,up:7.5,size:wet?.2:.13,life:.9});
    fx.ring(x,.06,z,2.6,c,.7);fx.ring(x,.06,z,1.5,c,.45);fx.dust(x,.1,z,12,c,.5,2.4);
  }
  #lamp(x,y,z,radius,c,power){
    if(this.lamps>=LIGHTS)return;
    const f=this.stage.frame,a=80+this.lamps*4,b=a+LIGHTS*4;this.lamps++;
    f[a]=x;f[a+1]=y;f[a+2]=z;f[a+3]=radius;f[b]=c[0]*power;f[b+1]=c[1]*power;f[b+2]=c[2]*power;
  }
  // Write one instance: feet at x y z, leaning about the feet.
  #put(style,x,y,z,yaw,pitch,roll,sx,sy,sz,flash,dissolve,glow,floor,pose=-1,id=style.id,key=id){
    const c=Math.cos(yaw),s=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch),cr=Math.cos(roll),sr=Math.sin(roll),u=style.unit;
    sx*=u;sy*=u;sz*=u;
    this.#write(style,x,y,z,(c*cr+s*sp*sr)*sx,(-c*sr+s*sp*cr)*sy,s*cp*sz,cp*sr*sx,cp*cr*sy,-sp*sz,
      (-s*cr+c*sp*sr)*sx,(s*sr+c*sp*cr)*sy,c*cp*sz,flash,dissolve,glow,floor,pose,id,key);
  }
  // Where the drawn player looks: at its target while it strikes, and at the title camera until the game begins.
  #heading(yaw,rig,menu){
    if(!menu){
      if(this.turn>.002)yaw+=around(this.facing-yaw)*this.turn;
      if(this.swing>0&&!rig)yaw+=Math.sin(this.swing*TAU)*-.75;
      if(this.blend>=1)return yaw;
    }
    return yaw+around(this.portrait+.03*this.sway-yaw)*(menu?1:1-ease(this.blend));
  }
  // The same with the quaternion of a row that a system draws.
  #turned(style,o,scale,flash,glow,pose,id,key=id){
    const {qx:x,qy:y,qz:z,qw:w}=o,u=style.unit*o.size*scale;
    this.#write(style,o.x,o.y,o.z,(1-2*(y*y+z*z))*u,2*(x*y-z*w)*u,2*(x*z+y*w)*u,2*(x*y+z*w)*u,(1-2*(x*x+z*z))*u,2*(y*z-x*w)*u,
      2*(x*z-y*w)*u,2*(y*z+x*w)*u,(1-2*(x*x+y*y))*u,flash,0,glow,o.y,pose,id,key);
  }
  // Rotation times size by rows, a b e, f g h, k l m.
  #write(style,x,y,z,a,b,e,f,g,h,k,l,m,flash,dissolve,glow,floor,pose,id,key){
    const batch=this.#batch(style,x,y,z,Math.sqrt(Math.max(a*a+f*f+k*k,b*b+g*g+l*l,e*e+h*h+m*m)),key),tint=this.paint??style.tint;
    this.paint=null;
    if(batch.count>=batch.capacity){if(batch===style.model.batch&&!this.game.rows)return;batch.grow();}
    if(id===this.stage.spot?.id)batch.bearer=batch.count;
    if(batch.ids){batch.ids[batch.count*2]=id;batch.ids[batch.count*2+1]=id?style.id:0;}
    const d=batch.data,i=batch.count++*ROW;
    const ox=-style.cx,oy=-style.my,oz=-style.cz;
    d[i]=a;d[i+1]=b;d[i+2]=e;d[i+3]=x+a*ox+b*oy+e*oz;
    d[i+4]=f;d[i+5]=g;d[i+6]=h;d[i+7]=y+f*ox+g*oy+h*oz;
    d[i+8]=k;d[i+9]=l;d[i+10]=m;d[i+11]=z+k*ox+l*oy+m*oz;
    d[i+12]=tint[0];d[i+13]=tint[1];d[i+14]=tint[2];
    d[i+15]=style.role==='goal'&&(this.game.gate&GATE_CLOSED)?2:style.role==='scenery'?1+4*(this.game.gone.get(id)??0):opens[style.role]??0;
    // Keep the controlled character's material readable during the blink.
    d[i+16]=style.role==='player'?flash*(this.calm?.09:.19):flash;d[i+17]=dissolve;d[i+18]=glow;d[i+19]=floor;d[i+20]=pose;
  }
  // The model held in view. Its own turn in the scene is how it lies in the hand.
  #hand(style){
    const {batch}=style.model,e=this.eye,at=this.game.hand(e[0],e[1],e[2],this.game.part);
    if(!at||batch.count>=batch.capacity)return;
    const [x,y,z,yaw,pitch]=at,size=at[5]*(style.component.scale??100)/100,d=batch.data,i=batch.count*ROW,c=Math.cos(style.turn),s=Math.sin(style.turn);
    // Always all of it, and in the row that is turned below.
    this.#put(style,x,y,z,yaw,pitch,0,size,size,size,0,0,0,y,style.model.rig?this.cast.row(FIXED+style.id):-1,style.id,0);
    for(let r=0;r<3;r++){
      const k=i+r*4,a=d[k],m=d[k+2],g=[x,y,z][r];
      d[k]=a*c-m*s;d[k+2]=a*s+m*c;
      d[k+3]=g-d[k]*style.cx-d[k+1]*style.my-d[k+2]*style.cz;
    }
  }
  #close(){
    const ask=this.close,g=this.game,i=ask?g.find(ask[0]):-1,style=i>=0?this.styles.get(g.now.source[i]):null;
    this.closeSeen=false;
    if(!style||g.now.flags[i]&HIDDEN)return null;
    const p=g.sample(i,{});
    if(style.role==='player')p.yaw=this.#heading(p.yaw,style.model.rig,this.mode==='menu');
    const row=g.close(ask[0],p,style.height*p.scale,ask.slice(1));
    this.closeSeen=!!row;
    return row;
  }
  #camera(aspect){
    const g=this.settings,h=this.hero.height,e=this.eye,o=this.target;
    let yaw=g.camera_yaw*Math.PI/180;
    // Narrow screens widen the lens first and then step back.
    const need=clamp(1.34/aspect,1,g.camera===0?3.2:1.75),lens=Math.min(need,1.45),back=this.back=need/lens;
    let fov=2*Math.atan(Math.tan(g.camera_fov*Math.PI/360)*lens)*180/Math.PI;
    let up=g.camera_height/10*back,far=g.camera_distance/10*back,rise=g.camera===0?0:h*.3;
    // Turned by the player and held back by walls: play/camera.blood.
    if(this.game.turns)({high:up,away:far,rise,yaw}=this.game.camera(this.fx,this.fy,this.fz,h,back));
    let ex=this.fx+Math.sin(yaw)*far,ey=this.fy+up+rise,ez=this.fz+Math.cos(yaw)*Math.max(.01,far),tx=this.fx,ty=this.fy+rise,tz=this.fz;
    // Out of the eyes: the real feet without a lag, and a metre along the look.
    if(this.inside){
      const {tilt}=this.game.eye,flat=Math.cos(tilt);
      ex=this.px;ey=this.py+rise;ez=this.pz;tx=ex-Math.sin(yaw)*flat;ty=ey+Math.sin(tilt);tz=ez-Math.cos(yaw)*flat;
    }
    const closing=!this.inside&&(this.mode==='won'||this.mode==='lost')?ease(this.finish/1.6)*.42:0;
    const k=this.mode==='menu'?1:1-ease(this.blend);
    if(k>0){
      const row=this.game.titleCamera(this.titlePlan,aspect,this.sway),tall=aspect<.95;
      const a=row?.[0]??this.portrait+.24*this.sway+.1,dist=h*(row?.[2]??(tall?3.9:2.5));
      const side=h*(row?.[1]??(tall?0:-.62*Math.min(1.5,aspect*.62))),cx=this.px+Math.cos(a)*side,cz=this.pz-Math.sin(a)*side;
      const my=this.py+h*(row?.[3]??(tall?.95:.72)),ly=this.py+h*(row?.[4]??(tall?-.22:.56));
      // Orbit to the gameplay heading. A straight chord through opposite
      // views could drive the lens through the hero.
      const angle=yaw+around(a-yaw)*k,flat=Math.hypot(ex-tx,ez-tz);
      const range=flat+(dist-flat)*k;
      tx+=(cx-tx)*k;ty+=(ly-ty)*k;tz+=(cz-tz)*k;
      ex=tx+Math.sin(angle)*range;ey+=(my-ey)*k;ez=tz+Math.cos(angle)*range;
      fov+=((row?.[5]??(tall?44:38))-fov)*k;
    }
    if(closing>0){
      const mx=this.px,my=this.py+h*.5,mz=this.pz;
      // Look right at the player, who may stand at the edge of a fixed picture.
      const look=closing/.42*.9;
      ex+=(mx-ex)*closing;ey+=(my+h*.4-ey)*closing;ez+=(mz-ez)*closing;tx+=(mx-tx)*look;ty+=(my-ty)*look;tz+=(mz-tz)*look;
      // Slide the picture so the player stands beside the card, or above it.
      const dist=Math.hypot(ex-tx,ey-ty,ez-tz)*Math.tan(fov*Math.PI/360)*(closing/.42),wide=aspect>1;
      const k=wide?-dist*aspect*.42:0,drop=wide?0:-dist*.5;
      ex+=Math.cos(yaw)*k;tx+=Math.cos(yaw)*k;ez-=Math.sin(yaw)*k;tz-=Math.sin(yaw)*k;ey+=drop*.6;ty+=drop;
    }
    if(!this.calm&&this.effects.shake>0){
      const s=this.effects.shake**2*.016*this.reach,t=this.time;
      ex+=Math.sin(t*71)*s;ey+=Math.sin(t*83+1)*s;tx+=Math.sin(t*67+2)*s*.6;
    }
    // A picture for agents from close by. No part of the game, and the game's own while it is not there.
    const near=this.#close();
    if(near){[ex,ey,ez,,,tx,ty,tz]=near;fov=35;}
    e[0]=ex;e[1]=ey;e[2]=ez;o[0]=tx;o[1]=ty;o[2]=tz;
    const cover=g.camera===0?Math.max(g.bound_x,g.bound_z,60)/10*1.25:this.game.turns?this.reach*1.1:Math.hypot(up,far)*1.1;
    this.stage.aim(e,o,fov,this.inside||near?.05:Math.max(.08,this.reach*.01),this.layer?2400:Math.max(320,this.reach*12),this.look.dir,clamp(this.mode==='menu'?14:cover,9,48));
  }
  // Refresh the sky, sun projection, ambient light, tone and air together
  // before any pass draws. A paused frame uses the last sampled tick.
  #weather(){
    const {game,look:l,stage:s,story,weather}=this;
    if(!story&&(!weather||this.weatherReport?.tick===game.tick))return;
    let f;
    if(weather){
      if(!weather.reason&&weather.words[1]>0&&game.weather(weather.words,weather.frame,weather.light,this.calm)){
        f=weather.frame;
        this.weatherReport={status:['before','active','complete'][f[63]-1],tick:game.tick,rain:f[61],share:f[62]};
      }else{
        weather.reason||='Invalid weather cue. Check tick, light, rain, fog, dark and cover ranges.';
        this.weatherReport={status:'unsupported',reason:weather.reason};
      }
    }
    if(!f){
      if(!story)return;
      if(!game.weather(story.words,story.frame,story.light,this.calm))throw new Error('Could not sample the authored story light.');
      f=story.frame;
    }
    l.rows.set(f.subarray(0,60));
    for(let i=0;i<3;i++)l.dir[i]=f[4+i];
    l.night=f[15];this.lantern=f[60];
    s.weather.set(f.subarray(48,52));s.weatherInk.set(f.subarray(52,56));
    this.#shared();
  }
  draw(aspect=this.aspect){
    // The land came after the picture did.
    if(this.game.stand()&&this.game.rose){this.game.rose=false;this.reset();}
    this.#weather();
    const g=this.game,t=g.now,r=this.row,s=this.stage,l=this.look,menu=this.mode==='menu',time=this.time;
    this.aspect=aspect;this.#camera(aspect);
    const {basis:b,projection:p}=s,tall=menu||this.inside||this.closeSeen&&this.close[0]!==this.hero.id?0:this.hero.height*ease(this.blend);
    g.shade([...this.eye,...b,1/p[0],1/p[5],this.px,this.py,this.pz,tall]);
    const wind=breeze(this.room,l.rows[59],l.rows[27]);
    s.gale=[time,wind];
    s.wake=g.wake;s.effectTick=g.tick;s.beds=g.beds();
    if(this.layer){
      this.layer.wind=wind;
      if(this.layer.sways!==this.sways)this.layer.setSways(this.sways);
      this.layer.rules.projectGame(g.removals());
      if(!this.layer.update({x:this.target[0],z:this.target[2]}))throw new Error(this.layer.problem);
      s.frame[67]=Math.max(64,this.layer.shown);this.layer.tick=g.tick;
    }
    this.fewer?.step(2);
    const previous=this.detail;
    this.detail=this.lastDetail;this.detail.clear();this.lastDetail=previous;
    for(const b of s.batches){b.count=0;b.bearer=-1;}
    s.decals.count=s.sprites.count=0;this.lamps=0;
    s.frame.fill(0,80,80+LIGHTS*8);
    s.frame[35]=time;s.frame[76]=this.px;s.frame[77]=this.py;s.frame[78]=this.pz;s.frame[79]=clamp(this.hero.wide,.25,1.2);
    // The title picks its own clear view. Outside it things open around the player.
    // Nothing opens around somebody who looks out of their own eyes, nor in a
    // picture of somebody else, who might stand right between.
    const within=this.inside&&!menu&&this.blend>.5&&!this.closeSeen;
    s.frame[75]=s.cinematic?l.rows[57]:0;s.frame[115]=l.rows[58];s.frame[119]=l.rows[47];
    s.frame[107]=tall;s.frame[111]=this.look.rows[56];
    // Sample impacts at the same fractional tick as the actors, even after a seek.
    s.frame[123]=!l.rows[59]?0:menu?time:Math.max(0,g.tick+g.part-1)/120+this.finish;
    s.frame[127]=this.calm?-this.look.rows[59]:this.look.rows[59];
    // Keep nearby shadow casters even beyond the edge of the eye camera.
    // At most 128 placements. Use a conservative radius around the bearer
    // before applying the exact light projection at draw time.
    let proximity=null;
    const bright=[];
    for(const id of s.shaded?this.carried.keys():s.spot?[s.spot.id]:[]){
      const style=this.styles.get(id),row=this.carried.get(id)?.[0],i=g.find(id);
      const pose=i<0?this.fixed.find(o=>o.id===id):t.flags[i]&HIDDEN?null:g.sample(i,this.pose);
      if(pose&&style&&row&&row[3]>0&&!(within&&style.role==='player')){
        const {x,y,z}=pose,reach=row[2]/10+Math.hypot(row[4],row[5],row[6])*style.height*pose.scale/100;
        if(id===s.spot?.id||bright.length<16&&s.sees(x,y,z,reach))bright.push([x,y,z,reach]);
      }
    }
    if(bright.length)proximity=(p,r)=>bright.some(([x,y,z,reach])=>Math.hypot(p.x-x,p.y-y,p.z-z)<=reach+r);
    let shining=0;
    const bear=(id,p,height,closed)=>{
      for(const row of this.carried.get(id)??[]){
        if((shining+1)*11>this.lampRows.length)return;
        this.lampRows.set(row,shining*11);
        if(closed)this.lampRows[shining*11+3]>>=3;
        this.lampPoses.set([p.x,p.y,p.z,p.yaw/TAU,height*p.scale],5*shining++);
      }
    };
    if(this.lantern>0&&!this.carried.has(this.hero.id))this.#lamp(this.px,this.py+this.hero.height*.9,this.pz,7.5,[1,.8,.55],.85*this.lantern);
    const e=this.eye,lead=g.draws?g.find(this.hero.id):-1;
    // What the player holds is drawn with it, and may come before it in the list.
    if(lead>=0&&!(t.flags[lead]&HIDDEN)){
      const p=g.sample(lead,this.pose),born=r.born[lead],k=born<1?Math.max(.02,1-(1-born)**3*Math.cos(born*7)):1,own=this.styles.get(this.hero.id);
      g.draws(t.id[lead],p.x,p.y,p.z,this.#heading(p.yaw,own.model.rig,menu),own.height*p.scale*k);
    }else g.draws?.();
    for(let i=0;i<t.count;i++){
      const style=this.styles.get(t.source[i]);
      if(t.flags[i]&HIDDEN||!style||style.role==='zone'||style.template&&t.id[i]===style.id||within&&style.role==='player')continue;
      const p=g.sample(i,this.pose),{role}=style,h=style.height*p.scale,wide=style.wide*p.scale,low=g.low(p.x,p.z);
      const closed=role==='goal'&&(g.gate&GATE_CLOSED);
      bear(t.source[i],p,style.height,closed);
      // The margin keeps shadows of objects just outside the picture.
      if(!s.sees(p.x,p.y+h*.5,p.z,Math.hypot(h*.5,wide)+h*1.2)&&!proximity?.(p,h*2+wide*2))continue;
      const hand=g.held?.(t.id[i]);
      if(hand){
        // In somebody's hands. Their figures say where that is.
        const o=this.inHand;
        o.x=hand[0];o.y=hand[1];o.z=hand[2];o.qx=hand[3];o.qy=hand[4];o.qz=hand[5];o.qw=hand[6];o.size=p.scale;
        this.#turned(style,o,1,r.flash[i],0,style.model.rig?this.cast.rest(style.slot):-1,t.id[i],0);
        continue;
      }
      const own=g.rows?.own(i)??-1;
      if(own>=0){
        // A loose body lies as it fell. Nothing bobs, leans or squashes it.
        const born=r.born[i],k=born<1?Math.max(.02,1-(1-born)**3*Math.cos(born*7)):1;
        this.#turned(style,g.posed(own,i),k,r.flash[i],born<1?(1-born)*.8:0,style.model.rig?this.cast.rest(style.slot):-1,t.id[i]);
        continue;
      }
      let {x,y,z,yaw}=p,pitch=0,roll=0,wx=p.scale,wy=p.scale,glow=0,dissolve=0;
      const born=r.born[i],q=r.squash[i];
      if(born<1){const k=1-(1-born)**3*Math.cos(born*7);wx*=Math.max(.02,k);wy*=Math.max(.02,k);glow=(1-born)*.8;}
      const size=wx;
      const {rig}=style.model;
      if(isActor[role]){
        const anim=t.flags[i]>>8&15,gait=clamp(r.speed[i]/2.2),step=Math.sin(r.phase[i]);
        const breath=Math.sin(time*2.3+i*1.7)*.014*(1-gait);
        y+=Math.abs(step)*h*.055*gait;roll=step*.075*gait+r.roll[i];pitch=r.lean[i]-r.kick[i]*.16;
        let tall=1+breath+q+(Math.abs(step)-.5)*.05*gait;
        if(anim===2){tall*=.88;}
        if(anim===3)roll+=Math.sin(time*52)*.13*r.flash[i];
        if(anim===5)pitch+=.12;
        if(role==='player'&&!rig&&(this.mode==='won'||anim===4)){
          const hop=Math.abs(Math.sin(time*5.2));y+=hop*h*.2;tall*=.94+.1*hop;yaw+=Math.sin(time*2.6)*.5;
        }
        if(role==='player')yaw=this.#heading(yaw,rig,menu);
        if(r.fall[i]>0){
          const k=ease(r.fall[i]);
          if(role==='player'||t.flags[i]&FELL){roll+=k*1.45;y+=Math.sin(k*Math.PI)*h*.12;}else{dissolve=k*.7;glow+=k*.6;}
        }
        tall=clamp(tall,.55,1.5);wy*=tall;wx/=Math.sqrt(tall);
        // Blinking while safe from another hit.
        if(role==='player'&&this.mode==='play'&&g.invulnerable>0&&r.flash[i]<.2&&(g.tick/7|0)%2)r.flash[i]<.1&&(glow+=.55);
        if(role==='player'&&g.shield)this.#shield(x,y,z,h,powers[2]);
        if(role==='player'&&g.haste)s.decals.add(x,low+.05,z,wide+.55,1.7,1.3,.25,.55,SIGIL,1,1,time*5);
      }else if(floats[role]){
        if(style.motion===0){y+=h*.13+Math.sin(time*2.6+i)*h*.07;yaw+=time*1.7+i;}
        glow+=.1+.08*Math.sin(time*4+i);
        const c=style.ink,near=(x-this.px)**2+(z-this.pz)**2<130;
        s.decals.add(x,p.y+.04,z,wide+.42,c[0],c[1],c[2],.3+.1*Math.sin(time*3+i),GLOW,1,1);
        if(role!=='pickup')s.decals.add(x,p.y+.045,z,wide+.5,c[0],c[1],c[2],.75,SIGIL,1,1,time*1.3);
        if(near)s.sprites.add(x+Math.sin(time*2+i)*wide*.5,y+h*.75,z+wide*.4,.16+.1*Math.sin(time*5+i*2),1.4,1.4,1.2,.8,FLARE,1,0,time);
        if(this.lantern>0&&near)this.#lamp(x,y+h*.5,z,3.4,c,.55*this.lantern);
      }else if(closed){
        s.decals.add(x,y+.16,z,1.30,1,1,1,1,ARCS,0,1);
        s.sprites.add(x,y+.58,z,.58,1,1,1,1,PADLOCK,0);
      }else if(role==='goal'){
        const ready=g.gate&GATE_READY,c=l.accent,on=ready?1:r.open[i],w=Math.max(.9,wide);
        if(ready)s.decals.add(x,low+.05,z,1.16,c[0],c[1],c[2],.9,RING,1,1);
        s.decals.add(x,low+.05,z,w*1.35,c[0],c[1],c[2],.35+.6*on,SIGIL,1,1,time*(.3+on));
        s.decals.add(x,low+.04,z,w*1.9,c[0],c[1],c[2],.18+.5*on,GLOW,1,1);
        if(on>.05){
          s.sprites.add(x,low,z,w*.95,c[0],c[1],c[2],.42*on*(1+.12*Math.sin(time*3)),BEAM,1,2,Math.max(2.2,h));
          for(let k=0;k<6;k++){const u=(time*.4+k/6)%1,a=k*2.4+time;s.sprites.add(x+Math.cos(a)*w*.7,low+u*h*1.4,z+Math.sin(a)*w*.7,.1,c[0]*1.5,c[1]*1.5,c[2]*1.5,on*Math.sin(u*Math.PI),SPARK);}
          this.#lamp(x,low+1.4,z,6.5,c,on*.9);
        }
        glow+=on*.12;
      }else if(role==='checkpoint'){
        const c=l.accent,on=r.open[i];
        s.decals.add(x,p.y+.05,z,wide+.8,c[0],c[1],c[2],.3+.6*on,SIGIL,1,1,time*(.2+on*.8));
        s.decals.add(x,p.y+.04,z,wide+1.2,c[0],c[1],c[2],.08+.36*on,GLOW,1,1);
        glow+=on*.25;yaw+=Math.sin(time*1.8+i)*.08;
        if(on>.5&&this.lantern>0)this.#lamp(x,y+h*.8,z,4.5,c,.6*this.lantern);
      }else if(role==='door'){
        x+=Math.sin(time*60)*.03*r.open[i];
      }else if(role==='switch'){
        wy*=1-.55*r.open[i];glow+=r.open[i]*.5;
        s.decals.add(x,p.y+.05,z,wide+.55,l.accent[0],l.accent[1],l.accent[2],.35+.45*r.open[i],RING,1,1);
      }else if(role==='hazard'){
        // Spikes below ground leave a faint mark where they will return.
        const out=p.y<low?clamp(1+(p.y-low)/h):1;
        s.decals.add(x,Math.max(low,p.y)+.04,z,wide*1.25+.35,1.5,.22,.1,(.1+.14*out)*(1+.4*Math.sin(time*5+i)),GLOW,1,1);
      }else if(role==='turret'){
        pitch=-r.kick[i]*.12;wy*=1+q;
        // The rules flag the last moments before a shot.
        if(t.flags[i]&ATTACKING){glow+=.7;s.sprites.add(x,y+h*.7,z,h*.55,1.8,.5,.2,.55+.3*Math.sin(time*30),GLOW);}
        s.decals.add(x,low+.05,z,wide+.35,1.4,.3,.2,.45,RING,1,1);
      }else if(role==='spawner'){
        wy*=1+q+Math.sin(time*2.2+i)*.025;
        s.decals.add(x,low+.05,z,wide+.7,1,.35,1.4,.45,SIGIL,1,1,-time*.8);
      }else if(role==='shot'){
        const c=this.#ink(i,style);glow=1;roll=time*9;
        if(c===danger)this.paint=danger;
        s.sprites.add(x,y+h*.5,z,Math.max(.45,h*1.7),c[0],c[1],c[2],.85,GLOW);
        s.decals.add(x,low+.05,z,.9+h,c[0],c[1],c[2],.32,GLOW,1,1);
        this.#lamp(x,y+h*.5,z,4.2,c,1);
      }
      // Airborne things get a mark straight below them to judge depth.
      if(p.y-low>.12&&(isActor[role]||role==='hazard'||floats[role])&&l.style!==NONE)s.decals.add(x,low+.03,z,Math.max(.3,wide*1.1),0,0,0,.42*clamp(1.2-(p.y-low)*.12,.25,1),SHADE,0,1);
      if(rig){
        // The clips carry every bob, lean and fall. The row only turns, and banks in curves.
        // A figure from the rules leans by itself, with its feet on the ground.
        const pose=this.cast.row(t.id[i]),own=isActor[role]||role==='scenery'?g.figure?.(t.id[i],x,p.y,z,yaw,style.height*size)??null:null;
        this.cast.take(t.id[i],own);
        if(pose>=0)this.#put(style,x,isActor[role]?p.y:y,z,yaw,0,own?0:isActor[role]?r.roll[i]*.5:roll,size,size,size,r.flash[i],dissolve,glow,p.y,pose,t.id[i]);else this.paint=null;
      }else this.#put(style,x,y,z,yaw,pitch,roll,wx,wy,wx,r.flash[i],dissolve,glow,p.y,-1,t.id[i]);
    }
    if(within&&this.styles.get(this.settings.held))this.#hand(this.styles.get(this.settings.held));
    for(const p of this.fixed){
      bear(p.id,p,p.style.height);
      const h=p.style.height*p.scale;
      if(s.sees(p.x,p.y+h*.5,p.z,h*1.7+p.style.wide*p.scale)||proximity?.(p,h*2+p.style.wide*p.scale*2))this.#put(p.style,p.x,p.y,p.z,p.yaw,0,0,p.scale,p.scale,p.scale,0,0,0,p.y,p.style.model.rig?this.cast.row(FIXED+p.id):-1);
    }
    for(let i=0,n=g.rows?.count??0;i<n;i++){
      const like=g.rows.like[i],style=like<0?null:this.styles.get(t.source[like]);
      if(!style)continue;
      const o=g.posed(i),h=style.height*o.size,reach=Math.hypot(h,style.wide*o.size);
      if(style.model.rig&&!this.crowds.has(style.slot)){this.crowds.add(style.slot);this.cast.sheet(style.slot,g.figureSheet?.(style.slot));}
      if(o.size>0&&(s.sees(o.x,o.y,o.z,reach+h*1.2)||proximity?.(o,h*2+style.wide*o.size*2))){
        // rows.id hides the negative IDs of people. Keep the signed row ID
        // for detail only, below the range of placement and spawn IDs.
        const key=-16777217-g.rows.of[i];
        this.#turned(style,o,1,0,0,style.model.rig?g.stroll(i,this.cast,style.slot,style.height):-1,g.rows.id(i),key);
      }
    }
    for(const q of this.ghosts){
      if(!q.style||q.style.model.rig)continue;
      const k=q.age/q.life,h=q.style.height*q.scale;
      if(q.kind===1)this.#put(q.style,q.x,q.y+h*k*1.1,q.z,q.yaw+k*7,0,0,q.scale*(1-k*k),q.scale*(1-k*k),q.scale*(1-k*k),.5*(1-k),0,.8,q.y,-1,0);
      else this.#put(q.style,q.x,q.y+h*.12*k,q.z,q.yaw,0,0,q.scale*(1+.16*k),q.scale*(1-.3*k),q.scale*(1+.16*k),Math.max(0,1-k*3),.08+k*.92,.4,q.y,-1,0);
    }
    s.frame.fill(0,LOOK_FLOATS);
    s.frame[LOOK_FLOATS+SHINING*12]=g.shine(s.frame.subarray(LOOK_FLOATS,LOOK_FLOATS+SHINING*12),this.lampRows,this.lampPoses,shining,this.target,menu?time:g.tick/120,this.calm,s.spot);
    if(s.spot)s.frame[LOOK_FLOATS+SHINING*12+1]=s.spot.slot;
    // The Blood host uses the same coordinates, sizes and landing ticks.
    for(let i=0;i<g.drops;i+=this.calm?2:1){
      const d=g.spray,j=i*8,v=d[j+5],landed=d[j+6]>0;
      (landed?s.decals:s.sprites).add(d[j],d[j+1],d[j+2],d[j+3],.40+.52*v,.86+.12*v,1,
        d[j+4]*(this.calm?.65:1),landed?RING:DISC,landed?1:0,landed?1:0);
    }
    // Presets first, then the effects of the author. Each view ends with the next call.
    for(const own of [false,true]){
      const rows=own?g.flights(this.calm):g.particles(this.calm);
      if(rows)for(let i=0;i<rows.count;i++){
        const d=rows.data,k=10*i,f=d[k+8],ring=f===3;
        (ring?s.decals:s.sprites).add(d[k],d[k+1],d[k+2],d[k+3],d[k+4],d[k+5],d[k+6],d[k+7],
          FORMS[f],ring||f===4?1:0,ring?1:0,d[k+9]);
      }
    }
    if(s.extras)s.effectSources=g.emissions();
    this.effects.draw(s.decals,s.sprites,within?this.eye:null,this.calm);
    // Last: its rows are a view of the memory of the game, which can grow until here.
    s.pool=g.pool();
    const stats=s.render();
    if(stats)stats.portrait=menu?this.titlePlan:null;
    if(stats&&this.close)stats.close_up=this.closeSeen;
    if(stats&&this.story)stats.story_light=this.game.storyLight(this.calm);
    if(stats&&this.weatherReport)stats.weather_transition=this.weatherReport;
    if(stats&&this.spot){
      const {id,slot}=this.spot,reason=this.spot.reason||s.spotFault;
      const status=reason?'unsupported':slot?'active':'inactive',size=s.spotSize??0;
      stats.shadow_lamp={id,status,size,draws:s.spotDraws??0,depthBytes:size*size*4,
        ...(reason?{reason}:slot?{}:{reason:'Lamp hidden, off or outside the active light budget.'})};
    }
    return stats;
  }
  #shield(x,y,z,h,c){
    const s=this.stage.sprites,a=this.calm?.5:.5+.1*Math.sin(this.time*6);
    s.add(x,y+h*.5,z,h*.82,c[0],c[1],c[2],a,RING);s.add(x,y+h*.5,z,h*1.15,c[0],c[1],c[2],.2,GLOW);
  }
  // Where a world point lands on screen, 0..1 from the top left corner.
  project(x,y,z,out=this.screen){
    const m=this.stage.camera,w=m[3]*x+m[7]*y+m[11]*z+m[15];
    out.visible=w>.01;
    out.x=.5+.5*(m[0]*x+m[4]*y+m[8]*z+m[12])/w;out.y=.5-.5*(m[1]*x+m[5]*y+m[9]*z+m[13])/w;
    return out;
  }
  dispose(){this.fewer?.close();this.layer?.dispose();for(const s of this.slots.values())s.dispose();this.slots.clear();this.stage.dispose();}
}
