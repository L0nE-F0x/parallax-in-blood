// node browser/play/checks/hollow.mjs [LIGHT.js WGSL.js]
// A pixel looks at 12 of up to 46 pieces of the streams. This measures in WebGL 2 and
// WebGPU how far the hollow of those 12 is from the hollow of all, which is what the
// rules have. Needs playwright and Chrome; PARALLAX_PLAYWRIGHT, CHROME and PARALLAX_GPU_ARGS as for the other checks.
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const {chromium}=createRequire(import.meta.url)(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const load=(name,own)=>import(name?pathToFileURL(resolve(name)):own);
const {bed}=await load(process.argv[2],'../light.js'),{hollows}=await load(process.argv[3],'../wgsl.js');
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];

// Streams as beds_of() in play/beds.blood lays them out: [x,z,width,depth] in metres, percent of roughness.
function rows(streams){
  const points=streams.reduce((n,s)=>n+s.line.length,0),gaps=streams.reduce((n,s)=>n+s.line.length-1,0);
  const pieces=gaps?Math.min(8,1+Math.floor((46-points)/gaps)):1,out=new Float32Array(200),nodes=[];
  const bent=(a,b,c,d,t)=>b+.5*t*(c-a+t*(2*a-5*b+4*c-d+t*(3*(b-c)+d-a)));
  for(const {line,rough=0} of streams)line.forEach((p,i)=>{
    const last=i+1===line.length,next=line[last?i:i+1],before=line[Math.max(0,i-1)],after=line[Math.min(line.length-1,i+2)];
    for(let j=0;j<(last?1:pieces);j++){
      const t=j/pieces,v=p.map((x,q)=>q<2?bent(before[q],x,next[q],after[q],t):x+(next[q]-x)*t);
      nodes.push([v[0],v[1],i||j?v[2]/2:-v[2]/2,Math.floor(rough+.5)*8+v[3]]);
    }
  });
  const far=nodes.map(n=>Math.abs(n[2])*1.5);
  out.set([nodes.length,Math.max(...nodes.map(n=>n[3]%8)),0,0,Math.min(...nodes.map((n,i)=>n[0]-far[i])),Math.min(...nodes.map((n,i)=>n[1]-far[i])),
    Math.max(...nodes.map((n,i)=>n[0]+far[i])),Math.max(...nodes.map((n,i)=>n[1]+far[i]))]);
  nodes.forEach((n,i)=>out.set(n,16+4*i));
  return out;
}
let seed=7;
const chance=()=>(seed=Math.imul(seed^seed>>>15,seed|1)+0x6d2b79f5|0,((seed^seed>>>14)>>>0)/4294967296);
const scenes=[
  ['a pond, a brook and a bay',[{line:[[-24,0,14,3],[-17,0,7,2.5],[-6,0,6,2],[6,0,6,2],[20,0,26,3]]}]],
  ['a rough brook into a lake',[{rough:60,line:[[-30,-8,3,1],[-18,4,4,1.2],[-6,-5,5,1.4],[8,2,28,3.5]]}]],
  ['a pond and a brook that cross',[{line:[[-6,-6,24,3],[4,4,20,2.5]]},{rough:40,line:[[-30,6,4,1],[-8,0,4,1],[12,-4,5,1.2],[30,4,4,1]]}]],
];
for(let n=0;n<9;n++)scenes.push(['chance '+n,Array.from({length:1+n%3},()=>({rough:Math.floor(chance()*80),
  line:Array.from({length:2+Math.floor(chance()*4)},(_,k)=>[-32+k*14+chance()*8,-12+chance()*24,2+chance()*22,.8+chance()*3])}))]);

