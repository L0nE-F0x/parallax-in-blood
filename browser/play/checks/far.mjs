// The same optional job as a game page, with the actual multi-material rig.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Far} from '../far.js';
import {initPlay} from '../host.js';
import {loadCharacter} from '../../skin/character.js';

const api=initPlay(readFileSync('browser/play/play.wasm'))();
// The test exercises geometry only. Chrome covers the decoded texture in test_far_models.py.
globalThis.createImageBitmap=async blob=>{
  const d=new DataView(await blob.arrayBuffer());
  assert.equal(d.getUint32(0),0x89504e47);
  return {width:d.getUint32(16),height:d.getUint32(20),close(){}};
};
const ray=await loadCharacter(new Uint8Array(readFileSync('tools/rigs/ray.glb')));
const model=['ray',ray.children,ray.rig];
assert.equal(ray.children.length,3);
const total=parts=>parts.reduce((n,p)=>n+p.geometry.i.length/3,0);
let opened=0,closed=0;
const loans=new Map();
const tracked={...api,
  blood_alloc(n,align){
    const address=api.blood_alloc(n,align);
    assert(address>0&&!loans.has(address));
    loans.set(address,n);
    return address;
  },
  blood_free(address,n){
    assert.equal(loans.get(address),n);
    loans.delete(address);api.blood_free(address,n);
  },
  px_far_open(...args){const handle=api.px_far_open(...args);if(handle)opened++;return handle;},
  px_far_close(handle){closed++;api.px_far_close(handle);}
};
const produced=[];
const work=new Far(tracked,[model],(key,{parts})=>produced.push([key,parts]));
for(let i=0;work.busy;i++){
  assert(i<20000);
  const old=produced.length;
  work.step(Number.MAX_VALUE); // Finite budget, even if the whole job fits
  assert(produced.length-old<=1);
  assert.equal(loans.size,0);
}
// Inspect after step. The fallback handles exceptions thrown by an uploader.
const counts=[];
for(const [key,parts] of produced){
  assert.equal(key,'ray');
  counts.push(total(parts));
  assert.equal(parts.length,ray.children.length);
  parts.forEach(({material,geometry:g},i)=>{
    assert.equal(material,ray.children[i].material);
    const n=g.p.length/3;
    assert.equal(g.skin.bones.length,4*n);
    assert.equal(g.skin.weights.length,4*n);
    assert.equal(g.skin.p.length,3*n);
    assert.equal(g.c.length,3*n);
    assert(g.i.every(index=>index<n));
  });
}
assert.equal(opened,1);
assert.equal(closed,1);
assert(counts.length>=2&&counts.at(-1)<total(ray.children)*.7);
console.log('ray triangles',total(ray.children),counts);
let unexpected=0;
const never=()=>unexpected++;
// Cancellation after the first slice is safe even if a view closes twice.
const cancelled=new Far(tracked,[model],never);
cancelled.step(0);assert(cancelled.busy);
cancelled.close();cancelled.close();cancelled.step();
assert.equal(opened,2);assert.equal(closed,2);
// A budget refusal precedes the first copy. Test with counts only.
let reads=0;
const large={geometry:{p:{length:3*131073},i:{length:1200,[Symbol.iterator](){reads++;return [][Symbol.iterator]();}}}};
new Far(tracked,[[null,[large],null]],never).step();
assert.equal(reads,0);assert.equal(opened,2);
assert.equal(api.px_far_cost(131073,1200,0),0);
assert.equal(api.px_far_cost(1000,1200,134217728),0);
// No far API in an older module, and a short allocation after the first loan.
assert.equal(new Far({},[model],never).busy,false);
const warn=console.warn,warnings=[];
try{
  console.warn=message=>warnings.push(message);
  const short=new Far({...tracked,blood_alloc:(n,a)=>loans.size?0:tracked.blood_alloc(n,a)},[model],never);
  short.step();assert(!short.busy);
  assert.equal(loans.size,0);
  assert.equal(warnings.length,1);assert.match(warnings[0],/no room/);
  const failed=new Far(tracked,[model],()=>{throw Error('upload failed');});
  failed.step();assert(!failed.busy);
  assert.equal(opened,3);assert.equal(closed,3);
  assert.equal(loans.size,0);assert.match(warnings[1],/upload failed/);
}finally{console.warn=warn;ray.dispose();}
assert.equal(unexpected,0);
