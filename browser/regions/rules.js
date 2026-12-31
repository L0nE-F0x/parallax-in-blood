// The Blood rules for a large world, behind plain JavaScript values. Every
// decision and every check happens in regions.wasm; this file moves numbers.
export const LOAD=1,CANCEL=2,PLACE=3,DROP=4,MODEL_LOAD=5,MODEL_DROP=6;
export const NAMES=['tick','loading','arrived','live','placements','used','peak','holes','blocked','starved','spare',
  'loads','drops','cancels','failures','dead','modelsLive','modelsBusy','clear'];

// ground.png as an image that knows where it lies. A chunk behind the header
// says so (tools/ground_map.py), and without one it covers the squares.
export async function groundPicture(bytes){
  const v=new DataView(bytes.buffer??bytes,bytes.byteOffset??0,bytes.byteLength);
  const image=await createImageBitmap(new Blob([bytes],{type:'image/png'}),{premultiplyAlpha:'none',colorSpaceConversion:'none'});
  if(v.byteLength>=57&&v.getUint32(33)===12&&v.getUint32(37)===0x7078506c&&v.getInt32(49)>0)
    image.place=[41,45,49].map(at=>v.getInt32(at)/1000);
  return image;
}
// The exact numbers of an unpremultiplied picture. A 2D canvas would lose the
// colours where alpha is 0, and in ground.png all four mean something.
export function pixels(image){
  const canvas=typeof OffscreenCanvas==='undefined'?document.createElement('canvas'):new OffscreenCanvas(1,1);
  const gl=canvas.getContext('webgl2');
  if(!gl)return null;
  const {width,height}=image,data=new Uint8Array(width*height*4);
  gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,image);
  gl.bindFramebuffer(gl.FRAMEBUFFER,gl.createFramebuffer());
  gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,gl.getParameter(gl.TEXTURE_BINDING_2D),0);
  gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,data);
  const good=!gl.getError();
  gl.getExtension('WEBGL_lose_context')?.loseContext();
  return good?data:null;
}