// Three numbers for a place: the hollow by the chosen 12, that of all pieces, and by 12 chosen from 2 m away, as along a slanting look.
const glsl=`#version 300 es
precision highp float;precision highp int;
${bed.slice(0,bed.indexOf("float bedLevel"))}
out vec4 colour;
float whole(vec2 p){
  float most=0.;int count=int(beds[0].x);
  for(int i=0;i<count;i+=8){
    bedCount=0;
    for(int k=i;k<min(i+8,count);k++)if(bedStart(k,count)>=0)bedRow[bedCount++]=k;
    most=max(most,bedDeep(p));
  }
  return most;
}
void main(){
  vec2 p=(gl_FragCoord.xy-vec2(200.,100.))*.2;
  bedNear(p,0.);float own=bedDeep(p);
  bedNear(p+vec2(1.2,-1.6),2.);float far=bedDeep(p);
  colour=vec4(own,whole(p),far,1.);
}`;
const wgsl=`@group(0) @binding(0) var<uniform> beds:array<vec4f,50>;
@group(0) @binding(1) var<storage,read_write> put:array<vec4f>;
fn bed(i:i32)->vec4f {return beds[i];}
${hollows}
fn whole(p:vec2f)->f32 {
  var most=0.;let count=i32(bed(0).x);
  for(var i=0;i<count;i+=8){
    bedCount=0;
    for(var k=i;k<min(i+8,count);k++){if(bedStart(k,count)>=0){bedRow[bedCount]=k;bedCount++;}}
    most=max(most,bedDeep(p));
  }
  return most;
}
@compute @workgroup_size(8,8) fn main(@builtin(global_invocation_id) g:vec3u) {
  let p=(vec2f(g.xy)+.5-vec2f(200.,100.))*.2;
  bedNear(p,0.);let own=bedDeep(p);
  bedNear(p+vec2f(1.2,-1.6),2.);let far=bedDeep(p);
  put[g.y*400u+g.x]=vec4f(own,whole(p),far,1.);
}`;
const browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless:true,args});
let bad=0;
try{
  const page=await browser.newPage();
  await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:'<!doctype html><title>hollow</title>'}));
  await page.goto('https://parallax.invalid/');
  const got=await page.evaluate(async({glsl,wgsl,data})=>{
    const W=400,H=200,out={gl:[],gpu:[]};
    const sum=o=>{const r=[0,0,0,0];for(let i=0;i<W*H;i++){const [a,b,c]=[o[4*i],o[4*i+1],o[4*i+2]];r[0]=Math.max(r[0],Math.abs(a-b));r[1]=Math.max(r[1],Math.abs(c-b));r[2]+=Math.abs(a-b)>.05;r[3]+=b>.05;}return r;};
    const gl=new OffscreenCanvas(W,H).getContext('webgl2');
    if(!gl.getExtension('EXT_color_buffer_float'))throw new Error('no float target');
    const program=gl.createProgram();
    for(const [kind,text] of [[gl.VERTEX_SHADER,'#version 300 es\nvoid main(){gl_Position=vec4(vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.,0.,1.);}'],[gl.FRAGMENT_SHADER,glsl]]){
      const s=gl.createShader(kind);gl.shaderSource(s,text);gl.compileShader(s);
      if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(program,s);
    }
    gl.linkProgram(program);gl.useProgram(program);
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA32F,W,H);
    gl.bindFramebuffer(gl.FRAMEBUFFER,gl.createFramebuffer());
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,gl.getParameter(gl.TEXTURE_BINDING_2D),0);
    gl.viewport(0,0,W,H);
    for(const rows of data){
      gl.uniform4fv(gl.getUniformLocation(program,'beds'),rows);gl.drawArrays(gl.TRIANGLES,0,3);
      const o=new Float32Array(W*H*4);gl.readPixels(0,0,W,H,gl.RGBA,gl.FLOAT,o);out.gl.push(sum(o));
    }
    const adapter=await navigator.gpu?.requestAdapter(),device=await adapter?.requestDevice();
    if(!device)return out;
    const module=device.createShaderModule({code:wgsl}),notes=(await module.getCompilationInfo()).messages.filter(m=>m.type==='error');
    if(notes.length)throw new Error(notes[0].message);
    const pipeline=await device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:'main'}}),size=W*H*16;
    for(const rows of data){
      const u=device.createBuffer({size:800,usage:72}),s=device.createBuffer({size,usage:132}),r=device.createBuffer({size,usage:9});
      device.queue.writeBuffer(u,0,new Float32Array(rows));
      const e=device.createCommandEncoder(),c=e.beginComputePass();
      c.setPipeline(pipeline);c.setBindGroup(0,device.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries:[{binding:0,resource:{buffer:u}},{binding:1,resource:{buffer:s}}]}));
      c.dispatchWorkgroups(W/8,H/8);c.end();e.copyBufferToBuffer(s,0,r,0,size);device.queue.submit([e.finish()]);
      await r.mapAsync(1);out.gpu.push(sum(new Float32Array(r.getMappedRange())));
    }
    return out;
  },{glsl,wgsl,data:scenes.map(([,s])=>[...rows(s)])});
  for(const host of ['gl','gpu']){
    if(!got[host].length){console.log(host+': not here');continue;}
    got[host].forEach(([own,far,places,deep],i)=>{
      const wrong=own>.001||far>.001;bad+=wrong;
      console.log(`${wrong?'WRONG':'ok   '} ${host} ${scenes[i][0]}: at most ${(own*1000).toFixed(1)} mm off, from 2 m away ${(far*1000).toFixed(1)} mm, ${places} of ${deep} places more than 5 cm`);
    });
  }
}finally{await browser.close();}
assert.equal(bad,0,'the picture leaves out part of a hollow');
