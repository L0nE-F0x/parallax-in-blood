// node browser/crew/test.mjs [path-to-original-Railrift] [path-to-baked-hachi.glb]
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {Node,multiply,transform,vertexData} from '../engine/scene.js';
import {createRunner} from './runners.js';
import {Part,solveHinge} from './rig.js';
import {loadGLB,inspectGLB} from './glb.js';
import {inspectModel,loadModel} from '../skin/model.js';

const approx=(a,b,tol=1e-6)=>assert.ok(Math.abs(a-b)<=tol,a+' differs from '+b);
const hinge=solveHinge(.28,.25,.37,-.16,{});
approx(.28*Math.cos(hinge.hip)+.25*Math.cos(hinge.hip+hinge.knee),.37);
approx(-.28*Math.sin(hinge.hip)-.25*Math.sin(hinge.hip+hinge.knee),-.16);
assert.ok(Number.isFinite(solveHinge(.2,.2,0,0,{}).hip));
assert.throws(()=>solveHinge(.2,0,.4,0,{}),RangeError);
const example=new Part(new Node(),'Prop');
assert.throws(()=>example.form(0,0,0,0,[]),RangeError);
example.box(0xffffff,0,0,0,1,1,1);
example.finish([{},{}]);
assert.throws(()=>example.form(0,0,0,0,[]),/finished/);

// Evaluate the actual world-space vertices. Check the edge of the gate
// collision window, full slide, landing, neutral running, jump and crash.
let maxSlide=0,poses=0;
for(let i=0;i<3;i++){
  const runner=createRunner(i);
  let draws=0,triangles=0;
  runner.root.traverse(part=>{
    if(!part.geometry)return;
    vertexData(part.geometry);
    draws++;
    triangles+=part.geometry.i.length/3;
  });
  assert.equal(draws,[24,26,24][i]);
  assert.equal(triangles,[24296,24416,25248][i]);
  for(let f=0;f<210;f++){
    const mode=f<20?'menu':f>200?'crash':'run';
    const jump=f>=90&&f<120?.199:f>=155&&f<180?2.2:0;
    const slide=f>=50&&f<120?(f%2===0?1:.46):0;
    runner.pose(f/60,15+21*f/210,mode,jump,slide,Math.sin(f*.61));
    let ceiling=-Infinity,floor=Infinity;
    runner.root.traverse(node=>{
      transform(node.local,node);
      if(node.parent)multiply(node.world,node.parent.world,node.local);
      else node.world.set(node.local);
      const m=node.world;
      assert.ok(m.every(Number.isFinite));
      if(!node.geometry)return;
      const p=node.geometry.p;
      for(let k=0;k<p.length;k+=3){
        const y=m[1]*p[k]+m[5]*p[k+1]+m[9]*p[k+2]+m[13]+jump;
        floor=Math.min(floor,y);ceiling=Math.max(ceiling,y);
      }
    });
    assert.ok(floor>-.15&&ceiling<4.5,'unexpected vertical extent');
    if(slide){
      maxSlide=Math.max(maxSlide,ceiling);
      // The arcade scene applies a 1.8 cm shoe offset. Its lowest center
      // gate panel spans 1.84 ± .715 m above the track.
      assert.ok(ceiling+.018<1.125,'gate clearance at '+f+' / '+i);
    }
    poses++;
  }
}
console.log('Three runners, '+poses+' poses. Peak slide height before shoe offset '+maxSlide.toFixed(3)+' m.');

