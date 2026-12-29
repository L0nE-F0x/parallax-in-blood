// An azimuth strip stores a layered bank of cloud tops. Rasterizing once is
// considerably cheaper on mobile than per-pixel three-dimensional noise.
import {rgb} from '../engine/scene.js';
import {program} from '../engine/renderer.js';
import {randomStream} from './world-shapes.js';

function cloudMap(scale) {
  const w=1536*scale, h=256*scale, map=new Uint8Array(w*h*2), random=randomStream(311);
  const cloud=(x,y,r,v)=>{
    x*=scale;y*=scale;r*=scale;
    const left=Math.floor(x-r), right=x+r, bottom=Math.floor(y-r), top=y+r;
    for(let j=Math.max(0,bottom);j<=top && j<h;j++){
      const dy=(j-y)/r;
      for(let i=left;i<=right;i++) {
        const dx=(i-x)/r, f=dx*dx+dy*dy;
        if(f>=1) continue;
        const p=2*(j*w+((i+w)%w));
        const l=.8*dy+.35*dx+.28*Math.sqrt(1-f);
        const shade=v*(l>.89?1:l>.28?.81:l>-.22?.57:.34);
        map[p]=Math.min(255,Math.round(255*shade));
        map[p+1]=255;
      }
    }
  };
  for(let rank=0;rank<3;rank++) {
    const amount=rank===1?17:53;
    for(let n=0;n<amount;n++){
      const base=(n+.8*random())*w/scale/amount;
      const r=rank===1?14+random()*29:5+random()*11;
      const y=rank===1?random()*26+6:random()*15-3;
      for(let i=0;i<6;i++){
        const phase=(i-2.5)/2.5, a=r*(.93-.43*phase*phase)*(.76+.27*random());
        cloud(base+phase*r*1.55,y+(.7-phase*phase)*a,a, .90+random()*.10);
      }
    }
  }
  // Keep a patch of sky around the sun and frame it with high cumulus.
  for(const [x,y,r] of [[815,31,34],[962,20,29],[851,41,23],[836,42,24],[871,27,20],[854,34,17],[818,13,27]]){
    for(let i=0;i<7;i++){
      const offset=(i-3)*.4;
      cloud(x+r*offset,y+r*(.18-offset*offset*.39),r*(.82-.32*offset*offset+.27*random()),.89+.11*random());
    }
  }
  return {w,h,map};
}

const day=[
  {zenith:0x0359d6, high:0x1ec2fc, low:0xfff3d1, cloud:0xfffcef, shade:0x69c3f4,
    fog:0xa4dbed,sun:0xfffce8,light:0xfff0d4,fill:0xf1faff,ground:0xb5b4e7,
    ocean:0x03accc,wake:0x6affff,skyPower:2.08,direct:2.44},
  {zenith:0x603ca0, high:0xff784f, low:0xffdf94, cloud:0xffe195, shade:0xe96372,
    fog:0xffac76,sun:0xfffcd0,light:0xffbe80,fill:0xfff1ef,ground:0xc18ac1,
    ocean:0xdb5533,wake:0xffc240,skyPower:1.98,direct:2.5},
  {zenith:0x090d3c, high:0x38317e, low:0xff78bb, cloud:0x7041a5, shade:0x312d73,
    fog:0x5e4b9d,sun:0x7effff,light:0x9cdeff,fill:0xc0e8ff,ground:0x8350ce,
    ocean:0x122a61,wake:0x07dffe,skyPower:1.75,direct:2.09}
];
for(const theme of day) for(const key of Object.keys(theme)){
  if(key!=='skyPower' && key!=='direct') theme[key]=rgb(theme[key]);
}

