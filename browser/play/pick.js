// Replay-only, one geometric sample at the centre of a draw-buffer pixel.
// Use the live pose, frustum, culling, winding and discard rules. Nothing here
// advances play, re-renders the canvas or decides coverage from a model box.
import {tiers} from './stage.js';
import {meshes} from './webgpu.js';
import {playWGSL,lookOf} from './wgsl.js';
import * as glsl from './programs.js';
import {program} from '../engine/renderer.js';
import {sceneryShader,sceneryLayout} from '../regions/gpulayer.js';
import regionGLSL from '../regions/shader.js';

const caches={pick:new WeakMap(),receiver:new WeakMap(),caster:new WeakMap()};
const MAX_ROWS=4096,MAX_ID=2147483646;
const need=(ok,why)=>{if(!ok)throw Error(why);};

function submitted(stage,target){
  const list=[],objects=[];
  let selected=null;
  for(const batch of stage.batches)if(batch.count){
    need(batch.ids&&objects.length+batch.count<=MAX_ROWS,'Missing or excessive replay geometry.');
    const first=objects.length;
    list.push({batch,first});
    for(let i=0;i<batch.count;i++){
      const id=batch.ids[2*i],source=batch.ids[2*i+1];
      if(id===target&&id)selected={batch,index:i,first};
      objects.push({kind:id?'object':'effect',id,source});
    }
  }
  return {list,objects,selected};
}

function decode(data,rows,regionIds){
  const [tag,row]=data,depth=tag?new Float32Array(data.buffer,data.byteOffset+8,1)[0]:1;
  need(depth>=0&&depth<=1,'Invalid pick depth.');
  if(tag===1){
    need(row<rows.objects.length,'Unknown model row.');
    return {...rows.objects[row],depth};
  }
  if(tag===4){
    const id=regionIds?.[row];
    need(Number.isInteger(id)&&id>=0&&id<=MAX_ID,'Unknown scenery row.');
    if(!id)return {kind:'grass',id,source:0,depth}; // a plant of a meadow
    return {kind:'scenery',id,source:id,depth};
  }
  const kind=['sky',null,'ground','grass'][tag];
  need(kind,'Unknown pick surface.');
  return {kind,id:0,source:0,depth};
}

// The centre texel answers "which submitted mesh is in this column?".
// A soft edge also receives contributions from neighbouring texels.
async function sunShadow(stage,x,y,kind,read){
  const unsupported=reason=>({supported:false,reason});
  if(stage.land)return unsupported('Streamed maps combine scenery cascades with the ordinary sun map. Inspect a grid scene.');
  if(kind==='sky')return unsupported('Select a solid surface under the sun.');
  const size=stage.shadowSize,m=stage.sunSpace;
  const texelMetres=2/(size*Math.hypot(m[0],m[4],m[8])),strength=stage.frame[39];
  const mask=await read(x,y,'receiver');
  const [u,v,z,light]=new Float32Array(mask.buffer,mask.byteOffset,4);
  if(u===-1)return unsupported('This surface faces away from the sun.');
  if(u===-2)return unsupported('This surface lies outside the sun map.');
  if(u===-3)return unsupported('This material ignores lighting.');
  need(u>0&&u<1&&v>0&&v<1&&z>=0&&z<=1&&light>=-.001&&light<=1.001&&
    strength>=0&&strength<=1&&Number.isFinite(texelMetres)&&texelMetres>0,'Invalid sun map sample.');
  const column=Math.floor(size*u),row=Math.floor(size*v);
  const caster=await read(column,size-row-1,'caster');
  return {supported:true,size,texelMetres,x:column,y:row,receiverDepth:z,
    visibility:Math.min(1,Math.max(0,light)),strength,caster};
}

