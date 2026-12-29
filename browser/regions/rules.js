// The Blood rules for a large world, behind plain JavaScript values. Every
// decision and every check happens in regions.wasm; this file moves numbers.
export const LOAD=1,CANCEL=2,PLACE=3,DROP=4,MODEL_LOAD=5,MODEL_DROP=6;
export const NAMES=['tick','loading','arrived','live','placements','used','peak','holes','blocked','starved','spare',
  'loads','drops','cancels','failures','dead','modelsLive','modelsBusy','clear'];

export async function loadRules(source){
  const bytes=source instanceof Uint8Array||source instanceof ArrayBuffer?source:await (await fetch(source)).arrayBuffer();
  const {instance}=await WebAssembly.instantiate(bytes,{});
  const e=instance.exports;
  e.__wasm_call_ctors?.();
  if(e.px_region_abi?.(0)!==2||!e.px_region_change_save||!e.px_region_tour_seconds)
    throw new Error('regions.wasm has another version. Run make regions-web.');
  return e;
}

export class Rules {
  constructor(exports){
    this.e=exports;
    const size=n=>exports.px_region_abi(n);
    this.sizes={world:size(1),stream:size(2),item:size(3),solid:size(4)};
    this.cellItems=size(5);this.stride=size(6);this.batches=size(7);
    this.owned=[];
    this.world=this.alloc(this.sizes.world);
    this.small=this.alloc(4096);        // short arguments and results
    this.commands=this.alloc(64*12);
    this.solidCount=256;
    this.solidList=this.alloc(this.solidCount*this.sizes.solid);
    this.cells=0;
  }
  // Views are made fresh each time, because memory can move when it grows.
  bytes(p,n){return new Uint8Array(this.e.memory.buffer,p,n);}
  f64(p,n){return new Float64Array(this.e.memory.buffer,p,n);}
  f32(p,n){return new Float32Array(this.e.memory.buffer,p,n);}
  u32(p,n){return new Uint32Array(this.e.memory.buffer,p,n);}
  i32(p,n){return new Int32Array(this.e.memory.buffer,p,n);}
  alloc(n,keep=true){
    const p=this.e.blood_alloc(n,16)>>>0;
    if(!p)throw new Error('Not enough memory for the world.');
    this.bytes(p,n).fill(0);
    if(keep)this.owned.push([p,n]);
    return p;
  }
  free(p,n){this.e.blood_free(p,n);}
  // Lend bytes to one call.
  lend(data,call){
    const n=Math.max(1,data.length),p=this.alloc(n,false);
    try{this.bytes(p,data.length).set(data);return call(p,data.length);}finally{this.free(p,n);}
  }
  reason(code){return new TextDecoder().decode(this.bytes(this.small,this.e.px_region_reason(code,this.small,512)).slice());}

