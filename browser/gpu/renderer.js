// Optional Parallax WebGPU backend. Keep all device state per renderer and
// share CPU-side scenes, materials and camera conventions with WebGL 2.
import {lookAt, perspective, multiply, normalize, transform, vertexData} from '../engine/scene.js';
import {checkSurface} from './surface.js';
import {surface, mip} from './programs.js';

const daylight={sky:[1.91,2.01,2.16],ground:[.78,.81,1.1],sun:[2.5,2.22,1.82],fog:[.47,.76,.96],near:14,far:130};
const white=[1,1,1],black=[0,0,0];
const textureFormat='rgba8unorm-srgb',depthFormat='depth24plus';
const attributes=(start,offsets,formats)=>offsets.map((offset,i)=>({shaderLocation:start+i,offset,format:'float32x'+formats[i]}));
const buffers=[
  {arrayStride:44,attributes:attributes(0,[0,12,24,36],[3,3,3,2])},
  {arrayStride:76,stepMode:'instance',attributes:attributes(4,[0,16,32,48,64],[4,4,4,4,3])}
];

export async function createGPU(canvas,{shadows=true,samples=4,powerPreference='low-power',onLost}={}){
  if(![1,4].includes(samples))throw new RangeError('WebGPU requires 1 or 4 samples');
  if(!globalThis.navigator?.gpu)throw new Error('WebGPU is unavailable in this browser or origin');
  // Prefer the display adapter on hybrid laptops. A discrete adapter can
  // succeed at requestDevice yet fail when importing the swapchain image.
  const gpu=navigator.gpu;
  let adapter=await gpu.requestAdapter({powerPreference});
  // On a cold Chrome 159 Vulkan startup the first probe can resolve to
  // null while the display surface changes. Retry that result once, with
  // the same preference. Denied or rejected requests propagate immediately.
  if(adapter===null)adapter=await gpu.requestAdapter({powerPreference});
  if(!adapter)throw new Error('No WebGPU adapter available');
  const device=await adapter.requestDevice();
  const renderer=new GPU(canvas,device,adapter.info,shadows,samples);
  let fault,ready=false;
  const fail=error=>{
    if(renderer.disposed)return;
    fault=error;
    renderer.dispose();
    if(ready)onLost?.(error);
  };
  device.lost.then(info=>fail(new Error('WebGPU device lost. '+info.message)));
  device.onuncapturederror=event=>{
    event.preventDefault();
    fail(new Error('WebGPU error. '+event.error.message));
  };
  try{
    device.pushErrorScope('validation');
    await renderer.init();
    const invalid=await device.popErrorScope();
    if(fault)throw fault;
    if(invalid)throw new Error(invalid.message);
    ready=true;
    return renderer;
  }catch(error){
    renderer.dispose();
    throw fault??error;
  }
}

class GPU {
  constructor(canvas,device,adapterInfo,shadows,samples){
    this.backend='webgpu';this.canvas=canvas;this.device=device;this.adapterInfo=adapterInfo;
    this.samples=samples;this.shadows=shadows;this.disposed=false;
    this.stats={calls:0,triangles:0,shadowCalls:0,geometries:0,textures:0};
    this.geometries=new Map();this.textures=new Map();
    this.opaque=[];this.transparent=[];
    this.uniformStride=Math.max(256,device.limits.minUniformBufferOffsetAlignment);
    this.vp=new Float32Array(16);this.sunVP=new Float32Array(16);
  }