export async function inspectPixel(stage,x,y,target,tick,stale,shadow=false){
  const {width,height}=stage.canvas,gpu=!!stage.gl.device;
  if(!Number.isInteger(x)||!Number.isInteger(y)||x<0||y<0||x>=width||y>=height)
    throw RangeError('Use a draw-buffer pixel inside '+width+'×'+height+', counting from (0,0) at the top left.');
  if(!Number.isInteger(target)||target<0||target>MAX_ID)throw RangeError('Use 0 or a positive game object ID up to '+MAX_ID+'.');
  if(typeof shadow!=='boolean')throw RangeError('Use true or false for the shadow probe.');
  const result={x,y,width,height,tick,backend:gpu?'webgpu':'webgl2',supported:false,hit:null,target:null,occluder:null};
  const rows=submitted(stage,target);
  const land=stage.land,runs=land?.runs;
  const moved=()=>land!==stage.land||land&&(land.lost||!runs||land.runs!==runs||
    land.count!==land.drawnCount||land.drawnRevision!==land.rules.changeRevision);
  need(!moved(),'World changed. Seek again before picking.');
  const count=land?.stats.visible??0;
  need(Number.isInteger(count)&&count>=0&&count<=65536,'Invalid scenery submission count.');
  const regionIds=count?land.rules.cullIds(count):null;
  if(count&&!regionIds)return {...result,reason:'Re-export with the current region module to inspect streamed placement IDs.'};
  const changed=()=>stale()||moved();
  const read=async(x,y,phase)=>{
    const data=gpu?await checkedGPU(stage,x,y,rows,changed,phase):webgl(stage,x,y,rows,phase);
    need(!changed(),'Frame changed during pixel inspection.');
    if(phase==='caster')return data[0]?decode(data,rows):null;
    return data;
  };
  const out=await read(x,y,'pick');
  const hit=decode(out,rows,regionIds);
  result.supported=true;result.hit=hit;
  if(target){
    const behind=decode(out.subarray(4),rows);
    const visible=hit.kind==='object'&&hit.id===target;
    const covered=!visible&&behind.kind==='object'&&behind.id===target;
    result.target={id:target,status:visible?'visible':covered?'occluded':rows.selected?'miss':'not-submitted',
      depth:visible?hit.depth:covered?behind.depth:null};
    if(covered)result.occluder=hit;
  }
  if(shadow)result.shadow=await sunShadow(stage,x,y,hit.kind,read);
  return result;
}

