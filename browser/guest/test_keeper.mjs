// Run with "node test_keeper.mjs". The pilot uses only held controls and
// published snapshots. The guest owns all drops, contacts and scoring.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Guest,initGuest} from './host.js';

const load=file=>readFileSync(new URL(file,import.meta.url));
const rows=JSON.parse(load('./keeper.json'));
const module=initGuest(load('./keeper.wasm'));
const game=(seed=1,items=rows)=>new Guest(module,items,seed);
const fox=g=>g.objects.find(p=>p.id===1);
const active=g=>g.objects.filter(p=>p.kindId===3 && !(p.flags&1));

function steer(g,dash) {
  const target=active(g).sort((a,b)=>a.y-b.y || a.id-b.id)[0];
  if (!target) return {};
  const x=target.x-fox(g).x, z=target.z-fox(g).z, d=Math.hypot(x,z);
  if (!d) return {};
  return {x:x/d,z:z/d,dash:dash && d>3.25 && !g.cooldown};
}

function play(g,{dash=true,miss=0,rate=30}={}) {
  const signal=[];
  const visits=[];
  let last=g.phase;
  for(let n=0;n<rate*25 && g.status==='playing';n++) {
    g.step(1/rate,g.tick<miss ? {} : steer(g,dash));
    assert.ok(Math.abs(fox(g).x)<=10 && Math.abs(fox(g).z)<=7);
    for(const star of active(g)){
      assert.equal(star.scale,.7);
      assert.ok(star.y>0 && star.y<=2.45);
    }
    for(const event of g.events.splice(0)){
      signal.push(event.type);
      if(event.type==='collect') {
        assert.ok(event.y>0);
        assert.ok(!active(g).some(p=>p.id===event.id));
        visits.push(event.id);
      }
    }
    if(g.phase!==last) {
      assert.equal(g.phase,last+1);
      last=g.phase;
    }
  }
  assert.equal(g.status,'won');
  assert.equal(g.total,6);
  assert.equal(g.collected,6);
  assert.equal(signal.at(-1),'win');
  assert.equal(visits.length,6);
  assert.ok(g.score>600);
  const result={tick:g.tick,score:g.score,health:g.health,visits,signal};
  const frozen=JSON.stringify(g);
  g.step(.25,{dash:true});
  assert.equal(JSON.stringify(g),frozen);
  return result;
}

for (const invalid of [
  rows.slice(1), rows.slice(0,3), [...rows,{id:9,x:9,z:-6,kind:3}],
  [{...rows[0],id:99},...rows.slice(1)],
  ...[{x:11},{z:-8},{kind:4},{id:2},{x:-4,z:1}].map(change=>[{...rows[0],...change},...rows.slice(1)])
]) assert.throws(()=>game(1,invalid),/Parallax guest/);

const initial=game();
assert.equal(fox(initial).yaw,0);
assert.equal(initial.health,3);
assert.equal(active(initial).length,3);
initial.step(1/120,{x:1,dash:true});
assert.equal(initial.cooldown,1.25);
assert.ok(Math.abs(fox(initial).yaw-Math.PI/2)<1e-6);
assert.ok(initial.dash>0);
for (let i=0;i<19;i++) initial.step(1/120,{z:1,dash:true});
assert.ok(Math.abs(fox(initial).x-3)<1e-6);
assert.equal(fox(initial).z,3);
initial.step(1/120,{z:1,dash:true});
assert.equal(initial.dash,0);
assert.equal(fox(initial).yaw,0);
for(let i=0;i<180;i++) initial.step(1/120,{z:1,dash:true});
assert.equal(fox(initial).z,7);
assert.equal(initial.cooldown,0);
assert.deepEqual(initial.events.map(e=>e.type),['dash']);

initial.restart();
const drops=[];
for(let n=0;n<900;n++) {
  initial.step(1/120);
  for(const event of initial.events.splice(0)){
    if(event.type==='hit')assert.equal(event.y,0);
    drops.push([initial.tick,event.type,event.id]);
  }
}
assert.deepEqual(drops,[[360,'hit',2],[600,'hit',3],[840,'hit',4],[840,'lose',4]]);
assert.equal(initial.status,'lost');
assert.equal(initial.health,0);
assert.equal(initial.tick,840);
initial.restart();
assert.equal(initial.score,0);
assert.equal(initial.health,3);
const reference=play(initial);
assert.equal(reference.health,3);
assert.ok(reference.signal.includes('dash'));
assert.deepEqual(reference.visits,[2,3,4,2,3,4]);
assert.deepEqual(play(initial.restart()),reference);
initial.dispose();

// Intentional miss forces a third wave. A clean win never requires dash.
for(const seed of [0,1,2,7,1024,0xffffffff]) {
  const trial=game(seed);
  const walk=play(trial,{dash:false});
  assert.equal(walk.health,3);
  assert.ok(!walk.signal.includes('dash'));
  const recovery=play(trial.restart(),{miss:390});
  assert.equal(recovery.health,2);
  assert.equal(trial.phase,2);
  assert.ok(recovery.signal.includes('hit'));
  trial.dispose();
}

const shuffled=game(1,[...rows].reverse());
assert.deepEqual(play(shuffled),reference);
shuffled.dispose();
for(const rate of [15,24,60,120,144,240]) {
  const run=game();
  assert.equal(play(run,{rate}).health,3);
  run.dispose();
}

// Hold the same inputs for equal tick counts at three host update rates.
const timelines=[game(),game(),game()];
for(let n=0;n<200;n++) {
  const input={x:Math.cos(n/11),z:Math.sin(n/11),dash:n%49===0};
  timelines.forEach((g,i)=>{
    for(let j=0;j<[1,4,8][i];j++)g.step(1/[30,120,240][i],input);
  });
}
for(const g of timelines.slice(1)) {
  assert.equal(g.tick,timelines[0].tick);
  assert.equal(g.score,timelines[0].score);
  assert.deepEqual(g.objects,timelines[0].objects);
  assert.deepEqual(g.events,timelines[0].events);
}
for(const g of timelines)g.dispose();
console.log('PASS Star Keeper. Six catches, three misses, dash, replay, recovery and 120 Hz parity.',reference);
