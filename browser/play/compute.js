// Optional presentation only. Grid and particle updates run at 120 Hz.
// The centred patch follows the active disturbance on whole-cell boundaries.
const SIDE=96,CELL=.1875,CAP=768,MAX_STEPS=30;
const FIELD=SIDE*SIDE*16,DROPS=CAP*48,CONTACTS=CAP*16,INPUT=224,VIEW=112;
const BOX_SLICE=400,BOX_HISTORY=88*BOX_SLICE,MARKS=CAP*16;
const common=`
const N=${SIDE};
const CELL=${CELL};
const CAP=${CAP}u;
struct Drop { place:vec4f, speed:vec4f, tint:vec4f }
// response (0 off, 1 spark, 2 droplet), hits, ticks since hit, impact speed
struct Flight { drop:Drop, contact:vec4f }
const FLOOR=.014;
`;
// The full oriented geometry is optional. No extra bindings, branches
// or upload in an ordinary game. Each step reads its own simulation tick.
const markType=`struct Mark { normal:vec3f, id:u32 }`;
const walls=markType+`
struct Blocker { center:vec4f, halfSize:vec4f, name:vec4f }
struct Snapshot { head:vec4f, blocks:array<Blocker,8> }
struct Candidate { t:f32, mark:Mark }
@group(0) @binding(5) var<storage,read> snapshots:array<Snapshot,88>;
@group(0) @binding(6) var<storage,read_write> struck:array<Mark>;
var<private> mark:Mark;
fn identity(b:Blocker)->u32{return u32(b.name.x)+(u32(b.name.y)<<16u);}
fn present(frame:u32,y:f32)->bool {
  if(mark.id==0u){return true;}
  for(var i=0u;i<min(8u,u32(snapshots[frame].head.x));i++){
    let b=snapshots[frame].blocks[i];
    if(identity(b)==mark.id && abs(y-b.center.y)<=b.halfSize.y+.0142){return true;}
  }
  return false;
}
// Same slabs, tie order and contact skin as play.box_step. A ray launched
// from inside an object may escape. An exact tie goes to the lower ID.
fn entry(q:Drop,b:Blocker)->Candidate {
  let no=Candidate(1.,Mark());
  let c=b.halfSize.w;
  let a=b.center.w;
  let x=q.place.xyz-b.center.xyz;
  let p=vec3f(x.x*c-x.z*a,x.y,x.x*a+x.z*c);
  let v=vec3f(q.speed.x*c-q.speed.z*a,q.speed.y,q.speed.x*a+q.speed.z*c);
  let w=b.halfSize.xyz+vec3f(FLOOR);
  var first=-1.;
  var last=1.;
  var axis=0;
  var side=0.;
  for(var k=0;k<3;k++){
    if(abs(v[k])<1e-7){
      if(abs(p[k])>w[k]){return no;}
      continue;
    }
    let face=select(1.,-1.,v[k]>0.);
    let t=(face*w[k]-p[k])/v[k];
    if(t>first){first=t;axis=k;side=face;}
    last=min(last,(-face*w[k]-p[k])/v[k]);
    if(last<first){return no;}
  }
  if(first< -1e-7 || last<=0.){return no;}
  var n=vec3f(c,0.,-a);
  if(axis==1){n=vec3f(0.,1.,0.);}
  if(axis==2){n=vec3f(a,0.,c);}
  return Candidate(max(0.,first),Mark(side*n,identity(b)));
}
fn sweep(before:Drop,previous:vec4f,frame:u32)->Flight {
  var q=before;
  var hit=previous;
  var left=DT;
  for(var part=0;part<2;part++){
    var best=Candidate(1.,Mark(vec3f(0.,1.,0.),0u));
    if(q.speed.y<0. && q.place.y+q.speed.y*left<=FLOOR){
      best.t=clamp((q.place.y-FLOOR)/(-q.speed.y),0.,left);
    }
    for(var i=0u;i<min(8u,u32(snapshots[frame].head.x));i++){
      let b=snapshots[frame].blocks[i];
      if(part>0&&identity(b)==mark.id){continue;}
      let next=entry(q,b);
      if(next.t<best.t || (next.t==best.t && next.mark.id<best.mark.id)){best=next;}
    }
    q.place+=vec4f(q.speed.xyz*min(best.t,left),0.);
    if(best.t>left){break;}
    mark=best.mark;
    if(mark.id==0u){q.place.y=FLOOR;}
    let impact=max(0.,-dot(q.speed.xyz,mark.normal));
    hit=vec4f(hit.x,min(2.,hit.y+1.),0.,impact);
    if(hit.x==1.&&hit.y==1.&&impact>=.35){
      let keep=1.-.42;
      q.speed=vec4f(q.speed.xyz*keep+mark.normal*(impact*(keep+.34)),q.speed.w);
      left-=best.t;
    }else{
      q.speed=vec4f(0.,0.,0.,q.speed.w);
      break;
    }
  }
  return Flight(q,hit);
}
`;
const evolution=solids=>common+(solids?walls:'')+`
struct Emission { source:vec4f, tint:vec4f, spawn:vec4u }
struct Step { pulse:vec4f, offset:vec4i, emissions:array<Emission,4> }
@group(0) @binding(0) var<uniform> s:Step;
@group(0) @binding(1) var<storage,read> src:array<vec4f>;
@group(0) @binding(2) var<storage,read_write> dst:array<vec4f>;
@group(0) @binding(3) var<storage,read_write> pool:array<Drop>;
@group(0) @binding(4) var<storage,read_write> contacts:array<vec4f>;

fn getCell(p:vec2i)->vec4f {
  let a=p+s.offset.xy;
  if(s.offset.z!=0 || any(a<vec2i(0)) || any(a>=vec2i(N))){return vec4f(0);}
  return src[a.y*N+a.x];
}
// Linear shallow water, 1.2 m depth. Edge velocities are staggered by
// half a cell. One invocation advances all four fluxes from the old field.
// Courant number ~0.152 per axis. Dissipative apron near the open boundary.
const DT=1./120.;
const K=DT/CELL;
fn flux(u:f32,dh:f32)->f32 {return clamp(.986*(u-9.81*K*dh),-2.,2.);}
@compute @workgroup_size(8,8)
fn flow(@builtin(global_invocation_id) id:vec3u) {
  let p=vec2i(id.xy);
  let c=getCell(p);
  let w=getCell(p-vec2i(1,0));
  let n=getCell(p-vec2i(0,1));
  let u=flux(c.y,getCell(p+vec2i(1,0)).x-c.x);
  let v=flux(c.z,getCell(p+vec2i(0,1)).x-c.x);
  let div=u+v-flux(w.y,c.x-w.x)-flux(n.z,c.x-n.x);
  let d=(vec2f(p)-s.pulse.xy)/s.pulse.w;
  let r=dot(d,d);
  let pulse=s.pulse.z*(1.-r)*exp(-r);
  let h=clamp(.997*(c.x-1.2*K*div)+pulse,-.18,.18);
  let foam=min(1.,c.w*.969+abs(pulse)*6.+abs(div)*.018);
  let edge=min(p,vec2i(N-1)-p);
  let fade=.76+.24*smoothstep(0.,9.,f32(min(edge.x,edge.y)));
  dst[p.y*N+p.x]=vec4f(h,u,v,foam)*fade;
}
fn rand(x:u32)->f32 {
  var y=(x^(x>>16u))*0x7feb352du;
  y=(y^(y>>15u))*0x846ca68bu;
  return f32((y^(y>>16u))&65535u)/65536.;
}
// Negative size marks soft dust. Negative initial lifetime marks an
// authored source, whose origin may be below sea level on a world.
fn advance(current:Flight${solids?',frame:u32':''})->Flight {
  var q=current.drop;
  var hit=current.contact;
  q.place.w-=1.;
  // Same swept step as play.contact_step. Resolve the incoming and
  // outgoing parts of the crossing tick separately, even on a seek.
  if(hit.y>0.){
    hit.z+=1.;
    if(all(q.speed.xyz==vec3f(0.)) && ${solids?'present(frame,q.place.y)':'q.place.y==FLOOR'}){return Flight(q,hit);}
  }
  if(q.tint.w<0.){
    q.speed*=vec4f(.975,.997,.975,1.);
  }else{
    q.speed=q.speed*vec4f(.992,.999,.992,1.)-vec4f(0.,9.81*DT,0.,0.);
  }
  ${solids?'if(hit.x!=0.){return sweep(q,hit,frame);}':''}
  if(hit.x!=0. && q.speed.y<0. && q.place.y+q.speed.y*DT<=FLOOR){
    let first=clamp((q.place.y-FLOOR)/(-q.speed.y),0.,DT);
    q.place+=vec4f(q.speed.xyz*first,0.);
    q.place.y=FLOOR;
    hit=vec4f(hit.x,hit.y+1.,0.,-q.speed.y);
    if(hit.x==1. && hit.y==1. && hit.w>=.35){
      q.speed=vec4f(q.speed.x*(1.-.42),hit.w*.34,q.speed.z*(1.-.42),q.speed.w);
      q.place+=vec4f(q.speed.xyz*(DT-first),0.);
    }else{
      q.speed=vec4f(0.,0.,0.,q.speed.w);
    }
  }else{
    q.place+=vec4f(q.speed.xyz*DT,0.);
  }
  return Flight(q,hit);
}
@compute @workgroup_size(64)
fn fly(@builtin(global_invocation_id) id:vec3u) {
  let i=id.x;
  ${solids?'let frame=u32(s.offset.w)>>8u;':''}
  for(var k=0;k<(s.offset.w&255);k++){
    let e=s.emissions[k];
    let local=(i+CAP-e.spawn.x)%CAP;
    if(local>=e.spawn.y){continue;}
    let kind=e.spawn.w&255u;
    let age=(e.spawn.w>>8u)&255u;
    let response=e.spawn.w>>16u;
    let authored=kind>=2u;
    // A splash or a different ordering in the pool cannot change the
    // shape of an authored burst. Legacy spray keeps its previous seeds.
    let seed=select(i,local,authored)+e.spawn.z*977u;
    let angle=6.283185*rand(seed);
    let rad=vec2f(cos(angle),sin(angle));
    var speed=.55+2.3*rand(seed+77u);
    var lift=select(1.6+2.1*rand(seed+89u),1.+rand(seed+14u),kind==1u);
    var radius=.11;
    if(authored){
      let choice=kind-2u;
      let scale=array(1.,.66,1.48)[choice%3u];
      let family=choice/3u;
      let v=rand(seed+89u);
      radius=.43*scale;
      speed*=scale*select(2.,1.2,family==2u);
      lift=select(2.35+1.2*v,.25+.67*v,family==1u);
      if(family==2u){lift=3.+1.27*v;}
      // The lower arc lets a surface response finish inside the same
      // Blood layer. High or airborne emissions may expire before landing.
      if(response==1u){lift=1.27+.76*v;}
      if(response==2u){lift=1.42+1.05*v;}
    }
    let q=Drop(e.source+vec4f(rad.x*radius,0.,rad.y*radius,0.),
        vec4f(rad.x*speed,lift,rad.y*speed,select(e.source.w,-e.source.w,authored)),e.tint);
    // An explicit cut can land within a layer. Reconstruct at most 87
    // ticks, using the exact same update as normal, uninterrupted play.
    var flight=Flight(q,vec4f(f32(response),0.,0.,0.));
    ${solids?'mark=Mark();':''}
    for(var a=0u;a<age;a++){flight=advance(flight${solids?',(frame+89u+a-age)%88u':''});}
    ${solids?'struck[i]=mark;':''}
    pool[i]=flight.drop;
    contacts[i]=flight.contact;
    return;
  }
  let q=pool[i];
  if(q.place.w>=1.){
    ${solids?'mark=struck[i];':''}
    let flight=advance(Flight(q,contacts[i])${solids?',frame':''});
    ${solids?'struck[i]=mark;':''}
    pool[i]=flight.drop;
    contacts[i]=flight.contact;
  }
}
`;
const painting=solids=>common+(solids?markType+'\n@group(0) @binding(4) var<storage,read> struck:array<Mark>;':'')+`
struct Camera { clip:mat4x4f, right:vec4f, up:vec4f, origin:vec4f }
@group(0) @binding(0) var<uniform> eye:Camera;
@group(0) @binding(1) var<storage,read> field:array<vec4f>;
@group(0) @binding(2) var<storage,read> drops:array<Drop>;
@group(0) @binding(3) var<storage,read> contacts:array<vec4f>;

struct Pixel { @builtin(position) clip:vec4f, @location(0) uv:vec2f, @location(1) tint:vec4f, @location(2) ring:f32 }
const corner=array(vec2f(-1,-1),vec2f(1,-1),vec2f(-1,1),vec2f(-1,1),vec2f(1,-1),vec2f(1,1));
fn project(p:vec3f)->vec4f {
  let t=eye.clip*vec4f(p,1.);
  return vec4f(t.xy,.5*(t.z+t.w),t.w);
}
@vertex fn surface(@builtin(vertex_index) k:u32)->Pixel {
  let uv=(corner[k]+1.)*.5*f32(N-1);
  let pos=eye.origin.xy+uv*CELL;
  return Pixel(project(vec3f(pos.x,.009,pos.y)),uv,vec4f(1.),0.);
}
@fragment fn sheen(p:Pixel)->@location(0) vec4f {
  let a=clamp(p.uv,vec2f(0.),vec2f(f32(N-1)));
  let b=min(vec2i(a),vec2i(N-2));
  let f=a-vec2f(b);
  let i=b.y*N+b.x;
  let c=mix(mix(field[i],field[i+1],f.x),mix(field[i+N],field[i+N+1],f.x),f.y);
  // Catch light on a rising front. Blue in the trough keeps the small
  // height and velocity perturbations legible on pale, sunlit water.
  let crest=clamp(c.x*47.+length(c.yz)*6.+c.w*.7,0.,.81);
  let alpha=max(crest,min(.5,abs(c.x)*25.));
  let rgb=mix(vec3f(.04,.27,.4),vec3f(.78,.985,1.),smoothstep(.01,.23,crest));
  return vec4f(rgb*alpha,alpha);
}
@vertex fn mote(@builtin(vertex_index) k:u32,@builtin(instance_index) i:u32)->Pixel {
  let q=drops[i];
  if(q.place.w<1. || (q.place.y<0. && q.speed.w>0.)){return Pixel(vec4f(0.,0.,2.,1.),vec2f(0.),vec4f(0.),0.);}
  let hit=contacts[i];
  if(hit.x==2. && hit.y>0. && all(q.speed.xyz==vec3f(0.))){
    let age=min(1.,hit.z/10.);
    let radius=q.tint.w*(1.45+3.35*age);
    var along=vec3f(corner[k].x,0.,corner[k].y);
    ${solids?`let n=struck[i].normal;
    if(abs(n.y)<.5){along=vec3f(n.z*corner[k].x,corner[k].y,-n.x*corner[k].x);}`:''}
    let pos=q.place.xyz+along*radius;
    let fade=(1.-age)*smoothstep(0.,6.,q.place.w)*clamp(hit.w*.32,.3,.85);
    return Pixel(project(pos),corner[k],vec4f(q.tint.rgb,fade),1.);
  }
  let velocity=vec2f(dot(q.speed.xyz,eye.right.xyz),dot(q.speed.xyz,eye.up.xyz));
  let along=select(vec2f(0.,1.),velocity/max(.0001,length(velocity)),length(velocity)>.0001);
  let remaining=q.place.w/abs(q.speed.w);
  let dust=q.tint.w<0.;
  let streak=along*corner[k].y*1.45+vec2f(-along.y,along.x)*corner[k].x*.65;
  let offset=select(streak,corner[k]*(1.9-remaining),dust);
  let fade=smoothstep(0.,.65,remaining)*select(1.,.38,dust);
  let pos=q.place.xyz+(eye.right.xyz*offset.x+eye.up.xyz*offset.y)*abs(q.tint.w);
  return Pixel(project(pos),corner[k],vec4f(q.tint.rgb,fade),0.);
}
@fragment fn glint(p:Pixel)->@location(0) vec4f {
  let dist=dot(p.uv,p.uv);
  let a=p.tint.w*select(1.-smoothstep(.05,1.,dist),1.-smoothstep(.1,.4,abs(dist-.61)),p.ring>.5);
  return vec4f(mix(p.tint.rgb,vec3f(1.),a*.45)*a,a);
}
`;

