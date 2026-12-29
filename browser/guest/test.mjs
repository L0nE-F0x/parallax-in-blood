// SDK-only tests. No renderer, browser or user files required.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Guest,initGuest} from './host.js';
import {pilot,steer} from './pilot.js';

const read = name=>readFileSync(new URL('./'+name,import.meta.url));
const rows = JSON.parse(read('vale.json'));
const vale = initGuest(read('vale.wasm')), relay = initGuest(read('relay.wasm'));
assert.throws(()=>initGuest(new Uint8Array()),/trusted Wasm/);
assert.throws(()=>initGuest(new Uint8Array(4194305)),/trusted Wasm/);
assert.throws(()=>initGuest(Uint8Array.of(0,97,115,109)),WebAssembly.CompileError);
const header=[0,97,115,109,1,0,0,0];
assert.throws(()=>initGuest(Uint8Array.from(header)),/invalid export/);
// A lone memory import, with no code.
assert.throws(()=>initGuest(Uint8Array.from([...header,2,8,1,1,97,1,98,2,0,1])),/cannot import/);
assert.throws(()=>new Guest(new WebAssembly.Module(read('vale.wasm')),rows),/initGuest/);

for (const bad of [
  null, [], [null], Array(129).fill(rows[0]), [...rows,rows[1]], rows.slice(1), rows.slice(2),
  rows.filter(p=>p.kind!=='firefly'), rows.filter(p=>p.kind!=='shrine'),
  [...rows,{id:80,x:2,z:2,kind:'wisp'}], [...rows,{id:80,x:2,z:2,kind:'firefly'}],
  ...[{x:12},{z:-9},{x:NaN},{y:Infinity},{scale:0},{yaw:null},{id:0},{id:2**32},{id:true},
      {kind:0},{kind:256},{kind:'__proto__'},{kind:6},{kind:'shrine'},{x:-5,z:3}]
    .map(change=>[{...rows[0],...change},...rows.slice(1)])
]) assert.throws(()=>new Guest(vale,bad),/Parallax guest/);

const game = new Guest(vale,rows);
for (const dt of [NaN,Infinity,-1,'0.1']) assert.throws(()=>game.step(dt));
for (const key of [{x:NaN},{z:-1.1},{dash:1},{action:'yes'}]) {
  assert.throws(()=>game.step(1/60,key));
}
assert.throws(()=>game.restart(-1));
assert.equal(game.tick,0);
// An input lasting less than one tick is latched exactly once.
game.step(1/240,{dash:true});
game.step(1/240);
assert.equal(game.tick,1);
assert.equal(game.events.filter(e=>e.type==='dash').length,1);
game.step(10);
assert.equal(game.tick,31);
assert.equal(game.dash,0);
assert.ok(game.cooldown>0);
assert.ok(game.objects[0].z<3);
game.restart();
assert.equal(game.events.length,0);
const neighbor = new Guest(vale,rows);
for (let i=0;i<30;i++) game.step(1/30,{x:1,z:-1});
for (let i=0;i<120;i++) neighbor.step(1/120,{x:1,z:-1});
assert.deepEqual(game.objects,neighbor.objects);
assert.equal(game.tick,120);
assert.ok(Math.abs(Math.hypot(game.objects[0].x,game.objects[0].z-6)-5)<1e-7);
neighbor.dispose();
neighbor.dispose();
assert.throws(()=>neighbor.step(1/120));
assert.throws(()=>neighbor.restart());

function finish(run,drive,max=1800) {
  const events=[];
  for (let n=0;n<max && run.status==='playing';n++) {
    run.step(1/30,drive(run));
    events.push(...run.events.splice(0));
  }
  return events.map(e=>e.type);
}

// Deliberately pursue the nearest wisp until defeated. A replay must start
// from the immutable source positions with clean event and timer state.
game.restart();
const failed=finish(game,g=>{
  const p=g.objects[0], w=g.objects.find(item=>item.id===8);
  const d=Math.max(0.2,Math.hypot(w.x-p.x,w.z-p.z));
  return {x:(w.x-p.x)/d,z:(w.z-p.z)/d};
});
assert.equal(game.status,'lost');
assert.equal(game.health,0);
assert.equal(failed.filter(name=>name==='hit').length,3);
assert.equal(failed.at(-1),'lose');
const failedTick=game.tick;
game.step(.25,{dash:true});
assert.equal(game.tick,failedTick);
game.restart();
assert.equal(game.health,3);
assert.equal(game.invulnerable,0);
const victory=finish(game,steer);
assert.equal(game.status,'won');
assert.equal(victory.filter(name=>name==='collect').length,5);
assert.ok(victory.includes('banish'));
assert.deepEqual(victory.slice(-2),['light','win']);
assert.equal(game.objects.find(p=>p.kind==='shrine').flags,2);
const result=pilot(vale,rows);
assert.equal(game.tick,result.ticks);
assert.equal(game.score,result.score);
assert.equal(result.health,3);
assert.equal(result.collected,5);
game.dispose();
for(let seed=0;seed<20;seed++) assert.equal(pilot(vale,rows,seed).collected,5);
console.log('PASS Lantern Vale, controls, bounds, restart, failure, 20 seeded wins',result);

// Same host, no Vale game logic. Numeric kind 3 maps to model slot 2.
const court = JSON.parse(read('relay.json'));
const paddle = new Guest(relay,court);
court[0].x=999;
assert.deepEqual(finish(paddle,()=>({})),['lose']);
assert.equal(paddle.status,'lost');
paddle.restart();
const rally=finish(paddle,g=>{
  const a=g.objects.find(p=>p.kindId===1), b=g.objects.find(p=>p.kindId===3);
  return {x:Math.max(-1,Math.min(1,(b.x-a.x)*2))};
});
assert.equal(rally.filter(event=>event===8).length,3);
assert.equal(rally.at(-1),'win');
assert.equal(paddle.status,'won');
assert.equal(paddle.score,450);
assert.ok(paddle.objects[1].y>0);
paddle.dispose();
console.log('PASS Relay paddle game, two independent ABI v1 modules');
