// Streams a large world and draws it with WebGL 2. GPURegionLayer replaces the
// graphics resources and draw calls while sharing streaming and Blood visibility.
import {swayOf,WIND_STEPS} from './sway.js';
import shader from './shader.js';
import {soilUnits,soilRows} from '../play/soils.js';
import {PAINT,LOAD,CANCEL,PLACE,DROP,MODEL_LOAD,MODEL_DROP} from './rules.js';
// How far from the camera a thing can stand and still shade the near tile. regions/view.blood explains it.
const NEAR_CASTERS=206;
const HEAD='#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2DShadow;\n#define WEB\n#define STAGE_';
const PAIRS={object:['OBJECT_VERT','OBJECT_FRAG'],depth:['DEPTH_VERT','DEPTH_FRAG'],leaves:['CUT_VERT','CUT_FRAG'],ground:['GROUND_VERT','GROUND_FRAG'],sky:['SKY_VERT','SKY_FRAG']};
// Land with a shape, and its shadow. Only a world that has hills builds them.
const HILLY={hilly:['GROUND_VERT\n#define HILLS','GROUND_FRAG\n#define HILLS'],rise:['GROUND_VERT\n#define HILLS\n#define SHADE','DEPTH_FRAG']};
// Blood emits ten words together. Camera motion often changes a fade
// without changing the transform, so keep the two streams adjacent in
// one buffer, with the second starting after the transform capacity.
// The ground with streams and ponds, see the section bed of look.glsl. Built with the first of them.
const HOLLOW={hollow:['GROUND_VERT','GROUND_FRAG\n#define BEDS']};
// Both together. The land throws no shadow into its hollows.
const DALE={dale:['GROUND_VERT\n#define HILLS','GROUND_FRAG\n#define HILLS\n#define BEDS'],sink:['GROUND_VERT\n#define HILLS\n#define SHADE','RISE_FRAG\n#define BEDS']};
const early=new WeakMap();
export const LODS=3,TRANSFORM=32,MOOD=8,STRIDE=TRANSFORM+MOOD;
const MAX_ROWS=65536,MAX_SPANS=8;
// Like regions.MAX_BUILDS. A canceled decoder still occupies a slot until
// its worker acknowledges cancellation or hands back a late answer.
const DECODERS=12;
// Same Frame as play/programs.js. In the standalone viewer all 16 lamps
// and their count stay zero.
export const FRAME_FLOATS=128+16*12+4;
// look.glsl's rows 1 to 9 for a clear day on a meadow, as px_look gives them for the
// colours in regions_run.blood, without mist.
const DAY=[-.4988,.7674,.4029,.7568,.9184,.8364,.697,1,.4062,.5041,.65,0,.1651,.1957,.136,0,.6939,.8632,1,20.55,
  .0782,.3278,.7454,.35,.0356,.7454,.6308,2,.1095,.2747,.0595,640,0,0,0,0];

// The materials of a model: factors, pictures and the indices in each copy.
export function paintsOf(rows,maps){
  const out=[],next=Array(LODS).fill(0);
  for(let at=0;at<rows.length;at+=PAINT){
    const f=rows.subarray(at,at+PAINT),map=k=>f[11+k]<0?null:maps[f[11+k]];
    const count=Array.from(f.subarray(15,15+LODS)),first=[...next];
    count.forEach((n,i)=>{next[i]+=n;});
    out.push({count,first,maps:[0,1,2,3].map(map),
      tint:f.slice(0,4),gloss:[f[4],f[5],f[7],map(1)?f[6]:0],glow:[f[8],f[9],f[10],map(3)?1:0],holes:f[18]>0,cover:f.slice(20,32)});
  }
  return out;
}

// What to draw for a batch: draws[pass][copy] lists {first,count,paint}. Pass 0
// is the picture. In pass 1, the shadows, only leaves need their material. The
// others come first, and neighbours go at once.
export function drawsOf({paints}){
  const copies=Array.from({length:LODS},(_,i)=>i);
  return [
    copies.map(i=>paints.filter(m=>m.count[i]).map(m=>({first:m.first[i],count:m.count[i],paint:m}))),
    copies.map(i=>{
      const solid=[],leaves=[];
      for(const m of paints)if(m.count[i]){
        const last=solid.at(-1);
        if(m.holes)leaves.push({first:m.first[i],count:m.count[i],paint:m});
        else if(last&&last.first+last.count===m.first[i])last.count+=m.count[i];
        else solid.push({first:m.first[i],count:m.count[i],paint:null});
      }
      return [...solid,...leaves];
    })
  ];
}

