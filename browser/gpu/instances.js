// Instanced boxes, metres, column-major orthographic cameras, GL clip depth.
// One compute workgroup per view. Each of its 64 lanes visits up to 64
// consecutive boxes. Prefixes preserve submission order across GPU schedules.
const commonBoxes=`
struct Frame { camera:mat4x4f, sun:mat4x4f, time:f32, count:u32 }
struct Box { data:array<f32,14> }
@group(0) @binding(0) var<uniform> frame:Frame;
@group(0) @binding(1) var<storage,read> boxes:array<Box>;
fn center(b:Box)->vec3f {return vec3f(b.data[0],b.data[1],b.data[2]);}
fn size(b:Box)->vec3f {return vec3f(b.data[3],b.data[4],b.data[5]);}
`;

const compactBoxes=commonBoxes+`
@group(0) @binding(2) var<storage,read_write> order:array<u32>;
@group(0) @binding(3) var<storage,read_write> draws:array<vec4u>;
var<workgroup> offsets:array<u32,64>;
@compute @workgroup_size(64)
fn compact(@builtin(workgroup_id) group:vec3u,@builtin(local_invocation_index) lane:u32){
  let passId=group.x;
  var m=frame.camera;
  if(passId==0u){m=frame.sun;}
  let r=transpose(m);
  let projected=vec3f(length(r[0].xyz),length(r[1].xyz),length(r[2].xyz));
  let start=lane*64u;
  let end=min(start+64u,frame.count);
  var masks=vec2u(0u);
  var hits=0u;
  for(var i=start;i<end;i++){
    let b=boxes[i];
    let p=m*vec4f(center(b),1);
    // Conservative sphere, including tilted and edge-crossing boxes.
    let radius=0.5*length(size(b));
    if(all(abs(p.xyz)<=vec3f(1.00001)+projected*radius)){
      let word=(i-start)>>5u;
      masks[word]|=1u<<(i&31u);
      hits++;
    }
  }
  offsets[lane]=hits;
  workgroupBarrier();
  if(lane==0u){
    var n=0u;
    for(var i=0u;i<64u;i++){
      let add=offsets[i];
      offsets[i]=n;
      n+=add;
    }
    draws[passId]=vec4u(36u,n,0u,0u);
  }
  workgroupBarrier();
  var dst=passId*4096u+offsets[lane];
  for(var j=0u;j<2u;j++){
    var bits=masks[j];
    while(bits!=0u){
      order[dst]=start+j*32u+firstTrailingBit(bits);
      bits&=bits-1u;
      dst++;
    }
  }
}
`;

const boxVertex=commonBoxes+`
@group(0) @binding(2) var<storage,read> order:array<u32>;
struct Varying {
  @builtin(position) pos:vec4f,
  @location(0) point:vec3f,
  @location(1) normal:vec3f,
  @location(2) face:vec2f,
  @location(3) @interpolate(flat) tint:vec4f
}
fn turn(b:Box,p:vec3f)->vec3f{
  let q=vec3f(b.data[6],b.data[7],b.data[8]);
  return p+2.*cross(q,cross(q,p)+b.data[9]*p);
}
fn clip(p:vec4f)->vec4f{return vec4f(p.xy,(p.z+p.w)*.5,p.w);}
@vertex fn depth(@location(0) p:vec3f,@builtin(instance_index) id:u32)->@builtin(position) vec4f{
  let b=boxes[order[id]];
  return clip(frame.sun*vec4f(center(b)+turn(b,p*size(b)),1));
}
@vertex fn color(@location(0) p:vec3f,@location(1) n:vec3f,@builtin(instance_index) id:u32)->Varying{
  let b=boxes[order[4096u+id]];
  let local=p*size(b);
  let point=center(b)+turn(b,local);
  let uv=select(select(local.xy,local.zy,abs(n.x)>.5),local.xz,abs(n.y)>.5);
  return Varying(clip(frame.camera*vec4f(point,1)),point,turn(b,n),uv,
    vec4f(b.data[10],b.data[11],b.data[12],b.data[13]));
}
@group(0) @binding(3) var shadowMap:texture_depth_2d;
fn shadow(point:vec3f)->f32{
  let p=(frame.sun*vec4f(point,1)).xyz*.5+vec3f(.5);
  if(any(abs(p.xy-vec2f(.5))>vec2f(.498))){return 0.;}
  let pixel=vec2i(vec2f(p.x,1.-p.y)*vec2f(textureDimensions(shadowMap)));
  var dark=0.;
  for(var i=-1;i<=1;i++){for(var j=-1;j<=1;j++){
    let z=textureLoad(shadowMap,pixel+vec2i(i,j),0);
    dark+=step(z+.00024,p.z);
  }}
  return dark/9.;
}
`;