// One far-plane triangle covers sky and ocean. Reconstruct the world ray from
// view and symmetric perspective matrices, keeping the sky fixed on turns.
const vertex=`#version 300 es
uniform mat4 view,projection;
out vec3 ray,eye;
void main(){
  vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
  mat3 basis=transpose(mat3(view));
  ray=basis*vec3(p.x/projection[0][0],p.y/projection[1][1],-1.);
  eye=-basis*view[3].xyz;
  gl_Position=vec4(p,1.,1.);
}`;
const fragment=`#version 300 es
precision highp float;
uniform sampler2D clouds;
uniform vec3 zenith,high,low,cloud,shade,sun,ocean,wake;
uniform float clock,night,seaOffset;
in vec3 ray,eye;
out vec4 pixel;
vec3 displayRGB(vec3 x){
  x=clamp(x,0.,1.);
  return mix(12.92*x,1.055*pow(x,vec3(1./2.4))-.055,step(.0031308,x));
}
float hash(vec2 p){return fract(sin(dot(mod(p,131.),vec2(41.35,27.86)))*437.127);}
vec3 sky(vec3 d){
  vec2 uv=vec2(atan(d.x,-d.z)*.15915494+.5,d.y);
  vec3 col=mix(low,high,smoothstep(-.06,.148,d.y));
  col=mix(col,zenith,smoothstep(.018,.55,d.y));
  float sa=distance(d,normalize(vec3(.101,.253,-1.)));
  col=mix(col,sun,.64*exp(-sa*6.8)+.23*exp(-sa*1.75));
  col=mix(col,sun,1.-smoothstep(.059,.061,sa));
  if(night>.001){
    vec2 tile=uv*vec2(1540.,267.)/11.;
    float star=hash(floor(tile));
    float fade=smoothstep(.04,.31,d.y)*night*smoothstep(.10,.19,sa);
    col+=fade*.77*step(.78,star)*(1.-smoothstep(.003,.055,length(fract(tile)-.5)))*(.5+.5*sin(clock*1.2+star*40.));
  }
  vec2 bank=texture(clouds,vec2(uv.x+.082+.014*sin(clock*.024),uv.y*.99+.005)).rg;
  vec3 cl=mix(shade,cloud,bank.r);
  cl=mix(cl,sun,.48*exp(-sa*5.));
  return mix(col,cl,bank.g*smoothstep(-.06,.04,d.y)*.94);
}
vec3 sea(vec3 point){
  vec2 q=point.xz-vec2(clock*.7,seaOffset);
  float waves=.5+.24*sin(q.x*.21+sin(q.y*1.7+clock))+.16*sin(q.y*1.7+sin(q.x*.4)+clock)+.10*sin(q.y*2.8);
  vec3 w=mix(ocean,wake,.070*waves+.4*smoothstep(.79,.85,waves));
  return mix(w,low,smoothstep(40.,330.,length(point)));
}
void main(){
  vec3 d=normalize(ray);
  float depth=(eye.y+16.)/max(-d.y,.0001);
  vec3 col=depth>0. && depth<240.?sea(eye+depth*d):sky(d);
  pixel=vec4(displayRGB(col),1.);
}`;

const skyColors=['zenith','high','low','cloud','shade','sun','ocean','wake'];
const lerp=(x,y,t)=>x+(y-x)*t;
function mix3(dst,x,y,t,gain=1){
  for(let i=0;i<3;i++)dst[i]=lerp(x[i],y[i],t)*gain;
}

function createBackground(gl){
  const shader=program(gl,vertex,fragment);
  const tex=gl.createTexture();
  try{
    if(!tex)throw new Error('No texture for the sky');
    const {w,h,map}=cloudMap(gl.getParameter(gl.MAX_TEXTURE_SIZE)>=3072?2:1);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RG8,w,h,0,gl.RG,gl.UNSIGNED_BYTE,map);
    gl.generateMipmap(gl.TEXTURE_2D);
    const loc={};
    for(const key of ['view','projection','clock','night','seaOffset','clouds',...skyColors])
      loc[key]=gl.getUniformLocation(shader,key);
    return {shader,tex,loc};
  }catch(error){
    gl.deleteProgram(shader);
    if(tex)gl.deleteTexture(tex);
    throw error;
  }
}