function safe(x){return Number.isFinite(x)&&Math.abs(x)<=100000;}
function clamp(x,lo,hi){return Math.max(lo,Math.min(x,hi));}

// Older players expose only sprite rows. For them, authored streaks
// come from the Blood burst pool. The ordinary idle
// glows, markers, flares and the other application's ink are left alone.
function streak(sprites){
  if(!sprites?.data)return -1;
  const d=sprites.data,n=Math.min(900,sprites.count,Math.floor(d.length/12));
  for(let i=0;i<n*12;i+=12){
    if(d[i+9]!==12||d[i+7]<=.05||d[i+11]!==0)continue;
    let ok=true;
    for(let j=0;j<8;j++)if(!safe(d[i+j])){ok=false;break;}
    if(ok)return i;
  }
  return -1;
}

const INK=[[1,.54,.09,.038],[.62,.41,.26,-.096],[.51,.88,1,.04]];
const SCALE=[1,.66,1.48],QUANTITY=[36,24,48];
const uint=x=>Number.isInteger(x)&&x>=0&&x<=0xffffffff;

// Conservative centre travel plus the largest billboard or mark and
// world-coordinate roundoff. Sum the decaying horizontal speeds. Ignoring
// drag on the upward arc gives an upper bound on the apex. Any impact can
// only dissipate energy. Dust rises slowly without gravity.
function bounds(e){
  const scale=SCALE[e.preset%3],n=e.lifetime,t=n/120,dust=e.preset>=3&&e.preset<6,drop=e.preset>=6;
  const pad=.3*scale+.04+Math.max(Math.abs(e.x),Math.abs(e.y),Math.abs(e.z))*n*1.5e-7;
  const drag=dust?.975:.992;
  const distance=(drop?3.42:5.7)*(1-Math.pow(drag,n))/(1-drag)/120;
  const radius=(.43+distance)*scale+pad;
  const slow=e.response?(drop?1.42:1.27):(drop?3:2.35);
  const fast=e.response?(drop?2.47:2.03):(drop?4.27:3.55);
  const start=e.y+.06;
  const high=start+(dust?.92*t:fast*fast/(2*9.81));
  const low=start+(dust?0:Math.min(0,slow*t*Math.pow(.999,n)-5*t*(t+1/120)));
  return {min:[e.x-radius,(e.response?Math.max(.014,low):low)-pad,e.z-radius],
    max:[e.x+radius,high+pad,e.z+radius]};
}

