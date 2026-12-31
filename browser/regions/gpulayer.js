// WebGPU counterpart of shaders/regions.glsl. The game stage handles ground
// and sky. Its models and the streamed scenery share lighting and shadow maps.
import {WIND_STEPS} from './sway.js';
import {RegionLayer,LODS,STRIDE,TRANSFORM,MOOD} from './layer.js';
import {Visibility,meshBox,unavailable} from './visibility.js';
import {playLighting,lookOf,hills,hollows,wind} from '../play/wgsl.js';
import {nearTargets,nearDepth} from '../play/radiance.js';

const points=`
struct Instance {
  @location(0) point:vec3f, @location(1) facing:vec3f, @location(2) uv:vec2f,
  @location(3) place:vec4f, @location(4) spin:vec4f, @location(5) mood:vec2f,
}
fn turned(p:vec3f,q:vec4f)->vec3f {
  return p+2.*cross(q.xyz,cross(q.xyz,p)+q.w*p);
}
// What bends in the wind, see shaders/regions.glsl: 1 a plant of a meadow, 2 and more a tree.
fn kindOf(i:Instance)->f32 {return floor(i.mood.y*.5);}
fn placed(i:Instance,ground:f32,gale:vec2f,near:f32)->vec3f {
  var q=turned(i.point*i.place.w,i.spin);
  if(kindOf(i)>1.5&&gale.y>0.){q+=(kindOf(i)-1.)*.1*near*swaying(q,i.place.xyz,i.place.w,gale);}
  return q+i.place.xyz+vec3f(0,ground,0);
}
// Plants of a meadow also bend away from the hero.
fn swayed(i:Instance,at:vec3f,gale:vec2f,hero:vec3f)->vec3f {
  if(kindOf(i)!=1.){return at;}
  let tip=i.point.y*i.point.y*i.place.w;
  let push=i.place.xz-hero.xz;
  let away=select(0.,(1.-smoothstep(.25,1.3,length(push)))*.45,hero.y-i.place.y<.6);
  let to=(bending(i.place.xz,gale)+normalize(push+1e-3)*away)*tip;
  return at+vec3f(to.x,0,to.y);
}
`;
// Factors for the alpha of the smaller copies, see coverage() in simplify.blood.
const leaf=`
struct Scenery {tint:vec4f, gloss:vec4f, glow:vec4f, cut:vec4f, cover:array<vec4f,3>}
@group(1) @binding(0) var<uniform> paint:Scenery;
@group(1) @binding(1) var pigment:texture_2d<f32>;
@group(1) @binding(3) var repeatMap:sampler;
fn leafAlpha(uv:vec2f,alpha:f32)->f32 {
  let size=vec2f(textureDimensions(pigment));
  let u=dpdx(uv)*size;let v=dpdy(uv)*size;
  if(paint.cut.x==0.){return alpha;}
  let a=dot(u,u);let b=dot(v,v);
  let level=clamp(.5*log2(max(max(min(a,b),max(a,b)*paint.cut.y*paint.cut.y),1e-9)),0.,10.99);
  let i=u32(level);
  return alpha*mix(paint.cover[i>>2u][i&3u],paint.cover[(i+1u)>>2u][(i+1u)&3u],fract(level));
}`;
const LEVEL=new Float32Array(200);
const shadow=wind+points+leaf+`
struct Leaf {@builtin(position) position:vec4f, @location(0) tex:vec2f}
@vertex fn leafCaster(i:Instance)->Leaf {
  let p=tile.light*vec4f(placed(i,tile.land.w,tile.gale.xy,1.),1);
  return Leaf(vec4f(p.xy,.5*(p.z+p.w),p.w),i.uv);
}
@fragment fn leafShadow(i:Leaf) {
  if(leafAlpha(i.tex,textureSample(pigment,repeatMap,i.tex).a*paint.tint.a)<.4){discard;}
}
struct Cascade { light:mat4x4f, land:vec4f, hills:vec4f, beds:array<vec4f,50>, gale:vec4f }
@group(0) @binding(0) var<uniform> tile:Cascade;
@group(1) @binding(6) var heights:texture_2d<i32>;
`+hills+`
fn bed(i:i32)->vec4f {return tile.beds[i];}
`+hollows+`
struct LandShade {@builtin(position) position:vec4f, @location(0) world:vec2f}
// Land with a shape throws a shadow as well, but none into its own hollows.
@fragment fn risen(i:LandShade) {
  bedNear(i.world,0.);
  if(bedDeep(i.world)>.02){discard;}
}
@vertex fn rise(@builtin(vertex_index) index:u32,@builtin(instance_index) instance:u32)->LandShade {
  let h=landMesh(index,instance,tile.hills);
  let p=tile.light*vec4f(h.world.x,tile.land.w+h.shape.x,h.world.y,1);
  return LandShade(vec4f(p.xy,.5*(p.z+p.w),p.w),h.world);
}
@vertex fn wipe(@builtin(vertex_index) i:u32)->@builtin(position) vec4f {
  return vec4f(f32(i&1u)*4.-1.,f32(i>>1u)*4.-1.,1.,1.);
}
@vertex fn caster(i:Instance)->@builtin(position) vec4f {
  let p=tile.light*vec4f(placed(i,tile.land.w,tile.gale.xy,1.),1);
  return vec4f(p.xy,.5*(p.z+p.w),p.w);
}`;