  async init(){
    const d=this.device,format=this.format=navigator.gpu.getPreferredCanvasFormat();
    checkSurface(this.canvas,d,format);
    const both=GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,fragment=GPUShaderStage.FRAGMENT;
    this.uniformLayout=d.createBindGroupLayout({entries:[
      {binding:0,visibility:both,buffer:{minBindingSize:224}},
      {binding:1,visibility:both,buffer:{minBindingSize:128,hasDynamicOffset:true}}
    ]});
    this.materialLayout=d.createBindGroupLayout({entries:[
      {binding:0,visibility:fragment,texture:{}},
      {binding:1,visibility:fragment,sampler:{}},
      {binding:2,visibility:fragment,texture:{sampleType:'depth'}},
      {binding:3,visibility:fragment,sampler:{type:'comparison'}}
    ]});
    const shadowLayout=d.createPipelineLayout({bindGroupLayouts:[this.uniformLayout]});
    const layout=d.createPipelineLayout({bindGroupLayouts:[this.uniformLayout,this.materialLayout]});
    const module=d.createShaderModule({label:'Parallax surface',code:surface});
    const pipelines=[];
    // Opaque, alpha and additive each have a one- and two-sided variant.
    for(const mode of ['opaque','alpha','add','shadow']){
      for(const cullMode of ['back','none']){
        const shadow=mode==='shadow',transparent=mode==='alpha'||mode==='add';
        const blend=transparent?{
          color:{srcFactor:'src-alpha',dstFactor:mode==='add'?'one':'one-minus-src-alpha'},
          alpha:{srcFactor:'one',dstFactor:'one-minus-src-alpha'}
        }:undefined;
        pipelines.push(d.createRenderPipelineAsync({
          label:'Parallax '+mode+' '+cullMode,
          layout:shadow?shadowLayout:layout,primitive:{cullMode},
          vertex:{module,entryPoint:shadow?'shadow':'vertex',buffers},
          fragment:shadow?undefined:{module,entryPoint:'color',targets:[{format,blend}]},
          depthStencil:{format:depthFormat,depthWriteEnabled:!transparent,depthCompare:'less-equal'},
          multisample:{count:shadow?1:this.samples}
        }));
      }
    }
    const levels=d.createShaderModule({label:'Parallax mipmaps',code:mip});
    pipelines.push(d.createRenderPipelineAsync({label:'Parallax mipmaps',layout:'auto',
      vertex:{module:levels,entryPoint:'triangle'},
      fragment:{module:levels,entryPoint:'average',targets:[{format:textureFormat}]}}));
    this.pipelines=await Promise.all(pipelines);
    this.mipPipeline=this.pipelines.pop();
    const side=this.shadows?1024:1;
    this.shadow=d.createTexture({size:[side,side],format:depthFormat,
      usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.TEXTURE_BINDING});
    this.shadowView=this.shadow.createView();
    this.comparison=d.createSampler({compare:'less-equal',minFilter:'linear',magFilter:'linear'});
    this.sampler=d.createSampler({addressModeU:'repeat',addressModeV:'repeat',
      minFilter:'linear',magFilter:'linear',mipmapFilter:'linear'});
    this.blank=this.texture(null);
    // Keep a failed adapter or shader probe from consuming the caller's canvas.
    this.context=this.canvas.getContext('webgpu');
    if(!this.context)throw new Error('WebGPU needs a fresh canvas');
    this.context.configure({device:d,format,alphaMode:'opaque'});
  }

  resize(w,h,ratio=1){
    if(this.disposed)throw new Error('Disposed renderer');
    const width=Math.max(1,Math.round(w*ratio)),height=Math.max(1,Math.round(h*ratio));
    if(![w,h,ratio].every(Number.isFinite)||ratio<=0||Math.max(width,height)>this.device.limits.maxTextureDimension2D)
      throw new RangeError('Invalid WebGPU viewport');
    if(this.canvas.width!==width)this.canvas.width=width;
    if(this.canvas.height!==height)this.canvas.height=height;
  }

  targets(w,h){
    if(this.depth?.width===w&&this.depth.height===h)return;
    this.depth?.destroy();this.msaa?.destroy();
    const target=format=>this.device.createTexture({size:[w,h],format,
      sampleCount:this.samples,usage:GPUTextureUsage.RENDER_ATTACHMENT});
    this.depth=target(depthFormat);this.depthView=this.depth.createView();
    if(this.samples>1){
      this.msaa=target(this.format);
      this.msaaView=this.msaa.createView();
    }
  }