export class ComputeEffects{
  constructor(device,format,samples=4,solids=false){
    this.device=device;
    this.buffers=[];
    this.stride=Math.ceil(INPUT/device.limits.minUniformBufferOffsetAlignment)*device.limits.minUniformBufferOffsetAlignment;
    const bytes=this.stride*MAX_STEPS;
    this.inputs=new Float32Array(bytes/4);
    this.words=new Uint32Array(this.inputs.buffer);
    this.eye=new Float32Array(VIEW/4);
    this.expiry=new Float64Array(CAP);
    this.owners=new Array(CAP).fill(null);
    this.previous=[];
    this.stats={tick:0,water:false,waves:false,particles:0,steps:0,dispatches:0,draws:0,triangles:0,
      sources:[],added:0,dropped:0,rejected:0,
      resets:0,impulses:0,spawned:0,overwrites:0,side:SIDE,cell:CELL,particleCapacity:CAP,maxSteps:MAX_STEPS,
      contacts:false,contactBytes:CONTACTS,bytes:bytes+VIEW+FIELD*2+DROPS+CONTACTS,traceBytes:FIELD+DROPS};
    this.last=-1;
    const buffer=(label,size,usage)=>{
      const b=device.createBuffer({label,size,usage:usage|GPUBufferUsage.COPY_DST});
      this.buffers.push(b);
      return b;
    };
    const binding=(binding,buffer,size)=>({binding,resource:{buffer,size}});
    try{
      const compute=device.createShaderModule({label:'Play · wake and spray',code:evolution(solids)});
      const render=device.createShaderModule({label:'Play · water and billboards',code:painting(solids)});
      this.shaders=[compute,render];
      this.params=buffer('Play · tick inputs',bytes,GPUBufferUsage.UNIFORM);
      this.camera=buffer('Play · effect view',VIEW,GPUBufferUsage.UNIFORM);
      const state=GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_SRC;
      this.pool=buffer('Play · droplets',DROPS,state);
      this.contact=buffer('Play · ground impacts',CONTACTS,state);
      if(solids){
        this.snapshots=buffer('Play · obstacle history',BOX_HISTORY,GPUBufferUsage.STORAGE);
        this.marks=buffer('Play · impact normals and IDs',MARKS,state);
        this.stats.solids={ids:[],skipped:0,overflow:0,uploaded:0,historyBytes:BOX_HISTORY,markBytes:MARKS};
        this.stats.bytes+=BOX_HISTORY+MARKS;
      }
      this.field=[buffer('Play · surface A',FIELD,state),buffer('Play · surface B',FIELD,state)];
      const C=GPUShaderStage.COMPUTE,V=GPUShaderStage.VERTEX,F=GPUShaderStage.FRAGMENT;
      const layout=entries=>device.createBindGroupLayout({entries:entries.map(([visibility,type,minBindingSize,hasDynamicOffset=false],binding)=>
        ({binding,visibility,buffer:{type,minBindingSize,hasDynamicOffset}}))});
      const evolve=layout([[C,'uniform',INPUT,true],[C,'read-only-storage',FIELD],[C,'storage',FIELD],[C,'storage',DROPS],[C,'storage',CONTACTS],
        ...solids?[[C,'read-only-storage',BOX_HISTORY],[C,'storage',MARKS]]:[]]);
      const display=layout([[V,'uniform',VIEW],[F,'read-only-storage',FIELD],[V,'read-only-storage',DROPS],[V,'read-only-storage',CONTACTS],
        ...solids?[[V,'read-only-storage',MARKS]]:[]]);
      this.update=this.field.map((field,i)=>device.createBindGroup({layout:evolve,entries:[
        binding(0,this.params,INPUT),binding(1,field,FIELD),binding(2,this.field[1-i],FIELD),binding(3,this.pool,DROPS),binding(4,this.contact,CONTACTS),
        ...solids?[binding(5,this.snapshots,BOX_HISTORY),binding(6,this.marks,MARKS)]:[]]}));
      this.view=this.field.map(field=>device.createBindGroup({layout:display,entries:[
        binding(0,this.camera,VIEW),binding(1,field,FIELD),binding(2,this.pool,DROPS),binding(3,this.contact,CONTACTS),
        ...solids?[binding(4,this.marks,MARKS)]:[]]}));
      const sim=device.createPipelineLayout({bindGroupLayouts:[evolve]});
      const scene=device.createPipelineLayout({bindGroupLayouts:[display]});
      const solver=entryPoint=>device.createComputePipeline({label:'Play · '+entryPoint,layout:sim,compute:{module:compute,entryPoint}});
      this.flow=solver('flow');
      this.fly=solver('fly');
      const blend={operation:'add',srcFactor:'one',dstFactor:'one-minus-src-alpha'};
      const paint=(vertex,fragment)=>device.createRenderPipeline({label:'Play · '+vertex,layout:scene,
        vertex:{module:render,entryPoint:vertex},fragment:{module:render,entryPoint:fragment,
          targets:[{format,blend:{color:blend,alpha:blend}}]},primitive:{topology:'triangle-list'},
        depthStencil:{format:'depth24plus',depthWriteEnabled:false,depthCompare:'less-equal'},multisample:{count:samples}});
      this.surface=paint('surface','sheen');
      this.mote=paint('mote','glint');
    }catch(error){this.dispose();throw error;}
  }

