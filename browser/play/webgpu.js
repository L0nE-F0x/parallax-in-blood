// Play renders the same scene and Cast as Stage. All GPU resources belong to
// one device, including the optional streamed layer. No gameplay state lives here.
import {SceneStage,tiers,scatter,ROW,INK} from './stage.js';
import {vertexData} from '../engine/scene.js';
import {playSurface} from '../gpu/surface.js';
import {captureTarget} from '../gpu/readback.js';
import {mip} from '../gpu/programs.js';
import {playWGSL} from './wgsl.js';
import {ComputeEffects} from './compute.js';
import {playDevice} from './gputime.js';

const depth='depth24plus',samples=4;
const attribute=(shaderLocation,offset,format)=>({shaderLocation,offset,format});
const vertex=(arrayStride,...attributes)=>({arrayStride,attributes});
const instances=(arrayStride,...attributes)=>({arrayStride,attributes,stepMode:'instance'});
const vec=(where,offset)=>attribute(where,offset,'float32x4');
export const meshes=[
  vertex(44,attribute(0,0,'float32x3'),attribute(1,12,'float32x3'),attribute(2,24,'float32x3'),attribute(3,36,'float32x2')),
  instances(ROW*4,vec(4,0),vec(5,16),vec(6,32),vec(7,48),vec(8,64),attribute(11,80,'float32')),
  vertex(12,attribute(9,0,'uint8x4'),attribute(10,4,'unorm16x4'))
];
const group=(device,layout,...items)=>device.createBindGroup({layout,entries:items.map((resource,binding)=>({binding,resource}))});
const linear={magFilter:'linear',minFilter:'linear',mipmapFilter:'linear'};

function layouts(device){
  const V=GPUShaderStage.VERTEX,F=GPUShaderStage.FRAGMENT;
  const texture=(sampleType='float',visibility=F)=>({visibility,texture:{sampleType}});
  const data=(type,visibility)=>({visibility,buffer:{type}});
  const layout=(...items)=>device.createBindGroupLayout({entries:items.map((item,binding)=>({binding,...item}))});
  const frameLayout=layout(data('uniform',V|F),data('read-only-storage',V),texture('depth'),
    // The shared lamp function is also reachable from the rain vertex
    // shader, even when specialization disables its shadow lookup.
    {visibility:V|F,sampler:{type:'comparison'}},texture('depth',V|F),texture('float',V|F),
    {visibility:V|F,sampler:{}},data('read-only-storage',F));
  const materialLayout=layout(data('uniform',V|F),texture(),texture(),texture(),texture(),{visibility:F,sampler:{}});
  return {frameLayout,materialLayout};
}

