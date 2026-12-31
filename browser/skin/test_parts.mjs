// node browser/skin/test_parts.mjs
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {generateFox} from './generate.mjs';
import {loadSkin} from './skin.js';
import {createActor,loadActor} from './actors.js';
import {Node,vertexData} from '../engine/scene.js';

const read=name=>readFileSync(new URL(name,import.meta.url));
const bytes=read('keeper.glb'),fox=read('fox.glb'),clips={idle:'idle',move:'move'};
assert.ok(generateFox(true).equals(bytes),'Run node browser/skin/generate.mjs --keeper');

function variant(edit){
  const size=bytes.readUInt32LE(12),doc=JSON.parse(bytes.subarray(20,20+size));
  const bin=Buffer.from(bytes.subarray(28+size));
  edit(doc,bin);
  const meta=Buffer.from(JSON.stringify(doc)),length=(meta.length+3)&~3;
  const out=Buffer.alloc(28+length+bin.length,32);
  [0x46546c67,2,out.length,length,0x4e4f534a].forEach((v,i)=>out.writeUInt32LE(v,i*4));
  meta.copy(out,20);out.writeUInt32LE(bin.length,20+length);out.writeUInt32LE(0x004e4942,24+length);
  bin.copy(out,28+length);
  return out;
}

const original=loadSkin(fox),rig=loadSkin(bytes);
const {parts,bindings,stats}=rig;
assert.deepEqual([stats.vertices,stats.triangles,stats.primitives,stats.images,stats.pixels],[4707,9084,5,2,49152]);
assert.equal(parts.length,5);assert.equal(new Set(parts.map(p=>p.name)).size,3);
assert.deepEqual(parts.map(p=>p.material.roughness),[.8,.54,.29,.54,.8]);
assert.ok(bindings.every(b=>b.palette===bindings[0].palette));
for(const part of parts){
  assert.equal(part.parent,rig.root);
  assert.equal(vertexData(part.geometry).indices.length,part.geometry.i.length);
}
const refs=parts.map(p=>p.geometry.p),maps=parts.map(p=>p.geometry.uv?.slice());
// Same rig, vertex order and animation as the original one-piece model.
for(const [clip,duration] of rig.clips){
  for(const t of [0,.25,.5,.75,1]){
    const layers=[{clip,time:t*duration,loop:false}];
    original.pose(layers);rig.pose(layers);
    let offset=0;
    for(const [j,{geometry:g}] of parts.entries()){
      assert.equal(g.version,original.root.geometry.version);
      assert.equal(g.p,refs[j]);
      assert.deepEqual(g.uv,maps[j]);
      for(const key of ['p','n']){
        assert.deepEqual(g[key],original.root.geometry[key].subarray(offset,offset+g.p.length));
      }
      offset+=g.p.length;
    }
    assert.equal(offset,original.root.geometry.p.length);
  }
}
const legacy=createActor(fox,clips),split=createActor(bytes,clips);
assert.deepEqual(split.bounds,legacy.bounds);
assert.ok(Math.max(...parts[0].geometry.p.filter((_,i)=>i%3===1))<split.bounds.max[1]);
split.dispose();legacy.dispose();original.dispose();rig.dispose();

// Separate skin bindings may share animation targets. A bad matrix on the
// last binding must leave every currently visible part at the last pose.
const multi=loadSkin(variant(d=>{
  d.nodes.at(-1).skin=d.skins.push(structuredClone(d.skins[0]))-1;
}));
assert.notEqual(multi.bindings[0].palette,multi.bindings.at(-1).palette);
const saved=multi.parts.map(p=>p.geometry.p.slice());
multi.bindings.at(-1).palette[0].inverse[0]=0;
assert.throws(()=>multi.pose([{clip:'idle',time:.3}]),/matrix/);
multi.parts.forEach((part,i)=>{
  assert.deepEqual(part.geometry.p,saved[i]);assert.equal(part.geometry.version,1);
});
multi.dispose();