// batch supplies a triangle cube, position and normal, and 14 floats per
// instance: centre, dimensions, unit quaternion XYZW and linear RGBA/flag.
// The consumer provides a fragment shader and decides how to recover loss.
export async function createGPUInstances(canvas,batch,fragment,probe,onLost,capture=null){
  if(!navigator.gpu)throw Error('WebGPU unavailable for this browser or origin.');
  const opts={powerPreference:'high-performance'};
  const adapter=await navigator.gpu.requestAdapter(opts)??await navigator.gpu.requestAdapter(opts);
  if(!adapter)throw Error('No WebGPU adapter.');
  const {data,vertices,box,take}=batch;
  if(data.length!==4096*14||vertices.length!==36*6)throw Error('Unexpected instance layout.');
  const d=await adapter.requestDevice(),fmt=capture?'rgba8unorm':navigator.gpu.getPreferredCanvasFormat();
  let ctx,colour,depthTarget,closed=false,ready=false,fault=null,reading=false;
  const dispose=()=>{
    if(closed)return;
    closed=true;ctx?.unconfigure();d.destroy();
  };
  const fail=error=>{
    if(closed)return;
    fault=error;dispose();
    if(ready)onLost(error);
  };
  d.lost.then(info=>fail(Error('WebGPU device lost. '+info.message)));
  d.onuncapturederror=e=>{e.preventDefault();fail(Error(e.error.message));};
  try{
    d.pushErrorScope('validation');
    const U=GPUBufferUsage,T=GPUTextureUsage;
    const buffer=(size,usage)=>d.createBuffer({size,usage});
    const mesh=buffer(vertices.byteLength,U.VERTEX|U.COPY_DST);
    const params=buffer(144,U.UNIFORM|U.COPY_DST);
    const shapes=buffer(data.byteLength,U.STORAGE|U.COPY_DST);
    const indices=buffer(4096*2*4,U.STORAGE);
    const commands=buffer(32,U.STORAGE|U.INDIRECT|U.COPY_SRC);
    d.queue.writeBuffer(mesh,0,vertices);
    const shadow=d.createTexture({size:[2048,2048],format:'depth24plus',
      usage:T.RENDER_ATTACHMENT|T.TEXTURE_BINDING}).createView();
    const module=d.createShaderModule({label:'Box surfaces',code:boxVertex+fragment});
    const computeModule=d.createShaderModule({label:'Box visibility',code:compactBoxes});
    const buffers=[{arrayStride:24,attributes:[
      {shaderLocation:0,offset:0,format:'float32x3'},{shaderLocation:1,offset:12,format:'float32x3'}]}];
    const pipeline={layout:'auto',primitive:{cullMode:'back'}};
    const depthStencil={format:'depth24plus',depthWriteEnabled:true,depthCompare:'less'};
    const [compact,sun,main]=await Promise.all([
      d.createComputePipelineAsync({layout:'auto',compute:{module:computeModule,entryPoint:'compact'}}),
      d.createRenderPipelineAsync({...pipeline,vertex:{module,buffers,entryPoint:'depth'},
        depthStencil:{...depthStencil,depthBias:5,depthBiasSlopeScale:2.2}}),
      d.createRenderPipelineAsync({...pipeline,vertex:{module,buffers,entryPoint:'color'},depthStencil,
        fragment:{module,entryPoint:'surface',targets:[{format:fmt}]},multisample:{count:4}})
    ]);
    const group=(p,last)=>d.createBindGroup({layout:p.getBindGroupLayout(0),entries:[
      ...[params,shapes,indices].map((buffer,binding)=>({binding,resource:{buffer}})),
      ...(last?[{binding:3,resource:last}]:[])
    ]});
    const cullGroup=group(compact,{buffer:commands}),sunGroup=group(sun),mainGroup=group(main,shadow);
    ctx=capture?capture(canvas,d,fail):probe(canvas,d,fmt);
    const validation=await d.popErrorScope();
    if(fault||validation)throw fault??Error(validation.message);
    let w=0,h=0;
    const uniform=new Float32Array(36),words=new Uint32Array(uniform.buffer);
    const depthAttachment=view=>({view,depthLoadOp:'clear',depthClearValue:1,depthStoreOp:'store'});
    function draw(camera,time,light){
      const count=take();
      if(closed)return 0;
      if(canvas.width!==w||canvas.height!==h){
        w=canvas.width;h=canvas.height;
        if(w*h>4700000||Math.max(w,h)>d.limits.maxTextureDimension2D)throw Error('WebGPU target exceeds the view budget.');
        const target=format=>d.createTexture({size:[w,h],format,sampleCount:4,usage:T.RENDER_ATTACHMENT});
        depthTarget?.destroy();colour?.destroy();
        depthTarget=target('depth24plus');colour=target(fmt);
      }
      uniform.set(camera,0);uniform.set(light,16);uniform[32]=time;words[33]=count;
      d.queue.writeBuffer(params,0,uniform);
      if(count)d.queue.writeBuffer(shapes,0,data,0,count*14);
      const enc=d.createCommandEncoder();
      const c=enc.beginComputePass();
      c.setPipeline(compact);c.setBindGroup(0,cullGroup);c.dispatchWorkgroups(2);c.end();
      function pass(p,bindings,offset,view,colorAttachments){
        const r=enc.beginRenderPass({colorAttachments,depthStencilAttachment:depthAttachment(view)});
        r.setPipeline(p);r.setBindGroup(0,bindings);r.setVertexBuffer(0,mesh);
        r.drawIndirect(commands,offset);r.end();
      }
      pass(sun,sunGroup,0,shadow,[]);
      pass(main,mainGroup,16,depthTarget.createView(),[{view:colour.createView(),
        resolveTarget:ctx.getCurrentTexture().createView(),clearValue:[.07,.39,.5,1],loadOp:'clear',storeOp:'discard'}]);
      d.queue.submit([enc.finish()]);
      ctx.present?.();
      return count;
    }
    async function counts(){
      if(reading||closed)return null;
      const out=buffer(32,U.MAP_READ|U.COPY_DST);
      reading=true;
      try{
        const enc=d.createCommandEncoder();
        enc.copyBufferToBuffer(commands,0,out,0,32);
        d.queue.submit([enc.finish()]);
        await out.mapAsync(GPUMapMode.READ);
        const args=new Uint32Array(out.getMappedRange());
        return {shadow:args[1],camera:args[5]};
      }finally{out.destroy();reading=false;}
    }
    ready=true;
    const info=adapter.info;
    return {box,draw,counts,dispose,presentation:capture?'readback':ctx.presentation??'direct',flush:ctx.flush,get busy(){return !!ctx.busy;},lose:()=>d.destroy(),adapter:{
      vendor:info?.vendor,architecture:info?.architecture,fallback:info?.isFallbackAdapter}};
  }catch(error){
    dispose();throw fault??error;
  }
}
