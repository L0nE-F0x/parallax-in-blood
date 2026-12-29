// Which pose each object shows. Pure state, no GL and no clock: everything
// follows from the rows a host sends. graphics/actors.h is the same logic in C
// and must give the same matrices.
import {HOLD,LOOP,ONCE,STRIDE} from './motion.js';

export const LIMIT=128,JOINTS=256;
const IDLE=0,MOVE=1,RUN=8,STILL=60; // mm/s. Below this a walk would tread on the spot.
const fadeTicks=[18,14,6,5,14,6,8,10,14];
const wrap=x=>x-Math.floor(x);

// Neighbours made from one model must not breathe and step in unison.
export function seed(id){
  const h=Math.imul(id,0x9e3779b1)>>>0;
  return ((h^h>>>15)&0xffff)/65536;
}
// Matrices blend linearly between samples at most 1/60 s apart.
function sample(rig,take,cycle,out,o){
  const t=rig.takes[take],at=Math.min(1,Math.max(0,cycle))*t.steps,i=Math.min(Math.floor(at),t.steps-1),mix=at-i;
  const n=rig.joints*12,f=rig.frames,a=(t.first+i)*n;
  for(let k=0;k<n;k++)out[o+k]=f[a+k]+(f[a+n+k]-f[a+k])*mix;
}
function write(p,rig,out,o=0){
  const t=rig.takes[p.shown];
  let cycle;
  if(t.mode===STRIDE)cycle=wrap(seed(p.id)+p.travel/Math.fround(t.stride*(p.height||1)));
  else if(t.mode===LOOP)cycle=wrap((p.shown===IDLE?seed(p.id):0)+p.age/t.ticks);
  else cycle=Math.min(1,p.age/t.ticks);
  sample(rig,p.shown,cycle,out,o);
  if(p.since<p.fade&&p.from){
    let u=p.since/p.fade;u=u*u*(3-2*u);
    for(let k=0;k<p.from.length;k++)out[o+k]=p.from[k]+(out[o+k]-p.from[k])*u;
  }
}
// Walk or run by speed, with a dead band so the gait does not flicker.
function gait(p,rig){
  if(p.speed<STILL)return IDLE;
  const walk=rig.takes[MOVE],run=rig.takes[RUN];
  if(walk.first===run.first||walk.mode!==STRIDE||run.mode!==STRIDE)return MOVE;
  const limit=Math.sqrt(walk.stride/walk.ticks*(run.stride/run.ticks))*120*(p.height||1)*1000;
  return p.speed>limit*(p.shown===RUN?.9:1.1)?RUN:MOVE;
}
// How many ticks ago a one-shot ended, and the take for a row.
function ended(p,rig){
  const t=rig.takes[p.clip];
  return p.clip!==MOVE&&t.mode===ONCE&&p.ticks>=t.ticks?p.ticks-t.ticks:-1;
}
const choose=(p,rig)=>p.clip===MOVE||ended(p,rig)>=0?gait(p,rig):p.clip;
// Show a take that suits the new row. Fade from whatever is on screen, so an
// interrupted fade never jumps.
function advance(p,rig,clip,ticks,speed){
  const again=clip!==p.clip||ticks<p.ticks,elapsed=again?ticks:ticks-p.ticks;
  p.clip=clip;p.ticks=ticks;p.speed=speed;
  const take=choose(p,rig),late=Math.max(0,ended(p,rig)),mode=rig.takes[take].mode;
  if(take!==p.shown||again&&(mode===HOLD||mode===ONCE)){
    // Two buffers in turn, since the old pose may itself be a fade.
    const from=p.spare??new Float32Array(rig.joints*12);
    write(p,rig,from);
    p.spare=p.from;p.from=from;p.fade=fadeTicks[take];p.shown=take;
    p.age=p.since=late||(again?ticks:0);
  }else{p.age+=elapsed;p.since+=elapsed;}
  p.since=Math.min(p.since,p.fade);
  // Past four steps a second legs only blur, so let the ground slip instead.
  let metres=speed*elapsed/120000;
  const t=rig.takes[p.shown];
  if(p.height>0&&t.mode===STRIDE)metres=Math.min(metres,4*t.stride*p.height*elapsed/120);
  p.travel+=metres;
}

/** Poses for many objects, 128 unless a host asks for more. After every simulation step call `pose` once
 * for each skinned object, then `end`. Before drawing, `fill` a palette. */
export class Cast{
  constructor(limit=LIMIT){this.limit=limit;this.joints=1;this.rigs=new Map();this.list=new Map();this.turn=0;this.top=0;this.free=[];this.dirty=true;}
  /** rig comes from loadCharacter. */
  add(slot,rig){this.rigs.set(slot,rig);this.joints=Math.max(this.joints,rig.joints);return this;}
  /** Pose one object. clip and ticks are the State's animation and the ticks
   * since it began, speed is over the ground in mm/s, height is in metres. */
  pose(slot,id,clip,ticks,speed,height){
    const rig=this.rigs.get(slot);
    if(!rig)throw new Error('There is no character in slot '+slot);
    if(!(clip>=0&&clip<8)||!(ticks>=0)||!(speed>=0)||!(height>0))throw new RangeError('Invalid pose for object '+id);
    let p=this.list.get(id);
    height=Math.fround(height);
    if(p&&p.slot===slot){
      if(p.height!==height){p.height=height;this.dirty=true;}
      if(p.ticks!==ticks||p.clip!==clip||p.speed!==speed){advance(p,rig,clip,ticks,speed);this.dirty=true;}
    }else{
      if(!p&&this.list.size>=this.limit)throw new Error('More than '+this.limit+' posed objects');
      p={id,slot,clip,ticks,speed,shown:clip,age:ticks,since:0,fade:0,height,travel:speed*ticks/120000,from:null,spare:null,row:this.free.pop()??this.top++,turn:0};
      const take=choose(p,rig),late=ended(p,rig);
      p.shown=take;if(late>0)p.age=late;
      this.list.set(id,p);this.dirty=true;
    }
    p.turn=this.turn;
  }
  /** Objects that were not posed since the last call are gone. */
  end(){
    for(const [id,p] of this.list)if(p.turn!==this.turn){this.list.delete(id);this.free.push(p.row);this.dirty=true;}
    this.turn++;
  }
  clear(){this.list.clear();this.free.length=this.top=0;this.dirty=true;}
  /** Write each object's matrices into data at its row, `stride` floats per
   * row. Returns how many rows are in use, counting gaps. */
  fill(data,stride=JOINTS*12){
    for(const p of this.list.values())write(p,this.rigs.get(p.slot),data,p.row*stride);
    this.dirty=false;
    return this.top;
  }
  /** The palette row of an object while it is posed, or -1. */
  row(id){return this.list.get(id)?.row??-1;}
}
