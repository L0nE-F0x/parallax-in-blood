// Light between nearby surfaces, on WebGPU only. The solid scene is drawn once
// at half width in linear light. From that small picture come the open share
// of the sky, the light that one surface throws on the next, and the glow
// around what is brighter than the screen can show. It keeps no history, so a
// frame depends on its tick alone and nothing trails behind what moves.
import {playLighting,lookOf} from './wgsl.js';

const LIGHT='rgba16float',NORMAL='rgba8unorm',DEPTH='depth32float';
export const nearTargets=[{format:LIGHT},{format:NORMAL}],nearDepth=DEPTH;
const GLOWS=5; // from a quarter of the width downwards

const gathering=playLighting+`
override SLICES:i32=1;
override STEPS:i32=6;
override HAZE:i32=20;
const REACH_M=3.;   // Surfaces farther apart than this ignore each other.
const THICK_M=.6;  // How deep things are behind what the camera sees.
@group(1) @binding(0) var nearLight:texture_2d<f32>;
@group(1) @binding(1) var nearNormal:texture_2d<f32>;
@group(1) @binding(2) var nearDepth:texture_depth_2d;
@group(1) @binding(3) var result:texture_storage_2d<rgba16float,write>;

// From the eye to a texel. Along the ground axes, in metres.
fn placeOf(q:vec2i,size:vec2f,depth:f32)->vec3f {
  let uv=(vec2f(q)+.5)/size*2.-1.;
  return metresAway(depth)*(frame.rays[0].xyz*uv.x-frame.rays[1].xyz*uv.y-frame.rays[2].xyz);
}
fn normalOf(q:vec2i)->vec3f {return normalize(textureLoad(nearNormal,q,0).xyz*2.-1.);}
// Every 4 x 4 block holds sixteen turns and sixteen offsets, each once. The
// filter below averages exactly one block, so no grain is left over.
fn lattice(q:vec2i)->vec3f {
  let i=u32(q.x&3)+4u*u32(q.y&3);
  let turn=array<u32,16>(0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5)[i];
  let push=array<u32,16>(5,14,3,9,11,0,13,6,2,8,15,4,12,7,1,10)[i];
  return (vec3f(f32(turn),f32(push),f32((turn*5u+push)&15u))+.5)/16.;
}
fn covered(low:f32,high:f32,part:f32)->u32 {
  let a=u32(clamp(low*32.+part,0.,32.));
  let b=u32(clamp(high*32.+part,0.,32.));
  if(b<=a){return 0u;}
  let n=b-a;
  return select((1u<<n)-1u,0xffffffffu,n>=32u)<<(a&31u);
}
// Each slice through the view keeps 32 sectors of the half circle above the
// surface. What a sample covers first darkens the sky and adds its own light.
@compute @workgroup_size(8,8) fn collect(@builtin(global_invocation_id) id:vec3u){
  let q=vec2i(id.xy);
  let bounds=vec2i(textureDimensions(nearDepth));
  if(any(q>=bounds)){return;}
  let depth=textureLoad(nearDepth,q,0);
  if(depth>=1.){textureStore(result,q,vec4f(0.,0.,0.,1.));return;}
  let size=vec2f(bounds);
  let at=placeOf(q,size,depth);
  let v=normalize(-at);
  // Smooth normals can turn away from the eye at an outline.
  let own=normalOf(q);
  let n=normalize(own+v*max(0.,.15-dot(own,v)));
  let far=metresAway(depth);
  // One texel in metres at the receiving surface.
  let fine=2.*far*length(frame.rays[1].xyz)/size.y;
  // The search stops at a quarter of the picture height. In close-ups
  // a bright edge much farther back must not light the foreground.
  let reach=min(REACH_M,.25*size.y*fine);
  let wide=reach/fine;
  if(wide<2.){textureStore(result,q,vec4f(0.,0.,0.,1.));return;}
  let grain=lattice(q);
  let brightest=6./exposure();
  var open=0.;
  var weight=0.;
  var light=vec3f(0.);
  for(var i=0;i<SLICES;i++){
    let angle=3.14159265*(f32(i)+grain.x)/f32(SLICES);
    let way=vec2f(cos(angle),sin(angle));
    let across=frame.basis[0].xyz*way.x+frame.basis[1].xyz*way.y;
    let flatWay=across-v*dot(across,v);
    let axis=normalize(cross(flatWay,v));
    let bent=n-axis*dot(n,axis);
    let long=length(bent);
    if(long<.02){continue;}
    let tilt=select(-1.,1.,dot(flatWay,bent)>=0.)*acos(clamp(dot(bent,v)/long,-1.,1.));
    var taken=0u;
    for(var side=-1.;side<2.;side+=2.){
      for(var j=0;j<STEPS;j++){
        let t=(f32(j)+grain.y)/f32(STEPS);
        let p=q+vec2i(round(side*vec2f(way.x,-way.y)*(1.+wide*t*t)));
        if(any(p<vec2i(0))||any(p>=bounds)){break;}
        let there=textureLoad(nearDepth,p,0);
        if(there>=1.){continue;}
        let gap=placeOf(p,size,there)-at;
        let long2=dot(gap,gap);
        if(long2<1e-6){continue;}
        let away=sqrt(long2);
        // A surface can still block the sky beyond the range of its
        // reflected light. Keep that coverage stable as the camera moves.
        let cover=1.-smoothstep(.45*REACH_M,REACH_M,away);
        let keep=cover*smoothstep(1.,3.5,away/fine);
        if(keep<=0.){continue;}
        let front=acos(clamp(dot(gap,v)/away,-1.,1.));
        let behind=gap-v*THICK_M;
        let back=acos(clamp(dot(behind,v)*inverseSqrt(dot(behind,behind)),-1.,1.));
        let ends=.5+.5*sin(clamp(side*vec2f(front,mix(front,back,keep))-tilt,vec2f(-1.5707963),vec2f(1.5707963)));
        let sectors=covered(min(ends.x,ends.y),max(ends.x,ends.y),fract(grain.z+.5*f32(i)))&~taken;
        if(sectors!=0u){
          // A surface only lights what its front can see.
          let faces=smoothstep(0.,.2,-dot(normalOf(p),gap)/away);
          let sent=textureLoad(nearLight,p,0).rgb;
          // The sector already includes cover. Replace its distance
          // falloff for light only. keep > 0 guarantees cover > 0.
          let bounce=(1.-smoothstep(.45*reach,reach,away))/cover;
          light+=bounce*long*f32(countOneBits(sectors))/32.*faces*min(sent,vec3f(brightest));
          taken|=sectors;
        }
      }
    }
    open+=long*(1.-f32(countOneBits(taken))/32.);
    weight+=long;
  }
  if(weight<=0.){textureStore(result,q,vec4f(0.,0.,0.,1.));return;}
  // A little deeper than a clear sky alone would give. It seats things.
  let sure=smoothstep(2.,8.,wide);
  textureStore(result,q,vec4f(sure*1.3*light/weight,mix(1.,pow(open/weight,1.6),sure)));
}
@compute @workgroup_size(8,8) fn settle(@builtin(global_invocation_id) id:vec3u){
  let q=vec2i(id.xy);
  let bounds=vec2i(textureDimensions(nearDepth));
  if(any(q>=bounds)){return;}
  let depth=textureLoad(nearDepth,q,0);
  var sum=textureLoad(nearLight,q,0);
  if(depth<1.){
    let size=vec2f(bounds);
    let at=placeOf(q,size,depth);
    let n=normalOf(q);
    let far=metresAway(depth);
    let fine=5.*far*length(frame.rays[1].xyz)/size.y;
    var total=1.;
    for(var i=0;i<16;i++){
      let hop=vec2i(i&3,i>>2)-vec2i(1);
      if(all(hop==vec2i(0))){continue;}
      let p=q+hop;
      if(any(p<vec2i(0))||any(p>=bounds)){continue;}
      let there=textureLoad(nearDepth,p,0);
      if(there>=1.){continue;}
      // Distance from the plane of this surface, so that slopes stay whole.
      let gap=placeOf(p,size,there)-at;
      let off=abs(dot(gap,n))/(.01*far+.02);
      // A ledge one texel high takes the light of the wall it lies on.
      let beside=.6*step(dot(gap,gap),fine*fine);
      let weight=max(beside,exp(-off*off)*pow(max(0.,dot(n,normalOf(p))),8.));
      sum+=weight*textureLoad(nearLight,p,0);
      total+=weight;
    }
    sum/=total;
  }
  textureStore(result,q,sum);
}

// The sun in the haze between the eye and each texel, as in shaders/near.frag.
fn sunIn(p:vec3f)->f32 {
  let s=(frame.sunSpace*vec4f(p,1.)).xyz*.5+.5;
  var seen=1.;
  if(all(s>vec3f(0))&&all(s<vec3f(1))){seen=castSample(s.xy,s.z);}
  if(frame.land.z<=0.){return seen;}
  for(var i=0u;i<2u;i++){
    let q=.5+.5*(frame.landLights[i]*vec4f(p,1.)).xyz;
    let e=abs(q-.5);
    if(max(e.x,max(e.y,e.z))<.49){return min(seen,landSample(vec2f((q.x+f32(i))*.5,q.y),q.z));}
  }
  return seen;
}
@compute @workgroup_size(8,8) fn haze(@builtin(global_invocation_id) id:vec3u){
  let q=vec2i(id.xy);
  let bounds=vec2i(textureDimensions(nearDepth));
  if(any(q>=bounds)){return;}
  let strength=frame.look[20].w*fog();
  if(strength<=0.||sunWay().y<=.02){textureStore(result,q,vec4f(0.));return;}
  let depth=textureLoad(nearDepth,q,0);
  let uv=(vec2f(q)+.5)/vec2f(bounds)*2.-1.;
  let way=frame.rays[0].xyz*uv.x-frame.rays[1].xyz*uv.y-frame.rays[2].xyz;
  let ray=normalize(way);
  let stop=min(select(metresAway(depth)*length(way),1000.,depth>=1.),55.);
  let push=lattice(q).y;
  let ground=vec3f(0.,select(0.,frame.land.w,frame.land.z>0.),0.);
  var sum=0.;
  for(var i=0;i<HAZE;i++){
    let a=(f32(i)+push)/f32(HAZE);
    let t=stop*a*(.35+.65*a);
    let p=eye()+ray*t;
    if(p.y<0.){break;}
    sum+=(sunIn(p+ground)-.7)*(.35+1.3*a)*exp(-fog()*t);
  }
  sum*=strength*stop/f32(HAZE);
  let toward=max(0.,dot(ray,sunWay()));
  textureStore(result,q,vec4f(select(sum,sum*(.5+1.6*pow(toward,4.)),sum>0.),0.,0.,0.));
}
@compute @workgroup_size(8,8) fn calm(@builtin(global_invocation_id) id:vec3u){
  let q=vec2i(id.xy);
  let bounds=vec2i(textureDimensions(nearDepth));
  if(any(q>=bounds)){return;}
  let z=min(1e4,metresAway(textureLoad(nearDepth,q,0)));
  var sum=0.;
  var total=0.;
  for(var i=0;i<16;i++){
    let p=clamp(q+vec2i(i&3,i>>2)-vec2i(1),vec2i(0),bounds-1);
    let off=(min(1e4,metresAway(textureLoad(nearDepth,p,0)))-z)/(.035*z+.02);
    let weight=1./(1.+off*off*off*off);
    sum+=weight*textureLoad(nearLight,p,0).x;
    total+=weight;
  }
  textureStore(result,q,vec4f(sum/total,0.,0.,0.));
}
`;

