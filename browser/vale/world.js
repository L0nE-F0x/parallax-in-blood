import {Node,Mesh,Instances,rgb} from '../engine/scene.js';
import {Kit} from '../railway/world-shapes.js';
import {createFox} from '../skin/fox.js';
import {garden} from './garden.js';
import {glow,circle} from '../engine/lights.js';

const sin=Math.sin,cos=Math.cos,tau=Math.PI*2;
const mix=(a,b,t)=>a+(b-a)*t;
const blend=(a,b,t)=>a.map((x,i)=>mix(x,b[i],t));
function firefly(){
  const k=new Kit();
  k.glow().lump(0,0,0,.18,.28,.18,0xffef81,1);
  for(const s of [-1,1]){
    k.glow().lump(.21*s,.14,0,.22,.13,.14,0xffebae);
    k.glow().lump(.19*s,-.12,.01,.15,.09,.081,0xff9543);
  }
  const sprite=k.build('Golden firefly');
  glow(sprite,0,0,.12,1.5,0xffa41b,.98);
  return sprite;
}
function enemy(){
  const k=new Kit();
  k.lump(0,0,0,.54,.59,.49,0x341541,1);
  k.glow().lump(0,-.11,.21,.47,.43,.37,0x521448,1);
  for(const side of [-1,1]){
    k.glow().box(.18*side,-.015,.564,.24,.13,.09,0xff88b2,.47*side);
    k.cone(.31*side,.46,0,.008,.19,.58,0x992653);
    k.glow().lump(side*.52,.21,0,.075,.29,.065,0xf33684);
  }
  const spirit=k.build('Shadow wisp');
  glow(spirit,0,-.09,-.25,1.45,0xee0c69,.56);
  glow(spirit,0,.6,0,.9,0x9954ff,.4);
  return spirit;
}

