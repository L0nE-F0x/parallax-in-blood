// The world viewer: fly or walk with keys, mouse or touch, and the fixed
// flight used for measurements (?flight=60, ?cycles=20, ?all=1, ?pose=…).
import {loadRules,Rules} from './rules.js';
import {WorldSource} from './source.js';
import {RegionLayer} from './layer.js';

const query=new URLSearchParams(location.search),$=id=>document.getElementById(id);
const number=(key,fallback)=>query.has(key)&&Number.isFinite(+query.get(key))?+query.get(key):fallback;
const canvas=$('view'),note=$('note'),ui=$('ui');
const say=text=>{if(note.textContent!==text)note.textContent=text;};
const low=query.get('quality')==='low'||(query.get('quality')!=='high'&&matchMedia('(pointer: coarse)').matches);
const state={x:0,y:24,z:60,yaw:0,pitch:-.17,vx:0,vz:0,walking:false,left:0,waits:0};
const input={keys:new Set(),stick:[0,0],look:[0,0],rise:0};
let gl,rules,source,layer,ratio=1,failed=false;

function fail(error){failed=true;console.error(error);say(error.message||String(error));window.worldResult??={error:String(error.message??error)};}

function resize(){
  const w=Math.max(1,Math.round(innerWidth*ratio)),h=Math.max(1,Math.round(innerHeight*ratio));
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
}
const near=.25,far=12000;
function matrices(x,y,z,yaw,pitch){
  const aspect=canvas.width/canvas.height;
  // Keep a useful width of view on a tall phone.
  const tan=aspect<1?.59/Math.max(.62,aspect):.59;
  const s=Math.sin(yaw),c=Math.cos(yaw),p=Math.sin(pitch),q=Math.cos(pitch);
  const right=[c,0,s],up=[-p*s,q,p*c],back=[-s*q,-p,c*q],eye=[x,y,z];
  const dot=a=>-(a[0]*eye[0]+a[1]*eye[1]+a[2]*eye[2]);
  return {view:[right[0],up[0],back[0],0,right[1],up[1],back[1],0,right[2],up[2],back[2],0,dot(right),dot(up),dot(back),1],
    projection:[1/(tan*aspect),0,0,0,0,1/tan,0,0,0,0,(near+far)/(near-far),-1,0,0,2*near*far/(near-far),0]};
}
// Smooth edges in a buffer of our own. With a multisampled canvas, Chrome 159
// on an NVIDIA GLX driver lost the colour of whole draws in 2 of 100 frames.
let smooth=null;
function surface(){
  const w=canvas.width,h=canvas.height;
  if(smooth&&smooth.w===w&&smooth.h===h)return smooth;
  dropSurface();
  const make=(format,at)=>{const id=gl.createRenderbuffer();gl.bindRenderbuffer(gl.RENDERBUFFER,id);
    gl.renderbufferStorageMultisample(gl.RENDERBUFFER,Math.min(4,gl.getParameter(gl.MAX_SAMPLES)),format,w,h);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER,at,gl.RENDERBUFFER,id);return id;};
  // RGB8 like the canvas, or the copy is refused.
  smooth={w,h,id:gl.createFramebuffer()};
  gl.bindFramebuffer(gl.FRAMEBUFFER,smooth.id);
  smooth.parts=[make(gl.RGB8,gl.COLOR_ATTACHMENT0),make(gl.DEPTH_COMPONENT24,gl.DEPTH_ATTACHMENT)];
  return smooth;
}
function dropSurface(){
  if(!smooth)return;
  gl.deleteFramebuffer(smooth.id);for(const r of smooth.parts)gl.deleteRenderbuffer(r);smooth=null;
}
function render(x,y,z,yaw,pitch,seconds){
  const {view,projection}=matrices(x,y,z,yaw,pitch),to=surface();
  gl.bindFramebuffer(gl.FRAMEBUFFER,to.id);
  gl.viewport(0,0,canvas.width,canvas.height);
  gl.clearColor(.66,.77,.86,1);gl.depthMask(true);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  layer.draw(view,projection,seconds,[0,0,canvas.width,canvas.height]);
  gl.bindFramebuffer(gl.READ_FRAMEBUFFER,to.id);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,null);
  gl.blitFramebuffer(0,0,to.w,to.h,0,0,to.w,to.h,gl.COLOR_BUFFER_BIT,gl.NEAREST);
  gl.invalidateFramebuffer(gl.READ_FRAMEBUFFER,[gl.COLOR_ATTACHMENT0,gl.DEPTH_ATTACHMENT]);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);
}