// Keep the same weather state, world-space rays and cloud atlas on both
// backends. The sky is one full-screen triangle outside the mesh counters.
const skyWGSL=`
struct Weather {
  view: mat4x4f,
  projection: mat4x4f,
  zenith: vec4f,
  high: vec4f,
  low: vec4f,
  cloud: vec4f,
  shade: vec4f,
  sun: vec4f,
  ocean: vec4f,
  wake: vec4f,
  time: vec4f,
}
@group(0) @binding(0) var<uniform> weather: Weather;
@group(0) @binding(1) var clouds: texture_2d<f32>;
@group(0) @binding(2) var bankSampler: sampler;
struct Varying {
  @builtin(position) position: vec4f,
  @location(0) ray: vec3f,
  @location(1) eye: vec3f,
}
@vertex fn triangle(@builtin(vertex_index) i: u32) -> Varying {
  let p=vec2f(select(-1.0,3.0,i==1u),select(-1.0,3.0,i==2u));
  let v=weather.view;
  let basis=transpose(mat3x3f(v[0].xyz,v[1].xyz,v[2].xyz));
  let ray=basis*vec3f(p.x/weather.projection[0].x,p.y/weather.projection[1].y,-1);
  return Varying(vec4f(p,1,1),ray,-(basis*v[3].xyz));
}
fn display(x: vec3f) -> vec3f {
  let v=clamp(x,vec3f(0),vec3f(1));
  return select(12.92*v,1.055*pow(v,vec3f(1.0/2.4))-.055,v>=vec3f(.0031308));
}
fn hash(p: vec2f) -> f32 {
  let cycle=p-131.*floor(p/131.);
  return fract(sin(dot(cycle,vec2f(41.35,27.86)))*437.127);
}
fn sky(d: vec3f) -> vec3f {
  let clock=weather.time.x;
  let night=weather.time.y;
  let uv=vec2f(atan2(d.x,-d.z)*.15915494+.5,d.y);
  let bank=textureSample(clouds,bankSampler,vec2f(uv.x+.082+.014*sin(clock*.024),uv.y*.99+.005)).rg;
  var col=mix(weather.low.rgb,weather.high.rgb,smoothstep(-.06,.148,d.y));
  col=mix(col,weather.zenith.rgb,smoothstep(.018,.55,d.y));
  let sa=distance(d,normalize(vec3f(.101,.253,-1)));
  col=mix(col,weather.sun.rgb,.64*exp(-sa*6.8)+.23*exp(-sa*1.75));
  col=mix(col,weather.sun.rgb,1.-smoothstep(.059,.061,sa));
  if(night>.001){
    let tile=uv*vec2f(1540,267)/11.;
    let star=hash(floor(tile));
    let fade=smoothstep(.04,.31,d.y)*night*smoothstep(.10,.19,sa);
    col+=vec3f(fade*.77*step(.78,star)*(1.-smoothstep(.003,.055,length(fract(tile)-.5)))*
               (.5+.5*sin(clock*1.2+star*40.)));
  }
  var cl=mix(weather.shade.rgb,weather.cloud.rgb,bank.r);
  cl=mix(cl,weather.sun.rgb,.48*exp(-sa*5.));
  return mix(col,cl,bank.g*smoothstep(-.06,.04,d.y)*.94);
}
fn sea(point: vec3f) -> vec3f {
  let clock=weather.time.x;
  let q=point.xz-vec2f(clock*.7,weather.time.z);
  let waves=.5+.24*sin(q.x*.21+sin(q.y*1.7+clock))+.16*sin(q.y*1.7+sin(q.x*.4)+clock)+.10*sin(q.y*2.8);
  let w=mix(weather.ocean.rgb,weather.wake.rgb,.070*waves+.4*smoothstep(.79,.85,waves));
  return mix(w,weather.low.rgb,smoothstep(40.,330.,length(point)));
}
@fragment fn horizon(v: Varying) -> @location(0) vec4f {
  let d=normalize(v.ray);
  let depth=(v.eye.y+16.)/max(-d.y,.0001);
  var col=sky(d);
  if(depth>0. && depth<240.){col=sea(v.eye+depth*d);}
  return vec4f(display(col),1);
}`;

// The cloud map stores two linear channels, brightness and coverage. Build
// levels once at creation. The color renderer's sRGB mip filter is for art.
function uploadClouds(device){
  let {w,h,map}=cloudMap(device.limits.maxTextureDimension2D>=3072?2:1);
  const texture=device.createTexture({size:[w,h],format:'rg8unorm',mipLevelCount:1+Math.floor(Math.log2(w)),
    usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});
  for(let level=0;level<texture.mipLevelCount;level++){
    device.queue.writeTexture({texture,mipLevel:level},map,{bytesPerRow:w*2},[w,h]);
    if(level+1===texture.mipLevelCount)break;
    const width=Math.max(1,w>>1),height=Math.max(1,h>>1);
    const next=new Uint8Array(width*height*2),stride=h>1?w*2:0;
    for(let y=0;y<height;y++)for(let x=0;x<width;x++){
      const i=4*(y*w+x),o=2*(y*width+x);
      for(let k=i;k<i+2;k++)next[o+k-i]=(map[k]+map[k+2]+map[k+stride]+map[k+stride+2]+2)>>2;
    }
    map=next;w=width;h=height;
  }
  return texture;
}

