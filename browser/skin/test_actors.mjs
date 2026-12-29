// node browser/skin/test_actors.mjs
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Node} from '../engine/scene.js';
import {loadSkin} from './skin.js';
import {createActor} from './actors.js';

const bytes=readFileSync(new URL('fox.glb',import.meta.url));
// Re-export the same skeleton with arbitrary clip names and a two-second
// movement cycle. The idle-only variant actually has no other clips.
function renamed(names){
  const size=bytes.readUInt32LE(12),json=JSON.parse(bytes.subarray(20,20+size));
  const rest=Buffer.from(bytes.subarray(20+size));
  json.animations=json.animations.slice(0,names.length);
  json.animations.forEach((clip,i)=>{
    if(clip.name==='move'){
      const accessor=json.accessors[clip.samplers[0].input];
      const offset=8+json.bufferViews[accessor.bufferView].byteOffset;
      for(let j=0;j<accessor.count;j++){
        const at=offset+4*j;
        rest.writeFloatLE(rest.readFloatLE(at)*2,at);
      }
      accessor.max[0]*=2;
    }
    clip.name=names[i];
  });
  const encoded=Buffer.from(JSON.stringify(json)),padded=(encoded.length+3)&~3;
  const out=Buffer.alloc(20+padded+rest.length,32);
  bytes.copy(out,0,0,20);
  out.writeUInt32LE(out.length,8);out.writeUInt32LE(padded,12);
  encoded.copy(out,20);rest.copy(out,20+padded);
  return out;
}

const names={idle:'Look around',move:'Trot',dash:'Burst',hurt:'Flinch',cheer:'Celebrate'};
const glb=renamed(Object.values(names));
const actor=createActor(glb,names),ref=loadSkin(glb),shape=actor.root.geometry;
const bind=structuredClone(actor.bounds);
const exact=layers=>{
  ref.pose(layers);
  assert.ok(shape.p.every((v,i)=>Math.abs(v-ref.root.geometry.p[i])<1e-5),'posed coordinates differ');
  assert.deepEqual(actor.bounds,bind);
};
assert.equal(actor.root.bounds,actor.bounds);
for(let i=0;i<3;i++){
  const values=shape.p.filter((_,j)=>j%3===i);
  assert.equal(Math.min(...values),bind.min[i]);
  assert.equal(Math.max(...values),bind.max[i]);
  assert.equal(bind.center[i],(bind.min[i]+bind.max[i])/2);
}
assert.equal(bind.width,bind.max[0]-bind.min[0]);
actor.pose(0,5);actor.pose(.135,5);
exact([{clip:'Trot',time:1}]); // Half a 1.35 m stride at 5 m/s
for(const [i,action] of ['dash','hurt','cheer'].entries()){
  const onset=1+i;
  actor.pose(onset,0,action);
  const t=ref.clips.get(names[action])/2;
  actor.pose(onset+t,0,action);
  exact([{clip:names[action],time:t}]);
}
actor.pose(.01,0,'idle');exact([{clip:'Look around',time:.01}]);

const single=renamed(['Sway']),singleRef=loadSkin(single),binding={idle:'Sway'};
const still=createActor(single,binding);
binding.idle='Mutated';
for(const [i,action] of Object.keys(names).entries()){
  still.pose(.2*i,5,action);
  singleRef.pose([{clip:'Sway',time:.2*i}]);
  assert.ok(still.root.geometry.p.every((x,j)=>x===singleRef.root.geometry.p[j]));
}
const partial=createActor(glb,{idle:'Look around',move:'Trot'});
partial.pose(0,5);partial.pose(.135,5,'hurt');
ref.pose([{clip:'Trot',time:1}]);
assert.ok(partial.root.geometry.p.every((x,j)=>Math.abs(x-ref.root.geometry.p[j])<1e-5));
const invalid=[null,undefined,[],{},'Sway',{move:'Trot'},{idle:'missing'},{idle:' '},
  {idle:'x'.repeat(81)},{idle:'Sway',move:1},{idle:'Sway',dash:''},
  {idle:'Sway',jump:'Sway'},{idle:'Sway',hurt:'Flinch'},Object.create({idle:'Sway'})];
for(const map of invalid)assert.throws(()=>createActor(single,map),/clip|binding/);
assert.throws(()=>createActor(new Uint8Array(0),binding),/GLB/);
for(const args of [[NaN,0],[0,Infinity],[0,-1],[0,0,'run']])assert.throws(()=>actor.pose(...args),/pose/);
const scene=new Node();scene.add(actor.root,still.root,partial.root);
for(const item of [actor,still,partial]){
  item.dispose();item.dispose();
  assert.throws(()=>item.pose(0,0),/disposed/);
}
assert.equal(scene.children.length,0);ref.dispose();singleRef.dispose();
console.log('Actor bindings passed. Five renamed clips, two-second gait, static placement bounds, missing action fallback, idle-only and release.');
