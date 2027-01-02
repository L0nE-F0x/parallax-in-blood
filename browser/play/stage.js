// WebGL 2 stage for Parallax Play. The view fills instance rows and sprites,
// and the stage draws them. Nothing here allocates once a level is on screen.
import {ahead,program,tidy} from '../engine/renderer.js';
import {vertexData} from '../engine/scene.js';
import {Palette,attach,rows} from '../skin/palette.js';
import {Cinema,Lamps,boxOf} from './cinema.js';
import * as glsl from './programs.js';
import {SoilMaps,soilUnits,soilRows} from './soils.js';

// Instance row: 3 x 4 transform, tint and visibility, effect, pose row or -1.
export const ROW=21,INK=12,QUAD=44;
const MAX_SPRITES=900,MAX_DECALS=220;
export const tiers=[
  {name:'high',shadow:2048,grass:5200,air:260,sprites:MAX_SPRITES},
  {name:'medium',shadow:1024,grass:2400,air:140,sprites:500},
  {name:'low',shadow:1024,grass:900,air:70,sprites:280}
];

// Without a large world nothing lies in its shadow map, and no map of the ground is there.
const FLAT=new Float32Array(200),AWAY=new Float32Array(32),NOWHERE=new Float32Array(4);
for(const i of [12,13,14,28,29,30])AWAY[i]=5;
AWAY[15]=AWAY[31]=1;

// Column-major 4x4 helpers that write into a caller's array.
function product(out,a,b){
  for(let j=0;j<16;j+=4){
    const x=b[j],y=b[j+1],z=b[j+2],w=b[j+3];
    for(let i=0;i<4;i++)out[j+i]=a[i]*x+a[4+i]*y+a[8+i]*z+a[12+i]*w;
  }
  return out;
}
function lookFrom(out,ex,ey,ez,tx,ty,tz){
  let zx=ex-tx,zy=ey-ty,zz=ez-tz,l=1/Math.max(1e-9,Math.hypot(zx,zy,zz));
  zx*=l;zy*=l;zz*=l;
  // Looking straight down keeps -Z at the top of the screen.
  let xx=zz,xz=-zx;l=Math.hypot(xx,xz);
  if(l<1e-5){xx=1;xz=0;}else{xx/=l;xz/=l;}
  const yx=zy*xz,yy=zz*xx-zx*xz,yz=-zy*xx;
  out[0]=xx;out[1]=yx;out[2]=zx;out[3]=0;out[4]=0;out[5]=yy;out[6]=zy;out[7]=0;
  out[8]=xz;out[9]=yz;out[10]=zz;out[11]=0;
  out[12]=-(xx*ex+xz*ez);out[13]=-(yx*ex+yy*ey+yz*ez);out[14]=-(zx*ex+zy*ey+zz*ez);out[15]=1;
  return out;
}

// One model slot: its parts share a single instance buffer.
export class Batch{
  constructor(parts,capacity){
    this.parts=parts;this.capacity=capacity;this.count=0;
    this.data=new Float32Array(capacity*ROW);
    this.triangles=parts.reduce((n,p)=>n+p.geometry.i.length/3,0);
    this.gpu=null;
  }
  // Systems may draw far more than the level has placements. Doubling, so a
  // growing crowd does not get a new buffer in every frame.
  grow(){
    const data=new Float32Array(this.data.length*2);
    data.set(this.data);this.data=data;this.capacity*=2;
    if(this.ids){const ids=new Uint32Array(this.ids.length*2);ids.set(this.ids);this.ids=ids;}
  }
  // If a shorter list cannot hold this frame, keep its rows on the full model.
  append(other){
    const first=this.count;
    while(first+other.count>this.capacity)this.grow();
    this.data.set(other.data.subarray(0,other.count*ROW),first*ROW);
    if(this.ids)this.ids.set(other.ids.subarray(0,other.count*2),first*2);
    if(other.bearer>=0)this.bearer=first+other.bearer;
    this.count+=other.count;
  }
}
// Sprites and floor marks. A full pool drops new ink instead of growing.
export class Ink{
  constructor(capacity){this.capacity=capacity;this.limit=capacity;this.count=0;this.data=new Float32Array(capacity*INK);this.gpu=null;}
  // mode 0 faces the camera, 1 lies on the floor, 2 stands up as a beam
  // whose half height is the rotation argument.
  add(x,y,z,size,r,g,b,alpha,shape=0,additive=1,mode=0,turn=0){
    if(this.count>=this.limit||alpha<=0||size<=0)return;
    const d=this.data,i=this.count++*INK;
    d[i]=x;d[i+1]=y;d[i+2]=z;d[i+3]=size;d[i+4]=r;d[i+5]=g;d[i+6]=b;d[i+7]=alpha;
    d[i+8]=turn;d[i+9]=shape;d[i+10]=additive;d[i+11]=mode;
  }
}

// Both backends consume the same camera, pose rows, weather seeds and quality limits.
export function scatter(){
  let s=0x51f15e;
  const next=()=>{s=s+0x6d2b79f5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return ((t^t>>>14)>>>0)/4294967296;};
  const blades=[];
  for(let k=0;k<3;k++){
    const a=k*2.1+.3,x=Math.cos(a),z=Math.sin(a),w=.13,lean=.34;
    const at=(side,h)=>[x*w*side*(1-h)+z*lean*h*h+z*.09,h,z*w*side*(1-h)-x*lean*h*h-x*.09];
    const [a0,b0,a1,b1,tip]=[at(-1,0),at(1,0),at(-1,.55),at(1,.55),at(0,1)];
    blades.push(a0,b0,b1,a0,b1,a1,a1,b1,tip);
  }
  const seeds=new Float32Array(tiers[0].grass*4),air=new Float32Array(tiers[0].air*4);
  for(let i=0;i<seeds.length;i+=4){seeds[i]=next();seeds[i+1]=next();seeds[i+2]=next()*6.283;seeds[i+3]=.7+next()*.6;}
  for(let i=0;i<air.length;i++)air[i]=next();
  return {blades:new Float32Array(blades.flat()),seeds,air};
}