  mipmaps(texture){
    const d=this.device,encoder=d.createCommandEncoder();
    let view=texture.createView({baseMipLevel:0,mipLevelCount:1});
    for(let level=1;level<texture.mipLevelCount;level++){
      const source=d.createBindGroup({layout:this.mipPipeline.getBindGroupLayout(0),entries:[
        {binding:0,resource:view},{binding:1,resource:this.sampler}]});
      view=texture.createView({baseMipLevel:level,mipLevelCount:1});
      const pass=encoder.beginRenderPass({colorAttachments:[{view,loadOp:'clear',storeOp:'store'}]});
      pass.setPipeline(this.mipPipeline);pass.setBindGroup(0,source);pass.draw(3);pass.end();
    }
    d.queue.submit([encoder.finish()]);
  }

  texture(image,stage){
    if(this.textures.has(image))return this.textures.get(image).binding;
    const d=this.device,w=image?image.width:1,h=image?image.height:1;
    if(![w,h].every(x=>Number.isInteger(x)&&x>0&&x<=d.limits.maxTextureDimension2D))
      throw new RangeError('Invalid WebGPU texture dimensions');
    const levels=1+Math.floor(Math.log2(Math.max(w,h)));
    const tex=d.createTexture({size:[w,h],format:textureFormat,mipLevelCount:levels,
      usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.RENDER_ATTACHMENT});
    try{
      if(image){
        const copy=(y,rows)=>{
          d.queue.copyExternalImageToTexture({source:image,origin:[0,y]},{texture:tex,origin:[0,y]},[w,rows]);
          if(y+rows===h&&levels>1)this.mipmaps(tex);
        };
        if(stage)stage(h,w*4,copy);else copy(0,h);
      }else d.queue.writeTexture({texture:tex},new Uint8Array([255,255,255,255]),{},[1,1]);
      const binding=d.createBindGroup({layout:this.materialLayout,entries:[
        {binding:0,resource:tex.createView()},{binding:1,resource:this.sampler},
        {binding:2,resource:this.shadowView},{binding:3,resource:this.comparison}
      ]});
      this.textures.set(image,{tex,binding});
      if(image)this.stats.textures++;
      return binding;
    }catch(error){tex.destroy();throw error;}
  }

  buffer(bytes,usage){
    const size=Math.ceil(bytes/4)*4;
    if(size>this.device.limits.maxBufferSize)throw new RangeError('WebGPU buffer exceeds device limit');
    return this.device.createBuffer({size,usage:usage|GPUBufferUsage.COPY_DST});
  }

  geometry(g,stage){
    const current=this.geometries.get(g);
    if(current){
      if(current.version!==g.version){
        const {vertices}=current;
        if(!vertices||!Number.isSafeInteger(g.version)||!g.n||g.p.length!==g.n.length||
           g.p.length*11!==vertices.length*3)throw new RangeError('Invalid pose buffer');
        for(let a=0,b=0;a<g.p.length;a+=3,b+=11){
          for(let k=0;k<3;k++){
            vertices[b+k]=g.p[a+k];vertices[b+3+k]=g.n[a+k];
            if(!Number.isFinite(vertices[b+k])||!Number.isFinite(vertices[b+3+k]))throw new RangeError('Invalid pose');
          }
        }
        this.device.queue.writeBuffer(current.vertex,0,vertices);
        current.version=g.version;
      }
      return current;
    }
    const dynamic=g.dynamic||g.version!==undefined;
    if(dynamic&&(!Number.isSafeInteger(g.version)||!g.n))throw new RangeError('Invalid dynamic geometry');
    const {vertices,indices}=vertexData(g);
    const vertex=this.buffer(vertices.byteLength,GPUBufferUsage.VERTEX);
    // A triangle's three uint16 indices need two trailing bytes for writeBuffer.
    const packed=indices.byteLength%4?new Uint16Array(indices.length+1):indices;
    if(packed!==indices)packed.set(indices);
    const index=this.buffer(packed.byteLength,GPUBufferUsage.INDEX);
    if(stage){
      // GPUQueue offsets and writes must both be multiples of four bytes.
      for(const [buffer,data] of [[vertex,vertices],[index,packed]]){
        stage(data.byteLength/4,4,(start,n)=>
          this.device.queue.writeBuffer(buffer,start*4,data.buffer,data.byteOffset+start*4,n*4));
      }
    }else{
      this.device.queue.writeBuffer(vertex,0,vertices);
      this.device.queue.writeBuffer(index,0,packed);
    }
    const state={vertex,index,count:indices.length,format:indices.BYTES_PER_ELEMENT===2?'uint16':'uint32',version:g.version};
    if(dynamic)state.vertices=vertices;
    this.geometries.set(g,state);this.stats.geometries++;
    return state;
  }

