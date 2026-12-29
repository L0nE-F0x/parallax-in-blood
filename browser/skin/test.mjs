// node browser/skin/test.mjs
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Node,vertexData} from '../engine/scene.js';
import {generateFox} from './generate.mjs';
import {createFox} from './fox.js';
import {loadSkin} from './skin.js';

const near=(a,b,epsilon=1e-5)=>assert.ok(Math.abs(a-b)<epsilon,a+' differs from '+b);
const close=(a,b,epsilon)=>{assert.equal(a.length,b.length);a.forEach((x,i)=>near(x,b[i],epsilon));};

// A second rig. Joint 1 pivots one metre from its translating parent and
// influences half of vertex zero. No generator or fox conventions needed.
function fixture(edit=()=>{}){
  const bin=Buffer.alloc(512);
  const doc={asset:{version:'2.0'},scenes:[{nodes:[0,2]}],
    nodes:[{children:[1]},{translation:[1,0,0]},{mesh:0,skin:0}],
    meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1,JOINTS_0:2,WEIGHTS_0:3},indices:4}]}],
    skins:[{joints:[0,1],inverseBindMatrices:5}],accessors:[],bufferViews:[],
    animations:[{name:'swing',samplers:[{input:6,output:7},{input:6,output:8}],
      channels:[{sampler:0,target:{node:0,path:'translation'}},{sampler:1,target:{node:1,path:'rotation'}}]}]};
  function data(type,count,offset,values,t=5126){
    const width=t===5126?4:1;
    const bufferView=doc.bufferViews.push({buffer:0,byteOffset:offset,byteLength:values.length*width})-1;
    values.forEach((v,i)=>width===4?bin.writeFloatLE(v,i*4+offset):bin.writeUInt8(v,offset+i));
    doc.accessors.push({bufferView,componentType:t,type,count});
  }
  data('VEC3',3,0,[2,0,0, 2,1,0, 2,0,1]);
  data('VEC3',3,36,[1,0,0, 1,0,0, 1,0,0]);
  data('VEC4',3,72,[0,1,0,0, 1,0,0,0, 0,0,0,0],5121);
  data('VEC4',3,84,[.5,.5,0,0, 1,0,0,0, 1,0,0,0]);
  data('SCALAR',3,132,[0,1,2],5121);
  const identity=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],offset=identity.slice();
  offset[12]=-1;
  data('MAT4',2,136,[...identity,...offset]);
  data('SCALAR',2,264,[0,1]);
  data('VEC3',2,272,[0,0,0, 2,0,0]);
  data('VEC4',2,296,[0,0,0,1, 0,0,1,0]);
  doc.buffers=[{byteLength:bin.length}];
  edit(doc,bin);
  const json=Buffer.from(JSON.stringify(doc)),len=(json.length+3)&~3;
  const bytes=Buffer.alloc(len+28+bin.length,32);
  [0x46546c67,2,bytes.length,len,0x4e4f534a].forEach((x,i)=>bytes.writeUInt32LE(x,i*4));
  json.copy(bytes,20);bytes.writeUInt32LE(bin.length,len+20);bytes.writeUInt32LE(0x004e4942,len+24);bin.copy(bytes,len+28);
  return bytes;
}
const rig=loadSkin(fixture()),geo=rig.root.geometry;
assert.ok(geo.dynamic&&geo.version===1);
close(geo.p,[2,0,0, 2,1,0, 2,0,1]);
rig.pose([{clip:'swing',time:.5}]);
close(geo.p,[2.5,.5,0, 1,1,0, 3,0,1]);
close(geo.n.slice(0,3),[Math.SQRT1_2,Math.SQRT1_2,0]);
rig.pose([{clip:'swing',time:2.5,mix:.5}]);
close(geo.p.slice(0,3),[2+Math.SQRT1_2/2,Math.SQRT1_2/2,0]);
rig.pose([{clip:'swing',time:2,loop:false}]);
close(geo.p.slice(0,3),[3,0,0]);
assert.equal(geo.version,4);
for(const layer of [{clip:'lost'},{clip:'swing',time:NaN},{clip:'swing',time:-1},{clip:'swing',mix:1.1}]){
  assert.throws(()=>rig.pose([layer]),/clip/);
  assert.equal(geo.version,4);
}
rig.pose();close(geo.p,[2,0,0, 2,1,0, 2,0,1]);
rig.dispose();assert.throws(()=>rig.pose(),/disposed/);
const held=loadSkin(fixture(d=>d.animations[0].samplers[1].interpolation='STEP'));
held.pose([{clip:'swing',time:.5}]);close(held.root.geometry.p.slice(0,3),[3,0,0]);
const shortest=loadSkin(fixture((d,b)=>b.writeFloatLE(-1,308)));
shortest.pose([{clip:'swing',time:.5}]);close(shortest.root.geometry.p.slice(0,3),[2.5,-.5,0]);
const packed=loadSkin(fixture((d,b)=>{
  Object.assign(d.accessors[3],{componentType:5121,normalized:true});
  b.set([128,127,0,0,255,0,0,0,255,0,0,0],84);
}));
packed.pose([{clip:'swing',time:.5}]);close(packed.root.geometry.p.slice(0,3),[2+128/255,127/255,0]);
const stretched=loadSkin(fixture((d,b)=>{
  d.nodes[0].scale=[2,1,1];
  b.writeFloatLE(1,40);
}));
close(stretched.root.geometry.n.slice(0,3),[1/Math.sqrt(5),2/Math.sqrt(5),0]);
const broken=[
  d=>d.buffers[0].uri='outside.bin',d=>d.bufferViews[0].byteLength--,d=>d.bufferViews[0].byteOffset=1,
  d=>d.accessors[0].count=65536,d=>d.accessors[1].sparse={},d=>d.nodes[1].children=[0],
  d=>d.nodes[1].scale=[1,0,1],d=>d.nodes[1].matrix=[],d=>d.nodes[0].children=[],
  d=>d.skins[0].joints=[0,0],d=>d.skins[0].joints=[0,2],d=>d.accessors[5].count=1,
  d=>d.animations[0].samplers[0].interpolation='CUBICSPLINE',
  d=>d.animations[0].channels[0].target.path='weights',d=>d.animations[0].channels.push(d.animations[0].channels[0]),
  d=>d.accessors[7].count=1,(_,b)=>b.writeFloatLE(Infinity,0),(_,b)=>b.writeUInt8(3,132),
  (_,b)=>b.writeUInt8(2,72),(_,b)=>b.writeFloatLE(-1,84),(_,b)=>b.writeFloatLE(.1,84),
  (_,b)=>b.writeFloatLE(0,268),(_,b)=>b.writeFloatLE(2,308),(_,b)=>b.writeFloatLE(0,136)
];
for(const edit of broken)assert.throws(()=>loadSkin(fixture(edit)),/Skin:/);
for(const n of [0,20,50,200])assert.throws(()=>loadSkin(fixture().subarray(0,n)),/Skin:/);
console.log('Two-joint deformation, inverse bind, scaled normals, shortest arc, STEP, normalized weights, blend and 28 malformed inputs passed.');