// The pick pass has its own frame copy. The weather row, unused by solid
// geometry, carries width, height and the original bottom-left pixel centre.
const crop=`
fn crop(p:vec4f)->vec4f {
  let size=frame.weather.xy;
  let delta=frame.weather.zw*2.-size;
  return vec4f(p.xy*size-p.w*delta,p.zw);
}
fn hit(kind:u32,row:u32,z:f32)->vec4u {return vec4u(kind,row,bitcast<u32>(z),0u);}
`;
const actor=`
struct Sample {
  @builtin(position) p:vec4f,
  @location(0) at:vec3f,
  @location(1) @interpolate(flat) fx:vec4f,
  @location(2) @interpolate(flat) opens:f32,
  @location(3) @interpolate(flat) row:u32,
  @location(4) coord:vec2f,
}
@vertex fn actorVS(v:Model,@location(12) row:u32)->Sample {
  let at=worldPose(v).point;
  return Sample(crop(clip(frame.camera*vec4f(at,1.))),at,v.effect,v.tint.a,row,v.uv);
}
@fragment fn actorFS(v:Sample,@builtin(front_facing) front:bool)->@location(0) vec4u {
  if(holed(v.coord)){discard;}
  _=coverage(v.at,v.fx,v.opens,frame.weather.zw,front);
  return hit(1u,v.row,v.p.z);
}
@vertex fn turfVS(@location(0) blade:vec3f,@location(1) tuft:vec4f)->@builtin(position) vec4f {
  return crop(grassVertex(blade,tuft).position);
}
@fragment fn turfFS(@builtin(position) p:vec4f)->@location(0) vec4u {return hit(3u,0u,p.z);}
@vertex fn floorVS(@builtin(vertex_index) i:u32,@builtin(instance_index) row:u32)->@builtin(position) vec4f {
  return crop(groundVertex(i,row).position);
}
@fragment fn floorFS(@builtin(position) p:vec4f)->@location(0) vec4u {return hit(2u,0u,p.z);}
`;
// Probe the actual light map at the same receiver, including material and
// weather normals. No additional shadow atlas or canvas attachment is needed.
const receiver=`
@vertex fn actorVS(v:Model)->ModelVarying {
  let pose=worldPose(v);
  return ModelVarying(crop(clip(frame.camera*vec4f(pose.point,1.))),pose.point,pose.normal,v.color*v.tint.rgb,v.uv,v.effect,v.tint.a);
}
@fragment fn actorFS(v:ModelVarying,@builtin(front_facing) front:bool)->@location(0) vec4u {
  let n=modelNormal(v,front);
  if(holed(v.coord)){discard;}
  _=coverage(v.at,v.fx,v.opens,frame.weather.zw,front);
  if(material.surface.w>.5){return bitcast<vec4u>(vec4f(-3,0,0,1));}
  return bitcast<vec4u>(castPoint(v.at,n));
}
@vertex fn turfVS(@location(0) blade:vec3f,@location(1) tuft:vec4f)->Grass {
  var v=grassVertex(blade,tuft);
  v.position=crop(v.position);
  return v;
}
@fragment fn turfFS(v:Grass)->@location(0) vec4u {
  return bitcast<vec4u>(castPoint(v.at,vec3f(0,1,0)));
}
@vertex fn floorVS(@builtin(vertex_index) i:u32,@builtin(instance_index) row:u32)->Ground {
  var v=groundVertex(i,row);
  v.position=crop(v.position);
  return v;
}
@fragment fn floorFS(v:Ground)->@location(0) vec4u {
  let sample=groundLight(v.world,max(fwidth(v.world),vec2f(1e-4)),frame.weather.zw,groundShape(v.shape));
  return bitcast<vec4u>(sample.map);
}`;
const caster=`
struct Blocker {
  @builtin(position) p:vec4f,
  @location(0) @interpolate(flat) dissolve:f32,
  @location(1) @interpolate(flat) row:u32,
  @location(2) coord:vec2f,
}
@vertex fn actorVS(v:Model,@location(12) row:u32)->Blocker {
  return Blocker(crop(clip(frame.sunSpace*vec4f(worldPose(v).point,1.))),v.effect.y,row,v.uv);
}
@fragment fn actorFS(v:Blocker)->@location(0) vec4u {
  if(holed(v.coord)||v.dissolve>.35){discard;}
  return hit(1u,v.row,v.p.z);
}`;
const scenery=`
struct SceneSample {
  @builtin(position) p:vec4f,
  @location(0) world:vec3f,
  @location(1) tex:vec2f,
  @location(2) @interpolate(flat) fade:f32,
  @location(3) @interpolate(flat) row:u32,
}
@vertex fn placeVS(i:Instance,@location(6) row:u32)->SceneSample {
  let world=swayed(i,placed(i,frame.land.w,frame.gale.xy,1.-smoothstep(90.,150.,distance(i.place.xz,eye().xz))),frame.gale.xy,hero().xyz);
  return SceneSample(crop(clip(frame.camera*vec4f(world,1.))),world,i.uv,i.mood.x,row);
}
@fragment fn placeFS(v:SceneSample,@builtin(front_facing) front:bool)->@location(0) vec4u {
  let alpha=leafAlpha(v.tex,textureSample(pigment,repeatMap,v.tex).a*paint.tint.a);
  sceneryCoverage(v.world-vec3f(0,frame.land.w,0),v.fade,alpha,frame.weather.zw,front);
  return hit(4u,v.row,v.p.z);
}
`;
const format='rgba32uint',depth='depth24plus';
const indexRows=shaderLocation=>({stepMode:'instance',arrayStride:4,attributes:[{shaderLocation,offset:0,format:'uint32'}]});
async function pipelines(stage,phase){
  const {device:d,frameLayout,materialLayout}=stage.gl;
  const casting=phase==='caster',sampling=phase==='receiver';
  const module=d.createShaderModule({label:'Play '+phase,code:lookOf(playWGSL,stage.gl.cinematic)+crop+(casting?caster:sampling?receiver:actor)});
  const frames=d.createPipelineLayout({bindGroupLayouts:[frameLayout]});
  const models=d.createPipelineLayout({bindGroupLayouts:[frameLayout,materialLayout]});
  const build=(name,buffers,cullMode='none',topology='triangle-list')=>d.createRenderPipelineAsync({
    label:phase+' '+name,layout:name==='actor'?models:frames,primitive:{topology,cullMode},
    vertex:{module,entryPoint:name+'VS',buffers},
    fragment:{module,entryPoint:name+'FS',targets:[{format}]},
    depthStencil:{format:depth,depthWriteEnabled:true,depthCompare:'less-equal',
      depthBias:casting?2:0,depthBiasSlopeScale:casting?1.5:0}
  });
  const actors=[...meshes,indexRows(12)];
  const grass=[{arrayStride:12,attributes:[{shaderLocation:0,offset:0,format:'float32x3'}]},
    {arrayStride:16,stepMode:'instance',attributes:[{shaderLocation:1,offset:0,format:'float32x4'}]}];
  const [front,both,turf,floor]=await Promise.all([build('actor',actors,'back'),build('actor',actors),
    !casting&&build('turf',grass),!casting&&build('floor',[],'none','triangle-strip')]);
  const material=stage.land?.material;
  let region=null;
  if(material){
    const pipeline=d.createPipelineLayout({bindGroupLayouts:[frameLayout,material]});
    const mod=d.createShaderModule({label:'Scenery pixel inspection',code:lookOf(sceneryShader,stage.gl.cinematic)+crop+scenery});
    region=await d.createRenderPipelineAsync({label:'Pick scenery',layout:pipeline,
      vertex:{module:mod,entryPoint:'placeVS',buffers:[...sceneryLayout,indexRows(6)]},
      fragment:{module:mod,entryPoint:'placeFS',targets:[{format}]},
      depthStencil:{format:depth,depthWriteEnabled:true,depthCompare:'less-equal'}});
  }
  const value={front,both,turf,floor,region,material};
  caches[phase].set(stage,value);return value;
}