export const PAINT=32,PICTURES=64;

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
  i16(p,n){return new Int16Array(this.e.memory.buffer,p,n);}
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
    this.fine=!!sight&&!least&&!!this.e.px_region_fine(this.world,sight,memory);
    this.shrink=sight?this.e.px_region_shrink(this.world,sight,memory,least):least;
    this.itemCount=this.cells*this.cellItems;
    this.stream=this.alloc(this.sizes.stream);
    this.items=this.alloc(this.itemCount*this.sizes.item);
    // Visible instances can never outnumber what is resident twice over.
    this.most=Math.min(65536,this.itemCount);
    // Meadows. See regions/meadow.blood.
    this.each=0;
    if(this.e.px_region_lawn){
      this.lawn=this.alloc(this.e.px_region_abi(10));
      this.each=this.e.px_region_lawn(this.world,this.lawn);
      if(this.each){
        this.plantCount=this.each*this.e.px_region_abi(12);
        this.plants=this.alloc(this.plantCount*this.e.px_region_abi(11));
        this.most=Math.min(65536,this.itemCount+this.e.px_region_abi(13));
      }
    }
    // Heights around the camera, 0 for flat land. See regions/relief.blood.
    this.span=this.e.px_region_land?.(this.world)??0;
    if(this.span){this.high=this.alloc(this.span*this.span*2);this.tile=this.alloc(8192);}
    this.scratch=this.alloc(this.most*8);
    this.shown=this.alloc(this.most*this.stride*4);
    this.runs=this.alloc(this.batches*8);
    if(!this.e.px_region_begin(this.stream,this.cells,this.shrink,+this.fine))throw new Error('The world needs room for a region.');
    this.projected=0;
    return this.info;
  }
  // Corner and width of the ground map in metres, see placed().
  pictured(image){
    const {minX,minZ,maxX}=this.info;
    return image?.place??[minX*128-64,minZ*128-64,(maxX-minX+1)*128];
  }
  // The ground map tells the meadows where roads, water and woods are.
  setGround(image){
    if(!this.each||this.mapped===image)return;
    const data=pixels(image);
    if(!data||image.width!==image.height)return;
    this.map=this.alloc(data.length);this.mapSize=data.length;this.mapSide=image.width;
    this.bytes(this.map,data.length).set(data);
    this.mapped=image;
    this.e.px_region_lawn(this.world,this.lawn); // everything grows again
  }
  restart(){
    if(!this.e.px_region_restart(this.stream))throw new Error('Open a world before restarting the stream.');
  }
  get changeRevision(){return this.e.px_region_change_revision(this.stream);}
  // Game saves own the projection. Only the Blood culler consumes it.
  // Reapplying an identical list preserves cached shadows and visibility.
  projectGame(snapshot){
    const count=snapshot===null?0:snapshot?.count;
    this.#projectActors(snapshot?.actors??null);
    if(count===0&&!this.projected)return;
    if(!this.e.px_region_projection)throw new Error('Rebuild regions.wasm to use remove_scenery.');
    const n=count*3;
    if(!Number.isInteger(count)||count<0||count>128||(n&&(!(snapshot.data instanceof Uint32Array)||snapshot.data.length<n)))
      throw new Error('Invalid streamed removal list.');
    if(n){
      if(this.projection?.buffer!==this.e.memory.buffer)this.projection=this.u32(this.small,384);
      for(let i=0;i<n;i++)this.projection[i]=snapshot.data[i];
    }
    const code=this.e.px_region_projection(this.stream,this.world,this.small,n);
    if(code)throw new Error(this.reason(code));
    // Keep the checked identity and rule pairs for optional inspection.
    // Neither Wasm module lends memory beyond its next call.
    if(n){
      this.gameRows??=new Uint32Array(384);
      for(let i=0;i<n;i++)this.gameRows[i]=snapshot.data[i];
    }
    this.projected=count;
  }
  // Things in the squares that the game draws itself or that are gone, one bit each.
  #projectActors(bits){
    if(!bits&&!this.acting)return;
    if(!this.e.px_region_actors)throw new Error('Rebuild regions.wasm to use the streaming system.');
    if(bits)this.u32(this.small,512).set(bits);
    const code=this.e.px_region_actors(this.stream,this.world,this.small,bits?512:0);
    if(code)throw new Error(this.reason(code));
    this.acting=!!bits;
  }
  gameRemoval(id){
    for(let i=0;i<this.projected*3;i+=3)if(this.gameRows[i+1]===id){
      const key=this.gameRows[i],rule=this.gameRows[i+2];
      // 64: an earlier level that shares this world removed it.
      return {square:[key%64-32,(key>>6)-32],rule:rule<64?rule:null};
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
  modelReady(slot,kib=0){return this.e.px_region_model_ready(this.stream,slot,kib)===1;}
  modelLost(slot){return this.e.px_region_model_lost(this.stream,this.world,slot)===1;}
  // Check a region's bytes and decode them into its cell.
  place(row,cell,data){
    const at=this.items+cell*this.cellItems*this.sizes.item;
    const code=this.lend(data,(p,n)=>this.e.px_region_read(this.world,row,p,n,at,this.cellItems));
    this.e.px_region_placed(this.stream,this.world,row,code);
    return code;
  }
  // The heights in a region's bytes, 64 by 64 for the GPU. Without bytes the region is flat.
  relief(row,data){
    if(!this.lend(data??new Uint8Array(),(p,n)=>this.e.px_region_relief(this.world,row,p,n,this.high,this.span*this.span,this.tile,4096)))return null;
    return this.i16(this.tile,4096);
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
    if(this.each&&!c.disc){
      this.f64(this.small,5).set([...this.pictured(this.mapped),c.eye[0],c.eye[2]]);
      this.e.px_region_sprout(this.lawn,this.stream,this.world,this.items,this.itemCount,this.map??16,this.map?this.mapSize:0,this.mapSide??0,
        this.small,5,this.high??16,this.span*this.span,this.plants,this.plantCount);
    }
    const n=this.each?this.e.px_region_cull_all(this.stream,this.world,this.items,this.itemCount,this.lawn,this.plants,this.plantCount,
      this.camera(c),19,this.scratch,this.most*2,this.shown,this.most*this.stride,this.runs,this.batches*2)
      :this.e.px_region_cull(this.stream,this.world,this.items,this.itemCount,this.camera(c),19,this.scratch,this.most*2,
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
  setSway(slot,percent){return this.e.px_region_sway(this.world,slot,percent)===1;}
  setMatter(slot,words){
    if(!words)return;
    this.matterWords??=words.length;
    this.matter??=this.alloc(this.info.slots*words.length*4);
    this.u32(this.matter+slot*words.length*4,words.length).set(words);
  }
  // Before cull: what covers the camera goes out of the way. hero is the place
  // of the player and their height, 0 to keep everything.
  cover(c,hero,tick){
    if(!this.matter||!hero.every(Number.isFinite))return;
    const ticks=tick>=(this.looked??0)?tick-(this.looked??0):1200;this.looked=tick;
    const at=this.camera(c);
    this.f64(at+160,4).set(hero);
    this.e.px_region_cover(this.stream,this.world,this.items,this.itemCount,this.matter,this.info.slots*this.matterWords,at,19,at+160,4,ticks);
  }
  cascades(c,sun,map){
    const p=this.camera(c),q=this.small+256,out=this.small+512;
    this.f64(q,3).set(sun);
    this.e.px_region_cascades(p,19,q,3,map,this.high??16,this.span*this.span,out,32);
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
  // paints has a row of PAINT numbers for each material, see regions/simplify.blood.
  // images[material*4+kind] is a picture as it lies in the file, or empty.
  model(slot,glb){
    return this.lend(glb,(p,n)=>{
      const info=this.small,paints=this.small+1024,words=13+PICTURES*2;
      const call=(v,vn,i,ni,b,bn)=>this.e.px_region_model(this.world,slot,p,n,v,vn,i,ni,b,bn,paints,PAINT*16,info,words);
      let code=call(16,0,16,0,16,0);
      if(code===2)throw new Error(`Model ${slot} changed since the world was indexed.`);
      if(code!==1)throw new Error(`Model ${slot} is not a supported GLB.`);
      const a=this.u32(info,words).slice();
      const at=Array.from({length:a[12]*4},(_,k)=>[a[13+k*2],a[14+k*2]]);
      const floats=a[8]+a[9],count=a[10]+a[11],bytes=at.reduce((sum,[,size])=>sum+size,1);
      const v=this.alloc(floats*4,false),i=this.alloc(count*4,false),b=this.alloc(bytes,false);
      try{
        code=call(v,floats,i,count,b,bytes);
        if(code!==1)throw new Error(`Model ${slot} could not be decoded.`);
        const meshes=[0,1,2].map(k=>({vertices:this.f32(v+a[k*4]*4,a[k*4+1]).slice(),indices:this.u32(i+a[k*4+2]*4,a[k*4+3]).slice()}));
        // Where its leaves are, see regions/veil.blood. Read from the full mesh, all materials.
        const cells=this.e.px_region_matter(this.world,slot,16,0,16,0,16,0),m=this.alloc(cells*4,false);
        this.e.px_region_matter(this.world,slot,v+a[0]*4,a[1],i+a[2]*4,a[3],m,cells);
        const matter=this.u32(m,cells).slice();this.free(m,cells*4);
        const images=at.map(([first,size])=>this.bytes(b+first,size).slice());
        return {meshes,images,matter,paints:this.f32(paints,a[12]*PAINT).slice()};
      }finally{this.free(v,floats*4);this.free(i,count*4);this.free(b,bytes);}
    });
  }
  // Factors for the alpha of the smaller copies of a picture with holes, or null.
  coverage(alpha,width,height,solid){
    return this.lend(alpha,(p,n)=>this.e.px_region_coverage(p,n,width,height,solid,this.small,12)?this.f32(this.small,12).slice():null);
  }
  hash(data){
    this.lend(data,(p,n)=>this.e.px_region_hash(p,n,this.small,32));
    return Array.from(this.bytes(this.small,32),b=>b.toString(16).padStart(2,'0')).join('');
  }
  dispose(){for(const [p,n] of this.owned)this.free(p,n);this.owned.length=0;this.stream=null;}
}