function weatherGPU(device,format,samples,colors,timing){
  const module=device.createShaderModule({label:'Railrift sky',code:skyWGSL});
  const pipeline=device.createRenderPipeline({
    label:'Railrift sky',layout:'auto',vertex:{module,entryPoint:'triangle'},
    fragment:{module,entryPoint:'horizon',targets:[{format}]},
    depthStencil:{format:'depth24plus',depthWriteEnabled:false,depthCompare:'always'},
    multisample:{count:samples}
  });
  const map=uploadClouds(device);
  const params=new Float32Array(68);
  const buffer=device.createBuffer({size:params.byteLength,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});
  const sampler=device.createSampler({addressModeU:'repeat',minFilter:'linear',magFilter:'linear',mipmapFilter:'linear'});
  const group=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries:[
    {binding:0,resource:{buffer}},{binding:1,resource:map.createView()},{binding:2,resource:sampler}
  ]});
  return {
    draw(pass,view,projection){
      params.set(view);params.set(projection,16);
      for(let i=0;i<skyColors.length;i++)params.set(colors[skyColors[i]],32+i*4);
      params.set(timing,64);
      device.queue.writeBuffer(buffer,0,params);
      pass.setPipeline(pipeline);pass.setBindGroup(0,group);pass.draw(3);
    },
    dispose(){map.destroy();buffer.destroy();}
  };
}

// The scene owns the weather state, while each GL context owns its program
// and cloud texture. Release through disposeBackground on shutdown/context loss.
export function addSky(scene) {
  const resources=new WeakMap(),colors={};
  for(const k of skyColors)colors[k]=new Float32Array(3);
  const light=scene.light={sky:[0,0,0],ground:[0,0,0],sun:[0,0,0],fog:[0,0,0],near:14,far:130};
  let clock=0,night=0,seaOffset=0;
  const timing=new Float32Array(3);
  scene.createBackgroundGPU=(device,format,samples)=>weatherGPU(device,format,samples,colors,timing);
  scene.background=(gl,view,projection)=>{
    if(!resources.has(gl))resources.set(gl,createBackground(gl));
    const {shader,tex,loc}=resources.get(gl);
    gl.useProgram(shader);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.uniform1i(loc.clouds,0);
    gl.uniformMatrix4fv(loc.view,false,view);
    gl.uniformMatrix4fv(loc.projection,false,projection);
    for(const k of skyColors)gl.uniform3fv(loc[k],colors[k]);
    gl.uniform1f(loc.clock,clock);
    gl.uniform1f(loc.night,night);
    gl.uniform1f(loc.seaOffset,seaOffset);
    gl.drawArrays(gl.TRIANGLES,0,3);
  };
  scene.disposeBackground=gl=>{
    const resource=resources.get(gl);
    if(resource){
      gl.deleteProgram(resource.shader);
      gl.deleteTexture(resource.tex);
      resources.delete(gl);
    }
  };
  return (distance,time,stage,blend)=>{
    const a=day[stage],b=day[(stage+1)%3];
    const t=blend*blend*(3-2*blend);
    for(const k of skyColors)mix3(colors[k],a[k],b[k],t);
    clock=time;
    seaOffset=distance;
    night=stage===2?1-t:stage===1?t:0;
    timing[0]=clock;timing[1]=night;timing[2]=seaOffset;
    const power=lerp(a.skyPower,b.skyPower,t);
    mix3(light.fog,a.fog,b.fog,t);
    mix3(light.sky,a.fill,b.fill,t,power);
    mix3(light.ground,a.ground,b.ground,t,power);
    mix3(light.sun,a.light,b.light,t,lerp(a.direct,b.direct,t));
  };
}