const PROGRAMS={model:[glsl.modelVertex,glsl.modelFragment],caster:[glsl.modelVertex,glsl.depthFragment],
  floor:[glsl.groundVertex,glsl.groundFragment],sky:[glsl.skyVertex,glsl.skyFragment],ink:[glsl.spriteVertex,glsl.spriteFragment],
  grass:[glsl.grassVertex,glsl.grassFragment],air:[glsl.airVertex,glsl.airFragment],water:[glsl.poolVertex,glsl.poolFragment]};
// Only for the cinematic look on a computer, see cinema.js.
const CINEMA={near:[glsl.wholeVertex,glsl.nearFragment],final:[glsl.wholeVertex,glsl.finalFragment]};
const LATER={quick:[glsl.wholeVertex,glsl.nearFragment.replace('\n','\n#define QUICK\n')],lamp:[glsl.lampVertex,glsl.depthFragment]};
const TEXTS={...PROGRAMS,...CINEMA,...LATER};

export class SceneStage{
  constructor(canvas,{tier=0,keep=false,cast=null,landed=false,spot=null,cinematic=false,plain=false}={}){
    // `land` is the layer of a large world, when this level has one.
    this.spot=spot;this.spotSize=0;this.spotDraws=0;this.spotFault=null;
    this.landed=landed;this.cinematic=cinematic;this.plain=plain;this.land=null;this.soils=null;this.soiled=false;this.cast=cast;this.canvas=canvas;this.tier=tier;this.keep=keep;
    this.frame=new Float32Array(glsl.FRAME_FLOATS);
    this.view=new Float32Array(16);this.projection=new Float32Array(16);this.camera=this.frame.subarray(0,16);
    this.sunView=new Float32Array(16);this.sunProjection=new Float32Array(16);this.sunSpace=this.frame.subarray(16,32);
    this.basis=new Float32Array(9);this.rays=new Float32Array(9);
    this.planes=new Float32Array(24);
    this.batches=[];
    this.decals=new Ink(MAX_DECALS);this.sprites=new Ink(MAX_SPRITES);
    this.stats={calls:0,triangles:0,shadowCalls:0,geometries:0,textures:0,sprites:0};
    this.weather=new Float32Array(4);this.weatherInk=new Float32Array(4);
    this.options={ground:true,grass:false,air:false};
  }
  resize(width,height,ratio){
    const w=Math.max(1,Math.round(width*ratio)),h=Math.max(1,Math.round(height*ratio));
    if(this.canvas.width!==w||this.canvas.height!==h){this.canvas.width=w;this.canvas.height=h;}
  }
  // Place the camera and the sun. Call before culling and filling rows.
  aim(eye,target,fov,near,far,sunDir,reach){
    const {view:v,projection:p,frame:f}=this,aspect=this.canvas.width/this.canvas.height;
    lookFrom(v,eye[0],eye[1],eye[2],target[0],target[1],target[2]);
    const s=1/Math.tan(fov*Math.PI/360),k=1/(near-far);
    p.fill(0);p[0]=s/aspect;p[5]=s;p[10]=(far+near)*k;p[11]=-1;p[14]=2*near*far*k;
    product(this.camera,p,v);
    for(let i=0;i<3;i++){
      this.basis[i]=v[i*4];this.basis[3+i]=v[i*4+1];this.basis[6+i]=v[i*4+2];
      this.rays[i]=v[i*4]*aspect/s;this.rays[3+i]=v[i*4+1]/s;this.rays[6+i]=v[i*4+2];
    }
    // Snap the shadow centre to whole texels so edges do not crawl.
    const texel=2*reach/this.shadowSize,sv=lookFrom(this.sunView,sunDir[0],sunDir[1],sunDir[2],0,0,0);
    const tx=target[0],ty=target[1],tz=target[2];
    sv[12]=-Math.round((sv[0]*tx+sv[4]*ty+sv[8]*tz)/texel)*texel;
    sv[13]=-Math.round((sv[1]*tx+sv[5]*ty+sv[9]*tz)/texel)*texel;
    sv[14]=-(sv[2]*tx+sv[6]*ty+sv[10]*tz);
    const o=this.sunProjection,depth=reach*2.6;
    o.fill(0);o[0]=o[5]=1/reach;o[10]=-1/depth;o[15]=1;
    product(this.sunSpace,o,sv);
    f[32]=eye[0];f[33]=eye[1];f[34]=eye[2];
    f[72]=tx;f[73]=ty;f[74]=tz;f[75]=0; // The classic look, see SATURATION in look.glsl.
    // Clip planes from the camera matrix, normalised for sphere tests.
    const m=this.camera,q=this.planes;
    for(let i=0;i<6;i++){
      const a=i>>1,g=i&1?-1:1,x=m[3]+g*m[a],y=m[7]+g*m[4+a],z=m[11]+g*m[8+a],w=m[15]+g*m[12+a],l=1/Math.hypot(x,y,z);
      q[i*4]=x*l;q[i*4+1]=y*l;q[i*4+2]=z*l;q[i*4+3]=w*l;
    }
  }
  sees(x,y,z,r){
    const q=this.planes;
    for(let i=0;i<20;i+=4)if(q[i]*x+q[i+1]*y+q[i+2]*z+q[i+3]<-r)return false;
    return true;
  }
}