export const sceneryShader=playLighting+points+leaf+`
@group(1) @binding(2) var surface:texture_2d<f32>;
@group(1) @binding(4) var glowMap:texture_2d<f32>;
@group(1) @binding(5) var reliefMap:texture_2d<f32>;
struct Vertex {
  @builtin(position) position:vec4f,
  @location(0) world:vec3f, @location(1) normal:vec3f, @location(2) tex:vec2f,
  @location(3) @interpolate(flat) mark:vec3f,
}
@vertex fn scenery(i:Instance)->Vertex {
  // Far away it is less than a pixel, and stands still.
  let near=1.-smoothstep(90.,150.,distance(i.place.xz,eye().xz));
  let p=swayed(i,placed(i,frame.land.w,frame.gale.xy,near),frame.gale.xy,hero().xyz);
  return Vertex(clip(frame.camera*vec4f(p,1)),p,turned(i.facing,i.spin),i.uv,vec3f(i.mood.x,i.mood.y-2.*kindOf(i),i.place.y));
}
fn sceneryCoverage(at:vec3f,fade:f32,alpha:f32,pixel:vec2f,front:bool){
  let grain=speckle(floor(pixel));
  // Complementary thresholds for the near and far meshes of a fading LOD.
  if(select((grain<fade+2.),(grain>=fade),fade>=0.)||alpha<.4){discard;}
  if(opened(at,pixel,!front)){discard;}
}
// The relief of a material. shaders/regions.glsl describes it.
fn bumped(at:vec3f,uv:vec2f,n:vec3f,detail:vec3f)->vec3f {
  let dx=dpdx(at);let dy=dpdy(at);
  let u=dpdx(uv);let v=dpdy(uv);
  let det=u.x*v.y-u.y*v.x;
  if(abs(det)<1e-13){return n;}
  var t=(dx*v.y-dy*u.y)*sign(det);
  t-=n*dot(t,n);
  if(dot(t,t)<1e-18){return n;}
  t=normalize(t);
  var b=cross(n,t);
  b*=sign(dot(b,(dy*u.x-dx*v.x)*sign(det)));
  return normalize(mat3x3f(t,b,n)*detail);
}
fn scenerySurface(i:Vertex,front:bool)->Near {
  let pixel=pixelXY(i.position);
  let base=textureSample(pigment,repeatMap,i.tex)*paint.tint;
  let maps=textureSample(surface,repeatMap,i.tex).rgb;
  let relief=textureSample(reliefMap,repeatMap,i.tex).xyz*2.-1.;
  if(CINEMATIC&&paint.cut.x>0.){thin=.8;}
  let shine=select(1.,1.8,CINEMATIC)*paint.glow.rgb*textureSample(glowMap,repeatMap,i.tex).rgb;
  let at=i.world-vec3f(0,frame.land.w,0);
  sceneryCoverage(at,i.mark.x,leafAlpha(i.tex,base.a),pixel,front);
  let v=normalize(eye()-at);
  let n=normalize(i.normal);
  var facing=select(n,-n,dot(n,v)<0.);
  let c=base.rgb*mix(vec3f(.86,.88,.82),vec3f(1.12,1.07,1.02),i.mark.y);
  let g=paint.gloss;
  var rough=maps.g*g.x;
  if(g.w!=0.){
    let spread=clamp(1./max(length(relief),.4)-1.03,0.,.5);
    rough=pow(min(pow(rough,4.)+spread*min(g.w*g.w,1.),1.),.25);
    facing=bumped(i.world,i.tex,facing,vec3f(relief.xy*g.w,relief.z));
  }
  let lit=surfaceLight(at,facing,v,c,rough,maps.b*g.y,mix(1.,maps.r,g.z),i.mark.z,pixel,frame.land.w);
  return Near(vec4f(lit+shine,0.),vec4f(facing*.5+.5,1.));
}
@fragment fn color(i:Vertex,@builtin(front_facing) front:bool)->@location(0) vec4f {
  gather(i.position);
  return finish(hazed(scenerySurface(i,front).light.rgb,i.world-vec3f(0,frame.land.w,0)));
}
@fragment fn colorNear(i:Vertex,@builtin(front_facing) front:bool)->Near {return scenerySurface(i,front);}`;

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
      {binding:2,visibility,texture:{}},{binding:3,visibility,sampler:{}},{binding:4,visibility,texture:{}},{binding:5,visibility,texture:{}}
    ]});
    const depthStencil={format:'depth24plus',depthWriteEnabled:true,depthCompare:'less-equal'};
    const module=d.createShaderModule({label:'Streamed scenery',code:lookOf(sceneryShader,this.gl.cinematic)});
    this.objects=d.createRenderPipeline({
      label:'Streamed scenery',layout:d.createPipelineLayout({bindGroupLayouts:[frameLayout,this.material]}),
      vertex:{module,entryPoint:'scenery',buffers:sceneryLayout},fragment:{module,entryPoint:'color',targets:[{format}]},
      depthStencil,multisample:{count:samples}
    });
    this.nearObjects=this.gl.light?d.createRenderPipeline({
      label:'Streamed scenery near',layout:d.createPipelineLayout({bindGroupLayouts:[frameLayout,this.material]}),
      vertex:{module,entryPoint:'scenery',buffers:sceneryLayout},
      fragment:{module,entryPoint:'colorNear',targets:nearTargets,constants:{coarse:1}},depthStencil:{...depthStencil,format:nearDepth}
    }):null;
    const tile=d.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{}}]});
    const casting=d.createShaderModule({label:'Scenery shadows',code:shadow});
    const caster=(label,groups,vertex,fragment)=>d.createRenderPipeline({
      label,layout:d.createPipelineLayout({bindGroupLayouts:groups}),
      vertex:{module:casting,entryPoint:vertex,buffers:sceneryLayout},
      ...(fragment&&{fragment:{module:casting,entryPoint:fragment,targets:[]}}),
      depthStencil:{...depthStencil,depthBias:3,depthBiasSlopeScale:1.75}
    });
    this.casters=caster('Scenery shadows',[tile],'caster');
    // Empties one tile and leaves the other.
    this.wipe=d.createRenderPipeline({label:'Empty shadows',layout:d.createPipelineLayout({bindGroupLayouts:[tile]}),
      vertex:{module:casting,entryPoint:'wipe'},depthStencil:{...depthStencil,depthCompare:'always'}});
    this.leafCasters=caster('Leaf shadows',[tile,this.material],'leafCaster','leafShadow');
    if(this.rules.span){
      const relief=d.createBindGroupLayout({entries:[{binding:6,visibility:GPUShaderStage.VERTEX,texture:{sampleType:'sint'}}]});
      this.rise=d.createRenderPipeline({label:'Land shadows',layout:d.createPipelineLayout({bindGroupLayouts:[tile,relief]}),
        vertex:{module:casting,entryPoint:'rise'},fragment:{module:casting,entryPoint:'risen',targets:[]},primitive:{topology:'triangle-strip'},depthStencil:{...depthStencil,depthBias:3,depthBiasSlopeScale:1.75}});
      this.reliefLayout=relief;
    }
    this.side=this.low||d.limits.maxTextureDimension2D<4096?1024:2048;
    this.depth=d.createTexture({size:[this.side*2,this.side],format:'depth24plus',
      usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.RENDER_ATTACHMENT});
    this.shadowView=this.depth.createView();
    this.lights=new Float32Array(32);
    this.land=new Float32Array([0,0,1,this.ground]);
    this.white=this.solid([255,255,255,255]);
    this.map=this.solid([0,128,0,20]);
    this.groundView=this.map.createView();
    this.buildRelief();
    this.kinds=[];this.camera=null;this.castRevision=undefined;this.settled='';
    this.stats.bytes=this.side*this.side*8+8+(this.rules.span??0)**2*2;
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
      const buffer=this.buffer(912,GPUBufferUsage.UNIFORM);
      const group=d.createBindGroup({layout:tile,entries:[{binding:0,resource:{buffer}}]});
      return {buffer,group};
    });
    this.stats.bytes+=2*(this.rules.most*STRIDE+912);
    if(this.image)this.setGround(this.image);
  }
  buildRelief(){
    const {device:d}=this.gl,n=this.rules.span;
    this.risen=new Set();
    if(!n)return;
    this.heights=d.createTexture({label:'Heights',size:[n,n],format:'r16sint',usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});
    this.heightsView=this.heights.createView();
    this.reliefGroup=d.createBindGroup({layout:this.reliefLayout,entries:[{binding:6,resource:this.heightsView}]});
  }
  sendRelief(x,z,tile){
    this.gl.device.queue.writeTexture({texture:this.heights,origin:[x*64,z*64]},tile,{bytesPerRow:128},[64,64]);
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
    const map=this.picture(image,false);
    this.stats.bytes-=textureBytes(this.map);
    this.image=image;this.rules.setGround(image);
    this.map.destroy();this.map=map;
    this.groundView=map.createView();
    this.land.set([...this.rules.pictured(image),this.ground]);
  }
  mesh(vertices,indices){
    const box=this.projector?meshBox(vertices):null;
    const v=this.buffer(vertices.byteLength,GPUBufferUsage.VERTEX);
    const e=this.buffer(indices.byteLength,GPUBufferUsage.INDEX);
    const {queue}=this.gl.device;
    queue.writeBuffer(v,0,vertices);queue.writeBuffer(e,0,indices);
    return {v,e,count:indices.length,box};
  }
  // One uniform buffer for all materials of the model.
  prepareMaterial(k){
    const {device:d,sampler}=this.gl,size=256*(k.paints.length-1)+112;
    k.uniform=this.buffer(size,GPUBufferUsage.UNIFORM);
    k.bytes+=size;this.stats.bytes+=size;
    k.paints.forEach((m,i)=>{
      d.queue.writeBuffer(k.uniform,i*256,new Float32Array([...m.tint,...m.gloss,...m.glow,m.holes?1:0,.25,0,0,...m.cover]));
      const view=kind=>(m.maps[kind]??this.white).createView();
      m.group=d.createBindGroup({layout:this.material,entries:[
        {binding:0,resource:{buffer:k.uniform,offset:i*256,size:112}},
        {binding:1,resource:view(0)},{binding:2,resource:view(2)},
        {binding:3,resource:sampler},{binding:4,resource:view(3)},{binding:5,resource:view(1)}
      ]});
    });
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
  retire(maps,uniform){for(const m of maps)m?.destroy();uniform?.destroy();}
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
  drawShadows({encoder,sample,tick},runs,lights,candidates,tiles=3){
    const {queue}=this.gl.device,mode=this.stats.shadowCullMode;
    const refine=mode==='gpu'&&candidates>0;
    if(refine)this.filterShadows(encoder,sample,runs,lights,candidates);
    const before=this.stats.triangles;
    const pass=encoder.beginRenderPass({label:'Near and far scenery',timestampWrites:sample?.stamp('land'),colorAttachments:[],
      depthStencilAttachment:{view:this.shadowView,depthLoadOp:tiles===3?'clear':'load',...(tiles===3&&{depthClearValue:1}),depthStoreOp:'store'}});
    for(let i=0;i<2;i++){
      if(!(tiles&1<<i))continue;
      const {buffer,group}=this.tiles[i];
      queue.writeBuffer(buffer,0,lights,i*16,16);queue.writeBuffer(buffer,64,this.land);
      if(this.hilly){queue.writeBuffer(buffer,80,new Float32Array(this.around()));queue.writeBuffer(buffer,96,this.beds??LEVEL);}
      // Trees move in the near tile alone. The far one is drawn too seldom.
      queue.writeBuffer(buffer,896,new Float32Array([this.breath/WIND_STEPS,i||this.low?0:this.wind,0,0]));
      pass.setViewport(this.side*i,0,this.side,this.side,0,1);
      if(tiles!==3){pass.setPipeline(this.wipe);pass.setBindGroup(0,group);pass.draw(3);}
      pass.setPipeline(this.casters);pass.setBindGroup(0,group);
      if(candidates)this.paintRuns(pass,runs,1,refine?this.shadowFilters[i]:null);
      if(this.hilly){
        pass.setPipeline(this.rise);pass.setBindGroup(1,this.reliefGroup);pass.draw(...this.swath);
        this.stats.draws++;this.stats.triangles+=104*this.blocks**2;
      }
    }
    pass.end();
    this.shadowInfo={mode,tick,candidates,triangles:(this.stats.triangles-before)/2};
    this.redrawn=true;
  }
  paintGPU(pass,near=null){
    if(this.lost||!this.camera)return;
    pass.setPipeline(near?this.nearObjects:this.objects);
    pass.setBindGroup(0,near??this.gl.sceneGroup);
    this.paintRuns(pass,this.runs,0,this.projector);
  }
  paintRuns(pass,runs,which,refine,pickRows=null){
    const cache=this.instances[which];
    if(!cache)return;
    const offset=cache.capacity*TRANSFORM;
    let command=0,leaves=false;
    if(!refine){
      pass.setVertexBuffer(1,this.buffers[which],0,offset);
      pass.setVertexBuffer(2,this.buffers[which],offset,cache.capacity*MOOD);
    }
    for(let i=0;i<runs.length/2;i++){
      const first=runs[i*2],count=runs[i*2+1],k=count&&this.kinds[i/LODS|0];
      if(!k?.ready)continue;
      const part=k.parts[i%LODS];
      pass.setVertexBuffer(0,part.v);pass.setIndexBuffer(part.e,'uint32');
      if(pickRows)pass.setVertexBuffer(3,pickRows,refine?first*4:0);
      if(refine){
        pass.setVertexBuffer(1,refine.data,first*TRANSFORM,count*TRANSFORM);
        pass.setVertexBuffer(2,refine.data,offset+first*MOOD,count*MOOD);
      }
      for(const {first:at,count:n,paint} of k.draws[which][i%LODS]){
        if(which&&leaves!==!!paint)pass.setPipeline((leaves=!!paint)?this.leafCasters:this.casters);
        if(paint)pass.setBindGroup(1,paint.group);
        if(refine)pass.drawIndexedIndirect(refine.commands,command++*20);
        else pass.drawIndexed(n,count,at,0,first);
        // Counts here are upper bounds for an indirect pass. Only an explicit
        // replay inspection reads the actual submitted triangle count back.
        if(!pickRows){this.stats.draws++;this.stats.triangles+=n/3*count;}
      }
    }
  }
  dispose(){
    this.forget();
    this.releaseFilters();
    this.projector?.dispose();
    this.kinds.forEach((_,slot)=>this.release(slot));
    for(const t of [this.white,this.map,this.depth,this.heights,...this.buffers])t?.destroy();
    for(const tile of this.tiles)tile.buffer.destroy();
    this.stats.bytes=0;
    this.source.dispose();this.lost=true;
  }
}