async function pipelines(gpu){
  const {device:d,format,frameLayout,materialLayout}=gpu;
  const shader=d.createShaderModule({code:playWGSL,label:'Play surfaces'});
  const diagnostic=(await shader.getCompilationInfo()).messages.find(m=>m.type==='error');
  if(diagnostic)throw Error('Play shader line '+diagnostic.lineNum+': '+diagnostic.message);
  const frame=d.createPipelineLayout({bindGroupLayouts:[frameLayout]});
  const scene=d.createPipelineLayout({bindGroupLayouts:[frameLayout,materialLayout]});
  const copy=d.createShaderModule({code:mip,label:'Play mipmaps'});
  const premultiplied={srcFactor:'one',dstFactor:'one-minus-src-alpha'};
  const blend={color:premultiplied,alpha:premultiplied};
  function make(name,buffers=[],topology='triangle-list',cullMode='none'){
    const caster=name==='depth',transparent=name==='sprite'||name==='air',solid=caster||name==='model';
    return d.createRenderPipelineAsync({label:'Play '+name+' '+cullMode,layout:solid?scene:frame,
      vertex:{module:shader,entryPoint:name+'VS',buffers},primitive:{topology,cullMode},
      fragment:{module:shader,entryPoint:name+'FS',targets:caster?[]:[{format,blend:transparent?blend:undefined}],
        constants:gpu.spot&&['model','ground','grass'].includes(name)?{spotEnabled:1}:{}},
      depthStencil:{format:depth,depthWriteEnabled:!transparent&&name!=='sky',depthCompare:'less-equal',
        depthBias:caster?2:0,depthBiasSlopeScale:caster?1.5:0},multisample:{count:caster?1:samples}});
  }
  const levels=format=>d.createRenderPipelineAsync({layout:'auto',vertex:{module:copy,entryPoint:'triangle'},
    fragment:{module:copy,entryPoint:'average',targets:[{format}]}});
  const tasks={
    model:make('model',meshes,'triangle-list','back'),twoSided:make('model',meshes),
    depth:make('depth',meshes,'triangle-list','back'),sheet:make('depth',meshes),
    ground:make('ground',[],'triangle-strip'),sky:make('sky'),
    grass:make('grass',[vertex(12,attribute(0,0,'float32x3')),instances(16,vec(1,0))]),
    sprite:make('sprite',[instances(INK*4,vec(0,0),vec(1,16),vec(2,32))],'triangle-strip'),
    motes:make('air',[instances(16,vec(0,0))],'triangle-strip'),rain:make('air',[instances(16,vec(0,0))]),
    rgba:levels('rgba8unorm'),srgb:levels('rgba8unorm-srgb')
  };
  return Object.fromEntries(await Promise.all(Object.entries(tasks).map(async ([k,v])=>[k,await v])));
}

// Probe a disposable canvas before adopting the player's. A provider that
// creates a device but silently displays transparent frames must still fail.
export async function openPlayGPU(canvas,{copy=false,effects=false,solids=false,profile=false,cull=false,shadowCull=false,spot=false,onLost}={}){
  const api=navigator.gpu,options={powerPreference:'high-performance'};
  if(!api)throw Error('WebGPU unavailable on this origin.');
  const choose=async()=>await api.requestAdapter(options)??await api.requestAdapter(options);
  const {adapter,device,timer}=await playDevice(choose,profile),info=adapter.info;
  const gpu={device,timer,samples,format:copy?'rgba8unorm':api.getPreferredCanvasFormat(),
    adapter:{vendor:info?.vendor,architecture:info?.architecture,fallback:info?.isFallbackAdapter},
    presentation:copy?'readback':'direct',effects,solids,cull,shadowCull,spot,closed:false};
  gpu.dispose=()=>{
    if(gpu.closed)return;
    gpu.closed=true;timer?.dispose();gpu.context?.unconfigure();device.destroy();
  };
  const fail=error=>{
    if(gpu.closed)return;
    gpu.fault=error;gpu.dispose();
    if(gpu.ready)onLost(error);
  };
  gpu.fail=fail;
  device.lost.then(info=>fail(Error('WebGPU device lost. '+info.message)));
  device.onuncapturederror=e=>{e.preventDefault();fail(Error(e.error.message));};
  try{
    device.pushErrorScope('validation');
    Object.assign(gpu,layouts(device));
    gpu.pipelines=await pipelines(gpu);
    if(copy)gpu.context=captureTarget(canvas,device,fail);
    else{
      gpu.context=playSurface(canvas,device,gpu.format);
      gpu.presentation=gpu.context.presentation??'direct';
    }
    const validation=await device.popErrorScope();
    if(validation||gpu.fault)throw gpu.fault??Error(validation.message);
    return gpu;
  }catch(error){gpu.dispose();throw gpu.fault??error;}
}

