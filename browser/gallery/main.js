import {display} from '../host/display.js';
import {Mesh} from '../engine/scene.js';
import {buildGrid,gridY} from './grid.js';

const $=id=>document.getElementById(id);
let canvas=$('view');
const focus=$('focus');
let renderer,model,ground,selected,frame=0,closed=false;
let yaw=.63,pitch=.51,distance=1,center=[0,gridY,0],fitted=true;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const scale=Math.tan(25*Math.PI/180);
const vector=(a,b,k)=>a.map((v,i)=>v+b[i]*k);
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];

function board(bounds){
  const texture=document.createElement('canvas');
  texture.width=texture.height=1024;
  const ctx=texture.getContext('2d');
  ctx.fillStyle='#232935';ctx.fillRect(0,0,1024,1024);
  for(let n=0;n<=8;n++){
    const w=n%4?2:4;
    ctx.fillStyle=w===4?'#414956':'#313948';
    ctx.fillRect(n*128-w/2,0,w,1024);ctx.fillRect(0,n*128-w/2,1024,w);
  }
  const step=bounds.radius>500?100:bounds.radius>100?10:bounds.radius>30?5:1;
  const repeat=Math.max(80,Math.ceil(bounds.radius*4/step));
  const r=step*repeat*8;
  const node=new Mesh({
    p:[-r,0,-r,-r,0,r,r,0,r,r,0,-r],
    i:[0,1,2,0,2,3],
    uv:[-repeat,-repeat,-repeat,repeat,repeat,repeat,repeat,-repeat]
  },{map:texture,roughness:1});
  node.position.set(Math.round(bounds.center[0]/step)*step,gridY,Math.round(bounds.center[2]/step)*step);
  node.receiveShadow=true;
  return node;
}