const image=(d,i=0)=>d.bufferViews[d.images[i].bufferView];
const p=d=>d.meshes[1].primitives[0];
const bad=[
  d=>d.nodes.at(-1).skin=12,
  d=>delete d.nodes.at(-1).mesh,
  d=>d.skins[0].skeleton=29,
  d=>d.meshes[2].primitives=[],
  d=>d.meshes[2].primitives[0].targets=[],
  d=>d.meshes[2].primitives[0].mode=5,
  d=>d.meshes[2].primitives=Array(30).fill(d.meshes[2].primitives[0]),
  d=>d.meshes[2].primitives=Array(26).fill(d.meshes[2].primitives[0]),
  d=>{for(let i=0;i<14;i++)d.scenes[0].nodes.push(d.nodes.push({mesh:1,skin:0})-1);},
  d=>d.animations[0].channels[0].target.node=d.nodes.length-1,
  d=>d.images[0].uri='no.png',
  d=>d.images[1].mimeType='image/webp',
  d=>d.images[0].bufferView=999,
  d=>image(d).byteLength=35,
  d=>image(d).byteStride=8,
  (d,b)=>b.writeUInt32BE(0,image(d).byteOffset+16),
  (d,b)=>{b.writeUInt32BE(4096,image(d).byteOffset+16);b.writeUInt32BE(2048,image(d).byteOffset+20);},
  d=>d.textures[1].source=999,
  d=>d.materials[1].alphaMode='BLEND',
  d=>d.materials[2].pbrMetallicRoughness.baseColorTexture.texCoord=1,
  d=>d.materials[2].normalTexture={index:0},
  d=>delete p(d).attributes.TEXCOORD_0,
  d=>d.accessors[p(d).attributes.TEXCOORD_0].count--,
  (d,b)=>b.writeFloatLE(Infinity,d.bufferViews[d.accessors[p(d).attributes.TEXCOORD_0].bufferView].byteOffset)
];
for(const edit of bad)assert.throws(()=>loadSkin(variant(edit)),/GLB:|Skin:/,String(edit));

// Simulate the image-codec boundary. The Playwright check uses Chrome's
// real PNG codec and exercises uploads on both WebGL 2 and WebGPU.
let closes=0,decodes=0;
const mock=async blob=>{
  assert.equal(blob.type,'image/png');
  const b=Buffer.from(await blob.arrayBuffer());
  assert.equal(b.readUInt32BE(0),0x89504e47);
  decodes++;
  return {width:b.readUInt32BE(16),height:b.readUInt32BE(20),close(){closes++;}};
};
globalThis.createImageBitmap=mock;
const copy=Buffer.from(bytes),actor=createActor(copy,clips);
copy.fill(0);
const world=new Node().add(actor.root);
await Promise.all([actor.prepareTextures(),actor.prepareTextures()]);
assert.equal(decodes,2);
assert.equal(actor.parts[1].material.map,actor.parts[3].material.map);
assert.notEqual(actor.parts[1].material.map,actor.parts[2].material.map);
assert.equal(actor.parts[1].material.map.width,256);
actor.dispose();actor.dispose();assert.equal(world.children.length,0);assert.equal(closes,2);
assert.throws(()=>actor.prepareTextures(),/disposed/);
// Both pictures are asked for at once, and the second one fails.
let asked=0;
globalThis.createImageBitmap=async blob=>{
  if(++asked===2)throw Error('codec failure');
  return mock(blob);
};
const broken=createActor(bytes,clips);
await assert.rejects(broken.prepareTextures(),/codec failure/);
assert.ok(broken.parts.every(p=>!p.material.map));broken.dispose();assert.equal(closes,3);assert.equal(decodes,3);
globalThis.createImageBitmap=async blob=>({...await mock(blob),width:32});
await assert.rejects(loadActor(bytes,clips),/dimensions/);
assert.equal(closes,5);
globalThis.createImageBitmap=mock;
const pending=createActor(bytes,clips),loading=pending.prepareTextures();
pending.dispose();await assert.rejects(loading,/disposed/);assert.equal(closes,7);
const complete=await loadActor(bytes,clips);
assert.equal(complete.parts[2].material.map.height,128);
complete.dispose();assert.equal(closes,9);assert.equal(decodes,9);
delete globalThis.createImageBitmap;
console.log('Three meshes, five primitives, two embedded maps, 25 pose comparisons, palette rollback, codec ownership and '+bad.length+' malformed inputs passed.');