function texture(gpu,image,plain){
  const {device:d,pipelines:p}=gpu,w=image?.width??1,h=image?.height??1;
  if(![w,h].every(x=>Number.isInteger(x)&&x>0&&x<=d.limits.maxTextureDimension2D)||w*h>16777216)
    throw Error('Play texture exceeds the WebGPU device or 16 megapixel limit.');
  const n=1+Math.floor(Math.log2(Math.max(w,h))),T=GPUTextureUsage;
  const t=d.createTexture({size:[w,h],format:plain?'rgba8unorm':'rgba8unorm-srgb',mipLevelCount:n,
    usage:T.TEXTURE_BINDING|T.COPY_DST|T.RENDER_ATTACHMENT});
  try{
    if(image)d.queue.copyExternalImageToTexture({source:image},{texture:t},[w,h]);
    else d.queue.writeTexture({texture:t},new Uint8Array([255,255,255,255]),{},[1,1]);
    if(n>1){
      const pipe=plain?p.rgba:p.srgb,encoder=d.createCommandEncoder();
      const level=baseMipLevel=>t.createView({baseMipLevel,mipLevelCount:1});
      let view=level(0);
      for(let i=1;i<n;i++){
        const source=group(d,pipe.getBindGroupLayout(0),view,gpu.surfaceSampler);
        view=level(i);
        const pass=encoder.beginRenderPass({colorAttachments:[{view,loadOp:'clear',storeOp:'store'}]});
        pass.setPipeline(pipe);pass.setBindGroup(0,source);pass.draw(3);pass.end();
      }
      d.queue.submit([encoder.finish()]);
    }
    return t;
  }catch(error){t.destroy();throw error;}
}