  // Called on an explicit seek, a non-contiguous sample or a change of
  // level. A resumed game will generate new visual history from that point.
  clear(encoder){
    this.ping=0;
    this.next=0;
    this.until=-1;
    this.expiry.fill(0);
    this.owners.fill(null);
    this.stats.sources.length=this.previous.length=0;
    this.stats.particles=0;
    this.stats.waves=false;
    this.gx=this.gz=0;
    for(const b of this.field)encoder.clearBuffer(b);
    encoder.clearBuffer(this.pool);
    encoder.clearBuffer(this.contact);
    if(this.marks)encoder.clearBuffer(this.marks);
  }

  // Upload the actual snapshots used in this dispatch. A cut spans at
  // most 88 ticks. A live update spans 30. Never poll the GPU for IDs.
  obstacles(history,tick,cut){
    const s=this.stats,info=s.solids;
    if(!this.snapshots)return;
    info.uploaded=0;
    if(!cut&&tick===this.last)return;
    const ids=info.ids;
    ids.length=0;
    info.skipped=info.overflow=0;
    if(!s.contacts||!s.sources.length)return;
    const {rows,ticks}=history??{};
    if(!(rows instanceof Float32Array)||rows.byteLength!==BOX_HISTORY||
       !(ticks instanceof Uint32Array)||ticks.length!==88)throw RangeError('Invalid particle obstacle history');
    let first=tick;
    for(const source of s.sources)first=Math.min(first,source.tick);
    if(!cut)first=Math.max(first,this.last+1);
    for(let t=first;t<=tick;t++){
      const k=t%88,at=k*100,n=rows[at],skipped=rows[at+1],overflow=rows[at+2];
      if(ticks[k]!==t||rows[at+3]!==k||!uint(n)||n>8||!uint(skipped)||!uint(overflow)||n+skipped+overflow>128)
        throw RangeError('Invalid particle obstacle tick '+t);
      ids.length=0;
      for(let i=0;i<n;i++){
        const b=at+4+i*12,lo=rows[b+8],hi=rows[b+9],id=lo+65536*hi;
        if(!uint(lo)||lo>=65536||!uint(hi)||hi>=32768||id===0||id>=2147483647||ids.includes(id)||
           !(Math.abs(rows[b+3]**2+rows[b+7]**2-1)<=.00001))
          throw RangeError('Invalid particle obstacle ID or yaw');
        for(let j=0;j<3;j++)if(!safe(rows[b+j])||!(rows[b+4+j]>0&&rows[b+4+j]<=100000))
          throw RangeError('Invalid particle obstacle bounds');
        ids.push(id);
      }
      info.skipped=skipped;info.overflow=overflow;
    }
    while(first<=tick){
      const k=first%88,count=Math.min(tick-first+1,88-k);
      this.device.queue.writeBuffer(this.snapshots,k*BOX_SLICE,rows.buffer,rows.byteOffset+k*BOX_SLICE,count*BOX_SLICE);
      info.uploaded+=count*BOX_SLICE;
      first+=count;
    }
    s.upload+=info.uploaded;
  }

