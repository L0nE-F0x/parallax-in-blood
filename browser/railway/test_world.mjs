// node browser/railway/test_world.mjs
import assert from 'node:assert/strict';
import {Node,vertexData} from '../engine/scene.js';
import {Kit,box,cylinder,plane,randomStream} from './world-shapes.js';
import {createWorld,makeObstacle} from './world.js';

// The browser test covers actual texture sampling. The Node test only needs
// the small backing stores for the contact patches and train lamps.
globalThis.document={createElement(kind){
  assert.equal(kind,'canvas');
  return {getContext(){return {
    createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),
    putImageData({data}){assert.ok(data.some((v,i)=>i%4===3&&v>0));}
  };}};
}};

function meshTest(g){
  const {indices}=vertexData(g);
  const {p,n}=g;
  for(let i=0;i<n.length;i+=3)
    assert.ok(Math.abs(Math.hypot(n[i],n[i+1],n[i+2])-1)<1e-5,'unit normal');
  for(let i=0;i<indices.length;i+=3){
    const j=indices[i]*3,k=indices[i+1]*3,l=indices[i+2]*3;
    const x=p[k]-p[j],y=p[k+1]-p[j+1],z=p[k+2]-p[j+2];
    const a=p[l]-p[j],b=p[l+1]-p[j+1],c=p[l+2]-p[j+2];
    assert.ok((y*c-z*b)*n[j]+(z*a-x*c)*n[j+1]+(x*b-y*a)*n[j+2]>0,'outward winding');
  }
}
for(const g of [box(2,3,4),plane(2,3),cylinder(),cylinder(.8,0,4),cylinder(0,1,4,5)])meshTest(g);
for(const bad of [()=>plane(1,0),()=>box(-1,1,1),()=>box(2,3,NaN),()=>cylinder(0,0,1),
  ()=>cylinder(1,.5,1,2),()=>cylinder(1,1,0),()=>makeObstacle('car')])assert.throws(bad,RangeError);
for(const detail of [0,1]){
  const k=new Kit();
  k.lump(0,0,0,1,2,3,0x123456,detail,1.78);
  const rock=k.build('rock').children[0].geometry;
  assert.equal(rock.i.length,3*(detail?36:20));
  meshTest(rock);
}
const extents={};
for(const kind of ['train','barrier','gate']){
  const a=makeObstacle(kind),b=makeObstacle(kind);
  a.position.set(5,7,0);
  assert.equal(b.position.x,0);
  assert.equal(a.children[0].geometry,b.children[0].geometry);
  const all=a.children.filter(o=>!o.material.transparent);
  const bounds=extents[kind]=[-Infinity,-Infinity,-Infinity];
  for(const o of all){
    meshTest(o.geometry);
    o.geometry.p.forEach((value,i)=>bounds[i%3]=Math.max(value,bounds[i%3]));
  }
}
assert.ok(Math.abs(extents.train[2]-5)<.04);
assert.ok(extents.train[0]<1.34);
assert.ok(extents.barrier[1]<=1);
assert.ok(extents.gate[1]>2.5);

const scene=new Node(), world=createWorld(scene);
const move=d=>world.update(d,d/20,Math.floor(d/350)%3,Math.max(0,(d%350-270)/80));
const spans=scene.children.filter(o=>o.name==='Skyway'),seen=new Set(),rng=randomStream(12);
const names=['Sunport','Ember Ridge','Neon Heights'];
assert.equal(spans.length,8);
for(let j=0;j<4000;j++){
  const d=j%23===0?0:j%5===1?rng()*150000:j*25;
  move(d);
  const ids=new Set();
  for(const span of spans){
    const id=Math.round((d-span.position.z-12.5)/25);
    ids.add(id);
    const city=span.children.filter(o=>names.includes(o.name));
    assert.equal(city.length,1);
    assert.equal(city[0].name,names[Math.floor(Math.max(0,id)/14)%3]);
    assert.equal(city[0].parent,span);
  }
  assert.equal(ids.size,8);
  scene.traverse(({geometry:g})=>{
    if(g&&!seen.has(g)){meshTest(g);seen.add(g);}
  });
}
assert.equal(seen.size,22); // 9 lit districts, 6 with glow, 6 rail and arch batches, petals
for(const d of [350,700,1050,1400]){
  move(d-1e-5);
  const before=Object.values(scene.light).flat();
  move(d+1e-5);
  assert.ok(Object.values(scene.light).flat().every((x,j)=>Math.abs(before[j]-x)<1e-6));
}
for(const args of [[-1,0,1,0],[0,NaN,1,0],[0,0,3,0],[0,0,1,Infinity]])
  assert.throws(()=>world.update(...args),RangeError);
console.log('Railway passed 4,000 resets and jumps, 22 shared meshes, district light continuity and prop envelopes.');