function axes(){
  const x=Math.sin(yaw),z=Math.cos(yaw),c=Math.cos(pitch),s=Math.sin(pitch);
  return {back:[x*c,s,z*c],right:[z,0,-x],up:[-s*x,c,-s*z]};
}
function resize(){
  if(!renderer||closed)return;
  const {clientWidth:w,clientHeight:h}=canvas;
  if(w&&h)renderer.resize(w,h,Math.min(2,devicePixelRatio,Math.sqrt(3200000/(w*h))));
  if(fitted)fitDistance();
  redraw();
}
function fitDistance(){
  const {back,right,up}=axes(),box=selected?.bounds??model.bounds;
  const aspect=canvas.width/canvas.height;
  let needed=1;
  for(let i=0;i<8;i++){
    const p=box.center.map((c,j)=>(i&(1<<j)?box.max[j]:box.min[j])-c);
    const height=Math.max(Math.abs(dot(p,right))/aspect,Math.abs(dot(p,up)));
    needed=Math.max(needed,dot(p,back)+height*1.24/scale);
  }
  distance=needed;
}
function draw(){
  frame=0;
  if(closed||!renderer||!model)return;
  try{
    const {scene,bounds}=model;
    const eye=vector(center,axes().back,distance);
    const radius=Math.max(1,(selected?.bounds??bounds).radius);
    const span=radius+distance;
    scene.light.near=span*1.08;scene.light.far=span*2.3;
    scene.light.size=1.45*radius;scene.light.target=(selected?.bounds??bounds).center;
    const stats=renderer.render(scene,{eye,target:center,fov:50,near:Math.max(.015,distance*.0005),far:span*4});
    if(!stats)return;
    globalThis.__pxObserve?.({stats,distance,selected:selected?.id,objects:model.items.length,grid:ground.visible});
    $('mode').textContent='SCENE VIEWER · '+renderer.label;
    $('scale').textContent='Camera  '+distance.toLocaleString('en-US',{maximumFractionDigits:1})+' m';
    $('message').hidden=true;
    document.body.dataset.mode='gallery';
  }catch(error){fail(error);}
}
function redraw(){if(!frame&&!closed)frame=requestAnimationFrame(draw);}
function fit(item,top=false){
  selected=item;
  focus.value=item?String(item.id):'';
  const box=item?.bounds??model.bounds;
  center=[...box.center];
  yaw=top?0:.63;pitch=top?Math.PI/2-.02:.51;
  fitted=true;fitDistance();
  $('label').textContent=item?(item.name||'Object '+item.id):model.items.length?'Entire scene':'Empty grid';
  $('count').textContent=item?'X '+item.x+'   Z '+item.z+'   H '+item.height+' m   '+item.yaw+'°':
    model.items.length+' object'+(model.items.length===1?'':'s')+' · '+model.triangles.toLocaleString('en-US')+' triangles';
  redraw();
}
function zoom(factor){
  const max=Math.max(model.bounds.radius*35,100,12*model.bounds.radius*canvas.height/canvas.width);
  distance=clamp(distance*factor,.25,max);
  fitted=false;redraw();
}
function move(dx,dy,pan){
  if(pan){
    const {right,up}=axes();
    const k=2*distance*scale/canvas.clientHeight;
    center=vector(vector(center,right,-dx*k),up,dy*k);
  }else{
    yaw-=dx*.007;
    pitch=clamp(pitch+dy*.007,.05,Math.PI/2-.02);
  }
  fitted=false;redraw();
}
function toggleGrid(){
  ground.visible=!ground.visible;
  $('grid').setAttribute('aria-pressed',String(ground.visible));
  redraw();
}
function pointerControls(){
  const pointers=new Map();
  canvas.addEventListener('pointerdown',e=>{
    if(pointers.size>=2)return;
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,[e.clientX,e.clientY]);
    document.activeElement?.blur();
  });
  canvas.addEventListener('pointermove',e=>{
    const old=pointers.get(e.pointerId);
    if(!old)return;
    const next=[e.clientX,e.clientY],dx=next[0]-old[0],dy=next[1]-old[1];
    if(pointers.size===2){
      const partner=[...pointers.values()].find(x=>x!==old);
      const gap=p=>Math.max(3,Math.hypot(p[0]-partner[0],p[1]-partner[1]));
      zoom(gap(old)/gap(next));move(dx/2,dy/2,true);
    }else move(dx,dy,e.shiftKey||(e.buttons&6)!==0);
    pointers.set(e.pointerId,next);
  });
  for(const event of ['pointerup','pointercancel','lostpointercapture']){
    canvas.addEventListener(event,e=>pointers.delete(e.pointerId));
  }
  canvas.addEventListener('contextmenu',e=>e.preventDefault());
  canvas.addEventListener('wheel',e=>{
    e.preventDefault();
    zoom(Math.exp(clamp(e.deltaY*(e.deltaMode?15:1)*.0014,-.5,.5)));
  },{passive:false});
}
function controls(){
  pointerControls();
  focus.onchange=()=>fit(model.items.find(i=>String(i.id)===focus.value));
  $('top').onclick=()=>fit(selected,true);
  $('fit').onclick=()=>fit();
  $('plus').onclick=()=>zoom(.8);
  $('minus').onclick=()=>zoom(1.25);
  $('grid').onclick=toggleGrid;
  window.addEventListener('keydown',e=>{
    if(closed||e.altKey||e.ctrlKey||e.metaKey||e.target===focus)return;
    const arrows={ArrowUp:[0,16],ArrowDown:[0,-16],ArrowLeft:[16,0],ArrowRight:[-16,0]};
    if(arrows[e.key])move(...arrows[e.key],e.shiftKey);
    else if(e.key==='+'||e.key==='=')zoom(.8);
    else if(e.key==='-')zoom(1.25);
    else if(e.code==='KeyF'||e.key==='Escape')fit();
    else if(e.code==='KeyT')fit(selected,true);
    else if(e.code==='KeyG'&&!e.repeat)toggleGrid();
    else return;
    e.preventDefault();
  });
}
let observer;
function dispose(){
  closed=true;
  observer?.disconnect();
  cancelAnimationFrame(frame);
  renderer?.dispose();model?.dispose();
}
function status(mode,text){
  document.body.dataset.mode=mode;
  $('message').hidden=false;
  $('message').textContent=text;
}
function fail(error){
  dispose();
  status('error',error.message||'Parallax could not display this scene.');
}
async function init(){
  const project=window.parallax;
  if(typeof project?.name!=='string')throw new Error('Missing project data. Export this grid again.');
  document.title=project.name+' · Parallax';
  $('name').textContent=project.name;
  renderer=await display(canvas,project.backend,{
    lost(){if(!closed)status('loading','Waiting for the graphics device…');},
    change(surface){
      canvas=surface;
      if(observer){observer.disconnect();observer.observe(canvas);pointerControls();}
    },
    ready(){if(!closed&&model)resize();},fail
  });
  canvas=renderer.canvas;
  window.addEventListener('pagehide',e=>{if(!e.persisted)dispose();});
  model=await buildGrid(project);
  if(closed){model.dispose();return;}
  ground=board(model.bounds);model.scene.add(ground);
  for(const item of model.items){
    const label=(item.group?item.group+' / ':'')+(item.name||'Object')+'  #'+item.id;
    focus.add(new Option(label,String(item.id)));
  }
  focus.disabled=!model.items.length;
  controls();
  fit();
  observer=new ResizeObserver(resize);
  observer.observe(canvas);
  resize();
}
init().catch(fail);