const glowing=playLighting+`
@group(1) @binding(0) var source:texture_2d<f32>;
@group(1) @binding(1) var wider:texture_2d<f32>;
@group(1) @binding(2) var into:texture_storage_2d<rgba16float,write>;
fn texel4(uv:vec2f)->vec4f {return textureSampleLevel(source,groundSampler,uv,0.);}
// What shines by itself glows, and so does whatever outshines white.
fn blaze(uv:vec2f)->vec4f {
  let s=textureSampleLevel(source,groundSampler,uv,0.);
  let c=min(s.rgb*exposure(),vec3f(12.));
  let peak=max(c.r,max(c.g,c.b));
  let over=max(0.,peak-1.05)/max(peak,.001);
  let share=max(over,.55*s.a*smoothstep(.12,.7,peak));
  // Weighing by brightness keeps one hot texel from flickering.
  return vec4f(c*share*select(1.,frame.look[21].w,CINEMATIC),1.)/(1.+peak*share);
}
@compute @workgroup_size(8,8) fn first(@builtin(global_invocation_id) id:vec3u){
  let size=vec2f(textureDimensions(into));
  let uv=(vec2f(id.xy)+.5)/size;
  let e=.5/size;
  let c=blaze(uv+e)+blaze(uv-e)+blaze(uv+vec2f(e.x,-e.y))+blaze(uv-vec2f(e.x,-e.y));
  textureStore(into,id.xy,vec4f(c.rgb/c.w,1.));
}
@compute @workgroup_size(8,8) fn shrink(@builtin(global_invocation_id) id:vec3u){
  let size=vec2f(textureDimensions(into));
  let uv=(vec2f(id.xy)+.5)/size;
  let e=.5/size;
  var c=texel4(uv)*.5;
  c+=.125*(texel4(uv+2.*e)+texel4(uv-2.*e)+texel4(uv+2.*vec2f(e.x,-e.y))+texel4(uv-2.*vec2f(e.x,-e.y)));
  textureStore(into,id.xy,c);
}
@compute @workgroup_size(8,8) fn spread(@builtin(global_invocation_id) id:vec3u){
  let size=vec2f(textureDimensions(into));
  let uv=(vec2f(id.xy)+.5)/size;
  let e=.75/vec2f(textureDimensions(wider));
  var c=vec4f(0.);
  for(var i=0;i<4;i++){
    c+=.25*textureSampleLevel(wider,groundSampler,uv+e*corner(u32(i)),0.);
  }
  textureStore(into,id.xy,mix(texel4(uv),c,.7));
}
struct Whole {@builtin(position) position:vec4f,@location(0) uv:vec2f}
@vertex fn glowVS(@builtin(vertex_index) index:u32)->Whole {
  let q=vec2f(select(-1.,3.,index==1u),select(-1.,3.,index==2u));
  return Whole(vec4f(q,0.,1.),q*vec2f(.5,-.5)+.5);
}
@fragment fn glowFS(v:Whole)->@location(0) vec4f {
  let c=textureSample(source,groundSampler,v.uv).rgb;
  let glow=1.-exp(-2.6*c);
  let dither=(speckle(v.position.xy)-.5)/255.;
  return vec4f(max(vec3f(0.),glow+dither*step(vec3f(.002),glow)),0.);
}
`;