  gather(node,parent){
    if(!node.visible)return;
    transform(node.local,node);
    if(parent)multiply(node.world,parent,node.local);else node.world.set(node.local);
    if(node.geometry){
      if(node.data&&(!Number.isInteger(node.count)||node.count<0||node.count>node.capacity))
        throw new RangeError('Invalid batch length');
      if(!node.data||node.count){
        (node.material.transparent?this.transparent:this.opaque).push(node);
        if(node.data)this.batchCount+=node.count;
      }
    }
    for(const child of node.children)this.gather(child,node.world);
  }

  // A single upload per frame for camera + aligned object uniforms, and
  // another for instance matrices and colors. Ordinary meshes use slot 0.
  reserve(count){
    const stride=this.uniformStride;
    if(!this.uniforms||this.uniforms.size<stride*(count+1)){
      const capacity=Math.max(16,2**Math.ceil(Math.log2(count+1)));
      const next=this.buffer(stride*capacity,GPUBufferUsage.UNIFORM);
      this.uniforms?.destroy();this.uniforms=next;
      this.params=new Float32Array(next.size/4);
      this.bindings=this.device.createBindGroup({layout:this.uniformLayout,entries:[
        {binding:0,resource:{buffer:next,size:224}},
        {binding:1,resource:{buffer:next,size:128}}
      ]});
    }
    if(!this.instances||this.instances.size<76*this.batchCount){
      const next=this.buffer(76*2**Math.ceil(Math.log2(this.batchCount)),GPUBufferUsage.VERTEX);
      this.instances?.destroy();this.instances=next;
      this.data=new Float32Array(next.size/4);
      this.data.set([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1,1,1,1]);
    }
  }

  prepare(scene,camera,w,h){
    const {eye,target,fov,near,far}=camera;
    const view=this.view=lookAt(eye,target);
    this.projection=perspective(fov,w/h,near,far);
    multiply(this.vp,this.projection,view);
    const light=scene.light??daylight,dir=normalize(light.direction??[-14,24,11]);
    const focus=light.target??[0,0,-6],z=light.size??14;
    const lightView=lookAt(dir.map((v,k)=>v*z*2.3+focus[k]),focus);
    multiply(this.sunVP,[1/z,0,0,0,0,1/z,0,0,0,0,-1/(2.25*z),0,0,0,-2.3/2.25,1],lightView);
    this.opaque.length=this.transparent.length=0;this.batchCount=1;
    this.gather(scene,null);
    const depth=n=>view[2]*n.world[12]+view[6]*n.world[13]+view[10]*n.world[14];
    this.transparent.sort((a,b)=>depth(a)-depth(b));
    const count=this.opaque.length+this.transparent.length;
    this.reserve(count);
    const p=this.params;
    p.set(this.vp);p.set(this.sunVP,16);p.set(eye,32);p[35]=light.near;p.set(dir,36);p[39]=light.far;
    p.set(light.sky,40);p.set(light.ground,44);p.set(light.sun,48);p.set(light.fog,52);
    let row=0,instance=1;
    for(const list of [this.opaque,this.transparent])for(const node of list){
      const m=node.material,j=++row*this.uniformStride/4;
      p.set(node.world,j);p.set(m.color??white,j+16);p[j+19]=m.opacity??1;
      p.set(m.emission??black,j+20);p[j+23]=m.textureGlow??0;
      p[j+24]=m.roughness??1;p[j+25]=m.metallic??0;p[j+26]=m.cutoff??0;
      p[j+27]=this.shadows&&node.receiveShadow?1:0;p[j+28]=m.unlit?0:1;p[j+29]=m.rim?1:0;
      if(node.data){
        this.data.set(node.data.subarray(0,node.count*19),instance*19);
        instance+=node.count;
      }
      this.geometry(node.geometry);
      if(m.map)this.texture(m.map);
    }
    this.device.queue.writeBuffer(this.uniforms,0,p,0,(count+1)*this.uniformStride/4);
    this.device.queue.writeBuffer(this.instances,0,this.data,0,instance*19);
  }

