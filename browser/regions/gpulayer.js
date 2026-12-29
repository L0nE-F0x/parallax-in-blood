// WebGPU counterpart of shaders/regions.glsl. The game stage handles ground
// and sky. Its models and the streamed scenery share lighting and shadow maps.
import {RegionLayer,LODS,STRIDE,TRANSFORM,MOOD} from './layer.js';
import {Visibility,meshBox,unavailable} from './visibility.js';
import {playLighting} from '../play/wgsl.js';

const points=`
struct Instance {
  @location(0) point:vec3f, @location(1) facing:vec3f, @location(2) uv:vec2f,
  @location(3) place:vec4f, @location(4) spin:vec4f, @location(5) mood:vec2f,
}
fn turned(p:vec3f,q:vec4f)->vec3f {
  return p+2.*cross(q.xyz,cross(q.xyz,p)+q.w*p);
}
fn placed(i:Instance,ground:f32)->vec3f {
  return turned(i.point*i.place.w,i.spin)+i.place.xyz+vec3f(0,ground,0);
}
`;
const shadow=points+`
struct Cascade { light:mat4x4f, land:vec4f }
@group(0) @binding(0) var<uniform> tile:Cascade;
@vertex fn caster(i:Instance)->@builtin(position) vec4f {
  let p=tile.light*vec4f(placed(i,tile.land.w),1);
  return vec4f(p.xy,.5*(p.z+p.w),p.w);
}`;

export const sceneryShader=playLighting+points+`
struct Scenery {tint:vec4f, gloss:vec4f}
@group(1) @binding(0) var<uniform> paint:Scenery;
@group(1) @binding(1) var pigment:texture_2d<f32>;
@group(1) @binding(2) var surface:texture_2d<f32>;
@group(1) @binding(3) var repeatMap:sampler;
struct Vertex {
  @builtin(position) position:vec4f,
  @location(0) world:vec3f, @location(1) normal:vec3f, @location(2) tex:vec2f,
  @location(3) @interpolate(flat) mark:vec3f,
}
@vertex fn scenery(i:Instance)->Vertex {
  let p=placed(i,frame.land.w);
  return Vertex(clip(frame.camera*vec4f(p,1)),p,turned(i.facing,i.spin),i.uv,vec3f(i.mood,i.place.y));
}
fn sceneryCoverage(at:vec3f,fade:f32,alpha:f32,pixel:vec2f,front:bool){
  let grain=speckle(floor(pixel));
  // Complementary thresholds for the near and far meshes of a fading LOD.
  if(select((grain<fade+2.),(grain>=fade),fade>=0.)||alpha<.4){discard;}
  if(opened(at,pixel,!front)){discard;}
}
@fragment fn color(i:Vertex,@builtin(front_facing) front:bool)->@location(0) vec4f {
  let pixel=pixelXY(i.position);
  let base=textureSample(pigment,repeatMap,i.tex)*paint.tint;
  let maps=textureSample(surface,repeatMap,i.tex).rgb;
  let at=i.world-vec3f(0,frame.land.w,0);
  sceneryCoverage(at,i.mark.x,base.a,pixel,front);
  let v=normalize(eye()-at);
  let n=normalize(i.normal);
  let facing=select(n,-n,dot(n,v)<0.);
  let c=base.rgb*mix(vec3f(.86,.88,.82),vec3f(1.12,1.07,1.02),i.mark.y);
  let g=paint.gloss;
  let lit=surfaceLight(at,facing,v,c,maps.g*g.x,maps.b*g.y,mix(1.,maps.r,g.z),i.mark.z,pixel,frame.land.w);
  return finish(hazed(lit,at));
}`;

export const sceneryLayout=[
  {arrayStride:32,attributes:[
    {shaderLocation:0,offset:0,format:'float32x3'},{shaderLocation:1,offset:12,format:'float32x3'},
    {shaderLocation:2,offset:24,format:'float32x2'}]},
  {arrayStride:TRANSFORM,stepMode:'instance',attributes:[
    {shaderLocation:3,offset:0,format:'float32x4'},{shaderLocation:4,offset:16,format:'float32x4'}]},
  {arrayStride:MOOD,stepMode:'instance',attributes:[{shaderLocation:5,offset:0,format:'float32x2'}]}
];

function textureBytes(t){
  let bytes=0;
  for(let level=0;level<t.mipLevelCount;level++)
    bytes+=4*Math.max(1,t.width>>level)*Math.max(1,t.height>>level);
  return bytes;
}

