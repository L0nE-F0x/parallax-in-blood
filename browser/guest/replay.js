// Recorded controls for Parallax Guest ABI v1. No renderer or wall clock.
// Each step holds its inputs for the specified number of 120 Hz ticks.
// Validate the entire recording before starting, including any unused tail.
import {Guest} from './host.js';

const own=(p,name)=>Object.hasOwn(p,name);

function check(ok,detail) {
  if (!ok) throw new Error('Guest replay: '+detail);
}

function fields(p,allowed,where) {
  check(p && typeof p==='object' && !Array.isArray(p) &&
    [Object.prototype,null].includes(Object.getPrototypeOf(p)),where+' must be an object');
  for (const key of Object.keys(p)) check(allowed.includes(key),where+' has unknown field '+key);
}

function integer(n,min,max,where) {
  check(Number.isInteger(n) && n>=min && n<=max,where+' must be an integer in '+min+'..'+max);
  return n;
}

function decode(plan) {
  fields(plan,['steps','status','min_score'],'plan');
  check(own(plan,'steps') && Array.isArray(plan.steps) &&
    plan.steps.length>=1 && plan.steps.length<=512,'expected 1 to 512 steps');
  if (own(plan,'status')) check(['playing','won','lost'].includes(plan.status),'invalid expected status');
  if (own(plan,'min_score')) integer(plan.min_score,0,2147483647,'min_score');
  const steps=[];
  let total=0;
  for (let i=0;i<plan.steps.length;i++) {
    const p=plan.steps[i], where='step '+(i+1);
    fields(p,['ticks','x','z','dash','action'],where);
    const ticks=integer(own(p,'ticks')?p.ticks:null,1,7200,where+'.ticks');
    total+=ticks;
    check(total<=72000,'recording exceeds 72000 ticks at '+where);
    const input={};
    for (const axis of ['x','z']) {
      input[axis]=own(p,axis)?integer(p[axis],-100,100,where+'.'+axis)/100:0;
    }
    for (const button of ['dash','action']) {
      check(!own(p,button)||typeof p[button]==='boolean',where+'.'+button+' must be boolean');
      input[button]=own(p,button)?p[button]:false;
    }
    steps.push({ticks,input});
  }
  return steps;
}

export function replay(module,instances,plan) {
  const steps=decode(plan);
  const game=new Guest(module,instances,1);
  try {
    const events={};
    function drain() {
      for (const {type} of game.events) events[type]=(events[type]??0)+1;
      game.events.length=0;
    }
    drain();
    run: for (const {ticks,input} of steps) {
      for (let i=0;i<ticks;i++) {
        if (game.status!=='playing') break run;
        game.step(1/120,input);
        drain();
      }
    }
    const {tick:ticks,score,health,collected,status}=game;
    const actual='got '+status+' at tick '+ticks+' with score '+score;
    if (own(plan,'status')) check(status===plan.status,'expected '+plan.status+', '+actual);
    if (own(plan,'min_score')) check(score>=plan.min_score,'expected score >= '+plan.min_score+', '+actual);
    return {ticks,score,health,collected,status,events};
  } finally {
    game.dispose();
  }
}