// GPU elapsed time is reported by a later frame. Keep the originating render
// ID, tick and world epoch with each query. Never wait for a busy driver.
class SceneTimer{
  constructor(gl,p){
    this.gl=gl;this.report=p;
    this.ext=gl.getExtension('EXT_disjoint_timer_query_webgl2');
    this.slots=[];this.samples=[];this.head=0;this.active=false;
    if(this.ext)for(let i=0;i<4;i++){
      const query=gl.createQuery();
      if(!query)break;
      this.slots.push({query});
    }
    p.supported=this.slots.length>0;
    p.reason=p.supported?null:this.ext?'WebGL timer queries unavailable':'EXT_disjoint_timer_query_webgl2 unavailable';
  }
  invalidate(){
    const p=this.report;
    p.rejected+=p.pending;
    p.pending=0;p.last=null;this.samples.length=0;
  }
  poll(epoch){
    const {gl,ext,report:p,slots}=this;
    if(epoch!==p.epoch){p.epoch=epoch;p.last=null;this.samples.length=0;}
    if(!p.supported)return false;
    if(gl.isContextLost()){this.lost();return false;}
    // Read availability before the disjoint flag. A clock reset invalidates
    // every outstanding interval, including queries already marked ready.
    let ready=0;
    while(ready<p.pending&&gl.getQueryParameter(slots[(this.head+ready)%slots.length].query,gl.QUERY_RESULT_AVAILABLE))ready++;
    if(gl.getParameter(ext.GPU_DISJOINT_EXT)){
      this.invalidate();return false;
    }
    for(let i=0;i<ready;i++){
      const slot=slots[this.head];
      this.head=(this.head+1)%slots.length;p.pending--;
      if(slot.epoch!==epoch){p.stale++;continue;}
      const ns=gl.getQueryParameter(slot.query,gl.QUERY_RESULT);
      // Quantized timers may report 0 for a very short interval.
      if(!Number.isSafeInteger(ns)||ns<0){p.rejected++;continue;}
      p.completed++;
      p.last={renderId:slot.renderId,tick:slot.tick,epoch,sceneMs:ns/1e6,
        landMs:null,effectsMs:null,shadowMs:null,mainMs:null};
      // Keep two full batches if the observer doesn't collect every frame.
      if(this.samples.length===8)this.samples.shift();
      this.samples.push(p.last);
    }
    return true;
  }
  begin(tick,epoch){
    const {gl,ext,report:p,slots}=this;
    p.tick=tick;p.renderId++;p.blitSubmitCpuMs=null;
    if(!this.poll(epoch)){if(p.supported)p.skipped++;return;}
    if(p.pending===slots.length){p.skipped++;return;}
    const slot=slots[(this.head+p.pending)%slots.length];
    slot.tick=tick;slot.epoch=epoch;slot.renderId=p.renderId;
    gl.beginQuery(ext.TIME_ELAPSED_EXT,slot.query);this.active=true;
  }
  end(success){
    if(!this.active)return;
    this.active=false;
    if(this.gl.isContextLost()){this.lost();return;}
    this.gl.endQuery(this.ext.TIME_ELAPSED_EXT);
    if(success)this.report.pending++;
    else this.report.rejected++;
  }
  lost(){
    this.invalidate();
    this.slots.length=0;
    const p=this.report;
    p.supported=false;p.reason='WebGL context lost';p.blitSubmitCpuMs=null;
  }
  dispose(){
    if(!this.gl.isContextLost())for(const slot of this.slots)this.gl.deleteQuery(slot.query);
    this.lost();
  }
}