  // Keep one object per live Blood layer across repaints and reordering
  // when an older layer expires. The diagnostics need no GPU readback.
  sources(stage,tick){
    const rows=stage.effectSources,s=this.stats,old=s.sources;
    s.sources=this.previous;this.previous=old;
    s.sources.length=0;
    s.added=s.dropped=s.rejected=0;
    if(!rows)return;
    if(rows.length!==32||rows[0]!==tick||!uint(rows[1])||rows[1]>3||
       !uint(rows[2])||rows[2]>rows[1]||!uint(rows[3])||!uint(rows[4])||rows[3]>rows[4])
      throw RangeError('Invalid particle source snapshot');
    s.added=rows[2];s.dropped=rows[3];s.rejected=rows[4];
    for(let i=0;i<rows[1];i++){
      const p=5+9*i,index=rows[p],born=rows[p+1],preset=rows[p+2],object=rows[p+3],seed=rows[p+4];
      const x=rows[p+5],y=rows[p+6],z=rows[p+7],lifetime=rows[p+8],age=tick-born;
      if(!uint(index)||index>=64||!uint(born)||!uint(preset)||preset>8||!uint(object)||!object||
         !uint(seed)||!seed||!safe(x)||!safe(y)||!safe(z)||!uint(lifetime)||lifetime<=MAX_STEPS||
         lifetime>88||age<0||age>=lifetime)throw RangeError('Invalid particle source '+i);
      let item;
      for(const e of old)if(e.index===index&&e.tick===born){item=e;break;}
      if(!item){
        const trigger=stage.effectTriggers?.[index];
        const response=s.contacts&&y>=0?(preset<3?1:preset>=6?2:0):0;
        item={index,ruleId:stage.effectRuleIds?.[index]??null,event:trigger?.event??null,subject:trigger?.subject??null,
          object,seed,tick:born,preset,x,y,z,lifetime,alive:0,response};
        item.bounds=bounds(item);
      }
      item.age=age;
      s.sources.push(item);
    }
  }