// Synthetic GLB. The vertices interleave positions and normals. Indices
// use 8-bit components, the texture coordinates are a separate stream.
function fixture(edit=()=>{}){
  const bin=Buffer.alloc(196);
  const vertices=[0,0,0,1,1,0, 1,0,0,1,1,0, 0,1,0,1,1,0];
  vertices.forEach((n,i)=>bin.writeFloatLE(n,i*4));
  bin.set([0,1,2],72);
  const png=Buffer.from('89504e470d0a1a0a0000000d494844520000000100000001','hex');
  bin.set(png,100);bin.set(png,148);
  const doc={
    asset:{version:'2.0'},buffers:[{byteLength:196}],
    bufferViews:[
      {buffer:0,byteLength:72,byteStride:24},
      {buffer:0,byteOffset:72,byteLength:3},
      {buffer:0,byteOffset:76,byteLength:24},
      {buffer:0,byteOffset:100,byteLength:48},
      {buffer:0,byteOffset:148,byteLength:48}
    ],
    accessors:[
      {bufferView:0,componentType:5126,count:3,type:'VEC3'},
      {bufferView:0,componentType:5126,count:3,type:'VEC3',byteOffset:12},
      {bufferView:1,componentType:5121,count:3,type:'SCALAR'},
      {bufferView:2,componentType:5126,count:3,type:'VEC2'}
    ],
    materials:[{pbrMetallicRoughness:{baseColorFactor:[.1,.2,.3,1],metallicFactor:.4}}],
    meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1,TEXCOORD_0:3},indices:2,material:0}]}],
    nodes:[{translation:[1,2,3],children:[1]},{scale:[-2,1,1],mesh:0}],scenes:[{nodes:[0]}],
  };
  edit(doc,bin);
  const json=Buffer.from(JSON.stringify(doc)),padded=(json.length+3)&~3;
  const out=Buffer.alloc(28+padded+bin.length,0x20);
  [0x46546c67,2,out.length,padded,0x4e4f534a].forEach((n,i)=>out.writeUInt32LE(n,4*i));
  json.copy(out,20);
  out.writeUInt32LE(bin.length,padded+20);out.writeUInt32LE(0x004e4942,padded+24);bin.copy(out,padded+28);
  return out;
}
const sample=await loadGLB(fixture());
assert.deepEqual(sample.bounds,{center:[0,2.5,3],min:[-1,2,3],max:[1,3,3],width:2});
const geo=sample.children[0].geometry;
assert.deepEqual([...geo.i],[0,2,1]);
approx(geo.n[0],-1/Math.sqrt(5));approx(geo.n[1],2/Math.sqrt(5));
assert.deepEqual(sample.children[0].material.color,[.1,.2,.3]);
assert.equal(sample.children[0].material.metallic,.4);
const rotated=inspectGLB(fixture(doc=>{
  doc.nodes[1].rotation=[0,0,Math.SQRT1_2,Math.SQRT1_2];
}));
assert.deepEqual(rotated.bounds.min,[0,0,3]);
const affine=inspectGLB(fixture(doc=>{
  doc.nodes[1]={mesh:0,matrix:[1,0,0,0, 0,1,0,0, 0,0,1,0, 1,0,0,1]};
}));
assert.deepEqual(affine.bounds.min,[2,2,3]);

// Collision shapes say where a model is solid. They are not drawn.
const shaped=inspectGLB(fixture(doc=>{
  doc.nodes.push({name:'Collision_wall',mesh:0,scale:[9,9,9],children:[3]},{mesh:0,translation:[50,0,0]});
  doc.scenes[0].nodes=[2,0];
}));
assert.deepEqual(shaped,inspectGLB(fixture()));