async function checkedGPU(stage,x,y,rows,stale,phase){
  // Keep optional diagnostic failures out of the normal device-loss path.
  const d=stage.gl.device;
  d.pushErrorScope('validation');
  let out,problem;
  try{out=await webgpu(stage,x,y,rows,stale,phase);}
  finally{problem=await d.popErrorScope();}
  if(problem)throw Error('Pixel inspection failed. '+problem.message.slice(0,180));
  return out;
}

async function webgpu(stage,x,y,rows,stale,phase){
  const {canvas,land,gl:g}=stage,d=g.device,old=caches[phase].get(stage);
  const casting=phase==='caster',width=casting?stage.shadowSize:canvas.width,height=casting?stage.shadowSize:canvas.height;
  const p=old&&old.material===land?.material?old:await pipelines(stage,phase);
  need(!stale(),'Seek again after a display change.');
  const B=GPUBufferUsage,T=GPUTextureUsage,recycle=[];
  const keep=v=>{recycle.push(v);return v;};
  const allocate=(size,usage)=>keep(d.createBuffer({size,usage}));
  const texture=(format,usage=0)=>keep(d.createTexture({size:[1,1],format,usage:T.RENDER_ATTACHMENT|usage}));
  const upload=(data,usage)=>{
    const b=allocate(data.byteLength,usage|B.COPY_DST);d.queue.writeBuffer(b,0,data);return b;
  };
  try{
    const frame=stage.uniform.slice();frame.set([width,height,x+.5,height-y-.5],348);
    const binding=stage.bind(g.shadowView,land?.shadowView??stage.dummy,land?.groundView??stage.white,upload(frame,B.UNIFORM));
    const ids=upload(Uint32Array.from({length:Math.max(1,rows.objects.length)},(_,i)=>i),B.VERTEX);
    const color=texture(format,T.COPY_SRC),z=texture(depth),read=allocate(32,B.COPY_DST|B.MAP_READ);
    const enc=d.createCommandEncoder({label:'One replay pixel'});
    const visible=land?.stats.visible??0;
    let regions=null;
    if(visible){
      regions=allocate(visible*4,B.VERTEX|B.COPY_DST);
      if(land.projector)land.projector.copyRows(enc,regions,visible);
      else d.queue.writeBuffer(regions,0,Uint32Array.from({length:visible},(_,i)=>i));
    }
    const render=only=>{
      const pass=enc.beginRenderPass({colorAttachments:[{view:color.createView(),clearValue:[0,0,0,0],loadOp:'clear',storeOp:'store'}],
        depthStencilAttachment:{view:z.createView(),depthClearValue:1,depthLoadOp:'clear',depthStoreOp:'discard'}});
      pass.setBindGroup(0,binding);
      for(const {batch,first} of rows.list){
        if(only&&batch!==only.batch)continue;
        pass.setVertexBuffer(1,batch.gpu.buffer);pass.setVertexBuffer(3,ids,first*4,batch.count*4);
        for(const part of batch.gpu.parts){
          pass.setPipeline(part.two?p.both:p.front);
          pass.setBindGroup(1,part.binding);
          pass.setVertexBuffer(0,part.shape);pass.setVertexBuffer(2,part.skin);
          pass.setIndexBuffer(part.index,part.type);pass.drawIndexed(part.count,only?1:batch.count,0,0,only?.index??0);
        }
      }
      if(!only&&!casting){
        if(stage.options.grass){
          pass.setPipeline(p.turf);pass.setVertexBuffer(0,stage.blades);pass.setVertexBuffer(1,stage.seeds);
          pass.draw(stage.bladeCount,tiers[stage.tier].grass);
        }
        if(regions){
          pass.setPipeline(p.region);pass.setBindGroup(0,binding);
          land.paintRuns(pass,land.runs,0,land.projector,regions);
        }
        if(land||stage.options.ground){pass.setPipeline(p.floor);pass.setBindGroup(0,binding);pass.draw(...stage.groundMesh);}
      }
      pass.end();
      enc.copyTextureToBuffer({texture:color},{buffer:read,offset:only?16:0},[1,1]);
    };
    render(null);if(rows.selected&&phase==='pick')render(rows.selected);
    d.queue.submit([enc.finish()]);
    await read.mapAsync(GPUMapMode.READ);
    try{return new Uint32Array(read.getMappedRange()).slice();}finally{read.unmap();}
  }finally{for(const r of recycle)r.destroy();}
}