export class Stage extends SceneStage{
  constructor(canvas,options){
    super(canvas,options);
    if(options?.profile===true)this.stats.profile={renderId:0,tick:0,epoch:0,bitmapPresentCpuMs:null,
      blitSubmitCpuMs:null,pending:0,skipped:0,rejected:0,stale:0,completed:0,last:null};
    this.#open();
  }
  static #context(canvas,keep){
    return canvas.getContext('webgl2',{antialias:false,alpha:false,stencil:false,
      powerPreference:'high-performance',preserveDrawingBuffer:keep});
  }
  // Start the shaders of a stage that opens on this canvas later with the same
  // options. They are ready when the models arrive.
  static warm(canvas,options={}){
    const gl=Stage.#context(canvas,options.keep??false);
    if(gl)Stage.#begin(gl,options,Object.keys(options.cinematic&&!options.plain?{...PROGRAMS,...CINEMA}:PROGRAMS));
    return gl;
  }
  static #texts({landed=false,cinematic=false,soiled=false},dug,name){
    // The classic look compiles without a line of the cinematic one.
    const set=(landed?'#define LANDED\n':'')+(dug?'#define BEDS\n':'')+(soiled&&(name==='floor'||name==='grass')?'#define SOILS\n':'')+(cinematic?'#define PX_SHADES\n':'#define CLASSIC\n');
    return TEXTS[name].map(t=>t.replace('\n','\n'+set));
  }
  // A spotlight changes most of the texts, and may still be given up.
  static #begin(gl,options,names,dug=false){if(!options.spot)ahead(gl,names.map(name=>Stage.#texts(options,dug,name)));}
  #open(){
    const gl=this.gl=Stage.#context(this.canvas,this.keep);
    if(!gl)throw Object.assign(new Error('This game needs WebGL 2. Turn on hardware acceleration in the browser.'),{noWebGL:true});
    this.dug=false;this.soiled=false;this.soilMaps=null;this.spotFault=null;this.spotSize=0;this.local=null;
    this.textures=new Map();this.linearTextures=new Map();
    this.maxImageSide=gl.getParameter(gl.MAX_TEXTURE_SIZE);
    const build=this.build=name=>{
      const [v,f]=Stage.#texts(this,this.dug,name),u={};
      let p;
      if(this.spot&&!this.spotFault&&['caster','model','floor','grass','water'].includes(name)){
        try{
          p=name==='caster'?program(gl,v.replace('\n','\n#define PX_SPOT_CAST\n'),f):
            program(gl,v,f.replace('\n','\n#define PX_SPOT\n'));
        }catch{
          this.spotFault='The optional spotlight shader is unavailable. Drawing the original lamp.';
        }
      }
      p??=program(gl,v,f);
      for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++){
        const {name:key}=gl.getActiveUniform(p,i);
        u[key]=gl.getUniformLocation(p,key);
      }
      const block=gl.getUniformBlockIndex(p,'Frame');
      if(block!==gl.INVALID_INDEX)gl.uniformBlockBinding(p,block,0);
      const shades=gl.getUniformBlockIndex(p,'Shades');
      if(shades!==gl.INVALID_INDEX)gl.uniformBlockBinding(p,shades,1);
      gl.useProgram(p);
      for(const [key,unit] of [['image',0],['lampDepth',10],['sceneDepth',11],['nearLight',12],['blaze',13]])if(u[key])gl.uniform1i(u[key],unit);
      if(u.shadowMap)gl.uniform1i(u.shadowMap,1);
      // The landscape sampler is free on a grid. Default to a complete
      // texture until the optional second map has been allocated.
      if(u.spotDepth)gl.uniform1i(u.spotDepth,1);
      if(u.albedo)gl.uniform1i(u.albedo,0);
      if(u.joints)gl.uniform1i(u.joints,2);
      if(u.landShadow)gl.uniform1i(u.landShadow,4);
      if(u.groundMap)gl.uniform1i(u.groundMap,5);
      // 0–5 are shared with the shadow, joint and landscape passes.
      if(u.heightMap)gl.uniform1i(u.heightMap,9);
      if(u.detailMap)gl.uniform1i(u.detailMap,6);
      if(u.surfaceMap)gl.uniform1i(u.surfaceMap,7);
      if(u.emissionMap)gl.uniform1i(u.emissionMap,8);
      soilUnits(gl,u);
      this[name]={p,u};
    };
    this.cinema=this.cinematic&&!this.plain?Cinema.open(this):null;
    this.lamps=this.cinematic?new Lamps(gl):null;this.quick=this.lamp=null;
    const first=Object.keys(this.cinema?{...PROGRAMS,...CINEMA}:PROGRAMS).filter(name=>name!=='water');
    if(gl.isContextLost?.())tidy(gl);
    Stage.#begin(gl,this,first);
    for(const name of first)build(name);
    this.water=null;
    this.block=gl.createBuffer();
    gl.bindBuffer(gl.UNIFORM_BUFFER,this.block);gl.bufferData(gl.UNIFORM_BUFFER,this.frame.byteLength,gl.DYNAMIC_DRAW);
    gl.bindBufferBase(gl.UNIFORM_BUFFER,0,this.block);
    this.blank=gl.createVertexArray();this.spent=[gl.COLOR_ATTACHMENT0,gl.DEPTH_ATTACHMENT];
    this.palette=this.cast&&new Palette(gl,2,this.cast);
    this.smooth=null;this.#shadow();
    this.aniso=gl.getExtension('EXT_texture_filter_anisotropic');
    this.filter=this.aniso?Math.min(4,gl.getParameter(this.aniso.MAX_TEXTURE_MAX_ANISOTROPY_EXT)):1;
    for(const ink of [this.decals,this.sprites])this.#ink(ink);
    this.#scatter();
    this.batches=this.batches.filter(batch=>this.#upload(batch));
    if(this.stats.profile)this.timer=new SceneTimer(gl,this.stats.profile);
  }
  // Light, haze and lamps as on the desktop. Phones and the lowest quality keep the plain picture.
  get rich(){return !!this.cinema&&this.tier<2;}
  // Whether lamps throw shadows, so that casters outside the picture count.
  get shaded(){return this.rich;}
  #depth(size,unit){
    const gl=this.gl,texture=gl.createTexture(),target=gl.createFramebuffer();
    gl.activeTexture(unit);gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.texStorage2D(gl.TEXTURE_2D,1,gl.DEPTH_COMPONENT24,size,size);
    for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL]])
      gl.texParameteri(gl.TEXTURE_2D,k,v);
    gl.bindFramebuffer(gl.FRAMEBUFFER,target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,texture,0);
    gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
    const ok=gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE;
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.activeTexture(gl.TEXTURE0);
    if(!ok||!texture||!target){gl.deleteTexture(texture);gl.deleteFramebuffer(target);return null;}
    return {texture,target};
  }
  #shadow(){
    const gl=this.gl,size=tiers[this.tier].shadow;
    if(this.shadowMap){gl.deleteTexture(this.shadowMap);gl.deleteFramebuffer(this.shadowTarget);}
    const sun=this.#depth(size,gl.TEXTURE1);
    if(!sun)throw new Error('This device cannot draw shadows');
    this.shadowSize=size;this.shadowMap=sun.texture;this.shadowTarget=sun.target;
    if(this.spot&&!this.spotFault){
      if(this.local){gl.deleteTexture(this.local.texture);gl.deleteFramebuffer(this.local.target);}
      this.local=this.#depth(size/2,gl.TEXTURE4);
      this.spotSize=this.local?size/2:0;
      if(!this.local)this.spotFault='No spotlight depth target. Drawing the original lamp.';
      for(const {p,u} of [this.model,this.grass,this.floor]){
        gl.useProgram(p);gl.uniform1i(u.spotDepth,this.local?4:1);
      }
    }
  }
  // Smooth edges come from a buffer of our own. On a multisampled canvas Chrome
  // with an NVIDIA driver drew whole models black in 4 of 10 frames.
  #surface(){
    const gl=this.gl,w=this.canvas.width,h=this.canvas.height;
    if(this.smooth?.w===w&&this.smooth.h===h)return this.smooth.id;
    if(this.smooth){gl.deleteFramebuffer(this.smooth.id);for(const part of this.smooth.parts)gl.deleteRenderbuffer(part);}
    const id=gl.createFramebuffer(),samples=Math.min(4,gl.getParameter(gl.MAX_SAMPLES));
    gl.bindFramebuffer(gl.FRAMEBUFFER,id);
    // The copy to the canvas needs its format, which has no alpha.
    const parts=[[gl.RGB8,gl.COLOR_ATTACHMENT0],[gl.DEPTH_COMPONENT24,gl.DEPTH_ATTACHMENT]].map(([format,at])=>{
      const part=gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER,part);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,samples,format,w,h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER,at,gl.RENDERBUFFER,part);
      return part;
    });
    this.smooth={id,parts,w,h};
    if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE&&!gl.isContextLost())throw new Error('This device cannot draw at this size');
    return id;
  }
  #ink(ink){
    const gl=this.gl,vao=gl.createVertexArray(),buffer=gl.createBuffer();
    gl.bindVertexArray(vao);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
    gl.bufferData(gl.ARRAY_BUFFER,ink.data.byteLength,gl.DYNAMIC_DRAW);
    for(let j=0;j<3;j++){gl.enableVertexAttribArray(j);gl.vertexAttribPointer(j,4,gl.FLOAT,false,INK*4,j*16);gl.vertexAttribDivisor(j,1);}
    gl.bindVertexArray(null);ink.gpu={vao,buffer};
  }
  #scatter(){
    // Seeded, so a tuft of grass stands in the same place on every visit.
    const gl=this.gl,{blades,seeds,air}=scatter();
    this.bladeCount=blades.length/3;
    this.grassVao=gl.createVertexArray();gl.bindVertexArray(this.grassVao);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,blades,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,12,0);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,seeds,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,4,gl.FLOAT,false,16,0);gl.vertexAttribDivisor(1,1);
    this.airVao=gl.createVertexArray();gl.bindVertexArray(this.airVao);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,air,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,4,gl.FLOAT,false,16,0);gl.vertexAttribDivisor(0,1);
    gl.bindVertexArray(null);
  }
  add(batch){
    if(this.cinema){batch.box=boxOf(batch.parts);batch.posed=batch.parts.some(p=>p.geometry.skin);}
    if(!this.#upload(batch))return null;
    this.batches.push(batch);return batch;}
  // How far the wind bends this model, 1 as usual.
  bend(batch,sway){batch.sway=sway;}
  // Hollows are rare. The ground, its grass and the water learn of them with the first,
  // and so the first two with pictures of the creator.
  #dig(){
    const {gl,water}=this,dig=this.beds&&!this.dug,old=[this.floor,this.grass,dig&&water];
    if(!dig&&(!this.soils||this.soiled))return;
    if(dig)this.dug=true;
    if(this.soils)this.soiled=true;
    Stage.#begin(gl,this,['floor','grass',...dig&&water?['water']:[]],this.dug);
    this.build('floor');this.build('grass');
    if(dig&&water){
      const {vao,buffer,room}=water;
      this.build('water');Object.assign(this.water,{vao,buffer,room});
    }
    for(const w of old)if(w)gl.deleteProgram(w.p);
  }
  // The pictures as arrays, made anew when one of them or the quality changes.
  #soils(){
    const {gl,soils,soilMaps:old}=this;
    if(old&&(!soils||old.list!==soils||old.tier!==this.tier)){old.dispose();this.soilMaps=null;}
    if(!soils)return;
    if(!this.soilMaps){
      this.soilMaps=new SoilMaps(gl,soils,this.tier,(image,plain)=>(plain?this.linearTextures:this.textures).get(image),this.aniso,this.filter);
      this.soilMaps.list=soils;
    }
    this.soilMaps.bind();
  }
  #beds({u}){
    soilRows(this.gl,u,this.soilMaps);
    if(!u['beds[0]'])return;
    this.gl.uniform4fv(u['beds[0]'],this.beds??FLAT);this.stats.upload+=FLAT.byteLength;
  }
  // Basins are rare, so their program and buffer wait for the first water.
  #pool(){
    const gl=this.gl,s=this.stats,{rows,count}=this.pool;
    if(!this.water){
      this.build('water');
      const vao=gl.createVertexArray(),buffer=gl.createBuffer();
      gl.bindVertexArray(vao);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      for(let i=0;i<11;i++){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,4,gl.FLOAT,false,QUAD*4,i*16);gl.vertexAttribDivisor(i,1);}
      Object.assign(this.water,{vao,buffer,room:0});
    }
    const w=this.water,{p,u}=w;
    gl.useProgram(p);
    if(u.landOn)gl.uniform1i(u.landOn,this.land?.hilly?2:0);
    if(u.spotDepth)gl.uniform1i(u.spotDepth,this.local?4:1);
    if(u.spotSpace&&this.spot?.slot)gl.uniformMatrix4fv(u.spotSpace,false,this.spot.matrix);
    if(u['landLights[0]'])gl.uniformMatrix4fv(u['landLights[0]'],false,this.land?.lights??AWAY);
    this.#beds(w);
    gl.bindVertexArray(w.vao);gl.bindBuffer(gl.ARRAY_BUFFER,w.buffer);
    if(count>w.room){w.room=Math.ceil(count*1.25);gl.bufferData(gl.ARRAY_BUFFER,w.room*QUAD*4,gl.DYNAMIC_DRAW);}
    gl.bufferSubData(gl.ARRAY_BUFFER,0,rows,0,count*QUAD);
    gl.depthMask(true);gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,count);gl.depthMask(false);
    s.upload+=count*QUAD*4;s.calls++;s.triangles+=2*count;
  }
  #release({arrays,buffers}){
    const gl=this.gl;
    gl.bindVertexArray(null);gl.bindBuffer(gl.ARRAY_BUFFER,null);
    for(const vao of arrays)gl.deleteVertexArray(vao);
    for(const buffer of buffers)gl.deleteBuffer(buffer);
  }
  #failed(batch,error,drawing=false){
    if(!batch.unavailable)throw error;
    batch.gpu=null;batch.unavailable(drawing);
    console.warn('Keeping the available model detail. '+error.message);
    return false;
  }
  #upload(batch){
    // Publish only a complete batch. On failure keep shared maps and the
    // original model, including during context restoration.
    const gl=this.gl,added=[],maps=[],arrays=[],buffers=[];
    const take=(list,object)=>{
      if(!object){
        const error=gl.getError(),why=error===gl.NO_ERROR?'':'WebGL error '+error+'. ';
        throw new Error(why+'Cannot create model geometry. Use fewer or smaller models.');
      }
      list.push(object);return object;
    };
    try{
      for(const {material:m} of batch.parts){
        const color=m.map&&this.#texture(m.map,false,added);
        const normal=m.normalMap&&this.#texture(m.normalMap.map,true,added);
        const surface=m.surfaceMap&&this.#texture(m.surfaceMap.map,true,added);
        const emission=m.emissionMap&&this.#texture(m.emissionMap.map,false,added);
        const mask=(color?1:0)|(normal?2:0)|(surface?4:0)|(emission?8:0)|(color&&m.holes?16:0);
        maps.push({color,normal,surface,emission,mask});
      }
      const buffer=take(buffers,gl.createBuffer()),bytes=batch.data.byteLength;
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,bytes,gl.DYNAMIC_DRAW);
      const parts=batch.parts.map(({geometry,material},i)=>{
        const {skin}=geometry,{vertices,indices}=vertexData(skin?{...geometry,p:skin.p,n:skin.n}:geometry);
        const vao=take(arrays,gl.createVertexArray()),shape=take(buffers,gl.createBuffer());
        gl.bindVertexArray(vao);
        gl.bindBuffer(gl.ARRAY_BUFFER,shape);gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
        for(const [j,n,o] of [[0,3,0],[1,3,12],[2,3,24],[3,2,36]]){gl.enableVertexAttribArray(j);gl.vertexAttribPointer(j,n,gl.FLOAT,false,44,o);}
        gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        for(let j=0;j<5;j++){gl.enableVertexAttribArray(j+4);gl.vertexAttribPointer(j+4,4,gl.FLOAT,false,ROW*4,j*16);gl.vertexAttribDivisor(j+4,1);}
        rows(gl,80,ROW*4);if(skin)take(buffers,attach(gl,skin));
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,take(buffers,gl.createBuffer()));gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
        gl.bindVertexArray(null);
        return {vao,material,count:indices.length,type:indices.BYTES_PER_ELEMENT===2?gl.UNSIGNED_SHORT:gl.UNSIGNED_INT,...maps[i]};
      });
      const error=gl.getError();
      if(error!==gl.NO_ERROR)throw new Error('WebGL error '+error+' loading model geometry. Use fewer or smaller models.');
      batch.gpu={buffer,bytes,parts,arrays,buffers};
      this.stats.geometries+=parts.length;this.stats.textures+=added.length;
      return true;
    }catch(error){
      this.#release({arrays,buffers});
      for(const [cache,image,t] of added){cache.delete(image);gl.deleteTexture(t);}
      return this.#failed(batch,error);
    }
  }
  #texture(image,linear,added){
    const textures=linear?this.linearTextures:this.textures;
    if(textures.has(image))return textures.get(image);
    const gl=this.gl,limit=this.maxImageSide,size=`${image.width} × ${image.height}`;
    if(!(image.width>0&&image.height>0&&image.width<=limit&&image.height<=limit))
      throw new Error(`Model texture ${size} is outside this device's limits. Use 1 to ${limit} pixels per side.`);
    const t=gl.createTexture();
    if(!t)throw new Error(`Cannot create a ${size} model texture. Use fewer or smaller images.`);
    added.push([textures,image,t]);
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    gl.texImage2D(gl.TEXTURE_2D,0,linear?gl.RGBA8:gl.SRGB8_ALPHA8,gl.RGBA,gl.UNSIGNED_BYTE,image);
    // WebGL reports an out-of-memory upload through getError, without
    // throwing. Check at load and recovery, never in the draw loop.
    let error=gl.getError();
    if(error===gl.NO_ERROR){gl.generateMipmap(gl.TEXTURE_2D);error=gl.getError();}
    if(error!==gl.NO_ERROR)
      throw new Error(`WebGL error ${error} loading a ${size} model texture. Use fewer or smaller images.`);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
    if(this.aniso)gl.texParameterf(gl.TEXTURE_2D,this.aniso.TEXTURE_MAX_ANISOTROPY_EXT,this.filter);
    textures.set(image,t);
    return t;
  }
  // Put another picture in the place of one that is in use. After a lost
  // context the next upload takes it anyway.
  sharpen(old,image){
    const gl=this.gl;
    if(gl.isContextLost())return;
    for(const [linear,cache] of [[false,this.textures],[true,this.linearTextures]]){
      const before=cache.get(old);
      if(!before)continue;
      const added=[];
      let after;
      try{after=this.#texture(image,linear,added);}
      catch(error){for(const [,,t] of added)gl.deleteTexture(t);cache.delete(image);console.warn(error.message);continue;}
      for(const {gpu} of this.batches)for(const part of gpu?.parts??[])for(const k of ['color','normal','surface','emission'])if(part[k]===before)part[k]=after;
      cache.delete(old);gl.deleteTexture(before);
      this.soilMaps?.dispose();this.soilMaps=null;
    }
  }
  retier(tier){
    if(tier===this.tier||!tiers[tier])return;
    this.tier=tier;this.sprites.limit=tiers[tier].sprites;
    if(tiers[tier].shadow!==this.shadowSize)this.#shadow();
  }
  // A paused replay can collect its final interval without another draw.
  // Draining the history leaves the latest sample available for the HUD.
  collectProfile(){
    if(!this.timer)return [];
    this.timer.poll(this.effectEpoch??0);
    return this.timer.samples.splice(0);
  }
  render(){
    const gl=this.gl,s=this.stats;
    if(gl.isContextLost()){this.timer?.lost();return null;}
    s.calls=s.triangles=s.shadowCalls=s.modelCalls=s.modelTriangles=s.fullTriangles=0;
    // Dynamic frame, instance, pose and effect payloads only. Region traffic
    // and static geometry are separate, as in WebGPUStage.render().
    s.upload=this.frame.byteLength;
    if(this.spotFault)this.frame[glsl.LOOK_FLOATS+glsl.SHINING*12+1]=0;
    if(this.cinema&&!this.rich)this.cinema.forget();
    else if(this.cinema&&!this.cinema.resize(this.canvas.width,this.canvas.height))this.cinema=null;
    this.frame[glsl.LOOK_FLOATS+glsl.SHINING*12+3]=this.rich?1:0; // LINEAR in programs.js
    this.moved=!!this.palette&&(this.palette.empty||this.cast.dirty);
    gl.bindBuffer(gl.UNIFORM_BUFFER,this.block);gl.bufferSubData(gl.UNIFORM_BUFFER,0,this.frame);
    // Full batches come first. Upload their rows last, in case a reduced
    // batch needs to return its instances to the original on this frame.
    for(let i=this.batches.length-1;i>=0;i--){
      const batch=this.batches[i];
      if(!batch.count)continue;
      gl.bindBuffer(gl.ARRAY_BUFFER,batch.gpu.buffer);
      if(batch.gpu.bytes<batch.data.byteLength){
        gl.bufferData(gl.ARRAY_BUFFER,batch.data.byteLength,gl.DYNAMIC_DRAW);
        const error=gl.getError();
        // The context can disappear during growth. Keep every batch for restore().
        if(error===gl.CONTEXT_LOST_WEBGL||gl.isContextLost()){this.timer?.lost();return null;}
        if(error!==gl.NO_ERROR){
          this.#release(batch.gpu);this.stats.geometries-=batch.parts.length;
          this.batches.splice(i,1);
          this.#failed(batch,new Error('WebGL error '+error+' growing the instance buffer. Use fewer instances.'),true);
          continue;
        }
        batch.gpu.bytes=batch.data.byteLength;
      }
      gl.bufferSubData(gl.ARRAY_BUFFER,0,batch.data,0,batch.count*ROW);
      s.upload+=batch.count*ROW*4;
    }
    s.skinned=this.cast?.list.size??0;
    // Palette.update writes all rows up to Cast.top, including gaps.
    if(this.palette&&(this.palette.empty||this.cast.dirty))s.upload+=this.cast.top*this.cast.joints*12*4;
    this.palette?.update();
    const timer=this.timer;
    if(!timer)return this.#scene();
    timer.begin(this.effectTick??0,this.effectEpoch??0);
    let success=false;
    try{this.#scene();success=true;return s;}
    finally{timer.end(success);}
  }
  #casters(target,size,local){
    const {gl,caster:{p,u}}=this;
    gl.bindFramebuffer(gl.FRAMEBUFFER,target);gl.viewport(0,0,size,size);
    gl.clear(gl.DEPTH_BUFFER_BIT);gl.useProgram(p);gl.uniform1i(u.casting,1);
    gl.uniform2f(u.gale,...this.gale??[0,0]);
    if(u.castSpot)gl.uniform1i(u.castSpot,local?1:0);
    if(local)gl.uniformMatrix4fv(u.spotSpace,false,this.spot.matrix);
    for(const batch of this.batches)if(batch.count){
      if(local){
        if(batch.count===1&&batch.bearer===0)continue;
        gl.uniform1i(u.bearer,batch.bearer);
      }
      gl.uniform1f(u.sway,batch.sway??0);if(batch.sway)gl.uniform4f(u.root,...batch.root);
      for(const part of batch.gpu.parts){
        // A thin sheet has no back to cast a shadow with.
        if(part.material.doubleSided)gl.disable(gl.CULL_FACE);else gl.enable(gl.CULL_FACE);
        gl.uniform1i(u.textureMask,part.mask);
        if(part.mask&16){
          gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,part.color);gl.activeTexture(local?gl.TEXTURE4:gl.TEXTURE1);
        }
        gl.bindVertexArray(part.vao);gl.drawElementsInstanced(gl.TRIANGLES,part.count,part.type,0,batch.count);
        this.stats.shadowCalls++;
      }
    }
  }
  // Runs of [first, count] rows of a batch into the map of a lamp.
  castRuns(batch,runs,u){
    const gl=this.gl;
    gl.activeTexture(gl.TEXTURE0);
    for(const part of batch.gpu.parts){
      if(part.material.doubleSided)gl.disable(gl.CULL_FACE);else gl.enable(gl.CULL_FACE);
      gl.uniform1i(u.textureMask,part.mask);
      if(part.mask&16)gl.bindTexture(gl.TEXTURE_2D,part.color);
      gl.bindVertexArray(part.vao);
      let from=0;
      for(let i=0;i<runs.length;i+=2){
        if(runs[i]!==from)this.#from(batch,from=runs[i]);
        gl.drawElementsInstanced(gl.TRIANGLES,part.count,part.type,0,runs[i+1]);this.stats.shadowCalls++;
      }
      if(from)this.#from(batch,0);
    }
  }
  // WebGL has no first instance, so the rows start elsewhere.
  #from(batch,first){
    const gl=this.gl,at=first*ROW*4;
    gl.bindBuffer(gl.ARRAY_BUFFER,batch.gpu.buffer);
    for(let j=0;j<5;j++)gl.vertexAttribPointer(j+4,4,gl.FLOAT,false,ROW*4,at+j*16);
    rows(gl,at+80,ROW*4);
  }
  #scene(){
    const {gl,stats:s,land}=this;
    this.#dig();
    if(this.soils||this.soilMaps)this.#soils();
    gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(true);gl.disable(gl.BLEND);gl.enable(gl.CULL_FACE);gl.cullFace(gl.BACK);
    if(land){land.beds=this.beds;land.soils=this.soilMaps;}
    land?.cast(this.view,this.projection,this.frame,[0,0,1,1]);
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,null);
    gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.5,2);
    this.#casters(this.shadowTarget,this.shadowSize,false);
    this.spotDraws=0;
    if(this.local&&this.spot.slot){
      gl.activeTexture(gl.TEXTURE4);gl.bindTexture(gl.TEXTURE_2D,null);
      const before=s.shadowCalls;
      this.#casters(this.local.target,this.spotSize,true);
      this.spotDraws=s.shadowCalls-before;
      gl.bindTexture(gl.TEXTURE_2D,this.local.texture);gl.activeTexture(gl.TEXTURE1);
      for(const {p,u} of [this.model,this.grass,this.floor]){
        gl.useProgram(p);gl.uniformMatrix4fv(u.spotSpace,false,this.spot.matrix);
      }
      s.upload+=4*64;
    }
    const {rich}=this;
    if(this.lamps){
      const shining=rich&&this.frame[glsl.LOOK_FLOATS+glsl.SHINING*12]>0;
      if(shining&&!this.lamp)this.build('lamp');
      this.lamps.cast(this,shining?this.tier?2:4:0,this.tier?256:512,ROW);
      gl.activeTexture(gl.TEXTURE1);
    }
    gl.disable(gl.POLYGON_OFFSET_FILL);gl.bindFramebuffer(gl.FRAMEBUFFER,rich?this.cinema.scene:this.#surface());
    gl.bindTexture(gl.TEXTURE_2D,this.shadowMap);gl.activeTexture(gl.TEXTURE0);
    gl.viewport(0,0,this.canvas.width,this.canvas.height);gl.clear(gl.DEPTH_BUFFER_BIT);
    if(this.landed)for(const {p,u} of [this.model,this.grass,this.floor]){
      gl.useProgram(p);
      if(u['landLights[0]'])gl.uniformMatrix4fv(u['landLights[0]'],false,land?.lights??AWAY);
      if(u.land)gl.uniform4fv(u.land,land?.land??NOWHERE);
    }
    if(this.landed)for(const {p,u} of [this.grass,this.air,this.ink])if(u.landOn){gl.useProgram(p);gl.uniform1i(u.landOn,land?land.hilly?2:1:0);}
    land?.bind();
    const model=this.model.u;
    gl.useProgram(this.model.p);gl.uniform1i(model.casting,0);
    gl.uniform2f(model.gale,...this.gale??[0,0]);
    for(const batch of this.batches)if(batch.count)for(const part of batch.gpu.parts){
      gl.uniform1f(model.sway,batch.sway??0);if(batch.sway)gl.uniform4f(model.root,...batch.root);
      const m=part.material,e=m.emissionMap?.factor??m.emission,surface=m.surfaceMap,override=surface?.override;
      if(m.doubleSided)gl.disable(gl.CULL_FACE);else gl.enable(gl.CULL_FACE);
      gl.uniform3f(model.base,m.color[0],m.color[1],m.color[2]);
      gl.uniform3f(model.emission,e?e[0]:0,e?e[1]:0,e?e[2]:0);
      gl.uniform4f(model.surface,surface?.roughness??m.roughness??.7,surface?.metallic??m.metallic??0,m.textureGlow??0,m.unlit?1:0);
      gl.uniform1i(model.textureMask,part.mask);
      if(part.color)gl.bindTexture(gl.TEXTURE_2D,part.color);
      if(part.mask>1){
        gl.uniform4f(model.mapFactors,m.normalMap?.scale??1,surface?.occlusion??0,override?.[0]??-1,override?.[1]??-1);
        if(part.normal){gl.activeTexture(gl.TEXTURE6);gl.bindTexture(gl.TEXTURE_2D,part.normal);}
        if(part.surface){gl.activeTexture(gl.TEXTURE7);gl.bindTexture(gl.TEXTURE_2D,part.surface);}
        if(part.emission){gl.activeTexture(gl.TEXTURE8);gl.bindTexture(gl.TEXTURE_2D,part.emission);}
        gl.activeTexture(gl.TEXTURE0);
      }
      gl.bindVertexArray(part.vao);gl.drawElementsInstanced(gl.TRIANGLES,part.count,part.type,0,batch.count);
      s.calls++;s.triangles+=part.count/3*batch.count;
      s.modelCalls++;s.modelTriangles+=part.count/3*batch.count;
      if(part===batch.gpu.parts[0])s.fullTriangles+=(batch.fullTriangles??batch.triangles)*batch.count;
    }
    gl.disable(gl.CULL_FACE);
    if(this.options.grass){
      const n=tiers[this.tier].grass;
      gl.useProgram(this.grass.p);this.#beds(this.grass);
      gl.bindVertexArray(this.grassVao);gl.drawArraysInstanced(gl.TRIANGLES,0,this.bladeCount,n);
      s.calls++;s.triangles+=this.bladeCount/3*n;
    }
    gl.bindVertexArray(this.blank);
    if(land){
      const shadows=land.stats.draws,triangles=land.stats.triangles;
      s.shadowCalls+=shadows;
      land.paint();
      s.calls+=land.stats.draws-shadows+2;s.triangles+=land.stats.triangles-triangles;
      gl.bindVertexArray(this.blank);gl.depthFunc(gl.LEQUAL);
    }else if(this.options.ground){
      gl.useProgram(this.floor.p);this.#beds(this.floor);
      if(this.wake&&this.floor.u['wake[0]']){
        gl.uniform4fv(this.floor.u['wake[0]'],this.wake);s.upload+=this.wake.byteLength;
      }
      gl.drawArrays(gl.TRIANGLE_STRIP,0,4);s.calls++;
    }
    // The sky goes last, so it only fills pixels nothing else covered.
    gl.depthMask(false);
    if(!land){gl.useProgram(this.sky.p);gl.uniformMatrix3fv(this.sky.u.rays,false,this.rays);gl.drawArrays(gl.TRIANGLES,0,3);s.calls++;}
    gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    if(this.pool?.count)this.#pool();
    const rain=this.frame[127];
    if(this.options.air&&rain>=0){
      const u=this.air.u;
      gl.useProgram(this.air.p);gl.uniformMatrix3fv(u.basis,false,this.basis);
      gl.uniform4fv(u.weather,this.weather);gl.uniform4fv(u.ink,this.weatherInk);
      gl.bindVertexArray(this.airVao);
      if(rain>0){
        const n=260>>this.tier;
        gl.drawArraysInstanced(gl.TRIANGLES,0,60,n);s.triangles+=20*n;
      }else gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,tiers[this.tier].air);
      s.calls++;
    }
    gl.useProgram(this.ink.p);gl.uniformMatrix3fv(this.ink.u.basis,false,this.basis);
    for(const ink of [this.decals,this.sprites]){
      if(!ink.count)continue;
      gl.bindBuffer(gl.ARRAY_BUFFER,ink.gpu.buffer);gl.bufferSubData(gl.ARRAY_BUFFER,0,ink.data,0,ink.count*INK);
      s.upload+=ink.count*INK*4;
      gl.bindVertexArray(ink.gpu.vao);gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,ink.count);s.calls++;
    }
    s.sprites=this.decals.count+this.sprites.count;
    s.scenery=land?.stats.visible??0;s.regions=land?.count?.live??0;
    s.placements=land?.count?.placements??0;s.regionBytes=land?.stats.bytes??0;s.effects=null;
    if(rich){
      if(this.tier&&!this.quick)this.build('quick');
      const begin=s.profile?performance.now():0;
      this.cinema.finish(this,this.tier?this.quick:this.near,this.final);
      if(s.profile)s.profile.blitSubmitCpuMs=performance.now()-begin;
      gl.enable(gl.DEPTH_TEST);gl.depthMask(true);gl.bindVertexArray(null);
      return s;
    }
    const {id,w,h}=this.smooth;
    // CPU time to issue the explicit MSAA resolve. The browser owns the
    // compositor and scanout, so this cannot report display latency.
    const begin=s.profile?performance.now():0;
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER,id);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,null);
    gl.blitFramebuffer(0,0,w,h,0,0,w,h,gl.COLOR_BUFFER_BIT,gl.NEAREST);
    gl.invalidateFramebuffer(gl.READ_FRAMEBUFFER,this.spent);
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);
    if(s.profile)s.profile.blitSubmitCpuMs=performance.now()-begin;
    gl.depthMask(true);gl.disable(gl.BLEND);gl.bindVertexArray(null);
    return s;
  }
  // Rebuild every GPU resource after the browser lost the context.
  restore(){this.timer?.lost();this.stats.geometries=this.stats.textures=0;this.shadowMap=null;this.#open();}
  dispose(){this.timer?.dispose();this.gl.getExtension('WEBGL_lose_context')?.loseContext();}
}