function textured(doc){
  doc.materials[0].pbrMetallicRoughness.baseColorTexture={index:0};
  doc.textures=[{source:0}];
  doc.images=[{bufferView:3,mimeType:'image/png'}];
}
const invalid=[
  (d,b)=>{for(const i of [0,1,3])d.accessors[i].count=2;b[74]=0;},
  d=>{d.buffers[0].uri='external.bin';},
  d=>{d.animations=[{}];},
  d=>{d.meshes[0].primitives[0].mode=6;},
  d=>{d.nodes[0].children=[0];},
  d=>{d.nodes[0].children=[1,1];},
  d=>{d.nodes[0].translation=[1,2];},
  d=>{d.nodes[1].rotation=[0,0,0,0];},
  d=>{d.nodes[1].scale=[1,0,1];},
  d=>{d.scenes[0].nodes=[];},
  d=>{d.nodes[1].mesh=-1;},
  d=>{d.buffers[0].byteLength=100000;},
  d=>{d.bufferViews[0].byteStride=17;},
  d=>{d.bufferViews[1].byteOffset=194;},
  d=>{d.accessors[0].byteOffset=1;},
  d=>{d.accessors[1].count=1000001;},
  d=>{d.accessors[2].sparse={};},
  d=>{d.materials[0].alphaMode='BLEND';},
  d=>{d.materials[0].normalTexture={index:0};}, // a map that is not in the file
  d=>{textured(d);d.materials[0].emissiveTexture=0;},
  (d,b)=>b.writeFloatLE(NaN,0),
  (d,b)=>b.writeUInt8(3,72),
  d=>{textured(d);delete d.meshes[0].primitives[0].attributes.TEXCOORD_0;},
  d=>{textured(d);d.images[0].uri='external.png';},
  (d,b)=>{textured(d);b.writeUInt32BE(1000000,116);},
  d=>{textured(d);d.textures[0].source=400;},
];
for(const mutation of invalid)assert.throws(()=>inspectGLB(fixture(mutation)),/^Error: GLB:/);
// Direct loadGLB consumers retain the base colour fallback.
{
  const plain=inspectGLB(fixture(textured)),mapped=inspectGLB(fixture(d=>{
    textured(d);const m=d.materials[0];
    m.normalTexture={index:0,scale:.5};m.occlusionTexture={index:0};m.emissiveTexture={index:0};m.emissiveFactor=[1,1,1];
    m.pbrMetallicRoughness.metallicRoughnessTexture={index:0};m.pbrMetallicRoughness.metallicFactor=1;m.pbrMetallicRoughness.roughnessFactor=1;
  }));
  assert.deepEqual(mapped,plain);
  const real=globalThis.createImageBitmap;
  globalThis.createImageBitmap=async()=>({width:1,height:1,close(){}});
  const {roughness,metallic,emission}=(await loadGLB(fixture(d=>{
    textured(d);const m=d.materials[0];m.emissiveTexture={index:0};m.emissiveFactor=[1,1,1];
    m.pbrMetallicRoughness.metallicRoughnessTexture={index:0};m.pbrMetallicRoughness.metallicFactor=1;
  }))).children[0].material;
  assert.deepEqual([roughness,metallic,...emission],[.7,0,0,0,0]);
  globalThis.createImageBitmap=real;
}
// Play uses the full static material. Mirror assets/glb_tests.blood,
// including two texture references sharing one packed image.
{
  function packed(edit=()=>{}){
    return fixture(d=>{
      textured(d);
      const m=d.materials[0],p=m.pbrMetallicRoughness;
      d.textures.push({source:0});
      m.normalTexture={index:0,scale:-1.5};
      m.occlusionTexture={index:1,strength:.5};
      m.emissiveTexture={index:0};m.emissiveFactor=[0,.125,1];
      p.metallicRoughnessTexture={index:0};p.roughnessFactor=.3125;p.metallicFactor=.625;
      edit(m,p,d);
    });
  }
  const plain=inspectGLB(fixture(textured));
  assert.deepEqual(inspectModel(packed()),{...plain,pixels:2});
  const old=globalThis.createImageBitmap;
  let opened=0,closed=0;
  globalThis.createImageBitmap=async()=>{opened++;return {width:1,height:1,close(){closed++;}};};
  try{
    const model=await loadModel(packed()),m=model.children[0].material;
    assert.equal(model.rig,null);
    for(const slot of [m.normalMap,m.surfaceMap,m.emissionMap])assert.equal(slot.map,m.map);
    assert.deepEqual(m.normalMap,{scale:-1.5,map:m.map});
    assert.deepEqual(m.surfaceMap,{roughness:.3125,metallic:.625,occlusion:.5,map:m.map});
    assert.deepEqual(m.emissionMap,{factor:[0,.125,1],map:m.map});
    model.dispose();model.dispose();
    assert.equal(opened,1);assert.equal(closed,1);
    for(const strength of [undefined,0,1]){
      const a=await loadModel(packed((m,p)=>{
        if(strength===undefined)delete m.occlusionTexture;
        else if(strength)delete m.occlusionTexture.strength;
        else m.occlusionTexture.strength=0;
        delete m.normalTexture.scale;delete p.metallicFactor;delete p.roughnessFactor;
        m.extensions={KHR_materials_emissive_strength:{emissiveStrength:2}};
      }));
      const x=a.children[0].material;
      assert.equal(x.normalMap.scale,1);
      assert.deepEqual(x.surfaceMap,{roughness:1,metallic:1,occlusion:strength??0,map:x.map});
      assert.deepEqual(x.emissionMap.factor,[0,.25,2]);
      a.dispose();
    }
    const bad=[
      [(m,p)=>delete p.metallicRoughnessTexture,/pack occlusion/],
      [(m,p,d)=>{d.images.push({bufferView:4,mimeType:'image/png'});d.textures[1].source=1;},/pack occlusion/],
      [m=>m.occlusionTexture.texCoord=1,/UV set zero/],
      [m=>m.occlusionTexture.strength=1.1,/occlusion factors/],
      [m=>m.normalTexture.scale=null,/normal scale/],
      [m=>m.normalTexture.scale=1e80,/normal scale/],
      [m=>m.normalTexture.scale='1',/normal scale/],
      [(m,p)=>p.roughnessFactor=-.1,/roughness/],
      [(m,p)=>p.metallicFactor=null,/metal/],
      [(m,p)=>p.metallicFactor=1.1,/metal/],
      [m=>m.emissiveTexture.texCoord=1,/UV set zero/],
      [(m,p,d)=>d.images[0].uri='file.png',/embedded/],
    ];
    for(const [edit,reason] of bad){
      const file=packed(edit);
      assert.throws(()=>inspectModel(file),reason);
      await assert.rejects(loadModel(file),reason);
    }
    assert.equal(opened,4);assert.equal(closed,4);
    console.log('Static Play maps, shared packed AO, signed scale, emission and '+bad.length+' failures before decode passed.');
  }finally{
    if(old)globalThis.createImageBitmap=old;
    else delete globalThis.createImageBitmap;
  }
}
for(const n of [0,5,28,112])await assert.rejects(loadGLB(fixture().subarray(0,n)),/GLB:/);
await assert.rejects(loadGLB(null),/GLB:/);