  draw(pass,shadow){
    let row=0,instance=1,active;
    pass.setVertexBuffer(1,this.instances);
    const batches=shadow?[this.opaque]:[this.opaque,this.transparent];
    for(const list of batches)for(const node of list){
      const offset=++row*this.uniformStride,first=node.data?instance:0,count=node.data?node.count:1;
      if(node.data)instance+=count;
      if(shadow&&!node.castShadow)continue;
      const m=node.material,geo=this.geometries.get(node.geometry);
      const pipeline=this.pipelines[(shadow?6:m.transparent?(m.additive?4:2):0)+(m.doubleSided?1:0)];
      if(active!==pipeline){pass.setPipeline(pipeline);active=pipeline;}
      pass.setBindGroup(0,this.bindings,[offset]);
      if(!shadow)pass.setBindGroup(1,m.map?this.textures.get(m.map).binding:this.blank);
      pass.setVertexBuffer(0,geo.vertex);
      pass.setIndexBuffer(geo.index,geo.format);
      pass.drawIndexed(geo.count,count,0,0,first);
      if(shadow)this.stats.shadowCalls++;
      else{this.stats.calls++;this.stats.triangles+=geo.count/3*count;}
    }
    pass.end();
  }

  render(scene,camera){
    if(this.disposed)throw new Error('Disposed renderer');
    const {width:w,height:h}=this.canvas;
    this.stats.calls=this.stats.shadowCalls=this.stats.triangles=0;
    this.prepare(scene,camera,w,h);
    this.targets(w,h);
    // A scene may provide a full-screen background. Cache it only for
    // that scene and device. It shares the color pass and never writes depth.
    if(this.createBackdrop!==scene.createBackgroundGPU){
      this.backdrop?.dispose();
      this.backdrop=scene.createBackgroundGPU?.(this.device,this.format,this.samples);
      this.createBackdrop=scene.createBackgroundGPU;
    }
    const encoder=this.device.createCommandEncoder();
    const depth=view=>({view,depthClearValue:1,depthLoadOp:'clear',depthStoreOp:'store'});
    if(this.shadows)this.draw(encoder.beginRenderPass({
      colorAttachments:[],depthStencilAttachment:depth(this.shadowView)
    }),true);
    const target=this.context.getCurrentTexture().createView();
    const color=encoder.beginRenderPass({
      colorAttachments:[{view:this.msaaView??target,resolveTarget:this.msaaView?target:undefined,
        clearValue:[...(scene.clear??[.46,.67,.84]),1],loadOp:'clear',storeOp:this.msaaView?'discard':'store'}],
      depthStencilAttachment:depth(this.depthView)
    });
    this.backdrop?.draw(color,this.view,this.projection);
    this.draw(color,false);
    this.device.queue.submit([encoder.finish()]);
    return this.stats;
  }

  dispose(){
    if(this.disposed)return;
    this.disposed=true;
    this.device.onuncapturederror=null;
    this.backdrop?.dispose();
    this.backdrop=this.createBackdrop=null;
    this.context?.unconfigure();
    this.uniforms?.destroy();this.instances?.destroy();
    this.depth?.destroy();this.msaa?.destroy();this.shadow?.destroy();
    for(const {vertex,index} of this.geometries.values()){vertex.destroy();index.destroy();}
    for(const {tex} of this.textures.values())tex.destroy();
    this.geometries.clear();this.textures.clear();
    this.opaque.length=this.transparent.length=0;
    this.data=this.params=null;
    this.device.destroy();
  }
}
