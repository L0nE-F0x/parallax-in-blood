// Models with fewer triangles for whoever is far away. The maths is
// assets/fewer.blood in the game module. It works in slices between the
// pictures, so a game begins without waiting for it.

// How far the surface may be off, in thousandths of the size of the model.
export const OFFS=[3,10,30];
const FEW=400,WORK=2000;    // triangles that are worth it, and corners to measure in one slice
// Without a picture it does not matter where in it a corner lies.
const pictured=m=>!!(m&&(m.map||m.normalMap||m.surfaceMap||m.emissionMap));

// The corners that a list still needs, with everything that belongs to them.
function part({geometry:g,material},list){
  const seen=new Map(),i=new Uint32Array(list.length);
  for(let k=0;k<list.length;k++){
    let to=seen.get(list[k]);
    if(to===undefined)seen.set(list[k],to=seen.size);
    i[k]=to;
  }
  const from=[...seen.keys()],pick=(a,n)=>{
    if(!a)return a;
    const out=new (Array.isArray(a)?Float32Array:a.constructor)(from.length*n);
    for(let k=0;k<from.length;k++)for(let j=0;j<n;j++)out[k*n+j]=a[from[k]*n+j];
    return out;
  };
  const made={...g,i,p:pick(g.p,3),n:pick(g.n,3),uv:pick(g.uv,2),c:pick(g.c,3)};
  if(g.skin){
    made.skin={};
    // Four joints and weights for each corner, positions and normals of the pose that it was made in.
    for(const [key,a] of Object.entries(g.skin))made.skin[key]=ArrayBuffer.isView(a)||Array.isArray(a)?pick(a,a.length/(g.skin.p.length/3)):a;
  }
  return {geometry:made,material};
}