export class WebGPUStage extends SceneStage{
  constructor(canvas,options,gpu){
    super(canvas,options);
    const d=gpu.device,B=GPUBufferUsage,T=GPUTextureUsage;
    this.gl=gpu;
    gpu.sampler=d.createSampler({...linear,addressModeU:'repeat',addressModeV:'repeat',maxAnisotropy:4});
    gpu.surfaceSampler=d.createSampler(linear);
    gpu.compare=d.createSampler({...linear,compare:'less-equal'});
    gpu.texture=(image,plain=false)=>texture(gpu,image,plain);
    this.white=gpu.texture(null).createView();
    this.dummy=d.createTexture({size:[1,1],format:depth,usage:T.TEXTURE_BINDING}).createView();
    this.maps=[new Map(),new Map()];
    this.uniform=new Float32Array(392);
    gpu.frameBuffer=this.buffer(this.uniform.byteLength,B.UNIFORM);
    const n=(this.cast?.joints??1)*12*(this.cast?.limit??1);
    if(n*4>d.limits.maxStorageBufferBindingSize)throw Error('Character palette exceeds the WebGPU storage limit.');
    this.poses=new Float32Array(n);
    this.joints=this.buffer(n*4,B.STORAGE);this.empty=true;
    this.water=this.buffer(64*4,B.STORAGE);
    const {blades,seeds,air}=scatter();
    this.blades=this.upload(blades);this.bladeCount=blades.length/3;
    this.seeds=this.upload(seeds);this.air=this.upload(air);
    for(const ink of [this.decals,this.sprites])ink.gpu=this.buffer(ink.data.byteLength,B.VERTEX);
    this.shadow();this.sprites.limit=tiers[this.tier].sprites;
    this.casters=this.bind(this.dummy,this.dummy,this.white);
    this.extras=gpu.effects?new ComputeEffects(d,gpu.format,samples,gpu.solids):null;
  }
  buffer(bytes,flags){
    const size=Math.ceil(bytes/4)*4;
    if(!size||size>this.gl.device.limits.maxBufferSize)throw Error('Invalid Play geometry buffer size.');
    return this.gl.device.createBuffer({size,usage:flags|GPUBufferUsage.COPY_DST});
  }
  upload(data,flags=GPUBufferUsage.VERTEX){
    const b=this.buffer(data.byteLength,flags);
    if(data.byteLength%4){
      const padded=new Uint8Array(b.size);
      padded.set(new Uint8Array(data.buffer,data.byteOffset,data.byteLength));
      this.gl.device.queue.writeBuffer(b,0,padded);
    }else this.gl.device.queue.writeBuffer(b,0,data);
    return b;
  }
  shadow(){
    const size=this.shadowSize=tiers[this.tier].shadow,T=GPUTextureUsage;
    this.shadowMap?.destroy();
    this.shadowMap=this.gl.device.createTexture({size:[size,size],format:depth,usage:T.TEXTURE_BINDING|T.RENDER_ATTACHMENT});
    this.gl.shadowView=this.shadowMap.createView();this.gl.sceneGroup=null;
    if(this.spot){
      this.spotSize=size/2;
      this.spotMap?.destroy();
      this.spotMap=this.gl.device.createTexture({size:[this.spotSize,this.spotSize],format:depth,
        usage:T.TEXTURE_BINDING|T.RENDER_ATTACHMENT,label:'Carried spotlight'});
      this.spotView=this.spotMap.createView();
      if(!this.spotBuffer){
        this.spotBuffer=this.buffer(this.uniform.byteLength,GPUBufferUsage.UNIFORM);
        this.spotGroup=this.bind(this.dummy,this.dummy,this.white,this.spotBuffer);
        this.spotFrame=new Float32Array(this.uniform.length);
      }
    }
  }
  retier(tier){
    if(!tiers[tier]||tier===this.tier)return;
    this.tier=tier;this.sprites.limit=tiers[tier].sprites;
    if(tiers[tier].shadow!==this.shadowSize)this.shadow();
  }
  bind(shadow,land,ground,buffer=this.gl.frameBuffer){
    const g=this.gl;
    return group(g.device,g.frameLayout,{buffer},{buffer:this.joints},shadow,g.compare,land,
      ground,g.surfaceSampler,{buffer:this.water});
  }
  image(source,plain=false){
    if(!source)return this.white;
    const cache=this.maps[+plain];
    if(!cache.has(source)){
      cache.set(source,this.gl.texture(source,plain).createView());this.stats.textures++;
    }
    return cache.get(source);
  }
  add(batch){
    const g=this.gl,B=GPUBufferUsage;
    const parts=batch.parts.map(({geometry,material:m})=>{
      const {skin}=geometry;
      const {vertices,indices}=vertexData(skin?{...geometry,p:skin.p,n:skin.n}:geometry);
      const links=new Uint8Array(vertices.length/11*12);
      if(skin){
        const weights=new Uint8Array(skin.weights.buffer,skin.weights.byteOffset,skin.weights.byteLength);
        for(let i=0;i<links.length/12;i++){
          links.set(skin.bones.subarray(i*4,i*4+4),i*12);
          links.set(weights.subarray(i*8,i*8+8),i*12+4);
        }
      }
      const surface=m.surfaceMap,over=surface?.override,emission=m.emissionMap?.factor??m.emission;
      const mask=(m.map?1:0)|(m.normalMap?2:0)|(surface?4:0)|(m.emissionMap?8:0);
      const factors=new Float32Array([m.color[0],m.color[1],m.color[2],mask,
        emission?.[0]??0,emission?.[1]??0,emission?.[2]??0,0,
        surface?.roughness??m.roughness??.7,surface?.metallic??m.metallic??0,m.textureGlow??0,m.unlit?1:0,
        m.normalMap?.scale??1,surface?.occlusion??0,over?.[0]??-1,over?.[1]??-1]);
      const binding=group(g.device,g.materialLayout,{buffer:this.upload(factors,B.UNIFORM)},this.image(m.map),
        this.image(m.normalMap?.map,true),this.image(surface?.map,true),this.image(m.emissionMap?.map),g.sampler);
      this.stats.geometries++;
      return {shape:this.upload(vertices),skin:this.upload(links),index:this.upload(indices,B.INDEX),binding,
        count:indices.length,type:indices.BYTES_PER_ELEMENT===2?'uint16':'uint32',two:!!m.doubleSided};
    });
    batch.gpu={buffer:this.buffer(batch.data.byteLength,B.VERTEX),parts};
    this.batches.push(batch);return batch;
  }
  targets(){
    const {width:w,height:h}=this.canvas,{device:d,format}=this.gl;
    if(this.depth?.width===w&&this.depth.height===h)return;
    if(w*h>3705000||Math.max(w,h)>d.limits.maxTextureDimension2D)throw Error('WebGPU target exceeds the viewport budget.');
    this.depth?.destroy();this.color?.destroy();
    const make=format=>d.createTexture({size:[w,h],format,sampleCount:samples,usage:GPUTextureUsage.RENDER_ATTACHMENT});
    this.depth=make(depth);this.color=make(format);
    this.depthView=this.depth.createView();this.colorView=this.color.createView();
  }
  drawModels(pass,casting,local=false){
    const {pipelines:p}=this.gl;
    for(const batch of this.batches)if(batch.count){
      pass.setVertexBuffer(1,batch.gpu.buffer);
      for(const part of batch.gpu.parts){
        pass.setPipeline(casting?(part.two?p.sheet:p.depth):(part.two?p.twoSided:p.model));
        pass.setBindGroup(1,part.binding);pass.setVertexBuffer(0,part.shape);pass.setVertexBuffer(2,part.skin);
        pass.setIndexBuffer(part.index,part.type);
        if(local&&batch.bearer>=0){
          // A lantern must cast past its own glass. Its batch can contain
          // other instances of the same model that still cast normally.
          const n=batch.bearer,after=batch.count-n-1;
          if(n){pass.drawIndexed(part.count,n);this.stats.shadowCalls++;}
          if(after){pass.drawIndexed(part.count,after,0,0,n+1);this.stats.shadowCalls++;}
          continue;
        }
        pass.drawIndexed(part.count,batch.count);
        if(casting)this.stats.shadowCalls++;
        else{this.stats.calls++;this.stats.triangles+=batch.count*(part.count/3);}
      }
    }
  }
  render(){
    const g=this.gl,{device:d,context:ctx,pipelines:p}=g,s=this.stats,land=this.land;
    if(g.closed)return null;
    this.targets();
    s.calls=s.triangles=s.shadowCalls=s.skinned=s.upload=0;
    const upload=(buffer,values,n=values.length)=>{
      if(n){d.queue.writeBuffer(buffer,0,values,0,n);s.upload+=n*4;}
    };
    if(this.cast&&(this.empty||this.cast.dirty)){
      const stride=this.cast.joints*12;
      upload(this.joints,this.poses,this.cast.fill(this.poses,stride)*stride);this.empty=false;
    }
    s.skinned=this.cast?.list.size??0;
    for(const batch of this.batches)upload(batch.gpu.buffer,batch.data,batch.count*ROW);
    if(this.wake)upload(this.water,this.wake);
    const enc=d.createCommandEncoder(),u=this.uniform;
    const sample=g.timer?.start(enc,this.effectTick,this.effectEpoch);
    if(land){
      land.castGPU(enc,this.view,this.projection,this.frame,sample,this.effectTick);
      land.stats.visibilityBytes=(land.stats.shadowVisibilityBytes??0)+(land.projector?.encode(enc,sample,land,this.frame)??0);
    }
    s.cullMode=land?.stats.cullMode??'none';
    u.set(this.frame);
    for(let i=0;i<3;i++){
      u.set(this.basis.subarray(i*3,i*3+3),324+i*4);
      u.set(this.rays.subarray(i*3,i*3+3),336+i*4);
    }
    u[327]=this.canvas.height;u[331]=(this.cast?.joints??1)*3;
    u.set(this.weather,348);u.set(this.weatherInk,352);u.fill(0,356);
    if(land){u.set(land.land,356);if(land.lights)u.set(land.lights,360);}
    const local=!!this.spot?.slot;
    if(local){
      // The game and the spotlight use the same depth pipeline, poses and
      // winding. A second uniform copy changes just the light transform.
      u.set(this.spot.matrix,360);
      this.spotFrame.set(u);this.spotFrame.set(this.spot.matrix,16);
      upload(this.spotBuffer,this.spotFrame);
    }
    upload(g.frameBuffer,u);
    if(!g.sceneGroup||this.lastLand!==land||this.lastMap!==land?.groundView){
      g.sceneGroup=this.bind(g.shadowView,land?.shadowView??this.spotView??this.dummy,land?.groundView??this.white);
      this.lastLand=land;this.lastMap=land?.groundView;
    }
    this.extras?.step(sample??enc,this);
    const attachment=view=>({view,depthLoadOp:'clear',depthClearValue:1,depthStoreOp:'store'});
    // A single timing interval covers both depth passes when enabled.
    const stamp=sample?.stamp('shadow'),start=stamp&&local?
      {querySet:stamp.querySet,beginningOfPassWriteIndex:stamp.beginningOfPassWriteIndex}:stamp;
    const caster=enc.beginRenderPass({timestampWrites:start,colorAttachments:[],depthStencilAttachment:attachment(g.shadowView)});
    caster.setBindGroup(0,this.casters);this.drawModels(caster,true);caster.end();
    this.spotDraws=0;
    if(local){
      const before=s.shadowCalls,end=stamp&&{querySet:stamp.querySet,endOfPassWriteIndex:stamp.endOfPassWriteIndex};
      const pass=enc.beginRenderPass({timestampWrites:end,colorAttachments:[],depthStencilAttachment:attachment(this.spotView)});
      pass.setBindGroup(0,this.spotGroup);this.drawModels(pass,true,true);pass.end();
      this.spotDraws=s.shadowCalls-before;
    }
    const pass=enc.beginRenderPass({timestampWrites:sample?.stamp('main'),colorAttachments:[{view:this.colorView,resolveTarget:ctx.getCurrentTexture().createView(),
      loadOp:'clear',clearValue:[0,0,0,1],storeOp:'discard'}],depthStencilAttachment:attachment(this.depthView)});
    pass.setBindGroup(0,g.sceneGroup);this.drawModels(pass,false);
    const tier=tiers[this.tier];
    if(this.options.grass){
      pass.setPipeline(p.grass);pass.setVertexBuffer(0,this.blades);pass.setVertexBuffer(1,this.seeds);
      pass.draw(this.bladeCount,tier.grass);s.calls++;s.triangles+=this.bladeCount/3*tier.grass;
    }
    if(land){
      const shadows=land.stats.draws,triangles=land.stats.triangles;
      s.shadowCalls+=shadows;
      land.paintGPU(pass);pass.setBindGroup(0,g.sceneGroup);
      s.calls+=land.stats.draws-shadows;s.triangles+=land.stats.triangles-triangles;
      s.regions=land.count.live;s.placements=land.count.placements;s.regionBytes=land.stats.bytes;
    }
    if(land||this.options.ground){pass.setPipeline(p.ground);pass.draw(4);s.calls++;}
    pass.setPipeline(p.sky);pass.draw(3);s.calls++;
    const rain=this.frame[127];
    if(this.options.air&&rain>=0){
      const n=rain>0?260>>this.tier:tier.air;
      pass.setPipeline(rain>0?p.rain:p.motes);pass.setVertexBuffer(0,this.air);
      pass.draw(rain>0?60:4,n);s.calls++;if(rain>0)s.triangles+=20*n;
    }
    for(const ink of [this.decals,this.sprites])if(ink.count){
      upload(ink.gpu,ink.data,ink.count*INK);
      pass.setPipeline(p.sprite);pass.setVertexBuffer(0,ink.gpu);pass.draw(4,ink.count);s.calls++;
    }
    s.sprites=this.decals.count+this.sprites.count;
    this.extras?.draw(pass);pass.end();
    sample?.resolve();
    d.queue.submit([enc.finish()]);
    sample?.collect();
    if(g.timer&&g.presentation==='bitmap'){
      const start=performance.now();
      ctx.present();
      g.timer.stats.bitmapPresentCpuMs=performance.now()-start;
    }else ctx.present?.();
    if(g.timer)s.profile={...g.timer.stats};
    if(!land)s.regions=s.placements=s.regionBytes=0;
    if(this.extras){s.calls+=this.extras.stats.draws;s.triangles+=this.extras.stats.triangles;}
    s.scenery=land?.stats.visible??0;s.effects=this.extras?.stats??null;
    return s;
  }
  collectProfile(){return this.gl.timer?.collectProfile()??[];}
  dispose(){this.extras?.dispose();this.gl.dispose();}
}