  spawn(at,now,life,count,seed,kind,owner=null){
    const words=this.words,s=this.stats;
    this.inputs[at+3]=life;
    words[at+8]=this.next;words[at+9]=count;words[at+10]=seed;
    // Low byte is the preset tag. The next two hold age and response.
    words[at+11]=kind+((owner?now-owner.tick:0)<<8)+((owner?.response??0)<<16);
    for(let i=0;i<count;i++){
      if(this.expiry[this.next]>now)s.overwrites++;
      this.expiry[this.next]=(owner?.tick??now)+life;
      this.owners[this.next]=owner;
      this.next=(this.next+1)%CAP;
    }
    s.spawned+=count;
  }

  // This optional presentation pass consumes only activity the game
  // already produced. Repainting a paused scene updates only the camera.
  step(encoder,stage){
    if(this.closed)return;
    const f=stage.frame,s=this.stats,w=stage.wake;
    const tick=stage.effectTick??Math.round(f[35]*120);
    if(!Number.isSafeInteger(tick)||tick<0||tick>0xffffffff)throw RangeError('Invalid effect tick');
    const epoch=stage.effectEpoch??0;
    const flat=stage.options?.ground!==false&&!stage.land;
    const wet=f[63]===4&&flat;
    // Harmful floors set bit 4. Style 5 omits the plane. Never assume a
    // height for streamed worlds, unknown surfaces or disabled geometry.
    const contacts=flat&&stage.effectContacts!==false&&Number.isInteger(f[63])&&f[63]>=0&&f[63]<=7&&f[63]!==5;
    const x=f[76],z=f[78];
    const dt=tick-this.last;
    const moved=Math.hypot(x-this.x,z-this.z);
    const cut=this.last<0||epoch!==this.epoch||dt<0||dt>MAX_STEPS||wet!==s.water||this.style!==f[63]||contacts!==s.contacts||
      !safe(x)||!safe(z)||moved>Math.max(2,dt);
    s.upload=s.dispatches=s.steps=s.draws=s.triangles=0;
    if(cut){
      if(this.last>=0)s.resets++;
      this.clear(encoder);
    }
    s.tick=tick;
    s.water=wet;
    s.contacts=contacts;
    if(cut||dt)this.sources(stage,tick);
    this.obstacles(stage.effectBoxes,tick,cut);
    if(stage.effectBoxes===null&&!this.snapshots)s.solids??={unsupported:'Rebuild the game module for wall contacts.'};
    const count=cut?Number(s.sources.length>0):dt;
    if(count){
      const splash=!cut&&wet&&w?.length>=64&&w[59]>0&&w[59]<=2&&w[58]>=0&&w[58]<1&&safe(w[56])&&safe(w[57]);
      const hit=splash?tick-Math.round(w[58]*36):-1;
      // Packed ripples use words 4..53 for heights. A knot path uses
      // the first four of those words for X, Z, radius and amplitude.
      const ripple=wet&&w?.[63]===1;
      const moving=!cut&&wet&&w?.length>=64&&(ripple?safe(f[79]):w[7]>0&&w[7]<=4)&&Math.abs(f[77])<.15;
      const speed=moved*120/count;
      const hull=moving?clamp((speed-.35)/6,0,1)*clamp(ripple?f[79]*1.7:w[7],.35,1.5):0;
      const spark=stage.effectSources===undefined?streak(stage.sprites):-1;
      const data=this.inputs,words=this.words;
      let pass;
      for(let k=0;k<count;k++){
        const now=cut?tick:this.last+1+k,off=k*this.stride/4;
        const hitNow=now===hit;
        const wake=hitNow||hull>0;
        const px=cut?0:hitNow?w[56]:this.x+(x-this.x)*(k+1)/count;
        const pz=cut?0:hitNow?w[57]:this.z+(z-this.z)*(k+1)/count;
        let gx=this.gx,gz=this.gz;
        words[off+6]=+(wake&&now>this.until);
        if(wake){
          const ix=Math.round(px/CELL)-SIDE/2,iz=Math.round(pz/CELL)-SIDE/2;
          if(now>this.until||Math.abs(ix-gx)>SIDE/4||Math.abs(iz-gz)>SIDE/4){gx=ix;gz=iz;}
          s.impulses++;
          this.until=now+480;
        }
        data[off]=px/CELL-gx;data[off+1]=pz/CELL-gz;
        data[off+2]=hitNow ? .083*w[59] : .0036*hull;
        data[off+3]=hitNow?2.6:1.7;
        words[off+4]=gx-this.gx;words[off+5]=gz-this.gz;
        this.gx=gx;this.gz=gz;
        // One contact or wake command plus up to three authored commands.
        // A catch-up batch schedules each layer at its actual Blood tick.
        const fire=!hitNow&&spark>=0&&now%3===0;
        let born=hitNow?56:fire?12:hull>.18&&now%2===0?3:0,commands=0;
        if(born){
          const at=off+8;
          if(fire){
            const ink=stage.sprites.data;
            for(let j=0;j<3;j++){
              data[at+j]=ink[spark+j];
              data[at+4+j]=clamp(ink[spark+4+j],0,1);
            }
            data[at+7]=.037;
          }else{
            data[at]=px;data[at+1]=.04;data[at+2]=pz;
            data[at+4]=.51;data[at+5]=.88;data[at+6]=1;data[at+7]=hitNow ? .047 : .025;
          }
          this.spawn(at,now,hitNow?80:fire?44:40,born,now,+fire);
          commands++;
        }
        for(const e of s.sources)if(cut||e.tick===now){
          const at=off+8+commands*12,ink=INK[Math.floor(e.preset/3)],scale=e.preset%3;
          data[at]=e.x;data[at+1]=e.y+.06;data[at+2]=e.z;
          data[at+4]=ink[0];data[at+5]=ink[1];data[at+6]=ink[2];data[at+7]=ink[3]*SCALE[scale];
          this.spawn(at,now,e.lifetime,QUANTITY[scale],e.seed,e.preset+2,e);
          commands++;born+=QUANTITY[scale];
        }
        words[off+7]=commands+(this.snapshots?(now%88)<<8:0);
        const waves=wet&&now<=this.until;
        if(!waves&&!born&&!s.particles)continue;
        if(!pass)pass=encoder.beginComputePass({label:'Play · surface and spray'});
        const group=this.update[this.ping];
        pass.setBindGroup(0,group,[k*this.stride]);
        if(waves){
          pass.setPipeline(this.flow);
          pass.dispatchWorkgroups(SIDE/8,SIDE/8);
          this.ping=1-this.ping;
          s.dispatches++;
        }
        if(born||s.particles){
          pass.setPipeline(this.fly);
          pass.dispatchWorkgroups(CAP/64);
          s.dispatches++;
          s.particles+=born;
        }
        s.steps++;
      }
      if(pass){
        pass.end();
        this.device.queue.writeBuffer(this.params,0,data.buffer,0,count*this.stride);
        s.upload+=count*this.stride;
      }
      if(s.particles){
        s.particles=0;
        this.first=CAP;
        for(const e of s.sources)e.alive=0;
        for(let i=0;i<CAP;i++)if(this.expiry[i]>tick){
          if(this.owners[i])this.owners[i].alive++;
          this.first=Math.min(this.first,i);
          this.end=i+1;s.particles++;
        }
      }
      s.waves=wet&&tick<=this.until;
    }
    if(cut||count){
      this.last=tick;this.epoch=epoch;this.style=f[63];
      this.x=safe(x)?x:0;this.z=safe(z)?z:0;
    }
    if(!s.waves&&!s.particles)return;
    const a=this.eye;
    a.set(f.subarray(0,16));
    a.set(stage.basis.subarray(0,3),16);
    a.set(stage.basis.subarray(3,6),20);
    a[24]=this.gx*CELL;a[25]=this.gz*CELL;
    this.device.queue.writeBuffer(this.camera,0,a);
    s.upload+=a.byteLength;
  }