function controls(){
  const keys={KeyW:1,KeyA:1,KeyS:1,KeyD:1,KeyE:1,KeyC:1,ArrowUp:1,ArrowDown:1,ArrowLeft:1,ArrowRight:1,ShiftLeft:1,ShiftRight:1};
  const mode=()=>{state.walking=!state.walking;$('mode').textContent=state.walking?'Fly':'Walk';document.body.classList.toggle('walk',state.walking);if(!state.walking)state.y=Math.max(state.y,12);};
  addEventListener('keydown',e=>{if(e.code==='KeyG'&&!e.repeat)mode();if(keys[e.code]){input.keys.add(e.code);if(e.code.startsWith('Arrow'))e.preventDefault();}});
  addEventListener('keyup',e=>input.keys.delete(e.code));
  const release=()=>{input.keys.clear();input.stick=[0,0];input.look=[0,0];input.rise=0;$('knob').style.transform='';looking=null;held=null;};
  addEventListener('blur',release);
  canvas.addEventListener('webglcontextlost',release);
  canvas.addEventListener('webglcontextrestored',release);
  let looking=null,held=null,last=[0,0];
  addEventListener('pointerdown',e=>{if(e.pointerType==='touch')document.body.classList.add('touch');},{capture:true});
  canvas.addEventListener('pointerdown',e=>{if(looking!==null)return;looking=e.pointerId;last=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener('pointermove',e=>{if(e.pointerId!==looking)return;input.look[0]+=e.clientX-last[0];input.look[1]+=e.clientY-last[1];last=[e.clientX,e.clientY];});
  for(const type of ['pointerup','pointercancel'])canvas.addEventListener(type,e=>{if(e.pointerId===looking)looking=null;});
  const stick=$('stick'),move=e=>{
    const box=stick.getBoundingClientRect(),dx=(e.clientX-box.x-60)/44,dy=(e.clientY-box.y-60)/44,l=Math.max(1,Math.hypot(dx,dy));
    input.stick=[dx/l,dy/l];$('knob').style.transform=`translate(${dx/l*36}px,${dy/l*36}px)`;
  };
  stick.addEventListener('pointerdown',e=>{held=e.pointerId;stick.setPointerCapture(held);move(e);});
  stick.addEventListener('pointermove',e=>{if(e.pointerId===held)move(e);});
  for(const type of ['pointerup','pointercancel'])stick.addEventListener(type,e=>{if(e.pointerId!==held)return;held=null;input.stick=[0,0];$('knob').style.transform='';});
  for(const [id,by] of [['rise',1],['sink',-1]]){
    $(id).addEventListener('pointerdown',()=>{input.rise=by;});
    for(const type of ['pointerup','pointercancel','pointerleave'])$(id).addEventListener(type,()=>{input.rise=0;});
  }
  $('mode').addEventListener('click',()=>{mode();$('mode').blur();});
  if(matchMedia('(pointer: coarse)').matches)document.body.classList.add('touch');
  document.addEventListener('contextmenu',e=>e.preventDefault());
}

// Walking runs 120 fixed steps a second. A step waits for missing solids, so
// loading can delay the player but never change where they end up.
function move(elapsed){
  const k=input.keys,on=code=>k.has(code)?1:0;
  state.yaw+=input.look[0]*.0038+(on('ArrowRight')-on('ArrowLeft'))*elapsed*1.5;
  state.pitch=Math.max(-1.4,Math.min(1.4,state.pitch-input.look[1]*.0038+(on('ArrowUp')-on('ArrowDown'))*elapsed));
  input.look=[0,0];
  const f=on('KeyW')-on('KeyS')-input.stick[1],r=on('KeyD')-on('KeyA')+input.stick[0],l=Math.max(1,Math.hypot(f,r));
  const fast=on('ShiftLeft')||on('ShiftRight'),pace=(state.walking?(fast?14:5):(fast?140:36))/l;
  const s=Math.sin(state.yaw),c=Math.cos(state.yaw);
  state.vx=(s*f+c*r)*pace;state.vz=(-c*f+s*r)*pace;
  if(state.walking){
    state.y=1.7;
    state.left=Math.min(.1,state.left+elapsed);
    while(state.left>=1/120){
      const next=layer.walk(state.x,state.z,state.vx/120,state.vz/120,.45);
      if(!next){state.waits++;break;}
      state.left-=1/120;
      [state.x,state.z]=next;
    }
  }else{
    state.x+=state.vx*elapsed;state.z+=state.vz*elapsed;
    state.y=Math.max(1.5,Math.min(400,state.y+(on('KeyE')-on('KeyC')+input.rise)*pace*l*.5*elapsed));
  }
  state.x=Math.max(-6000,Math.min(6000,state.x));state.z=Math.max(-6000,Math.min(6000,state.z));
}

const frame=()=>new Promise(requestAnimationFrame);
const spread=list=>{
  if(!list.length)return null;
  const a=[...list].sort((x,y)=>x-y),at=q=>a[Math.max(0,Math.ceil(a.length*q)-1)];
  return [at(.5),at(.95),at(.99),a.at(-1)].map(v=>+v.toFixed(2));
};
const heap=()=>performance.memory?Math.round(performance.memory.usedJSHeapSize/1024):0;
const info=()=>{const x=gl.getExtension('WEBGL_debug_renderer_info');return x?gl.getParameter(x.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER);};

async function settle(view,done,limit=120000){
  const begin=performance.now();
  for(;;){
    if(!layer.update(view))throw new Error(layer.problem);
    if(done(layer.count)&&!layer.uploads.length)return performance.now()-begin;
    if(performance.now()-begin>limit)throw new Error(`The world did not load. ${layer.problem}`);
    await frame();
  }
}

// The same flight as parallax --world DIR --flight, tick for tick.
async function flight(seconds,stop){
  const minimum=rules.tourSeconds();
  if(!Number.isInteger(seconds)||seconds<minimum||seconds>3600)
    throw new Error(`Use flight=${minimum} to flight=3600 for this world to stay below 1000 m/s per axis.`);
  if(!Number.isInteger(stop)||stop<1||stop>3600)throw new Error('Use stop=1 to stop=3600 in whole seconds.');
  const ticks=seconds*60,end=Math.min(ticks,stop*60),all=layer.all;
  const at=t=>{const p=rules.tour(t,ticks);return {...p,yaw:Math.atan2(p.forward[0],-p.forward[2]),pitch:Math.asin(p.forward[1])};};
  const p0=at(0),first=await settle(p0,c=>all?c.live===rules.info.regions&&!c.modelsBusy:layer.near());
  const shownAt=performance.now(),timer=gl.getExtension('EXT_disjoint_timer_query_webgl2'),queries=[],gpu=[];
  const lists={interval:[],work:[],step:[],upload:[],cull:[]};
  let full=0,least=layer.sight,hazed=0,holes=0,blocked=0,most=0,top=0,visible=0,triangles=0,previous=0;
  const timeline=[];
  for(let f=-30;f<end;f++){
    const now=await frame(),p=at(Math.max(0,f)),begin=performance.now();
    if(!layer.update(p))throw new Error(layer.problem);
    let query=null;
    if(timer&&f>=0&&queries.length<8){query=gl.createQuery();gl.beginQuery(timer.TIME_ELAPSED_EXT,query);}
    render(p.x,p.y,p.z,p.yaw,p.pitch,Math.max(0,f)/60);
    if(query){gl.endQuery(timer.TIME_ELAPSED_EXT);queries.push(query);}
    const spent=performance.now()-begin;
    if(!full&&!layer.count.holes)full=performance.now();
    while(queries.length&&gl.getQueryParameter(queries[0],gl.QUERY_RESULT_AVAILABLE)){
      const q=queries.shift();
      if(!gl.getParameter(timer.GPU_DISJOINT_EXT))gpu.push(gl.getQueryParameter(q,gl.QUERY_RESULT)/1e6);
      gl.deleteQuery(q);
    }
    if(f>0)lists.interval.push(now-previous);
    previous=now;
    if(f<0)continue;
    lists.work.push(spent);lists.step.push(layer.stats.step);lists.upload.push(layer.stats.upload);lists.cull.push(layer.stats.cull);
    least=Math.min(least,layer.shown);if(layer.shown<layer.sight-1)hazed++;
    holes+=layer.count.holes;blocked+=layer.count.blocked;most=Math.max(most,layer.count.live);
    top=Math.max(top,Math.hypot(p.vx,p.vz));visible+=layer.stats.visible;triangles=Math.max(triangles,layer.stats.triangles);
    if(f%Math.max(60,Math.floor(end/60))===0)timeline.push([f/60,layer.count.live,layer.count.used,Math.round(layer.stats.bytes/1024),heap(),rules.e.memory.buffer.byteLength/1024]);
  }
  const c=layer.count,ms=Object.fromEntries(Object.entries(lists).map(([k,v])=>[`${k}_ms`,spread(v)]));
  return {host:'browser',mode:all?'all':'stream',renderer:info(),frames:end,size:[canvas.width,canvas.height],top_speed:Math.round(top),first_view_ms:Math.round(first),from_page_ms:Math.round(shownAt),full_from_page_ms:Math.round(full),least_sight:Math.round(least),hazed_frames:hazed,
    ...ms,gpu_ms:spread(gpu),over_16ms:lists.work.filter(v=>v>1000/60).length,late_frames:lists.interval.filter(v=>v>25).length,
    holes,blocked,starved:c.starved,failures:c.failures,loads:c.loads,drops:c.drops,cancels:c.cancels,most_live:most,peak_kib:c.peak,
    mean_visible:Math.round(visible/end),most_triangles:triangles,downloaded_kib:Math.round(source.fetched/1024),requests:source.requests,timeline};
}
// Visit far corners, then leave the world so that everything is dropped.
async function cycles(n){
  const w=rules.info,x0=(w.minX+3)*128,x1=(w.maxX-3)*128,z0=(w.minZ+3)*128,z1=(w.maxZ-3)*128,rows=[];
  for(let i=0;i<n;i++){
    for(const [x,z] of [[x0,z0],[x1,z0],[x0,z1],[x1,z1]]){
      await settle({x,z},c=>!c.holes);
      render(x,40,z,.4,-.2,0);
    }
    await settle({x:20000,z:20000},c=>!c.live&&!c.loading&&!c.modelsLive&&!c.modelsBusy);
    globalThis.gc?.();   // run.mjs offers it, so what stays is in use
    rows.push([Math.round(layer.stats.bytes/1024),heap(),rules.e.memory.buffer.byteLength/1024]);
  }
  const c=layer.count;
  return {host:'browser',cycles:n,loads:c.loads,drops:c.drops,cancels:c.cancels,used:c.used,'gpu_heap_wasm_kib':rows};
}

async function play(){
  const fixed=query.has('time')?number('time',-1):null;
  if(fixed!==null&&(fixed<0||fixed>86400))throw new Error('Choose a world time from 0 to 86400 seconds.');
  let last=performance.now(),times=[],shown=0;
  const data=$('data');
  if(query.has('stats'))data.style.display='block';
  for(;;){
    const now=await frame();
    if(failed)return;
    if(layer.lost){last=now;continue;}
    const elapsed=Math.min(.1,Math.max(0,(now-last)/1000));
    times.push(now-last);last=now;
    resize();
    move(elapsed);
    if(!layer.update(state))throw new Error(layer.problem);
    render(state.x,state.y,state.z,state.yaw,state.pitch,fixed??now/1000);
    const c=layer.count;
    if(c.dead)say(`Part of the world is missing.\n${layer.problem}`);
    else say(state.walking&&c.blocked?'Loading the ground ahead':'');
    if(times.length>=90){
      // Slow graphics get fewer pixels, never a shorter view.
      const median=times.sort((a,b)=>a-b)[45];
      if(median>21&&ratio>.6){ratio=Math.max(.6,ratio*.85);resize();}
      times=[];
    }
    if(data.style.display&&now-shown>250){
      shown=now;
      data.textContent=`${Math.round(1000/Math.max(1,times.at(-1)??16))} fps  ${canvas.width}x${canvas.height}\n${c.live} regions, ${c.loading} loading, ${c.holes} missing\n${layer.stats.visible} objects, ${layer.stats.draws} draws\n${Math.round(layer.stats.bytes/1048576)} MB graphics\n${Math.round(state.x)}, ${Math.round(state.z)}`;
    }
    window.worldFrames=(window.worldFrames??0)+1;
  }
}

async function start(){
  ratio=Math.min(devicePixelRatio||1,number('ratio',low?1.5:2));
  resize();
  gl=canvas.getContext('webgl2',{antialias:false,depth:false,alpha:false,powerPreference:'high-performance'});
  if(!gl)throw new Error('This browser has no WebGL 2, so it cannot show the world.');
  const url=query.get('world')??'./world/world.json',wasm=new URL('./regions.wasm',import.meta.url);
  // The page draws nothing useful without these, so ask for them together.
  const [exports,opened]=await Promise.all([loadRules(wasm),WorldSource.open(url)]);
  source=opened;
  rules=new Rules(exports);
  const sight=number('sight',low?448:640),memory=number('memory',low?192:512)*1024;
  rules.open(source.index,query.has('all')?4096:256,{sight,memory,least:low?1:0});
  if(query.has('all'))source.keep=64;   // every file, or the comparison reads some again
  source.startModels(rules,wasm.href);
  layer=new RegionLayer(gl,rules,source,{low,sight,memory,all:query.has('all')});
  if(source.manifest.ground){
    const bytes=await source.bytes(source.manifest.ground);
    layer.setGround(await createImageBitmap(new Blob([bytes],{type:'image/png'}),{premultiplyAlpha:'none',colorSpaceConversion:'none'}));
  }
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();layer.contextLost();smooth=null;say('Paused');window.worldLosses=(window.worldLosses??0)+1;});
  canvas.addEventListener('webglcontextrestored',()=>{try{layer.contextRestored();say('Loading');}catch(error){fail(error);}});
  addEventListener('resize',resize);
  if(query.has('pose')){
    const [x,y,z,yaw=0,pitch=0]=query.get('pose').split(',').map(Number);
    Object.assign(state,{x,y,z,yaw:yaw*Math.PI/180,pitch:pitch*Math.PI/180});
  }
  window.world={state,layer,rules,source,gl};
  if(query.has('flight')||query.has('cycles')){
    say('Measuring');
    window.worldResult=query.has('flight')?await flight(Number(query.get('flight')),Number(query.get('stop')??3600)):await cycles(number('cycles',10));
    say('Done');
    return;
  }
  await settle(state,()=>layer.near());
  say('');
  controls();canvas.focus({preventScroll:true});
  window.worldReady=true;
  await play();
}
start().catch(fail);
