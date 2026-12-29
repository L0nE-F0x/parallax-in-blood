// Public contract tests exercise the shipped Wasm, with no renderer or clock.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {initGuest} from './host.js';
import {replay} from './replay.js';

const file=name=>readFileSync(new URL('./'+name,import.meta.url));
function sample(name) {
  const mod=initGuest(file(name+'.wasm')), board=JSON.parse(file(name+'.json'));
  const plan=JSON.parse(file(name+'-run.json'));
  return {plan,play:(p=plan,instances=board)=>replay(mod,instances,p)};
}

const keeper=sample('keeper'), relay=sample('relay');
const inputs=JSON.stringify(keeper.plan);
const caught=keeper.play(), rally=relay.play();
assert.deepEqual(caught,{ticks:609,score:1276,health:3,collected:6,status:'won',
  events:{dash:3,collect:6,win:1}});
assert.deepEqual(rally,{ticks:985,score:450,health:1,collected:3,status:'won',
  events:{8:3,9:4,win:1}});
assert.deepEqual(keeper.play(),caught);
assert.equal(JSON.stringify(keeper.plan),inputs);

// Splitting a held dash across two steps must not create an extra press.
const long=keeper.play({steps:[{ticks:200,x:100,dash:true}]});
const split=keeper.play({steps:[{ticks:100,x:100,dash:true},{ticks:100,x:100,dash:true}]});
assert.deepEqual(long,split);
assert.equal(split.events.dash,1);
const tapped=keeper.play({steps:[{ticks:1,x:-100,dash:true},{ticks:149},{ticks:1,z:100,dash:true}]});
assert.equal(tapped.events.dash,2);
const idle=keeper.play({steps:[{ticks:1}],status:'playing',min_score:0});
assert.deepEqual(idle,{ticks:1,score:0,health:3,collected:0,status:'playing',events:{}});
assert.deepEqual(keeper.play({steps:[{ticks:1,x:0,z:0,dash:false,action:true}]}),idle);
const lost=keeper.play({steps:Array(10).fill({ticks:7200}),status:'lost'});
assert.deepEqual(lost,{ticks:840,score:0,health:0,collected:0,status:'lost',events:{hit:3,lose:1}});
assert.equal(keeper.play({steps:Array(512).fill({ticks:1})}).ticks,512);
assert.deepEqual(relay.play({...relay.plan,steps:[...relay.plan.steps,{ticks:7200}]}),rally);
// The Vale spawn is outside all patrols. Unlike the timed arcade games it
// exercises the full ten-minute budget without ending the replay early.
const garden=initGuest(file('vale.wasm'));
const wait={steps:Array(10).fill({ticks:7200}),status:'playing'};
assert.equal(replay(garden,JSON.parse(file('vale.json')),wait).ticks,72000);

// Invalid or unexpectedly short recordings should stop publication. Even
// input that would occur after a loss or win must fit the same budget.
const badSteps=[null, {}, [], {ticks:0}, {ticks:7201}, {ticks:1.1}, {ticks:'3'}, {ticks:true},
  {ticks:1,x:101},{ticks:1,z:-101},{ticks:1,x:.1},{ticks:1,z:NaN},
  {ticks:1,dash:1},{ticks:1,action:null},{ticks:1,dash:undefined},{ticks:1,fire:true}];
for (const step of badSteps) assert.throws(()=>relay.play({steps:[...relay.plan.steps,step]}),/Guest replay/);
for (const bad of [null,[],{},{steps:true},{steps:[]},{steps:Array(513).fill({ticks:1})},
  {steps:[...Array(10).fill({ticks:7200}),{ticks:1}]},
  ...[{status:'win'},{status:null},{min_score:-1},{min_score:1.7},{min_score:2147483648},
    {min_score:false},{seed:2}].map(p=>({...relay.plan,...p}))]) {
  assert.throws(()=>relay.play(bad),/Guest replay/);
}
assert.throws(()=>relay.play({...relay.plan,min_score:451}),/expected score >= 451.*won.*985.*450/);
assert.throws(()=>keeper.play({steps:[{ticks:1}],status:'won'}),/expected won.*playing.*tick 1/);
assert.throws(()=>keeper.play({steps:[{ticks:7200}],status:'won'}),/expected won.*lost.*840/);
assert.deepEqual(relay.play(),rally);
console.log('PASS browser guest replay, deterministic controls, events, bounds and expected outcomes.',{caught,rally});