  draw(pass){
    const s=this.stats;
    if(this.closed||!s.waves&&!s.particles)return;
    pass.setBindGroup(0,this.view[this.ping]);
    if(s.waves){
      pass.setPipeline(this.surface);
      pass.draw(6);
      s.draws++;s.triangles+=2;
    }
    if(s.particles){
      pass.setPipeline(this.mote);
      const count=this.end-this.first;
      pass.draw(6,count,0,this.first);
      s.draws++;s.triangles+=count*2;
    }
  }

  // Optional diagnostic copy, never a per-frame map or a readback stall.
  // Row-major f32 height, x/z velocities and foam, then CAP particles.
  trace(encoder,destination,impacts=null,marks=null){
    if(this.closed||!destination||destination.size<this.stats.traceBytes||impacts&&impacts.size<CONTACTS)
      throw RangeError('Missing or short compute trace buffer');
    if(marks&&(!this.marks||marks.size<MARKS))throw RangeError('Missing or short solid trace buffer');
    if(marks)encoder.copyBufferToBuffer(this.marks,0,marks,0,MARKS);
    if(impacts)encoder.copyBufferToBuffer(this.contact,0,impacts,0,CONTACTS);
    encoder.copyBufferToBuffer(this.field[this.ping],0,destination,0,FIELD);
    encoder.copyBufferToBuffer(this.pool,0,destination,FIELD,DROPS);
  }

  dispose(){
    if(this.closed)return;
    this.closed=true;
    for(const b of this.buffers)b.destroy();
    this.buffers.length=0;
  }
}
