// Deliberately delay, cancel, retarget and corrupt synthetic same-origin levels.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {LevelStream} from '../host/levels.js';

const assets=new Map(),levels=[];
function asset(body,ext,sizes){
  const path='assets/'+createHash('sha256').update(body).digest('hex')+'.'+ext;
  assets.set(path,body);sizes[path]=body.length;return path;
}
for(const title of ['A','B','C']){
  const sizes={},wasm=asset('code:'+title,'wasm',sizes);
  const scene=asset(JSON.stringify({name:title,mode:'custom',wasm}),'json',sizes);
  levels.push({title,scene,sizes});
}
let mutate=b=>b,fetches=0,preparing=0,peak=0,release,held,started;
const retired=[],visible=[],notes=[];
globalThis.requestAnimationFrame=f=>setTimeout(f,1);
globalThis.cancelAnimationFrame=id=>clearTimeout(id);
globalThis.fetch=async(name,{signal,mode,redirect})=>{
  fetches++;signal.throwIfAborted();
  assert.equal(redirect,'error');assert.equal(mode,'same-origin');
  return new Response(mutate(assets.get(name)));
};
const stream=new LevelStream(levels,{
  async prepare(project,load,pulse){
    preparing++;peak=Math.max(peak,preparing);
    const name=project.name;
    assert.equal(await (await load(project.wasm)).text(),'code:'+name);
    await assert.rejects(load('https://invalid.example/hero.glb'),/Undeclared/);
    await pulse(2*1024*1024);await pulse(4);
    if(held){started();await held;}
    preparing--;
    return {name,dispose(){retired.push(name);}};
  },
  install(session){visible.push(session.name);},
  report(message){notes.push(message);}
});
async function wait(test){
  for(let i=0;i<1000;i++){
    if(test())return;
    await new Promise(r=>setTimeout(r,1));
  }
  assert.fail('Timeout waiting for level transition');
}
const idle=()=>wait(()=>!stream.task);
assert.throws(()=>new LevelStream([],{}),/Expected/);
assert.throws(()=>new LevelStream([levels[0],{scene:'https://invalid.example/test.json',title:'B',sizes:{}}],{}),/descriptor/);
assert.throws(()=>new LevelStream([levels[0],{...levels[1],sizes:{...levels[1].sizes,[levels[1].scene]:200000}}],{}),/level file/);
assert.throws(()=>stream.select(-1),/Unknown/);
assert.equal(fetches,0);
stream.select(0);await idle();
assert.equal(fetches,2);
assert.deepEqual(visible,['A']);assert(stream.stats.yields>0);
assert.equal(stream.stats.uploadBytes,2097156);
assert.equal(stream.stats.largest,2097152);
stream.select(0);assert.equal(fetches,2);
held=new Promise(r=>release=r);
const entered=new Promise(r=>started=r);
stream.select(1);await entered; // Non-preemptible decoder.
for(let n=0;n<50;n++)stream.select(n%2?1:2);
stream.select(2);
assert.deepEqual(visible,['A']);assert.deepEqual(retired,[]);
release();await idle();
assert.deepEqual(visible,['A','C']);
assert.deepEqual(retired,['B','A']);
assert.equal(peak,1);assert.equal(stream.stats.swaps,2);
assert.equal(stream.stats.cancelled,51);
for(const [transform,reason] of [
  [s=>s+'!',/Oversized/],[s=>s.slice(1),/Incomplete/],[s=>'x'+s.slice(1),/digest/]
]){
  mutate=transform;stream.select(0);await idle();
  assert.match(notes.at(-1),reason);
  assert.equal(stream.current,2);assert.deepEqual(visible,['A','C']);
}
assert.equal(stream.stats.failed,3);
mutate=b=>b;stream.select(1);await idle();
assert.deepEqual(visible,['A','C','B']);
assert.match(stream.detail(),/Level 2 \/ 3/);
stream.select(0);stream.dispose();stream.dispose();await idle();
assert.deepEqual(retired,['B','A','C','B']);
assert.deepEqual(visible,['A','C','B']);
console.log('PASS level inventory, lazy reads, upload slices, 51 retargets, corruption, recovery and disposal');
