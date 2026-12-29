import {Node, Mesh, Instances, rgb} from '../engine/scene.js';
import {disk,ring as torus} from '../engine/forms.js';
import {makeObstacle} from '../railway/world.js';
import {plane,cylinder} from '../railway/world-shapes.js';

function money(root) {
  const rim=cylinder(.336,.336,.102,24);
  for(const a of [rim.p,rim.n]){
    for(let i=0;i<a.length;i+=3)[a[i+1],a[i+2]]=[-a[i+2],a[i+1]];
  }
  const inset=disk(.264,.054),glint=torus(.291,.022,.052);
  const bolt={p:[.083,.22,.063,-.152,-.02,.063,-.03,-.02,.063,-.08,-.22,.063,.16,.045,.063,.04,.045,.063],
    i:[0,1,2,0,2,5,2,3,4,2,4,5]};
  const parts=[rim,inset,glint,bolt].map((geo,i)=>{
    const color=rgb([0xffbf0b,0xff9300,0xfffa84,0xfffb98][i]);
    const mesh=new Instances(geo,{color,unlit:true,doubleSided:true},64);
    root.add(mesh);
    return mesh;
  });
  const dummy=new Node();
  let count=0;
  return {
    add(e,time){
      dummy.position.set(e.x,e.y+.043*Math.sin(e.id+time*4),e.z);
      dummy.rotation.set(0,Math.sin(time*3+e.distance*.19)*.92,.08);
      for(const part of parts)part.set(count,dummy);
      count++;
    },
    finish(){
      for(const part of parts)part.count=count;
      count=0;
    }
  };
}

function pickup(kind) {
  const color={magnet:'#ff388b',shield:'#20f9ff',double:'#ffbe00'}[kind];
  const canvas=document.createElement('canvas');canvas.width=canvas.height=256;
  const ctx=canvas.getContext('2d');
  ctx.translate(128,128);
  ctx.strokeStyle=color;ctx.fillStyle='#071837';ctx.lineWidth=13;
  ctx.beginPath();
  for(let i=0;i<=6;i++)ctx.lineTo(119*Math.sin(i*Math.PI/3),119*Math.cos(i*Math.PI/3));
  ctx.fill();ctx.stroke();
  ctx.fillStyle='#fff';
  if(kind==='magnet') {
    ctx.strokeStyle='white';ctx.lineWidth=32;
    ctx.beginPath();ctx.arc(0,9,45,0,Math.PI);ctx.stroke();
    ctx.fillRect(-61,-21,32,31);ctx.fillRect(29,-21,32,31);
    ctx.fillStyle=color;ctx.fillRect(-61,-58,32,30);ctx.fillRect(29,-58,32,30);
  } else if(kind==='shield') {
    ctx.beginPath();ctx.moveTo(0,-70);ctx.lineTo(61,-45);ctx.quadraticCurveTo(60,40,0,74);
    ctx.quadraticCurveTo(-60,40,-61,-45);ctx.fill();ctx.beginPath();
    ctx.moveTo(0,-50);ctx.lineTo(42,-33);ctx.quadraticCurveTo(42,20,0,52);ctx.fillStyle=color;ctx.fill();
  } else {
    ctx.font='italic 900 89px Barlow, sans-serif';ctx.textAlign='center';ctx.fillText('2×',-2,30);
  }
  const out=new Node();
  const ring=new Mesh(torus(.708,.043),{color:rgb(parseInt(color.slice(1),16)),unlit:true});
  const g=plane(1.35,1.35);
  for(let i=1;i<g.uv.length;i+=2)g.uv[i]=1-g.uv[i];
  const face=new Mesh(g,{map:canvas,cutoff:.3,unlit:true});
  out.add(face,ring);
  return out;
}

export function createObjects(scene) {
  const root=new Node();scene.add(root);
  const coins=money(root);
  const pools={};
  for(const kind of ['magnet','double','shield','train','barrier','gate']){
    const template=['train','barrier','gate'].includes(kind)?makeObstacle(kind):pickup(kind);
    pools[kind]={items:[],n:0,template};
  }
  const sparks=new Instances({p:[1,0,0, 0,1,0, -1,0,0, 0,-1,0, 0,0,1, 0,0,-1],
    i:[0,1,4,1,2,4,2,3,4,3,0,4,1,0,5,2,1,5,3,2,5,0,3,5]},{unlit:true},100);
  root.add(sparks);
  const particles=[],tmp=new Node();
  const flashColors={magnet:0xff47bd,shield:0x61ffff,double:0xffd20c,coin:0xffe12b,block:0x74f7ff,crash:0xff661f};
  function emit(event,time){
    const tint=flashColors[event.type];
    if(!tint)return;
    const n=event.type==='coin'?6:26;
    for(let i=0;i<n;i++){
      const a=i*6.283/n+time;
      if(particles.length>=100)particles.shift();
      particles.push({x:event.x,y:Math.max(.65,event.y),vx:Math.sin(a)*3.7,vy:Math.cos(a)*4.2+1.8,tint:rgb(i%4?tint:0xffffff),time});
    }
  }
  function update(run,menu) {
    root.visible=!menu;
    if(menu){particles.length=0;return;}
    for(const name in pools)pools[name].n=0;
    for(const e of run.entities){
      if(e.z>6||e.z< -120)continue;
      if(e.kind==='coin'){coins.add(e,run.time);continue;}
      const pool=pools[e.kind];
      if(pool.n===pool.items.length){
        const obj=pool.template.clone();
        pool.items.push(obj);
        root.add(obj);
      }
      const item=pool.items[pool.n++];
      item.visible=true;
      item.position.set(e.x,e.y,e.z);
      if(e.y){
        item.position.y+=Math.sin(run.time*4)*.08;
        item.rotation.y=Math.sin(run.time*4)*.23;
        item.children[1].rotation.y=run.time*3;
      }
    }
    coins.finish();
    for(const key in pools){
      const {items,n}=pools[key];
      for(let i=n;i<items.length;i++)items[i].visible=false;
    }
    let count=0;
    for(const p of particles){
      const t=run.time-p.time;
      if(t<0||t>.32)continue;
      tmp.position.set(p.x+p.vx*t,p.y+p.vy*t-6*t*t,t*3);
      tmp.scale.setScalar(.086*(1-t/.32));tmp.scale.y*=1.6;
      tmp.rotation.z=t*p.vx;
      sparks.set(count,tmp,p.tint);
      particles[count++]=p;
    }
    particles.length=count;sparks.count=count;
  }
  return {update,emit};
}
