// A plan is a list of held controls, the format bin/play and MCP use. The
// page and the Node tool share this reader, so both reject the same mistakes.
import {DASH,ACTION,JUMP} from './host.js';

export const MAX_STEPS=20000,MAX_TICKS=72000;
const LOOKING=256,buttons={dash:DASH,action:ACTION,jump:JUMP};
function check(ok,detail){if(!ok)throw new Error('Plan: '+detail);}
const integer=(n,lo,hi)=>Number.isInteger(n)&&n>=lo&&n<=hi;
function fields(row,allowed,where){
  check(row&&typeof row==='object'&&!Array.isArray(row),where+' must be an object');
  for(const key of Object.keys(row))check(allowed.includes(key),where+' has unknown field '+key);
}

function goal({status,min_score:score,seed=1}){
  check(status===undefined||['playing','won','lost'].includes(status),'status must be playing, won or lost');
  check(score===undefined||integer(score,0,0x7fffffff),'min_score must be a whole number');
  check(integer(seed,0,0xffffffff),'seed must be an unsigned 32-bit integer');
  return {status,score,seed};
}
function readSteps(steps,least,inside=''){
  check(Array.isArray(steps)&&steps.length>=least&&steps.length<=MAX_STEPS,inside+'expected '+least+' to '+MAX_STEPS+' steps');
  let ticks=0;
  const rows=steps.map((step,i)=>{
    const where=inside+'step '+(i+1);
    fields(step,['ticks','x','z','dash','action','jump','turn','tilt','pick'],where);
    const {x=0,z=0}=step;
    check(integer(step.ticks,1,MAX_TICKS),where+'.ticks must be 1..'+MAX_TICKS);
    check(integer(x,-100,100)&&integer(z,-100,100),where+' axes must be integers from -100 to 100');
    let bits=0;
    for(const name in buttons){
      check(step[name]===undefined||typeof step[name]==='boolean',where+'.'+name+' must be true or false');
      if(step[name])bits|=buttons[name];
    }
    // An offer of a shop or the bag, in the bits of play/offers.blood.
    if(step.pick!==undefined){check(integer(step.pick,1,31),where+'.pick must be 1..31');bits|=step.pick<<3;}
    // Where the player looks, in 4096ths of a full turn. The bits are those of play/camera.blood.
    const {turn,tilt=0}=step;
    if(turn!==undefined||step.tilt!==undefined){
      check(integer(turn,0,4095),where+'.turn must be 0..4095');
      check(integer(tilt,-1024,1023),where+'.tilt must be -1024..1023');
      bits|=LOOKING|turn<<9|(tilt&2047)<<21;
    }
    ticks+=step.ticks;
    check(ticks<=MAX_TICKS,'more than '+MAX_TICKS+' ticks at '+where);
    return {until:ticks,x,z,buttons:bits};
  });
  return {rows,ticks};
}
export function readPlan(plan){
  fields(plan,['steps','status','min_score','seed'],'plan');
  return {...readSteps(plan.steps,1),...goal(plan)};
}
// A plan for a game with `count` levels. A level without an entry gets no steps.
export function readRun(plan,count){
  check(!plan?.steps,'this game has levels, so the plan needs "levels" and not "steps"');
  fields(plan,['levels','status','min_score','seed'],'plan');
  const {levels}=plan;
  check(Array.isArray(levels)&&levels.length>=1&&levels.length<=count,'expected 1 to '+count+' levels');
  const parts=levels.map((level,i)=>{
    fields(level,['steps'],'level '+(i+1));
    return readSteps(level.steps,0,'level '+(i+1)+' ');
  });
  while(parts.length<count)parts.push({rows:[],ticks:0});
  return {parts,...goal(plan)};
}

// Controls for a tick, neutral after the end. Usually asked for in order.
export function player(plan){
  const idle={until:Infinity,x:0,z:0,buttons:0};
  let at=0;
  return tick=>{
    if(at&&tick<plan.rows[at-1].until)at=0;
    while(at<plan.rows.length&&tick>=plan.rows[at].until)at++;
    return plan.rows[at]??idle;
  };
}