// Test ownership on partial image decode failure with a fake host codec.
// Chrome integration separately exercises the real PNG payload.
let closes=0,decodes=0;
globalThis.createImageBitmap=async()=>{
  if(++decodes===2)throw new Error('fixture codec failure');
  return {width:1,height:1,close(){closes++;}};
};
await assert.rejects(loadGLB(fixture(d=>{
  textured(d);
  d.materials.push({pbrMetallicRoughness:{baseColorTexture:{index:1}}});
  d.images.push({bufferView:4,mimeType:'image/png'});
  d.textures.push({source:1});
  const parts=d.meshes[0].primitives;parts.push({...parts[0],material:1});
})),/fixture codec failure/);
assert.equal(closes,1);
const shared=await loadGLB(fixture(d=>{
  textured(d);
  const parts=d.meshes[0].primitives;parts.push({...parts[0]});
}));
assert.equal(shared.children[0].material.map,shared.children[1].material.map);
shared.dispose();shared.dispose();assert.equal(closes,2);
delete globalThis.createImageBitmap;
console.log('Static GLB transforms, '+(invalid.length+5)+' rejected inputs and texture release passed.');

if(process.argv[2]){
  const base=process.argv[2];
  for(const kind of ['cube','wall','pillar','ramp','slab']){
    const grid=await loadGLB(readFileSync(join(base,'models',kind+'.glb')));
    assert.ok(grid.bounds.width>0&&grid.children.length>0);
    grid.dispose();
  }
  const hachi=inspectGLB(readFileSync(join(base,'web/assets/hachi.glb')));
  assert.equal(hachi.triangles,12499);assert.equal(hachi.primitives,7);
  assert.equal(hachi.images,1);assert.equal(hachi.pixels,1024*1024);
  console.log('Verified five grid primitives and Hachi mesh, materials and image header.');
  if(process.argv[3]){
    // Compare the loader output from the baked atlas and the original
    // multi-material model independently of browser decoding or lighting.
    globalThis.createImageBitmap=async blob=>{
      const bytes=new DataView(await blob.arrayBuffer());
      return {width:bytes.getUint32(16),height:bytes.getUint32(20),close(){}};
    };
    const original=await loadGLB(readFileSync(join(base,'web/assets/hachi.glb')));
    const baked=await loadGLB(readFileSync(process.argv[3]));
    assert.equal(baked.children.length,1);
    assert.deepEqual(baked.bounds,original.bounds);
    const out=baked.children[0].geometry;
    let vertices=0,indices=0;
    for(const part of original.children){
      const g=part.geometry;
      assert.deepEqual(out.p.subarray(vertices*3,vertices*3+g.p.length),g.p);
      assert.deepEqual(out.n.subarray(vertices*3,vertices*3+g.n.length),g.n);
      for(const index of g.i)assert.equal(out.i[indices++],index+vertices);
      vertices+=g.p.length/3;
    }
    assert.equal(indices,out.i.length);assert.equal(vertices,out.p.length/3);
    original.dispose();baked.dispose();
    delete globalThis.createImageBitmap;
    console.log('Atlas parity passed for '+vertices+' vertices, normals and '+indices/3+' triangles.');
  }
}