export async function radiancePipelines(gpu){
  const {device:d,frameLayout,format,samples}=gpu,C=GPUShaderStage.COMPUTE,F=GPUShaderStage.FRAGMENT;
  const entry=(binding,visibility,kind)=>({binding,visibility,...kind});
  const out={storageTexture:{access:'write-only',format:LIGHT}};
  const gatherLayout=d.createBindGroupLayout({entries:[entry(0,C,{texture:{sampleType:'unfilterable-float'}}),
    entry(1,C,{texture:{sampleType:'unfilterable-float'}}),entry(2,C,{texture:{sampleType:'depth'}}),entry(3,C,out)]});
  const glowLayout=d.createBindGroupLayout({entries:[entry(0,C,{texture:{}}),entry(1,C,{texture:{}}),entry(2,C,out)]});
  const drawLayout=d.createBindGroupLayout({entries:[entry(0,F,{texture:{}})]});
  const modules={};
  for(const [name,code] of Object.entries({gathering,glowing})){
    const module=modules[name]=d.createShaderModule({label:'Play '+name,code:lookOf(code,gpu.cinematic)});
    const wrong=(await module.getCompilationInfo()).messages.find(m=>m.type==='error');
    if(wrong)throw Error('Play '+name+' shader line '+wrong.lineNum+': '+wrong.message);
  }
  const compute=(layout,module,entryPoint,constants={})=>d.createComputePipelineAsync({label:'Play '+entryPoint,
    layout:d.createPipelineLayout({bindGroupLayouts:[frameLayout,layout]}),compute:{module,entryPoint,constants}});
  const tasks={
    fine:compute(gatherLayout,modules.gathering,'collect',{SLICES:1,STEPS:6}),
    quick:compute(gatherLayout,modules.gathering,'collect',{SLICES:1,STEPS:4}),
    settle:compute(gatherLayout,modules.gathering,'settle'),
    ...(gpu.cinematic?{haze:compute(gatherLayout,modules.gathering,'haze'),haste:compute(gatherLayout,modules.gathering,'haze',{HAZE:12}),
      calm:compute(gatherLayout,modules.gathering,'calm')}:{}),
    first:compute(glowLayout,modules.glowing,'first'),shrink:compute(glowLayout,modules.glowing,'shrink'),
    spread:compute(glowLayout,modules.glowing,'spread'),
    draw:d.createRenderPipelineAsync({label:'Play glow',layout:d.createPipelineLayout({bindGroupLayouts:[frameLayout,drawLayout]}),
      vertex:{module:modules.glowing,entryPoint:'glowVS'},primitive:{topology:'triangle-list'},
      fragment:{module:modules.glowing,entryPoint:'glowFS',targets:[{format,blend:{
        // Lighter and lighter, but never past white.
        color:{srcFactor:'one',dstFactor:'one-minus-src'},alpha:{srcFactor:'zero',dstFactor:'one'}}}]},
      depthStencil:{format:'depth24plus',depthWriteEnabled:false,depthCompare:'always'},multisample:{count:samples}})
  };
  const done=await Promise.all(Object.entries(tasks).map(async([k,v])=>[k,await v]));
  return {...Object.fromEntries(done),gatherLayout,glowLayout,drawLayout};
}