export class GPURegionLayer extends RegionLayer {
  build(){
    const {device:d,format,samples,frameLayout}=this.gl;
    const visibility=GPUShaderStage.FRAGMENT;
    this.material=d.createBindGroupLayout({entries:[
      {binding:0,visibility,buffer:{}},{binding:1,visibility,texture:{}},
      {binding:2,visibility,texture:{}},{binding:3,visibility,sampler:{}}
    ]});
    const depthStencil={format:'depth24plus',depthWriteEnabled:true,depthCompare:'less-equal'};
    const module=d.createShaderModule({label:'Streamed scenery',code:sceneryShader});
    this.objects=d.createRenderPipeline({
      label:'Streamed scenery',layout:d.createPipelineLayout({bindGroupLayouts:[frameLayout,this.material]}),
      vertex:{module,entryPoint:'scenery',buffers:sceneryLayout},fragment:{module,entryPoint:'color',targets:[{format}]},
      depthStencil,multisample:{count:samples}
    });
    this.casters=d.createRenderPipeline({
      label:'Scenery shadows',layout:'auto',
      vertex:{module:d.createShaderModule({code:shadow}),entryPoint:'caster',buffers:sceneryLayout},
      depthStencil:{...depthStencil,depthBias:3,depthBiasSlopeScale:1.75}
    });
    this.side=this.low||d.limits.maxTextureDimension2D<4096?1024:2048;
    this.depth=d.createTexture({size:[this.side*2,this.side],format:'depth24plus',
      usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.RENDER_ATTACHMENT});
    this.shadowView=this.depth.createView();
    this.lights=new Float32Array(32);
    this.land=new Float32Array([0,0,1,this.ground]);
    this.white=this.solid([255,255,255,255]);
    this.map=this.solid([0,128,0,20]);
    this.groundView=this.map.createView();
    this.kinds=[];this.camera=null;this.castRevision=undefined;this.settled='';
    this.stats.bytes=this.side*this.side*8+8;
    // Rules.most bounds both culls. Shadow casters and visible instances
    // coexist because the queue may execute both passes after both writes.
    const B=GPUBufferUsage;
    this.stats.cullReason=this.gl.cull?unavailable(d,this.rules):'GPU visibility was not requested.';
    const refine=!this.stats.cullReason;
    this.buffers=[0,1].map(i=>this.buffer(this.rules.most*STRIDE,B.VERTEX|(refine&&(!i||this.gl.shadowCull)?B.STORAGE:0)));
    this.projector=refine?new Visibility(d,this.rules,this.buffers[0]):null;
    this.stats.cullMode=refine?'gpu':'blood';
    this.stats.shadowCullMode=refine&&this.gl.shadowCull?'gpu':'blood';
    this.shadowFilters=[];this.shadowCapacity=0;this.shadowInfo=null;
    this.stats.bytes+=this.projector?.bytes??0;
    this.tiles=[0,1].map(()=>{
      const buffer=this.buffer(80,GPUBufferUsage.UNIFORM);
      const group=d.createBindGroup({layout:this.casters.getBindGroupLayout(0),entries:[{binding:0,resource:{buffer}}]});
      return {buffer,group};
    });
    this.stats.bytes+=2*(this.rules.most*STRIDE+80);
    if(this.image)this.setGround(this.image);
  }
  buffer(size,usage){
    return this.gl.device.createBuffer({size,usage:usage|GPUBufferUsage.COPY_DST});
  }
  solid(rgba){
    const {device:d}=this.gl;
    const t=d.createTexture({size:[1,1],format:'rgba8unorm',usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});
    d.queue.writeTexture({texture:t},new Uint8Array(rgba),{},[1,1]);
    return t;
  }
  picture(image,srgb){
    const texture=this.gl.texture(image,!srgb);
    this.stats.bytes+=textureBytes(texture);
    return texture;
  }
  setGround(image){
    const {minX,minZ,maxX}=this.rules.info;
    const map=this.picture(image,false);
    this.stats.bytes-=textureBytes(this.map);
    this.image=image;
    this.map.destroy();this.map=map;
    this.groundView=map.createView();
    this.land.set([minX*128-64,minZ*128-64,(maxX-minX+1)*128,this.ground]);
  }
  mesh(vertices,indices){
    const box=this.projector?meshBox(vertices):null;
    const v=this.buffer(vertices.byteLength,GPUBufferUsage.VERTEX);
    const e=this.buffer(indices.byteLength,GPUBufferUsage.INDEX);
    const {queue}=this.gl.device;
    queue.writeBuffer(v,0,vertices);queue.writeBuffer(e,0,indices);
    return {v,e,count:indices.length,box};
  }
  prepareMaterial(k){
    const {device:d,sampler}=this.gl,f=k.factors;
    k.uniform=this.buffer(32,GPUBufferUsage.UNIFORM);
    d.queue.writeBuffer(k.uniform,0,new Float32Array([f[0],f[1],f[2],f[3],f[4],f[5],f[7],0]));
    k.bytes+=32;this.stats.bytes+=32;
    k.group=d.createBindGroup({layout:this.material,entries:[
      {binding:0,resource:{buffer:k.uniform}},
      {binding:1,resource:(k.maps[0]??this.white).createView()},
      {binding:2,resource:(k.maps[1]??this.white).createView()},
      {binding:3,resource:sampler}
    ]});
  }
  release(slot){
    const k=this.kinds[slot];
    if(!k)return;
    for(const {v,e} of k.parts){v.destroy();e.destroy();}
    for(const texture of k.maps)texture?.destroy();
    k.uniform?.destroy();
    this.stats.bytes-=k.bytes;
    delete this.kinds[slot];
  }
  castGPU(encoder,view,projection,frame,sample,tick){
    this.redrawn=false;
    this.stats.shadowVisibilityBytes=0;
    this.prepare(view,projection,frame,{encoder,sample,tick});
  }
  reserveInstances(){} // both buffers are allocated up front in build()
  sendInstances(which,words,first,n){
    this.gl.device.queue.writeBuffer(this.buffers[which],first*4,words,first,n);
  }
  releaseFilters(){
    for(const f of this.shadowFilters){f.dispose();this.stats.bytes-=f.bytes;}
    this.shadowFilters.length=this.shadowCapacity=0;
  }
  // Each tile has its own output and command stream. A compute pass can
  // prepare both before a single render pass draws the entire atlas.
  filterShadows(encoder,sample,runs,lights,candidates){
    const most=this.instances[1].capacity;
    if(most>this.shadowCapacity){
      this.releaseFilters();
      try{
        for(let i=0;i<2;i++){
          const f=new Visibility(this.gl.device,{most,batches:this.rules.batches},this.buffers[1],this.projector.pipeline);
          this.shadowFilters.push(f);this.stats.bytes+=f.bytes;
        }
        this.shadowCapacity=most;
      }catch(error){this.releaseFilters();throw error;}
    }
    for(let i=0;i<2;i++)
      this.stats.shadowVisibilityBytes+=this.shadowFilters[i].prepare(this,lights.subarray(i*16),1,runs,candidates);
    const pass=encoder.beginComputePass({label:'Region shadow visibility',timestampWrites:sample?.stamp('shadowVisibility')});
    for(const filter of this.shadowFilters)filter.dispatch(pass);
    pass.end();
  }
  drawShadows({encoder,sample,tick},runs,lights,candidates){
    const {queue}=this.gl.device,mode=this.stats.shadowCullMode;
    const refine=mode==='gpu'&&candidates>0;
    if(refine)this.filterShadows(encoder,sample,runs,lights,candidates);
    const before=this.stats.triangles;
    const pass=encoder.beginRenderPass({label:'Near and far scenery',timestampWrites:sample?.stamp('land'),colorAttachments:[],
      depthStencilAttachment:{view:this.shadowView,depthLoadOp:'clear',depthClearValue:1,depthStoreOp:'store'}});
    pass.setPipeline(this.casters);
    for(let i=0;i<2;i++){
      const {buffer,group}=this.tiles[i];
      queue.writeBuffer(buffer,0,lights,i*16,16);queue.writeBuffer(buffer,64,this.land);
      pass.setViewport(this.side*i,0,this.side,this.side,0,1);
      pass.setBindGroup(0,group);
      if(candidates)this.paintRuns(pass,runs,1,refine?this.shadowFilters[i]:null);
    }
    pass.end();
    this.shadowInfo={mode,tick,candidates,triangles:(this.stats.triangles-before)/2};
    this.redrawn=true;
  }
  paintGPU(pass){
    if(this.lost||!this.camera)return;
    pass.setPipeline(this.objects);
    pass.setBindGroup(0,this.gl.sceneGroup);
    this.paintRuns(pass,this.runs,0,this.projector);
  }
  paintRuns(pass,runs,which,refine,pickRows=null){
    const cache=this.instances[which];
    if(!cache)return;
    const offset=cache.capacity*TRANSFORM;
    let command=0;
    if(!refine){
      pass.setVertexBuffer(1,this.buffers[which],0,offset);
      pass.setVertexBuffer(2,this.buffers[which],offset,cache.capacity*MOOD);
    }
    for(let i=0;i<runs.length/2;i++){
      const first=runs[i*2],count=runs[i*2+1],k=count&&this.kinds[i/LODS|0];
      if(!k?.ready)continue;
      const part=k.parts[i%LODS];
      if(!which)pass.setBindGroup(1,k.group);
      pass.setVertexBuffer(0,part.v);pass.setIndexBuffer(part.e,'uint32');
      if(pickRows)pass.setVertexBuffer(3,pickRows,refine?first*4:0);
      if(refine){
        pass.setVertexBuffer(1,refine.data,first*TRANSFORM,count*TRANSFORM);
        pass.setVertexBuffer(2,refine.data,offset+first*MOOD,count*MOOD);
        pass.drawIndexedIndirect(refine.commands,command++*20);
      }else pass.drawIndexed(part.count,count,0,0,first);
      // Counts here are upper bounds for an indirect pass. Only an explicit
      // replay inspection reads the actual submitted triangle count back.
      if(!pickRows){this.stats.draws++;this.stats.triangles+=part.count/3*count;}
    }
  }
  dispose(){
    this.forget();
    this.releaseFilters();
    this.projector?.dispose();
    this.kinds.forEach((_,slot)=>this.release(slot));
    for(const t of [this.white,this.map,this.depth,...this.buffers])t.destroy();
    for(const tile of this.tiles)tile.buffer.destroy();
    this.stats.bytes=0;
    this.source.dispose();this.lost=true;
  }
}
