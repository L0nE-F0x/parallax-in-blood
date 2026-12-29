// Streams a large world and draws it with WebGL 2. GPURegionLayer replaces the
// graphics resources and draw calls while sharing streaming and Blood visibility.
import shader from './shader.js';
import {LOAD,CANCEL,PLACE,DROP,MODEL_LOAD,MODEL_DROP} from './rules.js';
const HEAD='#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2DShadow;\n#define WEB\n#define STAGE_';
const PAIRS={object:['OBJECT_VERT','OBJECT_FRAG'],depth:['DEPTH_VERT','DEPTH_FRAG'],ground:['GROUND_VERT','GROUND_FRAG'],sky:['SKY_VERT','SKY_FRAG']};
// Blood emits ten words together. Camera motion often changes a fade
// without changing the transform, so keep the two streams adjacent in
// one buffer, with the second starting after the transform capacity.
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

export class RegionLayer {
  constructor(gl,rules,source,{low=false,ground=0,sight=640,memory=262144,all=false}={}){
    Object.assign(this,{gl,rules,source,low,ground,sight,memory,all});
    this.sun=[0,1,0];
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
  compile(kind,name){
    const gl=this.gl,id=gl.createShader(kind);
    gl.shaderSource(id,HEAD+name+'\n'+shader);gl.compileShader(id);
    return id;
  }
  build(){
    const gl=this.gl;
    this.programs={};
    // Compile everything before asking for a result, so drivers can work in parallel.
    const made=Object.entries(PAIRS).map(([name,[v,f]])=>{
      const id=gl.createProgram(),parts=[this.compile(gl.VERTEX_SHADER,v),this.compile(gl.FRAGMENT_SHADER,f)];
      for(const p of parts)gl.attachShader(id,p);
      gl.linkProgram(id);
      return {name,id,parts};
    });
    for(const {name,id,parts} of made){
      if(!gl.getProgramParameter(id,gl.LINK_STATUS)&&!gl.isContextLost()){
        const log=parts.map(p=>gl.getShaderInfoLog(p)).concat(gl.getProgramInfoLog(id)).filter(Boolean).join('\n');
        throw new Error(`The ${name} program did not build.\n${log}`);
      }
      const u={};
      for(const key of ['light','rays','eye','land','landLights[0]','tint','gloss'])u[key]=gl.getUniformLocation(id,key);
      const block=gl.getUniformBlockIndex(id,'Frame');
      if(block!==gl.INVALID_INDEX)gl.uniformBlockBinding(id,block,0);
      gl.useProgram(id);
      // Units 1 and 2 belong to the game, see play/stage.js.
      for(const [sampler,unit] of [['albedoMap',0],['shadowMap',1],['surfaceMap',3],['landShadow',4],['groundMap',5]]){
        const at=gl.getUniformLocation(id,sampler);if(at)gl.uniform1i(at,unit);
      }
      this.programs[name]={id,u};
      for(const p of parts)gl.deleteShader(p);
    }
    gl.useProgram(null);
    this.white=this.solid([255,255,255,255]);
    this.map=this.solid([0,128,0,20]);
    this.land=[0,0,1,this.ground];
    this.empty=gl.createVertexArray();
    this.buffers=[gl.createBuffer(),gl.createBuffer()];
    this.kinds=[];
    this.side=this.low?1024:2048;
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
  solid(rgba){
    const gl=this.gl,id=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,id);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(rgba));
    return id;
  }
  // One small picture of roads, water and woods covers the whole world.
  setGround(image){
    const gl=this.gl,{minX,minZ,maxX}=this.rules.info;
    this.image=image;
    gl.deleteTexture(this.map);
    this.map=this.picture(image,false,false);
    this.land=[minX*128-64,minZ*128-64,(maxX-minX+1)*128,this.ground];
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
      else if(kind===DROP)this.tickets.delete(at),this.waiting.delete(at);
      else if(kind===PLACE){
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
  fetchModel(slot){
    this.modelTickets.set(slot,new AbortController());
    this.pending.push(slot);
    this.dispatch();
  }
  dispatch(){
    while(this.decoding<DECODERS&&this.pending.length){
      const slot=this.pending.shift(),ticket=this.modelTickets.get(slot);
      this.decoding++;
      this.source.model(slot,this.rules.shrink,ticket.signal).then(model=>{
        if(this.modelTickets.get(slot)!==ticket){for(const i of model.images)i?.close();return;}
        this.modelTickets.delete(slot);
        this.uploads.push({slot,part:0,...model});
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
  kind(slot){return this.kinds[slot]??={parts:[],maps:[null,null],bytes:0,ready:false};}
  // Three meshes and two pictures, one piece at a time.
  upload(){
    const u=this.uploads[0],k=this.kind(u.slot),before=this.stats.bytes;
    if(u.part<LODS){
      const {vertices,indices}=u.meshes[u.part];
      k.parts.push(this.mesh(vertices,indices));
      this.stats.bytes+=vertices.byteLength+indices.byteLength;
    }else{
      const which=u.part-LODS,image=u.images[which];
      if(image){k.maps[which]=this.picture(image,which===0,true);image.close();u.images[which]=null;}
    }
    k.bytes+=this.stats.bytes-before;
    if(++u.part<LODS+2)return;
    k.factors=u.factors;
    this.prepareMaterial?.(k);
    k.ready=true;
    this.uploads.shift();
    this.rules.modelReady(u.slot);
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
    for(const unit of [5,4,3,0]){gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,null);}
  }
  eyeOf(m){return [0,1,2].map(i=>-(m[12]*m[i*4]+m[13]*m[i*4+1]+m[14]*m[i*4+2]));}
  // Share exactly one camera, shadow cache policy and culling path on both APIs.
  prepare(m,projection,frame,target){
    const eye=this.eyeOf(m),begin=performance.now(),tanX=1/projection[0],tanY=1/projection[5];
    this.stats.draws=this.stats.triangles=0;
    this.stats.instanceBytes=this.stats.instanceFullBytes=this.stats.instanceWrites=0;
    if(this.lost||!this.count)return;
    for(let i=0;i<3;i++)this.sun[i]=frame[36+i];
    // The rules measure from the camera, the haze from what it looks at.
    const away=Math.hypot(eye[0]-frame[72],eye[2]-frame[74]);
    const c=this.camera={eye,right:[m[0],m[4],m[8]],up:[m[1],m[5],m[9]],forward:[-m[2],-m[6],-m[10]],tanX,tanY,
      sight:this.shown+away,detail:this.detail*.59/tanY,ground:this.ground,coarse:this.low?1:0};
    this.drawn=true;
    this.shadows(c,target);
    if(this.lost)return;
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
    gl.activeTexture(gl.TEXTURE0);
  }
  // At last scenery, ground and sky, with the depth test on and nothing culled.
  paint(){
    if(this.lost||!this.camera)return;
    const gl=this.gl,{eye,right,up,forward,tanX,tanY}=this.camera;
    this.use('object',eye);
    this.batches(this.runs,0,this.programs.object.u);
    gl.bindVertexArray(this.empty);
    this.use('ground',eye);
    gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    const sky=this.use('sky',eye);
    gl.uniformMatrix3fv(sky.rays,false,[...right.map(v=>v*tanX),...up.map(v=>v*tanY),...forward]);
    gl.drawArrays(gl.TRIANGLES,0,3);
  }
  use(name,eye,light){
    const gl=this.gl,{id,u}=this.programs[name];
    gl.useProgram(id);
    if(u.eye)gl.uniform3fv(u.eye,eye);
    if(u.land)gl.uniform4fv(u.land,this.land);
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
    if(this.lights&&this.castRevision===revision&&settled===this.settled&&lights.every((v,i)=>v===this.lights[i]))return;
    // A partial draw can have cleared either tile. Do not let a retry
    // accept the old map or throttle the new one on the low tier.
    this.lights=null;
    // Haze can still be opening when the last region arrives. Match
    // region_show and include the casters that will be visible afterwards.
    const cast=this.rules.cull({...c,sight:Math.min(this.sight,420),detail:c.detail*.5,disc:true,coarse:1}),runs=cast.runs.slice();
    this.writeInstances(1,cast.data);
    if(this.lost)return;
    this.drawShadows(target,runs,lights,cast.count);
    if(this.lost)return;
    this.castRevision=revision;
    this.lights=lights;this.settled=settled;this.age=0;
  }
  drawShadows(port,runs,lights){
    const gl=this.gl;
    const target=gl.getParameter(gl.FRAMEBUFFER_BINDING);port??=gl.getParameter(gl.VIEWPORT)??[0,0,1,1];
    gl.activeTexture(gl.TEXTURE4);gl.bindTexture(gl.TEXTURE_2D,null);gl.activeTexture(gl.TEXTURE0);
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
    try{
      gl.viewport(0,0,this.side*2,this.side);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.75,3);
      for(let i=0;i<2;i++){
        gl.viewport(this.side*i,0,this.side,this.side);
        this.use('depth',[0,0,0],lights.subarray(i*16,i*16+16));
        this.batches(runs,1,null);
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
      if(u){
        gl.activeTexture(gl.TEXTURE3);gl.bindTexture(gl.TEXTURE_2D,k.maps[1]??this.white);
        gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,k.maps[0]??this.white);
        gl.uniform4fv(u.tint,k.factors.subarray(0,4));
        gl.uniform4f(u.gloss,k.factors[4],k.factors[5],k.factors[7],0);
      }
      if(picking)gl.uniform1ui(u.firstRow,first);
      gl.drawElementsInstanced(gl.TRIANGLES,part.count,gl.UNSIGNED_INT,0,count);
      if(!picking){this.stats.draws++;this.stats.triangles+=part.count/3*count;}
    }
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
    for(const t of [this.white,this.map,this.depth])gl.deleteTexture(t);
    for(const b of this.buffers)gl.deleteBuffer(b);
    if(this.block)gl.deleteBuffer(this.block);
    gl.deleteFramebuffer(this.target);gl.deleteVertexArray(this.empty);
    this.source.dispose();this.lost=true;
  }
}
