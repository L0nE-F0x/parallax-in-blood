// Characters with legs: feet that stay where they stand, heads that look. The
// maths is figures/*.blood in the game module. This only hands the models over
// and gives the poses to a Cast. A module without it keeps the plain clips.
import {SHEET} from '../skin/cast.js';
const text=new TextEncoder();

export class Figures{
  #api;#stage;#out=0;#room=0;#held=0;
  constructor(api,input,size,rigs){
    this.#api=api;this.#stage=api.px_figure_open(input,size);this.count=0;
    for(const [slot,rig] of rigs)if(rig.skeleton&&this.#model(slot,rig)){this.count++;this.#room=Math.max(this.#room,rig.joints*12);}
    if(this.#room)this.#out=api.blood_alloc(this.#room*4,16);
    if(this.#room&&api.px_figure_thing)this.#held=api.blood_alloc(56,16);
    if(this.#room&&!(this.#out>0))throw new Error('no room for figures');
  }
  static open(api,input,size,rigs){
    return rigs?.size&&api.px_figure_open?new Figures(api,input,size,rigs):null;
  }
  // Returns the legs that were found, 0 for a model that is no figure.
  #model(slot,{skeleton,takes,frames,bind,bones,weights}){
    const api=this.#api,rows=new Int32Array(takes.length*4),strides=new Float32Array(takes.length);
    let made=0;
    takes.forEach((t,i)=>{rows.set([t.first,t.steps,t.ticks,t.mode],i*4);strides[i]=t.stride;if(!t.source)made|=1<<i;});
    const lists=[text.encode(skeleton.names.join('\n')),skeleton.parents,skeleton.inverse,bind,bones,weights,frames,rows,strides];
    const args=[],lent=[];
    for(const list of lists){
      const size=Math.max(16,list.byteLength),at=api.blood_alloc(size,16);
      if(!(at>0))throw new Error('no room for figures');
      new Uint8Array(api.memory.buffer,at,list.byteLength).set(new Uint8Array(list.buffer,list.byteOffset,list.byteLength));
      args.push(at,list.length);lent.push([at,size]);
    }
    const legs=api.px_figure_model(this.#stage,slot,...args,made);
    for(const [at,size] of lent)api.blood_free(at,size);
    return legs;
  }
  // The poses that a crowd of this model shares, for Cast.sheet. Null for clips as they are.
  sheet(slot){
    const api=this.#api,size=SHEET*this.#room*4+16;
    if(!this.count||!api.px_figure_sheet)return null;
    const at=api.blood_alloc(size,16);
    if(!(at>0))throw new Error('no room for figures');
    const n=api.px_figure_sheet(this.#stage,slot,at+16,SHEET*this.#room,at,2);
    const made=n?{rows:new Float32Array(api.memory.buffer,at+16,SHEET*n*12).slice(),strides:new Float32Array(api.memory.buffer,at,2).slice()}:null;
    api.blood_free(at,size);
    return made;
  }
  enter(input,size){this.#api.px_figure_enter(this.#stage,input,size);}
  tick(state,land,reset){if(this.count)this.#api.px_figure_tick(this.#stage,state,land,reset?1:0);}
  // The messages as they are shown, for the mouths of who says them.
  words(lines){
    const api=this.#api;
    if(!this.count||!api.px_figure_words)return;
    for(let i=6;i<lines.length;i++){
      const bytes=text.encode(lines[i]),size=Math.max(16,bytes.length),at=api.blood_alloc(size,16);
      if(!(at>0))return;
      new Uint8Array(api.memory.buffer,at,bytes.length).set(bytes);
      api.px_figure_words(this.#stage,i,at,bytes.length);
      api.blood_free(at,size);
    }
  }
  // How the player is drawn in this picture. What it holds goes along. ID 0 for nobody.
  draws(id,x,y,z,yaw,tall){if(this.#held>0)this.#api.px_figure_draws?.(this.#stage,id,x,y,z,yaw,tall);}
  // Place and turn of a thing that somebody has in hand, borrowed like a pose. Null for any other.
  thing(id,part){
    if(!(this.#held>0)||!this.#api.px_figure_thing(this.#stage,id,part,this.#held,7))return null;
    return new Float64Array(this.#api.memory.buffer,this.#held,7);
  }
  // Joint matrices for a figure drawn there, borrowed until the next call of
  // the module. Null when it is none and shows its clip as it is.
  pose(id,x,y,z,yaw,tall,part){
    if(!this.count)return null;
    const n=this.#api.px_figure_pose(this.#stage,id,x,y,z,yaw,tall,part,this.#out,this.#room);
    return n?new Float32Array(this.#api.memory.buffer,this.#out,n*12):null;
  }
  get stage(){return this.#stage;}
}

// Eye and point of a picture that shows a part of somebody from close by, see
// figures/close.blood. A game without characters has no stage, and things have a middle too.
export function closeUp(api,stage,id,{x,y,z,yaw},tall,part,[what,turn,lift,far]){
  const at=api.px_figure_close_up?api.blood_alloc(64,16):0;
  if(!(at>0))return null;
  const n=api.px_figure_close_up(stage??0n,id,x,y,z,yaw,tall,part,what,turn,lift,far*.01,at,8);
  const row=n?new Float64Array(api.memory.buffer,at,8).slice():null;
  api.blood_free(at,64);
  return row;
}