const solid=`#version 300 es
precision highp float;
precision highp int;
uniform uint kind;
out uvec4 result;
void main(){result=uvec4(kind,0u,floatBitsToUint(gl_FragCoord.z),0u);}`;
const worldHeader=`#version 300 es
precision highp float;
precision highp int;
#define WEB
#define STAGE_`;
const worldObject=worldHeader+'OBJECT_VERT\n#define main placeVertex\n'+regionGLSL+`
#undef main
flat out highp uint row;
void main(){placeVertex();row=uint(gl_InstanceID);}`;
const worldFloor=worldHeader+'GROUND_VERT\n'+regionGLSL,worldHills=worldHeader+'GROUND_VERT\n#define HILLS\n'+regionGLSL;
function resources(stage,phase){
  const gl=stage.gl,programs=[];
  function build(vertex,fragment,names){
    const p=program(gl,vertex,fragment),u={};programs.push(p);
    const block=gl.getUniformBlockIndex(p,'Frame');
    if(block!==gl.INVALID_INDEX)gl.uniformBlockBinding(p,block,0);
    for(const name of names)u[name]=gl.getUniformLocation(p,name);
    return {p,u};
  }
  try{
    const casting=phase==='caster',sampling=phase==='receiver';
    const fragment=casting?glsl.probeCasterFragment:sampling?glsl.probeModelFragment:glsl.pickModelFragment;
    const model=build(glsl.modelVertex.replace('\n','\n#define PICK\n'),fragment,
      ['samplePoint','firstRow','onlyRow','joints','casting','shadowMap','detailMap','textureMask','mapFactors','unlit','albedo','gale','sway','root']);
    const grass=!casting&&build(stage.landed?glsl.grassVertex.replace('\n','\n#define LANDED\n'):glsl.grassVertex,
      sampling?glsl.probeGrassFragment:solid,['kind','land','groundMap','shadowMap','landOn','heightMap']);
    const floor=!casting&&build(glsl.groundVertex,sampling?glsl.probeGroundFragment:solid,['kind','wake[0]','shadowMap']);
    const region=stage.landed&&build(worldObject,glsl.pickSceneryFragment,['land','samplePoint','firstRow','tint','albedoMap','cut','cover[0]']);
    const far=stage.landed&&build(worldFloor,solid,['land','eye','kind']);
    const high=stage.land?.hilly&&build(worldHills,solid,['land','eye','kind','hills','heightMap']);
    const value={block:stage.block,model,grass,floor,region,far,high};
    caches[phase].set(stage,value);return value;
  }catch(e){for(const p of programs)gl.deleteProgram(p);throw e;}
}