const bytes=readFileSync(new URL('fox.glb',import.meta.url));
assert.ok(generateFox().equals(bytes),'Regenerate fox.glb with node generate.mjs');
const skin=loadSkin(bytes),g=skin.root.geometry;
assert.deepEqual([...skin.clips.keys()],['idle','move','dash','hurt','cheer']);
assert.equal(vertexData(g).indices.length,9084*3);
const rest=g.p.slice(),normals=g.n,indices=g.i;
const height=()=>g.p.filter((_,i)=>i%3===1);
near(Math.min(...height()),0);near(Math.max(...height()),1.46449,.0001);
for(const [clip,duration] of skin.clips){
  let travel=0;
  for(let i=0;i<=60;i++){
    skin.pose([{clip,time:duration*i/60,loop:false}]);
    assert.ok(g.p.every(Number.isFinite));
    const y=height();
    assert.ok(Math.min(...y)>-.01&&Math.max(...y)<1.8,clip+' left expected Y bounds');
    for(let j=0;j<g.p.length;j+=3){
      near(Math.hypot(g.n[j],g.n[j+1],g.n[j+2]),1);
      travel=Math.max(travel,Math.abs(g.p[j+2]-rest[j+2]));
    }
  }
  assert.ok(travel>.05,clip+' did not animate');
  assert.ok(g.n===normals&&g.i===indices);
}
skin.dispose();
const scene=new Node(),a=await createFox(bytes),b=await createFox(bytes);
scene.add(a.root,b.root);
for(let i=0;i<=30;i++)a.pose(i/30,5,'move');
for(let i=0;i<=120;i++)b.pose(i/120,5,'move');
close(a.root.geometry.p,b.root.geometry.p);
a.pose(0,0,'idle');b.pose(0,0,'idle');
close(a.root.geometry.p,b.root.geometry.p);
const serial=b.root.geometry.version;
b.pose(0,0,'idle');assert.equal(b.root.geometry.version,serial);
const before=b.root.geometry.p.slice();
for(const action of ['dash','hurt','cheer']){
  a.pose(1,0,action);a.pose(1.1,0,action);
  assert.ok(a.root.geometry.p.some((v,i)=>Math.abs(v-before[i])>.05));
}
close(b.root.geometry.p,before);
assert.throws(()=>a.pose(-1,0));assert.throws(()=>a.pose(0,1,'missing'));
a.dispose();a.dispose();b.dispose();
assert.equal(scene.children.length,0);
assert.throws(()=>b.pose(0),/disposed/);
console.log('Fox source parity and five clips passed. 305 poses, 30/120 Hz stride agreement and isolated actors verified.');