export class Radiance{
  constructor(gpu){this.gpu=gpu;this.width=this.height=0;this.textures=[];this.bytes=0;}
  resize(width,height){
    if(width===this.width&&height===this.height)return false;
    this.forget();
    this.width=width;this.height=height;
    const {device:d,radiance:p}=this.gpu,T=GPUTextureUsage,w=width+1>>1,h=height+1>>1;
    const make=(format,usage,size=[w,h],texel=8)=>{
      const t=d.createTexture({size,format,usage:usage|T.TEXTURE_BINDING});
      this.textures.push(t);this.bytes+=size[0]*size[1]*texel;
      return t.createView();
    };
    this.light=make(LIGHT,T.RENDER_ATTACHMENT);this.normal=make(NORMAL,T.RENDER_ATTACHMENT,[w,h],4);
    this.depth=make(DEPTH,T.RENDER_ATTACHMENT,[w,h],4);
    this.raw=make(LIGHT,T.STORAGE_BINDING);this.gathered=make(LIGHT,T.STORAGE_BINDING);
    const bind=(layout,...items)=>d.createBindGroup({layout,entries:items.map((resource,binding)=>({binding,resource}))});
    this.collect=bind(p.gatherLayout,this.light,this.normal,this.depth,this.raw);
    this.settle=bind(p.gatherLayout,this.raw,this.normal,this.depth,this.gathered);
    this.beams=undefined; // Then bind() takes its plain texture.
    if(p.haze){
      const raw=make(LIGHT,T.STORAGE_BINDING);
      this.beams=make(LIGHT,T.STORAGE_BINDING);
      this.haze=bind(p.gatherLayout,this.light,this.normal,this.depth,raw);
      this.calm=bind(p.gatherLayout,raw,this.normal,this.depth,this.beams);
    }
    // Two chains, because a pass may not read the level it writes.
    const levels=Array.from({length:GLOWS},(_,i)=>[Math.max(1,w>>i+1),Math.max(1,h>>i+1)]);
    const down=levels.map(size=>make(LIGHT,T.STORAGE_BINDING,size)),up=levels.slice(0,-1).map(size=>make(LIGHT,T.STORAGE_BINDING,size));
    const around=n=>[Math.ceil(n[0]/8),Math.ceil(n[1]/8)];
    this.glows=[];
    for(let i=0;i<GLOWS;i++)
      this.glows.push([i?p.shrink:p.first,bind(p.glowLayout,i?down[i-1]:this.light,this.light,down[i]),around(levels[i])]);
    for(let i=GLOWS-2;i>=0;i--)
      this.glows.push([p.spread,bind(p.glowLayout,down[i],i===GLOWS-2?down[i+1]:up[i+1],up[i]),around(levels[i])]);
    this.glow=bind(p.drawLayout,up[0]);
    this.groups=around([w,h]);
    return true;
  }
  // The caller draws the solid scene into this pass.
  begin(encoder,timestampWrites){
    const target=view=>({view,loadOp:'clear',storeOp:'store',clearValue:[0,0,0,0]});
    const pass=encoder.beginRenderPass({label:'Play near light',timestampWrites,colorAttachments:[target(this.light),target(this.normal)],
      depthStencilAttachment:{view:this.depth,depthLoadOp:'clear',depthClearValue:1,depthStoreOp:'store'}});
    // Two full pixels to a texel, also when the canvas has an odd side.
    pass.setViewport(0,0,this.width/2,this.height/2,0,1);
    return pass;
  }
  gather(encoder,frameGroup,fine,timestampWrites){
    const p=this.gpu.radiance,pass=encoder.beginComputePass({label:'Play gathered light',timestampWrites});
    const run=(pipeline,binding,[x,y])=>{pass.setPipeline(pipeline);pass.setBindGroup(1,binding);pass.dispatchWorkgroups(x,y);};
    pass.setBindGroup(0,frameGroup);
    run(fine?p.fine:p.quick,this.collect,this.groups);
    run(p.settle,this.settle,this.groups);
    if(this.beams){run(fine?p.haze:p.haste,this.haze,this.groups);run(p.calm,this.calm,this.groups);}
    for(const [pipeline,binding,size] of this.glows)run(pipeline,binding,size);
    pass.end();
  }
  draw(pass){
    pass.setPipeline(this.gpu.radiance.draw);pass.setBindGroup(1,this.glow);pass.draw(3);
  }
  forget(){
    for(const t of this.textures)t.destroy();
    this.textures.length=0;this.bytes=0;this.width=this.height=0;
  }
}