// A shifted viewport keeps the exact projection. The 1×1 integer target is
// independent of the visible canvas, including its multisample resolve.
function webgl(stage,x,y,rows,phase){
  const {gl,canvas,land}=stage,old=caches[phase].get(stage);
  const casting=phase==='caster',sampling=phase==='receiver';
  const width=casting?stage.shadowSize:canvas.width,height=casting?stage.shadowSize:canvas.height;
  const {model,grass,floor,region,far,high}=old?.block===stage.block&&!old.high===!land?.hilly?old:resources(stage,phase);
  const out=new Uint32Array(8),zero=new Uint32Array(4),f=gl.createFramebuffer(),buffers=[];
  function attach(attachment,format){
    const b=gl.createRenderbuffer();buffers.push(b);gl.bindRenderbuffer(gl.RENDERBUFFER,b);
    gl.renderbufferStorage(gl.RENDERBUFFER,format,1,1);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER,attachment,gl.RENDERBUFFER,b);
  }
  try{
    gl.bindFramebuffer(gl.FRAMEBUFFER,f);
    attach(gl.COLOR_ATTACHMENT0,gl.RGBA32UI);attach(gl.DEPTH_ATTACHMENT,gl.DEPTH_COMPONENT24);
    need(gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE,'No integer replay pick target.');
    gl.viewport(-x,y+1-height,width,height);
    if(casting){gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.5,2);}
    gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(true);gl.disable(gl.BLEND);
    function render(only){
      gl.clearBufferuiv(gl.COLOR,0,zero);gl.clear(gl.DEPTH_BUFFER_BIT);
      const {p,u}=model;
      gl.useProgram(p);gl.uniform1i(u.joints,2);gl.uniform1i(u.albedo,0);gl.activeTexture(gl.TEXTURE0);gl.uniform1i(u.casting,casting?1:0);
      if(sampling){gl.uniform1i(u.shadowMap,1);gl.uniform1i(u.detailMap,6);}
      gl.uniform2f(u.samplePoint,x+.5,canvas.height-y-.5);
      gl.uniform2f(u.gale,...stage.gale??[0,0]);
      gl.uniform1ui(u.onlyRow,only?only.index+1:0);
      for(const {batch,first} of rows.list){
        if(only&&batch!==only.batch)continue;
        gl.uniform1ui(u.firstRow,first);
        gl.uniform1f(u.sway,batch.sway??0);if(batch.sway)gl.uniform4f(u.root,...batch.root);
        for(const part of batch.gpu.parts){
          if(part.material.doubleSided)gl.disable(gl.CULL_FACE);else gl.enable(gl.CULL_FACE);
          gl.uniform1i(u.textureMask,part.mask);
          if(part.mask&16)gl.bindTexture(gl.TEXTURE_2D,part.color);
          if(sampling){
            gl.uniform1i(u.unlit,part.material.unlit?1:0);
            gl.uniform4f(u.mapFactors,part.material.normalMap?.scale??1,0,0,0);
            if(part.normal){gl.activeTexture(gl.TEXTURE6);gl.bindTexture(gl.TEXTURE_2D,part.normal);gl.activeTexture(gl.TEXTURE0);}
          }
          gl.bindVertexArray(part.vao);gl.drawElementsInstanced(gl.TRIANGLES,part.count,part.type,0,batch.count);
        }
      }
      gl.disable(gl.CULL_FACE);
      if(!only&&!casting){
        land?.bind();
        if(stage.options.grass){
          gl.useProgram(grass.p);gl.uniform1ui(grass.u.kind,3);gl.bindVertexArray(stage.grassVao);
          if(sampling)gl.uniform1i(grass.u.shadowMap,1);
          if(stage.landed){
            gl.uniform4fv(grass.u.land,land?.land??[0,0,0,0]);gl.uniform1i(grass.u.groundMap,5);
            gl.uniform1i(grass.u.heightMap,9);gl.uniform1i(grass.u.landOn,land?land.hilly?2:1:0);
          }
          gl.drawArraysInstanced(gl.TRIANGLES,0,stage.bladeCount,tiers[stage.tier].grass);
        }
        if(land){
          gl.useProgram(region.p);gl.uniform4fv(region.u.land,land.land);
          gl.uniform2f(region.u.samplePoint,x+.5,canvas.height-y-.5);
          gl.uniform1i(region.u.albedoMap,0);
          land.batches(land.runs,0,region.u,true);
          const {p,u}=high||far;
          gl.useProgram(p);gl.uniform1ui(u.kind,2);gl.bindVertexArray(stage.blank);
          gl.uniform3fv(u.eye,land.camera.eye);gl.uniform4fv(u.land,land.land);
          if(high){gl.uniform1i(u.heightMap,9);land.swell(u);}else gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
        }else if(stage.options.ground){
          gl.useProgram(floor.p);gl.uniform1ui(floor.u.kind,2);gl.bindVertexArray(stage.blank);
          if(sampling){
            gl.uniform1i(floor.u.shadowMap,1);
            if(stage.wake)gl.uniform4fv(floor.u['wake[0]'],stage.wake);
          }
          gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
        }
      }
      gl.readPixels(0,0,1,1,gl.RGBA_INTEGER,gl.UNSIGNED_INT,out,only?4:0);
    }
    render(null);if(rows.selected&&phase==='pick')render(rows.selected);
    need(gl.getError()===gl.NO_ERROR,'WebGL could not inspect this replay pixel.');
    return out;
  }finally{
    if(casting)gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.disable(gl.CULL_FACE);gl.useProgram(null);gl.bindVertexArray(null);gl.bindRenderbuffer(gl.RENDERBUFFER,null);
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,canvas.width,canvas.height);
    for(const b of buffers)gl.deleteRenderbuffer(b);gl.deleteFramebuffer(f);
  }
}
