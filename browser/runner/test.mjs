// node test.mjs [path/to/Railrift/web] compares an optional immutable
// reference using the same controller choices at a 30 Hz decision cadence.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {Run,initRunner,compileCourse} from './sim.js';

const bytes = readFileSync(new URL('./runner.wasm',import.meta.url));
const program = new WebAssembly.Module(bytes);
assert.deepEqual(WebAssembly.Module.imports(program),[]);
assert.throws(()=>initRunner(new Uint8Array(0)),WebAssembly.CompileError);
const minimal = [
  {group:'Track/Launch',kind:'coin',guide:true,x:0,z:4,id:1},
  {group:'Track/Test',kind:'coin',guide:true,x:0,z:0,id:2},
  {group:'Track/Test',kind:'train',guide:false,x:3,z:0,id:3}
];
assert.throws(()=>new Run(minimal),/initRunner/);
initRunner(bytes);
for (const invalid of [
  [], [null], minimal.slice(0,1),
  ...[{id:0},{id:2},{guide:1},{kind:'train'},{kind:'left'},{x:1},{z:NaN},
      {id:2**32},{group:'Track/Launch/Sub'}].map(patch=>[{...minimal[0],...patch},...minimal.slice(1)]),
  [...minimal,{...minimal[1],x:3,id:4}],
  [...minimal,{...minimal[1],x:-3,id:4}],
  [...minimal,{...minimal[1],z:-3,id:4}],
  [...minimal,{...minimal[1],z:-9,id:4}],
  [...minimal,{...minimal[1],guide:false,z:-4,id:4}],
  [...minimal,...Array.from({length:256},(_,i)=>({...minimal[1],group:'Track/S'+i,id:10+i}))],
  [...minimal,...Array.from({length:4096},(_,i)=>({...minimal[1],z:-4-i*4,id:10+i}))]
]) assert.throws(()=>compileCourse(invalid),/Invalid Railrift course/);

// A central pickup cannot reveal the mirror sign. Its row must still locate
// authored scenery when the pickup is gone and another repetition is visible.
const anchors = new Run([minimal[0],minimal[2],{...minimal[1],id:0xffffffff}],1);
assert.deepEqual(anchors.rows.map(r=>[r.sourceId,r.direction]),
  [[1,1],[0xffffffff,-1],[0xffffffff,1],[0xffffffff,-1]]);
const mirrored = anchors.rows[1];
for (const row of anchors.rows.slice(1)) {
  const train = anchors.entities.find(e=>e.sourceId===3 && e.distance===row.distance);
  assert.equal(train.x,row.direction*3);
}
for (let i=0;i<240 && anchors.distance<mirrored.distance+2;i++) anchors.step(1/30);
assert.equal(anchors.rows[0],mirrored);
assert.ok(mirrored.cleared);
assert.ok(!anchors.entities.some(e=>e.sourceId===mirrored.sourceId && e.distance===mirrored.distance));
assert.deepEqual([mirrored.sourceId,mirrored.direction],[0xffffffff,-1]);
anchors.dispose();

const a = new Run(minimal);
const b = new Run(minimal.map(item=>({...item,slot:99,name:'decorative'})));
for (const dt of [NaN,0,-10,Infinity]) a.step(dt);
assert.equal(a.tick,0);
a.step(60);
assert.equal(a.tick,30);
assert.equal(b.tick,0);
for(let i=0;i<30;i++) b.step();
assert.deepEqual(a.entities,b.entities);
assert.equal(a.distance,b.distance);
a.input(a.entities.find(e=>e.kind==='train').x>0?'right':'left');
for(let i=0;i<20;i++) a.step(.25);
assert.equal(a.reason,'train');
assert.equal(b.reason,'');
const atCrash = JSON.stringify(a);
a.input('jump'); a.step(.25);
assert.equal(JSON.stringify(a),atCrash);
a.dispose(); a.dispose();
for(let i=0;i<720;i++) b.step(.25);
assert.equal(b.speed,36);
assert.equal(b.dead,false);
assert.equal(b.events.length,96);
b.dispose();
console.log('PASS freestanding Blood module, typed markers, allocation, interleaved games, 120 Hz and bounds');

if (process.argv[2]) await compareReference(resolve(process.argv[2]));

async function compareReference(dir) {
  const {Run: Reference} = await import(pathToFileURL(resolve(dir,'sim.js')));
  const board = JSON.parse(readFileSync(resolve(dir,'course.json'),'utf8'));
  // Legacy marker names are decoded here only, never used by the runtime.
  const markers = board.map(({id,group,x,z,name})=>({id,group,x,z,
    guide:name.startsWith('Guide '),kind:name.split(' ').at(-2).toLowerCase()}));
  const keys = ['tick','time','speed','distance','pending','lane','x','lean','air','jump','duck','slide',
    'buffer','score','points','coins','magnet','shield','double','section','rng','serial','reason','dead'];
  const effects = new Set();
  const failures = new Set();
  let maxEntities=0;
  function play(seed,leadTime,mode='pilot') {
    const ref = new Reference(board,seed), run = new Run(markers,seed);
    let handled = null;
    const both = input=>{ref.input(input);run.input(input);};
    const check = ()=>{
      for (const key of keys) assert.equal(run[key],ref[key],key+' at tick '+run.tick);
      assert.deepEqual(run.entities,ref.entities);
      assert.deepEqual(run.rows.map(({sourceId,direction,...legacy})=>legacy),ref.rows);
    };
    check();
    for(let frame=0;frame<180*30&&!run.dead;frame++){
      const next = run.rows.find(row=>row.distance > run.distance-9);
      if(mode==='pilot'){
        const diff = next.lane-run.lane;
        for(let j=0;j<Math.abs(diff);j++)both(diff>0?'right':'left');
        if(next.action && handled!==next && (next.distance-run.distance)/run.speed<=leadTime) {
          both(next.action);
          handled=next;
        }
      } else if (mode!=='train'){
        if (frame===85) both('left');
        if (mode!=='barrier') {
          if (frame===194) both('jump');
          if (frame===220) both('right');
          if (mode==='gate' && frame===264) both('jump');
        }
      }
      ref.step(1/30);run.step(1/30);
      if(frame%30===0 || run.dead)check();
      maxEntities=Math.max(maxEntities,run.entities.length);
      assert.deepEqual(run.events,ref.events);
      for(const event of run.events) effects.add(event.type);
      ref.events.length=run.events.length=0;
    }
    check();
    if(mode==='pilot'){
      assert.ok(!run.dead && run.time===180 && run.speed===36);
      if(seed===0)console.log('Seed 0:',run.score,'points,',run.coins,'coins,',Math.floor(run.distance),'m');
    } else {
      failures.add(run.reason);
      assert.equal(run.reason,mode==='shield'?'train':mode);
    }
    run.dispose();
  }
  for(let seed=0;seed<20;seed++)play(seed,[.4,.25,.55][seed%3]);
  assert.ok(!effects.has('block'));
  for (const mode of ['train','barrier','gate','shield'])play(123,.4,mode);
  assert.equal(failures.size,3);
  for (const name of ['magnet','shield','double','block','crash'])assert.ok(effects.has(name),name);
  console.log('PASS 20 × 180 s parity, exact one-second snapshots and all events, 3 crash kinds, shield, peak',maxEntities);
}