export class Far{
  #api;#jobs;#open=null;#reserved=0;
  // `models` are [key, parts, rig], the largest first. `put` gets the key and one {off, parts} after the other.
  constructor(api,models,put){
    this.#api=api;this.put=put;
    this.#jobs=api.px_far_open&&api.px_far_cost?models.filter(([,parts])=>parts.reduce((n,p)=>n+p.geometry.i.length/3,0)>=FEW):[];
  }
  get busy(){return !!this.#open||this.#jobs.length>0;}
  // Goes on for so many milliseconds, or until everything is there.
  step(ms=Infinity){
    const end=performance.now()+ms;
    // A model that cannot be made simpler is drawn as it is. The game goes on.
    while(this.busy){
      try{
        if(!this.#open)this.#begin(this.#jobs.shift());
        else if(this.#open.level>=0){
          this.#give();
          // Upload at most one list per live frame, even on a fast device.
          // An unbounded step still drains every job for a replay.
          if(Number.isFinite(ms))return;
        }
        else if(this.#api.px_far_step(this.#open.at,WORK))this.#open.level=0;
      }catch(error){
        console.warn('Keeping the available model detail. '+error.message);
        this.close();
        return;
      }
      if(performance.now()>=end)return;
    }
  }
  #lend(lists,then){
    const api=this.#api,lent=[];
    try{
      for(const list of lists){
        const size=Math.max(16,list.byteLength),at=api.blood_alloc(size,16);
        if(!(at>0))throw new Error('no room for far models');
        lent.push([at,size]);
        new Uint8Array(api.memory.buffer,at,list.byteLength).set(new Uint8Array(list.buffer,list.byteOffset,list.byteLength));
      }
      return then(...lent.map(([at])=>at));
    }finally{for(const [at,size] of lent)api.blood_free(at,size);}
  }
  #begin([key,parts,rig]){
    const first=[],shapes=parts.map(({geometry:{p,n,uv,i,c,skin},material})=>({p,n,uv:pictured(material)?uv:null,i,c,skin}));
    let corners=0,low=Infinity,high=-Infinity;
    for(const s of shapes){first.push(corners);corners+=s.p.length/3;}
    const indices=shapes.reduce((n,s)=>n+s.i.length,0);
    // Check before allocating or copying. Do not truncate oversized counts at the Wasm boundary.
    if(corners>0xffffffff||indices>0xffffffff)return;
    const bytes=this.#api.px_far_cost(corners,indices,this.#reserved);
    if(!bytes)return;
    const sk=rig?.skeleton,bent=!!sk&&sk.parents.length===rig.joints&&shapes.every(s=>s.skin);
    // Without a skeleton there is no way to estimate deformation error.
    if(!bent&&shapes.some(s=>s.skin))return;
    const v=new Float32Array(corners*8),counts=new Uint32Array(shapes.map(s=>s.i.length)),i=new Uint32Array(indices);
    let o=0,at=0;
    shapes.forEach((s,k)=>{
      for(let c=0;c<s.p.length/3;c++,o+=8){
        for(let j=0;j<3;j++){v[o+j]=s.p[c*3+j];v[o+3+j]=s.n?s.n[c*3+j]:0;}
        if(s.uv){v[o+6]=s.uv[c*2];v[o+7]=s.uv[c*2+1];}
        low=Math.min(low,v[o+1]);high=Math.max(high,v[o+1]);
      }
      for(const c of s.i)i[at++]=first[k]+c;
    });
    const tall=high-low;
    if(!(tall>0))return;
    // Colours, and what bends the model, if it has them.
    const none=new Float32Array(0),painted=shapes.some(s=>s.c);
    const ink=painted?new Float32Array(corners*4).fill(1):none,bones=new Uint32Array(bent?corners*4:0),weights=new Float32Array(bent?corners*4:0);
    shapes.forEach((s,k)=>{
      const o=first[k]*4,n=s.p.length/3;
      if(s.c)for(let c=0;c<n;c++)for(let j=0;j<3;j++)ink[o+c*4+j]=s.c[c*3+j];
      if(bent)for(let c=0;c<n*4;c++){bones[o+c]=s.skin.bones[c];weights[o+c]=s.skin.weights[c]/65535;}
    });
    const from=bent?rig.takes[0].first*rig.joints*12:0,parents=bent?Int32Array.from(sk.parents):new Int32Array(0);
    const inverse=bent?Float32Array.from(sk.inverse):none,stand=bent?rig.frames.slice(from,from+rig.joints*12):none;
    const offs=new Float64Array(OFFS.map(k=>k*.001*tall)),lists=[v,i,counts,offs,ink,bones,weights,parents,inverse,stand];
    const handle=this.#lend(lists,(...at)=>this.#api.px_far_open(...at.flatMap((a,k)=>[a,lists[k].length])));
    if(handle){
      this.#reserved+=bytes;
      this.#open={at:handle,key,parts,first,offs,most:i.length,last:i.length,level:-1};
    }
  }
  // One list in each slice.
  #give(){
    const api=this.#api,open=this.#open,{at,key,parts,first,offs,most}=open,k=open.level++;
    if(k>=offs.length){this.#open=null;api.px_far_close(at);return;}
    let level=null;
    this.#lend([new Uint32Array(parts.length),new Uint32Array(most)],(counts,out)=>{
      const n=api.px_far_list(at,k,counts,parts.length,out,most);
      // One that saves little costs a draw call and gains nothing.
      if(!n||n*10>open.last*7)return;
      open.last=n;
      const each=new Uint32Array(api.memory.buffer,counts,parts.length).slice(),list=new Uint32Array(api.memory.buffer,out,n).slice(),made=[];
      let from=0;
      parts.forEach((p,j)=>{
        if(each[j])made.push(part(p,list.subarray(from,from+each[j]).map(c=>c-first[j])));
        from+=each[j];
      });
      level={off:offs[k],parts:made};
    });
    if(level)this.put(key,level);
  }
  close(){
    const open=this.#open;
    this.#open=null;this.#jobs=[];
    if(open)this.#api.px_far_close(open.at);
  }
}
