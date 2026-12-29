// Bake a standard static GLB plus opt-in joint samples for the native Blood player.
// Node 22.2+ with zlib.crc32. Run beside fox.js or pass its directory:
//   node proxy.mjs path/to/browser/skin [fox-idle.glb]
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {deflateSync,crc32} from 'node:zlib';
import assert from 'node:assert/strict';

const here=fileURLToPath(new URL('.',import.meta.url));
const skin=resolve(process.argv[2]||here);
const {createFox}=await import(pathToFileURL(resolve(skin,'fox.js')));
const {loadSkin}=await import(pathToFileURL(resolve(skin,"skin.js")));
const fox=await createFox(readFileSync(resolve(skin,'fox.glb')));
fox.pose(.42,0,'idle');
const {geometry:g,material}=fox.root;
const y=g.p.filter((v,i)=>i%3===1);
const floor=Math.min(...y),height=fox.bounds.max[1]-fox.bounds.min[1];
const unit=height/(Math.max(...y)-floor);

// Each triangle in the authored mesh has at most two distinct colours.
// Assign each colour pair one horizontal linear-light gradient with wide
// gutters. Split vertices only at UV seams and retain their smooth normals.
const tile=64,side=8,width=side*tile;
const source=[];
const colors=[],blocks=[],refs=new Map(),vertex=new Map(),p=[],n=[],uv=[],ix=[];
for(let i=0;i<g.c.length;i+=3){
  const c=Array.from(g.c.subarray(i,i+3)),id=c.join('/');
  if(!refs.has(id))refs.set(id,colors.push(c)-1);
}
const paint=Array.from({length:g.c.length/3},(_,i)=>refs.get(g.c.subarray(3*i,3*i+3).join('/')));
for(let i=0;i<g.i.length;i+=3){
  const ids=Array.from(g.i.subarray(i,i+3));
  const ink=ids.map(j=>paint[j]),a=Math.min(...ink),b=Math.max(...ink);
  assert(ink.every(v=>v===a||v===b),'Fox palette exceeds two colours per triangle');
  let k=blocks.findIndex(pair=>pair[0]===a&&pair[1]===b);
  if(k<0)k=blocks.push([a,b])-1;
  assert(k<side*side);
  for(const j of ids){
    const key=j+':'+k;
    if(!vertex.has(key)){
      vertex.set(key,p.length/3);source.push(j);
      const [x,y,z]=g.p.subarray(j*3,j*3+3);
      p.push(x*unit,(y-floor)*unit,z*unit);
      n.push(...g.n.subarray(j*3,j*3+3));
      const sample=paint[j]===a?27:36;
      uv.push((k%side*tile+sample+.5)/width,(Math.floor(k/side)*tile+32)/width);
    }
    ix.push(vertex.get(key));
  }
}
fox.dispose();
assert(p.length/3<65536&&ix.length===g.i.length);
function word(v,little=false){
  const b=Buffer.alloc(4);
  if(little)b.writeUInt32LE(v);else b.writeUInt32BE(v);
  return b;
}
function png(){
  const data=Buffer.alloc(width*(width*3+1));
  const display=v=>Math.round(255*(v<.0031308?12.92*v:1.055*v**(1/2.4)-.055));
  for(const [i,[a,b]] of blocks.entries()){
    for(let x=0;x<tile;x++){
      const t=Math.min(1,Math.max(0,(x-27)/9));
      const rgb=colors[a].map((v,j)=>display(v+t*(colors[b][j]-v)));
      for(let y=0;y<tile;y++){
        const offset=(Math.floor(i/side)*tile+y)*(width*3+1)+1+3*(i%side*tile+x);
        data.set(rgb,offset);
      }
    }
  }
  function chunk(name,raw){
    const body=Buffer.concat([Buffer.from(name),raw]);
    return Buffer.concat([word(raw.length),body,word(crc32(body))]);
  }
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),
    chunk('IHDR',Buffer.concat([word(width),word(width),Buffer.from([8,2,0,0,0])])),
    chunk('IDAT',deflateSync(data,{level:9})),chunk('IEND',Buffer.alloc(0))]);
}
const parts=[],bufferViews=[],accessors=[];
let size=0;
function add(raw){
  const id=bufferViews.push({buffer:0,byteOffset:size,byteLength:raw.length})-1;
  const pad=Buffer.alloc((-raw.length)&3);
  parts.push(raw,pad);size+=raw.length+pad.length;return id;
}
function attribute(data,type,indices=false){
  const ar=indices?new Uint16Array(data):new Float32Array(data);
  const dim={VEC3:3,VEC2:2,SCALAR:1}[type];
  const accessor={bufferView:add(Buffer.from(ar.buffer)),type,count:ar.length/dim,componentType:indices?5123:5126};
  if(data===p){
    const extent=fn=>[0,1,2].map(k=>fn(...ar.filter((v,i)=>i%3===k)));
    accessor.min=extent(Math.min);accessor.max=extent(Math.max);
    assert(Math.abs(accessor.max[1]-height)<1e-6&&accessor.min[1]===0);
  }
  return accessors.push(accessor)-1;
}
const attributes={POSITION:attribute(p,'VEC3'),NORMAL:attribute(n,'VEC3'),TEXCOORD_0:attribute(uv,'VEC2')};
// The preview owns a single normalized model frame. Sample only joints,
// not per-frame vertices. UV seams duplicate a vertex's binding exactly.
function motion(){
  const rig=loadSkin(readFileSync(resolve(skin,'fox.glb')));
  const {positions,normals,weights,ids,palette}=rig.bindings[0];
  const header=Buffer.alloc(14*4);
  header.write('PXP1');header.writeUInt32LE(source.length,4);
  header.writeUInt32LE(palette.length,8);header.writeUInt32LE(5,12);
  const words=[];
  for(const j of source){
    for(const a of [positions,normals])words.push(...a.subarray(j*3,j*3+3));
    words.push(...ids.subarray(j*4,j*4+4),...weights.subarray(j*4,j*4+4));
  }
  // Reproduce assets.finalize_mesh on the static reference frame.
  const {min,max}=accessors[0],h=max[1]-min[1],scale=unit/h;
  const shift=[(min[0]+max[0])/(2*h),floor*scale,(min[2]+max[2])/(2*h)];
  for(const [i,clip] of ['idle','move','dash','hurt','cheer'].entries()){
    const duration=rig.clips.get(clip),ticks=Math.round(duration*120),steps=ticks;
    header.writeUInt32LE(ticks,16+i*8);header.writeUInt32LE(steps,20+i*8);
    for(let f=0;f<=steps;f++){
      rig.pose([{clip,time:duration*f/steps,loop:false}]);
      for(const {m,n} of palette){
        for(let k=0;k<3;k++)words.push(m[k]*scale,m[k+4]*scale,m[k+8]*scale,m[k+12]*scale-shift[k]);
        for(let k=0;k<3;k++)words.push(n[k],n[k+3],n[k+6]);
      }
    }
  }
  rig.dispose();
  const data=Buffer.alloc(words.length*4);
  words.forEach((x,i)=>data.writeFloatLE(x,i*4));
  return add(Buffer.concat([header,data]));
}
const model={asset:{version:'2.0',generator:'Parallax Pose 1',extras:{}},scene:0,scenes:[{nodes:[0]}],
  nodes:[{mesh:0,name:'Fox (idle)'}],meshes:[{primitives:[{attributes,indices:attribute(ix,'SCALAR',true),material:0}]}],
  materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0},metallicFactor:material.metallic,roughnessFactor:material.roughness}}],
  textures:[{source:0}],images:[{mimeType:'image/png',bufferView:add(png())}],
  accessors,bufferViews,buffers:[{byteLength:0}]};
model.asset.extras.poseView=motion();
model.buffers[0].byteLength=size;
const raw=Buffer.from(JSON.stringify(model)),meta=Buffer.concat([raw,Buffer.alloc((-raw.length)&3,32)]);
const glb=Buffer.concat([Buffer.from('glTF'),word(2,true),word(28+meta.length+size,true),
  word(meta.length,true),Buffer.from('JSON'),meta,word(size,true),Buffer.from('BIN\0'),...parts]);
const output=process.argv[3]??resolve(here,'fox-idle.glb');
writeFileSync(output,glb);
console.log({vertices:p.length/3,triangles:ix.length/3,colors:colors.length,gradients:blocks.length,
  height:accessors[0].max[1],bytes:glb.length});