export class RegionLayer {
  constructor(gl,rules,source,{low=false,ground=0,sight=640,memory=262144,all=false,cinematic=false}={}){
    this.cinematic=cinematic;
    Object.assign(this,{gl,rules,source,low,ground,sight,memory,all});
    this.sun=[0,1,0];
    // The wind: its strength, what the scene decides about models, and who has leaves.
    this.wind=1;this.gale=[0,0];this.sways=[];this.leafy=[];this.blows=false;
    this.detail=low?150:220;
    this.waiting=new Map();this.tickets=new Map();this.modelTickets=new Map();this.uploads=[];
    this.pending=[];this.decoding=0;
    this.ticket=1;this.problem='';this.lost=false;this.shown=0;this.drawn=false;this.last=0;
    this.stats={draws:0,triangles:0,visible:0,bytes:0,step:0,upload:0,cull:0,
      instanceBytes:0,instanceFullBytes:0,instanceWrites:0,instanceCacheBytes:0};
    this.instances=[null,null]; // visible and shadow culls reuse the same Wasm memory
    this.source.bind(rules.rows);
    this.build();
  }
  // Compile everything before asking for a result, so drivers can work in parallel.
  static begin(gl,pairs,cinematic){
    const compile=(kind,name)=>{
      const id=gl.createShader(kind);
      gl.shaderSource(id,HEAD+name+(cinematic?'\n':'\n#define CLASSIC\n')+shader);gl.compileShader(id);
      return id;
    };
    return Object.entries(pairs).map(([name,[v,f]])=>{
      const id=gl.createProgram(),parts=[compile(gl.VERTEX_SHADER,v),compile(gl.FRAGMENT_SHADER,f)];
      for(const p of parts)gl.attachShader(id,p);
      gl.linkProgram(id);
      return {name,id,parts};
    });
  }
  // The same before there is a layer, while the models of the game arrive.
  static warm(gl,cinematic=false){early.set(gl,{cinematic,made:RegionLayer.begin(gl,PAIRS,cinematic)});}
  link(pairs){
    const gl=this.gl,ready=pairs===PAIRS&&early.get(gl);
    if(ready)early.delete(gl);
    const made=ready&&ready.cinematic===this.cinematic?ready.made:RegionLayer.begin(gl,pairs,this.cinematic);
    for(const {name,id,parts} of made){
      if(!gl.getProgramParameter(id,gl.LINK_STATUS)&&!gl.isContextLost()){
        const log=parts.map(p=>gl.getShaderInfoLog(p)).concat(gl.getProgramInfoLog(id)).filter(Boolean).join('\n');
        throw new Error(`The ${name} program did not build.\n${log}`);
      }
      const u={};
      for(const key of ['light','rays','eye','land','hills','landLights[0]','tint','gloss','glow','cut','cover[0]','beds[0]','gale','soils[0]','soilColour','soilRelief','soilMatter'])u[key]=gl.getUniformLocation(id,key);
      const block=gl.getUniformBlockIndex(id,'Frame');
      if(block!==gl.INVALID_INDEX)gl.uniformBlockBinding(id,block,0);
      const shades=gl.getUniformBlockIndex(id,'Shades');
      if(shades!==gl.INVALID_INDEX)gl.uniformBlockBinding(id,shades,1);
      gl.useProgram(id);
      // Units 1 and 2 belong to the game, see play/stage.js.
      for(const [sampler,unit] of [['albedoMap',0],['shadowMap',1],['surfaceMap',3],['landShadow',4],['groundMap',5],['glowMap',8],['reliefMap',6],['heightMap',9],['lampDepth',10]]){
        const at=gl.getUniformLocation(id,sampler);if(at)gl.uniform1i(at,unit);
      }
      soilUnits(gl,u);
      this.programs[name]={id,u};
      for(const p of parts)gl.deleteShader(p);
    }
    gl.useProgram(null);
  }
  build(){
    const gl=this.gl;
    this.programs={};
    this.link(PAIRS);
    this.white=this.solid([255,255,255,255]);
    this.map=this.solid([0,128,0,20]);
    this.land=[0,0,1,this.ground];
    this.empty=gl.createVertexArray();
    this.buildRelief();
    this.buffers=[gl.createBuffer(),gl.createBuffer()];
    this.kinds=[];
    this.side=this.low?1024:2048;
    this.aniso=this.gl.getExtension('EXT_texture_filter_anisotropic');
    if(gl.getParameter(gl.MAX_TEXTURE_SIZE)<this.side*2)this.side=1024;
    this.depth=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,this.depth);
    gl.texStorage2D(gl.TEXTURE_2D,1,gl.DEPTH_COMPONENT24,this.side*2,this.side);
    for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL]])gl.texParameteri(gl.TEXTURE_2D,k,v);
    this.target=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,this.depth,0);
    gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.bindTexture(gl.TEXTURE_2D,null);
    this.stats.bytes=this.side*this.side*8;
    this.lights=null;this.settled='';this.camera=null;this.block=null;
    if(this.image)this.setGround(this.image);
  }
  // One texel for each line of heights, wrapped around every 2048 m.
  buildRelief(){
    const gl=this.gl,n=this.rules.span;
    this.risen=new Set();
    if(!n)return;
    this.link(HILLY);
    this.heights=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,this.heights);
    gl.texStorage2D(gl.TEXTURE_2D,1,gl.R16I,n,n);
    for(const k of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,k,gl.NEAREST);
    gl.bindTexture(gl.TEXTURE_2D,null);
    this.stats.bytes+=n*n*2;
  }
  // Is any land with a shape here? A flat world never pays for it.
  get hilly(){return this.risen?.size>0;}
  relief(row,data){
    if(!this.rules.span||!data&&!this.risen.has(row))return;
    const tile=this.rules.relief(row,data);
    if(!tile)return;
    if(data&&tile.some(h=>h))this.risen.add(row);else this.risen.delete(row);
    this.sendRelief(this.rules.rows[row].rx+64&15,this.rules.rows[row].rz+64&15,tile);
  }
  sendRelief(x,z,tile){
    const gl=this.gl;
    gl.bindTexture(gl.TEXTURE_2D,this.heights);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT,2);
    gl.texSubImage2D(gl.TEXTURE_2D,0,x*64,z*64,64,64,gl.RED_INTEGER,gl.SHORT,tile);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT,4);
    gl.bindTexture(gl.TEXTURE_2D,null);
  }
  // Cells in an eighth of a ring's half, see GROUND_VERT.
  get blocks(){return this.low?16:32;}
  // Vertices and instances of the land.
  get swath(){return [2*(this.blocks+1),52*this.blocks];}
  around(){return [this.camera.eye[0],this.camera.eye[2],this.blocks,1];}
  swell(u){
    const gl=this.gl,b=this.blocks;
    gl.uniform4f(u.hills,...this.around());
    gl.activeTexture(gl.TEXTURE9);gl.bindTexture(gl.TEXTURE_2D,this.heights);gl.activeTexture(gl.TEXTURE0);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,...this.swath);
    this.stats.draws++;this.stats.triangles+=104*b*b;
  }
  solid(rgba){
    const gl=this.gl,id=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,id);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(rgba));
    return id;
  }
  // One small picture of roads, water and woods covers the whole world.
  setGround(image){
    const gl=this.gl;
    this.image=image;this.rules.setGround(image);
    gl.deleteTexture(this.map);
    this.map=this.picture(image,false,false);
    this.land=[...this.rules.pictured(image),this.ground];
  }
  picture(image,srgb,repeat){
    const gl=this.gl,id=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,id);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL,gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D,0,srgb?gl.SRGB8_ALPHA8:gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
    for(const axis of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,axis,repeat?gl.REPEAT:gl.CLAMP_TO_EDGE);
    if(repeat&&this.aniso&&!this.low)gl.texParameterf(gl.TEXTURE_2D,this.aniso.TEXTURE_MAX_ANISOTROPY_EXT,4);
    this.stats.bytes+=image.width*image.height*16/3|0;
    return id;
  }

  // One step of streaming. view: x, z, vx, vz in metres and metres per second.
  update(view){
    if(this.lost)return true;
    const begin=performance.now(),{rules}=this;
    const commands=rules.step({sight:this.sight,memory:this.memory,all:this.all,...view});
    if(!commands){this.problem=rules.problem;return false;}
    for(const [kind,at,cell] of commands){
      if(kind===LOAD)this.read(at);
      else if(kind===CANCEL){this.tickets.delete(at);this.source.cancel(at);}
      else if(kind===DROP)this.tickets.delete(at),this.waiting.delete(at),this.relief(at,null);
      else if(kind===PLACE){
        this.relief(at,this.waiting.get(at));
        const code=rules.place(at,cell,this.waiting.get(at));
        if(!code)this.heard?.(at,this.waiting.get(at));
        this.waiting.delete(at);
        if(code)this.problem=`Region ${rules.rows[at].rx}, ${rules.rows[at].rz}: ${rules.reason(code)}`;
      }else if(kind===MODEL_LOAD)this.fetchModel(at);
      else if(kind===MODEL_DROP)this.dropModel(at);
    }
    this.count=rules.counters();
    this.shown=rules.haze(this.drawn?this.shown:0,this.sight,(begin-this.last)/1000);
    this.last=begin;
    const placed=performance.now();
    this.stats.step=placed-begin;
    while(this.uploads.length){
      this.upload();
      if((performance.now()-placed)*1000>=this.count.spare)break;
    }
    this.stats.upload=performance.now()-placed;
    return true;
  }
  read(row){
    const ticket=this.ticket++;
    this.tickets.set(row,ticket);
    this.source.region(row).then(data=>{
      if(this.tickets.get(row)!==ticket)return;
      this.tickets.delete(row);
      if(this.rules.arrive(row))this.waiting.set(row,data);
    },error=>{
      if(this.tickets.get(row)!==ticket)return;
      this.tickets.delete(row);
      this.problem=error.message;
      this.rules.lost(row);
    });
  }
  look(){return {shrink:this.rules.shrink,relief:!this.low,most:this.rules.fine?2048:1024,sharp:!!this.sharp};}
  // The real pictures of the models that came with small ones, one model after
  // the other. Models that come from now on have theirs at once.
  async sharpen(){
    if(this.sharp)return 0;
    this.sharp=true;
    let missing=0;
    const rows=this.source.manifest.models.flatMap((m,slot)=>m?.sharp?[{slot,bytes:m.sharp.reduce((n,p)=>n+p.bytes,0)}]:[]);
    for(const {slot} of rows.sort((a,b)=>a.bytes-b.bytes)){
      const k=this.kinds[slot];
      // What is not here yet, or on its way with small pictures, has its turn below.
      if(!k&&!this.modelTickets.has(slot)&&!this.uploads.some(u=>u.slot===slot))continue;
      try{
        const model=await this.source.model(slot,this.look());
        while(!this.lost&&this.uploads.some(u=>u.slot===slot))await new Promise(done=>requestAnimationFrame(done));
        this.swap(slot,model);
      }catch(error){missing++;console.warn('A sharp picture of the scenery did not come. '+error.message);}
    }
    return missing;
  }
  swap(slot,{images,paints}){
    const k=this.kinds[slot];
    if(this.lost||!k?.ready||k.sharp){for(const image of images)image?.close();return;}
    const before=this.stats.bytes,{maps,uniform}=k;
    k.maps=images.map((image,which)=>{
      const map=image&&this.picture(image,which%4===0||which%4===3,true);
      image?.close();return map;
    });
    k.paints=paintsOf(paints,k.maps);k.draws=drawsOf(k);
    this.prepareMaterial?.(k);
    k.bytes+=this.stats.bytes-before;
    this.retire(maps,uniform);
    // The shadows of leaves come from the new pictures.
    this.castRevision=undefined;this.settled='';k.sharp=true;
  }
  retire(maps){for(const m of maps)if(m)this.gl.deleteTexture(m);}
  fetchModel(slot){
    this.modelTickets.set(slot,new AbortController());
    this.pending.push(slot);
    this.dispatch();
  }
  dispatch(){
    while(this.decoding<DECODERS&&this.pending.length){
      const slot=this.pending.shift(),ticket=this.modelTickets.get(slot);
      this.decoding++;
      const look=this.look();
      this.source.model(slot,look,ticket.signal).then(model=>{
        if(this.modelTickets.get(slot)!==ticket){for(const i of model.images)i?.close();return;}
        this.modelTickets.delete(slot);
        this.uploads.push({slot,part:0,sharp:!!look.sharp,...model});
      },error=>{
        if(this.modelTickets.get(slot)!==ticket)return;
        this.modelTickets.delete(slot);
        this.problem=error.message;
        this.rules.modelLost(slot);
      }).finally(()=>{this.decoding--;this.dispatch();});
    }
  }
  dropModel(slot){
    this.modelTickets.get(slot)?.abort();
    this.modelTickets.delete(slot);
    this.pending=this.pending.filter(at=>at!==slot);
    this.uploads=this.uploads.filter(u=>{
      if(u.slot!==slot)return true;
      for(const image of u.images)image?.close();
      return false;
    });
    this.release(slot);
  }
  // rows: [slot, percent] of the scene, see play/sway.blood.
  setSways(rows){this.sways=rows;this.bend();}
  bend(){
    this.blows=false;
    for(let i=0;i<this.rules.info.slots;i++){
      const percent=swayOf(this.sways,i,this.leafy[i]);
      this.rules.setSway(i,percent);
      if(percent)this.blows=true;
    }
  }
  kind(slot){return this.kinds[slot]??={parts:[],maps:[],paints:[],bytes:0,ready:false};}
  // Three meshes and then the pictures, one piece at a time.
  upload(){
    const u=this.uploads[0],k=this.kind(u.slot),before=this.stats.bytes;
    while(u.part>=LODS&&u.part<LODS+u.images.length&&!u.images[u.part-LODS])u.part++;
    if(u.part<LODS){
      const {vertices,indices}=u.meshes[u.part];
      k.parts.push(this.mesh(vertices,indices));
      this.stats.bytes+=vertices.byteLength+indices.byteLength;
    }else if(u.part<LODS+u.images.length){
      const which=u.part-LODS,image=u.images[which];
      k.maps[which]=this.picture(image,which%4===0||which%4===3,true);image.close();u.images[which]=null;
    }
    k.bytes+=this.stats.bytes-before;
    if(++u.part<LODS+u.images.length)return;
    k.paints=paintsOf(u.paints,k.maps);
    k.draws=drawsOf(k);
    this.rules.setMatter(u.slot,u.matter);
    this.leafy[u.slot]=!!u.leafy;this.bend();
    this.prepareMaterial?.(k);
    k.ready=true;k.sharp=u.sharp;
    this.uploads.shift();
    // The rules keep room for the real pictures from the start.
    const {most,shrink}=this.look(),later=u.sharp?0:(this.source.manifest.models[u.slot]?.sharp??[]).reduce((n,p)=>n+Math.min(most*most,p.width*p.height/4**shrink)*16/3,0);
    this.rules.modelReady(u.slot,Math.ceil((k.bytes+later)/1024));
  }
  mesh(vertices,indices){
    const gl=this.gl,array=gl.createVertexArray(),v=gl.createBuffer(),e=gl.createBuffer();
    gl.bindVertexArray(array);
    gl.bindBuffer(gl.ARRAY_BUFFER,v);gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,e);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
    [[3,0],[3,12],[2,24]].forEach(([n,at],i)=>{gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,n,gl.FLOAT,false,32,at);});
    for(const i of [3,4,5]){gl.enableVertexAttribArray(i);gl.vertexAttribDivisor(i,1);}
    gl.bindVertexArray(null);
    return {array,buffers:[v,e],count:indices.length};
  }
  release(slot){
    const gl=this.gl,k=this.kinds[slot];
    if(!k)return;
    for(const p of k.parts){gl.deleteVertexArray(p.array);for(const b of p.buffers)gl.deleteBuffer(b);}
    for(const m of k.maps)if(m)gl.deleteTexture(m);
    this.stats.bytes-=k.bytes;
    delete this.kinds[slot];
  }

  // Draws into the bound framebuffer, alone and in the light of a clear day. port
  // is its viewport; without it the driver is asked, which can stall.
  draw(view,projection,seconds=0,port=null){
    if(this.lost||!this.count)return;
    const gl=this.gl,f=this.frame??=new Float32Array(FRAME_FLOATS),eye=this.eyeOf(view);
    for(let c=0;c<4;c++)for(let r=0;r<4;r++){let v=0;for(let i=0;i<4;i++)v+=projection[i*4+r]*view[c*4+i];f[c*4+r]=v;}
    // Nothing of a game is here, so its shadow map lies far away.
    f.fill(0,16,32);f[28]=f[29]=f[30]=5;f[31]=1;
    f.set(eye,32);f[35]=seconds;f.set(DAY,36);f[67]=Math.max(64,this.shown);
    f.set([eye[0],0,eye[2],0,1e6,0,0,0],72);f[111]=.75;
    this.block??=gl.createBuffer();
    gl.bindBuffer(gl.UNIFORM_BUFFER,this.block);gl.bufferData(gl.UNIFORM_BUFFER,f,gl.STREAM_DRAW);
    gl.bindBufferBase(gl.UNIFORM_BUFFER,0,this.block);
    gl.disable(gl.BLEND);gl.disable(gl.CULL_FACE);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(true);
    this.cast(view,projection,f,port);
    this.bind();this.paint();
    gl.depthFunc(gl.LESS);gl.depthMask(true);
    gl.bindVertexArray(null);gl.bindBuffer(gl.ARRAY_BUFFER,null);gl.useProgram(null);
    for(const unit of [9,8,6,5,4,3,0]){gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,null);}
  }
  eyeOf(m){return [0,1,2].map(i=>-(m[12]*m[i*4]+m[13]*m[i*4+1]+m[14]*m[i*4+2]));}
  // Share exactly one camera, shadow cache policy and culling path on both APIs.
  prepare(m,projection,frame,target){
    const eye=this.eyeOf(m),begin=performance.now(),tanX=1/projection[0],tanY=1/projection[5];
    this.stats.draws=this.stats.triangles=0;
    this.stats.instanceBytes=this.stats.instanceFullBytes=this.stats.instanceWrites=0;
    if(this.lost||!this.count)return;
    for(let i=0;i<3;i++)this.sun[i]=frame[36+i];
    this.gale=[frame[35],this.wind];
    // The rules measure from the camera, the haze from what it looks at.
    const away=Math.hypot(eye[0]-frame[72],eye[2]-frame[74]);
    const c=this.camera={eye,right:[m[0],m[4],m[8]],up:[m[1],m[5],m[9]],forward:[-m[2],-m[6],-m[10]],tanX,tanY,
      sight:this.shown+away,detail:this.detail*.59/tanY,ground:this.ground,coarse:this.low?1:0};
    this.drawn=true;
    this.shadows(c,target);
    if(this.lost)return;
    // Rows 11 and 18 of a game say where its player stands and for whom things open.
    this.rules.cover(c,[frame[76],frame[77],frame[78],frame[107]],this.tick??0);
    const shown=this.rules.cull(c);
    this.runs=shown.runs.slice();this.stats.visible=shown.count;
    this.writeInstances(0,shown.data);
    this.drawnCount=this.count;this.drawnRevision=this.rules.changeRevision;
    this.stats.cull=performance.now()-begin;
  }
  // A picture has three steps, so that a game can draw its own things between them.
  // First the shadows of the scenery, and what this camera sees.
  cast(view,projection,frame,port=null){
    if(!this.lost&&this.count)this.gl.disable(this.gl.CULL_FACE);
    this.prepare(view,projection,frame,port);
  }
  // The WebGL store grows with the visible set. The WebGPU store already
  // has room for the maximum set. Only count payload writes as uploads.
  reserveInstances(which,bytes,previous){
    const gl=this.gl;
    gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER,this.buffers[which]);
    gl.bufferData(gl.ARRAY_BUFFER,bytes,gl.DYNAMIC_DRAW);
    // WebGL can refuse storage without throwing. Check only on growth.
    // A context loss must reach the normal stop/restore path, not the
    // fatal game-error screen, even before the browser dispatches its event.
    const size=gl.getBufferParameter(gl.ARRAY_BUFFER,gl.BUFFER_SIZE);
    if(size!==bytes){
      if(gl.isContextLost()){this.contextLost();return;}
      throw new Error(`WebGL could not allocate ${bytes} bytes for region instances (got ${size}). Reduce the viewing distance.`);
    }
    this.stats.bytes+=bytes-previous;
  }
  sendInstances(which,words,first,n){
    const gl=this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER,this.buffers[which]);
    gl.bufferSubData(gl.ARRAY_BUFFER,first*4,words,first,n);
  }
  span(which,words,first,end){
    this.sendInstances(which,words,first,end-first);
    this.stats.instanceBytes+=(end-first)*4;
    this.stats.instanceWrites++;
  }
  writeInstances(which,data){
    if(this.lost)return;
    const count=data.byteLength/STRIDE,limit=Math.min(MAX_ROWS,this.rules.most);
    if(!Number.isInteger(count)||!Number.isInteger(limit)||count>limit)
      throw new Error('Region instance list exceeds its culling budget.');
    if(!count)return;
    this.stats.instanceFullBytes+=data.byteLength;
    let cache=this.instances[which];
    if(!cache||cache.capacity<count){
      const previous=cache?.words.byteLength??0;
      const capacity=Math.min(limit,Math.max(64,2**Math.ceil(Math.log2(count))));
      const words=new Uint32Array(capacity*STRIDE/4);
      // A failed bufferData may also invalidate the old store. Even a
      // smaller set needs a fresh reservation before reusing those rows.
      if(cache)cache.capacity=cache.valid=0;
      this.reserveInstances(which,words.byteLength,previous);
      if(this.lost)return;
      this.stats.instanceCacheBytes+=words.byteLength-previous;
      cache=this.instances[which]={words,capacity,valid:0};
    }
    // Compare the actual 32-bit words, including signed zeros. The view
    // expires on the next cull. Only retain the owned mirror (<=5 MiB total).
    const input=new Uint32Array(data.buffer,data.byteOffset,data.byteLength/4);
    const {words,valid}=cache,mood=cache.capacity*TRANSFORM/4;
    cache.valid=0; // a failed write must force a full refresh on retry
    let first=-1,end=0,spans=0,low=-1,high=0;
    for(let row=0,a=0,b=0,m=mood;row<count;row++,a+=10,b+=8,m+=2){
      if(row>=valid||input[a+8]!==words[m]||input[a+9]!==words[m+1]){
        if(low<0)low=m;
        high=m+2;
        words[m]=input[a+8];words[m+1]=input[a+9];
      }
      if(row<valid&&input[a]===words[b]&&input[a+1]===words[b+1]&&
         input[a+2]===words[b+2]&&input[a+3]===words[b+3]&&
         input[a+4]===words[b+4]&&input[a+5]===words[b+5]&&
         input[a+6]===words[b+6]&&input[a+7]===words[b+7])continue;
      // Coalesce gaps up to 256 bytes. After seven spans include the
      // remaining changes in one write, even with alternating dirty rows.
      if(first<0)first=b;
      else if(b-end>64&&spans<MAX_SPANS-1){
        this.span(which,words,first,end);
        spans++;
        first=b;
      }
      end=b+8;
      for(let k=0;k<8;k++)words[b+k]=input[a+k];
    }
    if(first>=0)this.span(which,words,first,end);
    if(low>=0)this.span(which,words,low,high);
    // Shrinking the draw list leaves the tail intact on both sides.
    cache.valid=Math.max(valid,count);
  }
  // Then the pictures that the game's own things need as well: units 4 and 5.
  bind(){
    const gl=this.gl;
    gl.activeTexture(gl.TEXTURE4);gl.bindTexture(gl.TEXTURE_2D,this.depth);
    gl.activeTexture(gl.TEXTURE5);gl.bindTexture(gl.TEXTURE_2D,this.map);
    if(this.hilly){gl.activeTexture(gl.TEXTURE9);gl.bindTexture(gl.TEXTURE_2D,this.heights);}
    gl.activeTexture(gl.TEXTURE0);
  }
  // Programs for streams are made with the first of them.
  dig(){if(this.beds&&!this.programs.hollow)this.link(this.rules.span?{...HOLLOW,...DALE}:HOLLOW);}
  // The same ground with pictures of the creator, also made with the first of them.
  own(name){
    const own=name+'Own';
    if(!this.programs[own]){
      const [v,f]={...PAIRS,...HILLY,...HOLLOW,...DALE}[name];
      this.link({[own]:[v,f+'\n#define SOILS']});
    }
    return own;
  }
  // At last scenery, ground and sky, with the depth test on and nothing culled.
  paint(){
    if(this.lost||!this.camera)return;
    const gl=this.gl,{eye,right,up,forward,tanX,tanY}=this.camera;
    this.use('object',eye);
    this.batches(this.runs,0,this.programs.object.u);
    gl.bindVertexArray(this.empty);
    this.dig();
    const name=this.hilly?this.beds?'dale':'hilly':this.beds?'hollow':'ground',floor=this.use(this.soils?this.own(name):name,eye);
    soilRows(gl,floor,this.soils);
    if(this.beds)gl.uniform4fv(floor['beds[0]'],this.beds);
    if(this.hilly)this.swell(floor);else gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    const sky=this.use('sky',eye);
    gl.uniformMatrix3fv(sky.rays,false,[...right.map(v=>v*tanX),...up.map(v=>v*tanY),...forward]);
    gl.drawArrays(gl.TRIANGLES,0,3);
  }
  use(name,eye,light,gale=this.gale){
    const gl=this.gl,{id,u}=this.programs[name];
    gl.useProgram(id);
    if(u.eye)gl.uniform3fv(u.eye,eye);
    if(u.land)gl.uniform4fv(u.land,this.land);
    if(u.gale)gl.uniform2f(u.gale,...gale);
    if(u.light)gl.uniformMatrix4fv(u.light,false,light);
    if(u['landLights[0]']&&this.lights)gl.uniformMatrix4fv(u['landLights[0]'],false,this.lights);
    return u;
  }
  // Drawn again only when the light moved a step or something loaded, and on
  // phones not more often than every fourth frame. The old map stays correct
  // with the old matrices.
  shadows(c,target){
    const revision=this.rules.changeRevision;
    if(this.low&&this.lights&&this.castRevision===revision&&this.age++<3)return;
    const lights=this.rules.cascades(c,this.sun,this.side),s=this.count;
    const settled=s?`${s.loads},${s.drops},${s.live},${s.modelsLive}`:'';
    // The wind moves the shadows of trees nearby, some steps in a second.
    const breath=Math.floor(this.gale[0]*WIND_STEPS),blown=!this.low&&this.blows&&this.wind>0&&breath!==this.breath;
    if(!blown&&this.lights&&this.castRevision===revision&&settled===this.settled&&lights.every((v,i)=>v===this.lights[i]))return;
    // Only the tile that moved, and never both in one frame unless what stands
    // there changed. The other keeps its old matrix. As region_show does.
    const old=this.lights,moved=i=>!old||lights.subarray(i*16,i*16+16).some((v,j)=>v!==old[i*16+j]);
    let tiles=3;
    if(old&&this.castRevision===revision&&settled===this.settled){
      tiles=(moved(0)?1:0)|(moved(1)?2:0);
      if(tiles===3)tiles=this.tile===1?2:1;
      tiles||=1;
      for(let i=0;i<2;i++)if(!(tiles&1<<i))lights.set(old.subarray(i*16,i*16+16),i*16);
    }
    // A partial draw can have cleared either tile. Do not let a retry
    // accept the old map or throttle the new one on the low tier.
    this.lights=null;
    if(tiles&1)this.breath=breath;
    // Haze can still be opening when the last region arrives. Match
    // region_show and include the casters that will be visible afterwards.
    const cast=this.rules.cull({...c,sight:Math.min(this.sight,tiles===1?NEAR_CASTERS:420),detail:c.detail*.5,disc:true,coarse:1}),runs=cast.runs.slice();
    this.writeInstances(1,cast.data);
    if(this.lost)return;
    this.drawShadows(target,runs,lights,cast.count,tiles);
    if(this.lost)return;
    this.castRevision=revision;
    this.lights=lights;this.settled=settled;this.tile=tiles;this.age=0;
  }
  drawShadows(port,runs,lights,_,tiles=3){
    const gl=this.gl;
    const target=gl.getParameter(gl.FRAMEBUFFER_BINDING);port??=gl.getParameter(gl.VIEWPORT)??[0,0,1,1];
    gl.activeTexture(gl.TEXTURE4);gl.bindTexture(gl.TEXTURE_2D,null);gl.activeTexture(gl.TEXTURE0);
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
    try{
      gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.75,3);
      for(let i=0;i<2;i++){
        if(!(tiles&1<<i))continue;
        gl.viewport(this.side*i,0,this.side,this.side);
        gl.scissor(this.side*i,0,this.side,this.side);gl.enable(gl.SCISSOR_TEST);
        gl.clear(gl.DEPTH_BUFFER_BIT);gl.disable(gl.SCISSOR_TEST);
        // Trees move in the near tile alone. The far one is drawn too seldom.
        const gale=[this.breath/WIND_STEPS,i||this.low?0:this.wind];
        this.use('depth',[0,0,0],lights.subarray(i*16,i*16+16),gale);
        this.batches(runs,1,null);
        this.batches(runs,1,this.use('leaves',[0,0,0],lights.subarray(i*16,i*16+16),gale));
        if(this.hilly){
          this.dig();
          const u=this.use(this.beds?'sink':'rise',[0,0,0],lights.subarray(i*16,i*16+16));
          if(this.beds)gl.uniform4fv(u['beds[0]'],this.beds);
          gl.bindVertexArray(this.empty);this.swell(u);
        }
      }
    }finally{
      gl.disable(gl.POLYGON_OFFSET_FILL);
      gl.bindFramebuffer(gl.FRAMEBUFFER,target);gl.viewport(...port);
    }
  }
  batches(runs,which,u,picking=false){
    const gl=this.gl;
    for(let i=0;i<runs.length/2;i++){
      const first=runs[i*2],count=runs[i*2+1],k=count&&this.kinds[i/LODS|0];
      if(!k?.ready)continue;
      const part=k.parts[i%LODS];
      gl.bindVertexArray(part.array);
      gl.bindBuffer(gl.ARRAY_BUFFER,this.buffers[which]);
      gl.vertexAttribPointer(3,4,gl.FLOAT,false,TRANSFORM,first*TRANSFORM);
      gl.vertexAttribPointer(4,4,gl.FLOAT,false,TRANSFORM,first*TRANSFORM+16);
      gl.vertexAttribPointer(5,2,gl.FLOAT,false,MOOD,this.instances[which].capacity*TRANSFORM+first*MOOD);
      if(picking)gl.uniform1ui(u.firstRow,first);
      for(const {first:at,count:n,paint} of k.draws[which][i%LODS]){
        // Shadows take two passes, one for each program.
        if(which&&!paint!==!u)continue;
        if(paint)this.paintWith(paint,u);
        gl.drawElementsInstanced(gl.TRIANGLES,n,gl.UNSIGNED_INT,at*4,count);
        if(!picking){this.stats.draws++;this.stats.triangles+=n/3*count;}
      }
    }
  }
  paintWith(m,u){
    const gl=this.gl;
    gl.uniform4fv(u.tint,m.tint);
    if(u.cut){gl.uniform4f(u.cut,m.holes?1:0,this.aniso&&!this.low?.25:1,0,0);if(m.holes)gl.uniform4fv(u['cover[0]'],m.cover);}
    if(!u.gloss){gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,m.maps[0]??this.white);return;}
    if(m.maps[1]){gl.activeTexture(gl.TEXTURE6);gl.bindTexture(gl.TEXTURE_2D,m.maps[1]);}
    if(m.maps[3]){gl.activeTexture(gl.TEXTURE8);gl.bindTexture(gl.TEXTURE_2D,m.maps[3]);}
    gl.activeTexture(gl.TEXTURE3);gl.bindTexture(gl.TEXTURE_2D,m.maps[2]??this.white);
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,m.maps[0]??this.white);
    if(u.gloss)gl.uniform4fv(u.gloss,m.gloss);
    if(u.glow)gl.uniform4fv(u.glow,m.glow);
  }

  // True when a circle and everything it can reach has its solids.
  ready(x,z,radius){return this.rules.ready(x,z,radius);}
  // Move an upright cylinder, or return null while something near is missing. Then the
  // whole simulation waits, so it takes the same steps on every connection.
  walk(x,z,dx,dz,radius,foot,top){return this.rules.walk(x,z,dx,dz,radius,foot,top);}
  // True when the first picture can be shown. The haze hides what is missing.
  near(){return !!this.count&&!this.count.blocked&&this.count.clear>=Math.min(this.sight,256);}

  // Phones take the GPU away in the background. Everything is rebuilt from
  // the files, which the browser still has in its cache.
  contextLost(){this.lost=true;this.forget();}
  contextRestored(){this.drawn=false;this.kinds=[];this.build();this.rules.restart();this.lost=false;}
  forget(){
    this.runs=null;this.drawnCount=null;
    this.instances.fill(null);
    this.stats.instanceCacheBytes=this.stats.instanceBytes=this.stats.instanceFullBytes=this.stats.instanceWrites=0;
    for(const row of this.tickets.keys())this.source.cancel(row);
    this.pending.length=0;
    for(const ticket of this.modelTickets.values())ticket.abort();
    this.waiting.clear();this.tickets.clear();this.modelTickets.clear();
    for(const u of this.uploads)for(const i of u.images)i?.close();
    this.uploads=[];
  }
  dispose(){
    const gl=this.gl;
    this.forget();
    this.kinds.forEach((_,slot)=>this.release(slot));
    for(const {id} of Object.values(this.programs))gl.deleteProgram(id);
    for(const t of [this.white,this.map,this.depth,this.heights])if(t)gl.deleteTexture(t);
    for(const b of this.buffers)gl.deleteBuffer(b);
    if(this.block)gl.deleteBuffer(this.block);
    gl.deleteFramebuffer(this.target);gl.deleteVertexArray(this.empty);
    this.source.dispose();this.lost=true;
  }
}
