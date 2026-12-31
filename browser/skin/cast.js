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

// Hundreds of figures share one sheet of poses for each model, which is made
// once: rows of standing, walking and running. A figure picks its rows from the
// body heights it has walked, so its steps fit the way at any speed, like the player's.
export const SHEET=256,SHEET_FAR=4096;
const GAIT=[[IDLE,0,48],[MOVE,48,112],[RUN,160,96]];
export function sheetPose(rig,row,out,o=0){
  const [take,first,many]=GAIT[row<48?0:row<160?1:2],{mode}=rig.takes[take];
  sample(rig,take,mode===HOLD||mode===ONCE?1:(row-first)/many,out,o);
}
// How far a figure is in the loop of a gait, in rows. `own` are the strides of a sheet that a host made.
function gaitAt(rig,g,heights,seed,ticks,own){
  const [take,,many]=GAIT[g],t=rig.takes[take];
  return wrap(seed+(t.mode===STRIDE?heights/(own&&g?own[g-1]:t.stride):ticks/t.ticks))*many;
}
const nearest=(g,at)=>GAIT[g][1]+(at+.5|0)%GAIT[g][2];

/** Poses for many objects, 128 unless a host asks for more. After every simulation step call `pose` once
 * for each skinned object, then `end`. Before drawing, `fill` a palette. */
export class Cast{
  constructor(limit=LIMIT){this.limit=limit;this.joints=1;this.rigs=new Map();this.list=new Map();this.turn=0;this.top=0;this.free=[];this.dirty=true;
    this.first=Math.ceil(limit/SHEET)*SHEET;this.sheets=new Map();this.own=new Map();}
  /** Rows that the palette needs, sheets included. */
  get height(){return this.sheets.size?this.first+SHEET*this.sheets.size:this.limit;}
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
  /** The row of a model that stands at rest, for many instances at once. */
  rest(slot){
    const key=-1-slot;
    let p=this.list.get(key);
    if(!p){
      if(this.list.size>=this.limit)throw new Error('More than '+this.limit+' posed objects');
      p={id:0,slot,clip:IDLE,ticks:0,speed:0,shown:IDLE,age:0,since:0,fade:0,height:1,travel:0,from:null,spare:null,row:this.free.pop()??this.top++,turn:0};
      this.list.set(key,p);this.dirty=true;
    }
    return p.row;
  }
  /** Poses for the crowd of a slot from elsewhere, SHEET rows and the way of a walk and a run loop in body
   * heights. Give it before the first `gait` of the slot. */
  sheet(slot,made){if(made)this.own.set(slot,made);else this.own.delete(slot);}
  /** The row of a figure in a crowd: gait 1 stands, 2 walks, 3 runs, `far` 0 to 1 is how much of the change
   * from `before` is over. The number holds two rows and the share of the second in 16 parts: the older gait
   * while the change lasts, else the next row of the loop, so slow steps are as smooth as quick ones. */
  gait(slot,now,before,far,heights,seed,ticks){
    const rig=this.rigs.get(slot);
    let first=this.sheets.get(slot);
    if(!first){
      first=this.first+SHEET*this.sheets.size;
      if(first+SHEET>SHEET_FAR)return this.rest(slot);
      this.sheets.set(slot,first);this.dirty=true;
    }
    const own=this.own.get(slot)?.strides,at=gaitAt(rig,now-1,heights,seed,ticks,own),left=Math.min(15,(1-far*far*(3-2*far))*16+.5|0);
    if(before>0&&before!==now&&left>0)return first+nearest(now-1,at)+SHEET_FAR*(nearest(before-1,gaitAt(rig,before-1,heights,seed,ticks,own))+SHEET*left);
    const [,from,many]=GAIT[now-1],row=Math.min(Math.floor(at),many-1),part=(at-row)*16+.5|0;
    return part>15?first+from+(row+1)%many:first+from+row+(part>0?SHEET_FAR*(from+(row+1)%many+SHEET*part):0);
  }
  /** Give each sheet that `known` lacks to `put(first row, data)`. */
  fillSheets(known,stride,put){
    for(const [slot,first] of this.sheets)if(!known.has(slot)){
      const rig=this.rigs.get(slot),data=new Float32Array(stride*SHEET),own=this.own.get(slot)?.rows,n=rig.joints*12;
      for(let i=0;i<SHEET;i++)if(own)data.set(own.subarray(i*n,i*n+n),i*stride);else sheetPose(rig,i,data,i*stride);
      put(first,data);known.add(slot);
    }
  }
  /** Objects that were not posed since the last call are gone. */
  end(){
    for(const [id,p] of this.list)if(p.id&&p.turn!==this.turn){this.list.delete(id);this.free.push(p.row);this.dirty=true;}
    this.turn++;
  }
  clear(){this.list.clear();this.free.length=this.top=0;this.dirty=true;}
  /** Write each object's matrices into data at its row, `stride` floats per
   * row. Returns how many rows are in use, counting gaps. */
  fill(data,stride=JOINTS*12){
    for(const p of this.list.values())if(p.taken)data.set(p.own,p.row*stride);else write(p,this.rigs.get(p.slot),data,p.row*stride);
    this.dirty=false;
    return this.top;
  }
  /** Show these matrices instead of a clip, or with null the clip again. */
  take(id,rows){
    const p=this.list.get(id);
    if(!p||!rows&&!p.taken)return;
    p.taken=!!rows;this.dirty=true;
    if(rows){if(p.own?.length!==rows.length)p.own=new Float32Array(rows.length);p.own.set(rows);}
  }
  /** The palette row of an object while it is posed, or -1. */
  row(id){return this.list.get(id)?.row??-1;}
}