  // With a sight in metres and a memory budget in KiB, images are halved as
  // often as the busiest place of the world needs it, at least least times.
  open(index,cells=256,{sight,memory=262144,least=0}={}){
    const code=this.lend(index,(p,n)=>this.e.px_region_index(this.world,p,n));
    this.e.px_region_world(this.world,this.small,8);
    const [regions,placements,slots,line,minX,minZ,maxX,maxZ]=this.i32(this.small,8);
    if(code)throw new Error(`index.pxr line ${line}: ${this.reason(code)}`);
    this.info={regions,placements,slots,minX,minZ,maxX,maxZ};
    this.rows=[];
    for(let i=0;i<regions;i++){
      this.e.px_region_row(this.world,i,this.small,4);
      const [rx,rz,count,bytes]=this.i32(this.small,4);
      this.rows.push({rx,rz,count,bytes});
    }
    this.cells=Math.min(cells,Math.max(1,regions));
    this.shrink=sight?this.e.px_region_shrink(this.world,sight,memory,least):least;
    this.itemCount=this.cells*this.cellItems;
    this.stream=this.alloc(this.sizes.stream);
    this.items=this.alloc(this.itemCount*this.sizes.item);
    // Visible instances can never outnumber what is resident twice over.
    this.most=Math.min(65536,this.itemCount);
    this.scratch=this.alloc(this.most*8);
    this.shown=this.alloc(this.most*this.stride*4);
    this.runs=this.alloc(this.batches*8);
    if(!this.e.px_region_begin(this.stream,this.cells,this.shrink))throw new Error('The world needs room for a region.');
    this.projected=0;
    return this.info;
  }
  restart(){
    if(!this.e.px_region_restart(this.stream))throw new Error('Open a world before restarting the stream.');
  }
  get changeRevision(){return this.e.px_region_change_revision(this.stream);}
  // Game saves own the projection. Only the Blood culler consumes it.
  // Reapplying an identical list preserves cached shadows and visibility.
  projectGame(snapshot){
    const count=snapshot===null?0:snapshot?.count;
    if(count===0&&!this.projected)return;
    if(!this.e.px_region_projection)throw new Error('Rebuild regions.wasm to use remove_scenery.');
    const n=count*3;
    if(!Number.isInteger(count)||count<0||count>64||(n&&(!(snapshot.data instanceof Uint32Array)||snapshot.data.length<n)))
      throw new Error('Invalid streamed removal list.');
    if(n){
      if(this.projection?.buffer!==this.e.memory.buffer)this.projection=this.u32(this.small,192);
      for(let i=0;i<n;i++)this.projection[i]=snapshot.data[i];
    }
    const code=this.e.px_region_projection(this.stream,this.world,this.small,n);
    if(code)throw new Error(this.reason(code));
    // Keep the checked identity and rule pairs for optional inspection.
    // Neither Wasm module lends memory beyond its next call.
    if(n){
      this.gameRows??=new Uint32Array(192);
      for(let i=0;i<n;i++)this.gameRows[i]=snapshot.data[i];
    }
    this.projected=count;
  }
  gameRemoval(id){
    for(let i=0;i<this.projected*3;i+=3)if(this.gameRows[i+1]===id){
      const key=this.gameRows[i];
      return {square:[key%64-32,(key>>6)-32],rule:this.gameRows[i+2]};
    }
    return null;
  }
  // Change the picture, shadows and walk queries together. Original files and
  // resident placement bytes stay intact, even when their cells are reused.
  setRemoved(rx,rz,id,absent){
    if(![rx,rz,id].every(x=>Number.isInteger(x)&&x>=-2147483648&&x<=2147483647)||typeof absent!=='boolean')
      throw new Error('Use integer square coordinates, a placement ID and a boolean removal flag.');
    const code=this.e.px_region_removed(this.stream,this.world,this.items,this.itemCount,rx,rz,id,+absent);
    if(code)throw new Error(this.reason(code));
    return this.changeRevision;
  }
  saveChanges(){
    const n=this.e.px_region_change_save(this.stream,this.world,this.small,4096);
    if(!n)throw new Error('Cannot save changes to this world.');
    return this.bytes(this.small,n).slice();
  }
  // Validate one square at a time, independently of rendering. If another
  // change wins the race while waiting for I/O the whole restore is refused.
  async restoreChanges(bytes,source){
    const e=this.e,size=e.px_region_abi(8),stream=this.stream;
    if(!(bytes instanceof Uint8Array)||bytes.length>e.px_region_abi(9))throw new Error('Invalid world change file size.');
    const plan=this.alloc(size,false);
    const check=code=>{if(code)throw new Error(this.reason(code));};
    try{
      check(this.lend(bytes,(p,n)=>e.px_region_change_stage(plan,stream,this.world,p,n)));
      for(;;){
        const row=e.px_region_change_row(plan);
        if(row<0)break;
        const data=await source.region(row);
        if(this.stream!==stream)throw new Error('World closed during restore.');
        if(!(data instanceof Uint8Array)||data.length!==this.rows[row].bytes)throw new Error('Wrong square length.');
        check(this.lend(data,(p,n)=>e.px_region_change_verify(plan,this.world,p,n)));
      }
      check(e.px_region_change_apply(stream,this.world,plan));
      return this.changeRevision;
    }finally{this.free(plan,size);}
  }
  // Returns [kind,index,cell] for each command, or null for a refused view.
  step(v){
    this.f64(this.small,11).set([v.x,v.z,v.vx??0,v.vz??0,v.sight??640,v.reach??32,v.lead??2,v.memory??262144,v.time??1000,v.loads??24,v.all?1:0]);
    const n=this.e.px_region_step(this.stream,this.world,this.small,11,this.commands,192);
    this.problem=n<0?this.reason(-n):'';
    if(n<0)return null;
    const words=this.u32(this.commands,n*3),out=[];
    for(let i=0;i<n;i++)out.push([words[i*3],words[i*3+1],words[i*3+2]]);
    return out;
  }
  counters(){
    this.e.px_region_counters(this.stream,this.small,19);
    const words=this.u32(this.small,19),out={};
    NAMES.forEach((name,i)=>{out[name]=words[i];});
    return out;
  }
  arrive(row){return this.e.px_region_arrive(this.stream,row)===1;}
  lost(row){return this.e.px_region_lost(this.stream,row)===1;}
  modelReady(slot){return this.e.px_region_model_ready(this.stream,slot)===1;}
  modelLost(slot){return this.e.px_region_model_lost(this.stream,this.world,slot)===1;}
  // Check a region's bytes and decode them into its cell.
  place(row,cell,data){
    const at=this.items+cell*this.cellItems*this.sizes.item;
    const code=this.lend(data,(p,n)=>this.e.px_region_read(this.world,row,p,n,at,this.cellItems));
    this.e.px_region_placed(this.stream,this.world,row,code);
    return code;
  }
  ready(x,z,radius){return this.e.px_region_near(this.stream,this.world,x,z,radius)===1;}
  // Number of solids now in this.solidList, -1 while a region is missing. Foot
  // and top are metres above the ground.
  solids(x,z,radius,foot=0,top=1.8){return this.e.px_region_solids(this.stream,this.world,this.items,this.itemCount,x,z,radius,foot,top,this.solidList,this.solidCount);}
  // Move an upright cylinder by (dx, dz) along solids. null means that something near is
  // not loaded: skip this simulation step for everybody and try again.
  walk(x,z,dx,dz,radius,foot=0,top=1.8){
    this.f64(this.small,7).set([x,z,dx,dz,radius,foot,top]);
    const code=this.e.px_region_walk(this.stream,this.world,this.items,this.itemCount,this.small,7,this.solidList,this.solidCount,this.small+64,2);
    if(code<0)return null;
    const [a,b]=this.f64(this.small+64,2);
    return [a,b];
  }
  // How far to draw, so that missing regions stay behind the haze.
  haze(shown,sight,elapsed){this.f64(this.small,3).set([shown,sight,elapsed]);return this.e.px_region_haze(this.stream,this.small,3);}
  pushOut(count,x,z,radius){
    this.f64(this.small,2).set([x,z]);
    this.e.px_region_push(this.solidList,this.solidCount,count,radius,this.small,2);
    const [a,b]=this.f64(this.small,2);
    return [a,b];
  }
  camera(c){
    this.f64(this.small,19).set([...c.eye,...c.right,...c.up,...c.forward,c.tanX,c.tanY,c.sight,c.detail??220,c.ground??0,c.disc?1:0,c.coarse??0]);
    return this.small;
  }
  // The result is a view of Wasm memory: use it before the next call.
  cull(c){
    const n=this.e.px_region_cull(this.stream,this.world,this.items,this.itemCount,this.camera(c),19,this.scratch,this.most*2,
      this.shown,this.most*this.stride,this.runs,this.batches*2);
    return {count:n,data:this.f32(this.shown,n*this.stride),runs:this.u32(this.runs,this.batches*2)};
  }
  // Inspect before the next cull or streaming step. Older exports can
  // still report counts without exposing their internal item layout.
  cullIds(count){
    if(!Number.isInteger(count)||count<0||count>this.most)throw Error('Invalid region visibility count.');
    if(!this.e.px_region_cull_ids)return null;
    if(!count)return new Int32Array();
    const p=this.alloc(count*4,false);
    try{
      if(!this.e.px_region_cull_ids(this.items,this.itemCount,this.scratch,count*2,p,count))
        throw Error('Region visibility changed. Draw the scene again before inspecting it.');
      return this.i32(p,count).slice();
    }finally{this.free(p,count*4);}
  }
  cascades(c,sun,map){
    const p=this.camera(c),q=this.small+256,out=this.small+512;
    this.f64(q,3).set(sun);
    this.e.px_region_cascades(p,19,q,3,map,out,32);
    return this.f32(out,32).slice();
  }
  tourSeconds(){return this.e.px_region_tour_seconds(this.world);}
  tour(tick,ticks){
    this.e.px_region_tour(this.world,tick,ticks,this.small,8);
    const v=this.f64(this.small,8);
    return {x:v[0],y:v[1],z:v[2],vx:v[3],vz:v[4],forward:[v[5],v[6],v[7]]};
  }
  rehearse(ticks,delay){return BigInt.asUintN(64,this.e.px_region_rehearse(this.world,ticks,delay));}
  survey(tick,ticks){
    return BigInt.asUintN(64,this.e.px_region_survey(this.stream,this.world,this.items,this.itemCount,tick,ticks,
      this.scratch,this.most*2,this.shown,this.most*this.stride));
  }
  // Meshes, material and encoded images of one model, as copies.
  model(slot,glb){
    return this.lend(glb,(p,n)=>{
      const info=this.small,factors=this.small+64;
      const call=(v,vn,i,ni,b,bn)=>this.e.px_region_model(this.world,slot,p,n,v,vn,i,ni,b,bn,factors,11,info,16);
      let code=call(16,0,16,0,16,0);
      if(code===2)throw new Error(`Model ${slot} changed since the world was indexed.`);
      if(code!==1)throw new Error(`Model ${slot} is not a supported GLB.`);
      const a=this.u32(info,16).slice();
      const floats=a[8]+a[9],words=a[10]+a[11],bytes=Math.max(1,a[13]+a[15]);
      const v=this.alloc(floats*4,false),i=this.alloc(words*4,false),b=this.alloc(bytes,false);
      try{
        code=call(v,floats,i,words,b,bytes);
        if(code!==1)throw new Error(`Model ${slot} could not be decoded.`);
        const meshes=[0,1,2].map(k=>({vertices:this.f32(v+a[k*4]*4,a[k*4+1]).slice(),indices:this.u32(i+a[k*4+2]*4,a[k*4+3]).slice()}));
        const images=[12,14].map(k=>this.bytes(b+a[k],a[k+1]).slice());
        return {meshes,images,factors:this.f32(factors,11).slice()};
      }finally{this.free(v,floats*4);this.free(i,words*4);this.free(b,bytes);}
    });
  }
  hash(data){
    this.lend(data,(p,n)=>this.e.px_region_hash(p,n,this.small,32));
    return Array.from(this.bytes(this.small,32),b=>b.toString(16).padStart(2,'0')).join('');
  }
  dispose(){for(const [p,n] of this.owned)this.free(p,n);this.owned.length=0;this.stream=null;}
}
