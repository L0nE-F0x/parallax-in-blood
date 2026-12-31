// Characters with legs: feet that stay where they stand, heads that look. The
// maths is figures/*.blood in the game module. This only hands the models over
// and gives the poses to a Cast. A module without it keeps the plain clips.
import {SHEET} from '../skin/cast.js';
const text=new TextEncoder();

export class Figures{
  #api;#stage;#out=0;#room=0;
  constructor(api,input,size,rigs){
    this.#api=api;this.#stage=api.px_figure_open(input,size);this.count=0;
    for(const [slot,rig] of rigs)if(rig.skeleton&&this.#model(slot,rig)){this.count++;this.#room=Math.max(this.#room,rig.joints*12);}
    if(this.#room)this.#out=api.blood_alloc(this.#room*4,16);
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
  // Joint matrices for a figure drawn there, borrowed until the next call of
  // the module. Null when it is none and shows its clip as it is.
  pose(id,x,y,z,yaw,tall,part){
    if(!this.count)return null;
    const n=this.#api.px_figure_pose(this.#stage,id,x,y,z,yaw,tall,part,this.#out,this.#room);
    return n?new Float32Array(this.#api.memory.buffer,this.#out,n*12):null;
  }
}