export async function vale(project,game,load=fetch){
  const scene=new Node(),fly=firefly(),bad=enemy(),bindings=new Map();
  const animate=garden(scene,game.initial);
  const fox=await createFox(new Uint8Array(await (await load(project.hero)).arrayBuffer()));
  const spawn=game.initial.find(o=>o.kind==='player');
  const shrine=game.initial.find(o=>o.kind==='shrine');
  const actor=fox.root;
  scene.add(actor);
  const shade=circle(scene,0,.143,0,.68,0,0x101531,.42);
  const aura=glow(scene,0,.142,0,2,0x55fff6,.65,true);
  const exit=glow(scene,spawn.x,.156,spawn.z,3.4,0x30ffca,.94,true);
  const sigil=circle(scene,shrine.x,1.54,shrine.z-.44,.71,.052,0xffcd5c);
  sigil.rotation.x=0;
  const warmth=glow(scene,shrine.x,1.54,shrine.z-.34,3.6,0xfcb81c);
  for(const o of game.objects){
    if(o.kind!=='firefly'&&o.kind!=='wisp')continue;
    const light=o.kind==='firefly',node=(light?fly:bad).clone();
    const halo=circle(scene,o.x,.143,o.z,light?.54:.83,.026,light?0xffcf4d:0xff479c);
    const pool=glow(scene,o.x,.125,o.z,light?1.66:1.72,light?0xff9826:0xff1675,.64,true);
    scene.add(node);bindings.set(o.id,{light,node,halo,pool});
  }
  const origin=new Node(),kit=new Kit();
  kit.glow().lump(0,0,0,1,1,1,0xffffff);
  const spark=kit.build('Dust').children[0],dust=new Instances(spark.geometry,spark.material,280);
  const motes=[];
  scene.add(dust);
  function burst(o,type){
    const colour=rgb(type==='hit'||type==='banish'?0xff5c90:type==='dash'?0x87fff9:0xffdd6d);
    const count=type==='dash'?8:type==='win'?112:22;
    for(let j=0;j<count&&motes.length<dust.capacity;j++){
      const a=2.4*j,len=(j%6+2)*.5;
      motes.push({colour,t:game.time,duration:type==='win'?1.45:.65,x:o.x,y:.75,z:o.z,
        vx:len*cos(a),vy:(j%7)*.57+(type==='win'?3:0),vz:len*sin(a)});
    }
  }
  let cx=spawn.x,cz=spawn.z,lastX=cx,lastZ=cz,lastTick=0,yaw=0,transition=0,finished=0;
  function draw(mode,clock,dt,aspect,events){
    if(mode==='paused')dt=0;
    const preview=mode==='menu',won=mode==='won';
    const p=game.objects.find(o=>o.kind==='player');
    if(game.tick<lastTick||preview){
      lastX=cx=p.x;lastZ=cz=p.z;lastTick=0;motes.length=0;finished=0;
    }
    if(won)finished+=dt;
    const t=preview?clock:game.time+finished;
    const speed=game.tick>lastTick?Math.hypot(p.x-lastX,p.z-lastZ)*120/(game.tick-lastTick):0;
    lastX=p.x;lastZ=p.z;lastTick=game.tick;
    animate(t);
    transition=preview?0:Math.min(1,transition+dt*1.65);
    const phase=1-(1-transition)**3;
    for(const event of events)burst(event,event.type);
    if(game.dash>0&&mode==='play')burst(p,'dash');
    dust.count=0;
    let keep=0;
    for(const f of motes){
      const s=t-f.t;
      if(s<0||s>=f.duration)continue;
      motes[keep++]=f;
      origin.position.set(f.x+f.vx*s,f.y+s*(f.vy-5*s),f.z+f.vz*s);
      origin.scale.setScalar(.082*(1-s/f.duration));
      dust.set(dust.count++,origin,f.colour);
    }
    motes.length=keep;
    for(const o of game.objects){
      const record=bindings.get(o.id);if(!record)continue;
      const {light,node,halo,pool}=record;
      const a=t*2.9+o.id;
      node.visible=halo.visible=pool.visible=!(o.flags&1);
      node.position.set(o.x,(light?1.04:.82)+.136*sin(a),o.z);
      node.rotation.y=sin(a*.7)*.54;
      node.rotation.z=.14*cos(a);
      if(light)node.scale.x=1+.09*sin(18*t);
      halo.position.set(o.x,.143,o.z);pool.position.set(o.x,.14,o.z);
      halo.scale.setScalar(1+.067*sin(a));
    }
    sigil.scale.setScalar(.91+.1*sin(t*2));
    const lit=game.phase>0;
    warmth.material.opacity=lit?.96:.38;
    sigil.material.color=lit?[.53,1,.75]:[1,.57,.13];
    exit.visible=game.phase===2;
    const angle=preview||won?-.67+.14*sin(t*.97):p.yaw;
    yaw+=Math.atan2(sin(angle-yaw),cos(angle-yaw))*(1-Math.exp(-dt*23));
    actor.rotation.y=preview?angle:yaw;
    actor.position.set(p.x,.116,p.z);
    const action=won?'cheer':game.dash?'dash':game.invulnerable>1.06?'hurt':speed>.12?'move':'idle';
    if(mode!=='paused')fox.pose(t,speed,action);
    shade.position.set(p.x,.142,p.z);
    aura.position.set(p.x,.151,p.z);aura.material.opacity=game.dash?.98:.22;
    // The menu is a close-up in the live scene, the field follows movement.
    const portrait=aspect<.9,h=portrait?4.22:3.56;
    const menuLook=[spawn.x-(portrait?0:Math.min(1.32,.6*aspect)),portrait?1.21:.92,spawn.z];
    const eye=[menuLook[0]+.36,portrait?2.11:1.88,spawn.z+h];
    const move=1-Math.exp(-dt*8);
    cx=mix(cx,p.x,move);cz=mix(cz,p.z,move);
    const target=[cx*(portrait?.91:.56),0,portrait?cz*.67-.74:cz*.45-1.52];
    const extra=portrait?1.08:1;
    return {eye:blend(eye,[target[0],15.4*extra,target[2]+11.3*extra],phase),
      target:blend(menuLook,target,phase),fov:mix(portrait?47:36,portrait?54:46,phase),near:.07,far:115};
  }
  return {scene,draw,dispose(){fox.dispose();}};
}
