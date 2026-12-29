// node browser/railway/test_props.mjs
import assert from 'node:assert/strict';
import {Node,Instances,rgb} from '../engine/scene.js';
import {inspectGLB} from '../crew/glb.js';
import {validateProp,createProps} from './props.js';

// Off-centre sign, two mesh parts sharing a single tiny texture. The host
// bitmap stub tracks ownership across repeated loads and partial failures.
function sign(){
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=','base64');
  const binary=Buffer.alloc((100+png.length+3)&~3);
  [0,0,0, 2,0,0, 1,2,0, 0,0,1, 0,0,1, 0,0,1, 0,0,1,0,.5,1]
    .forEach((n,i)=>binary.writeFloatLE(n,4*i));
  binary.set([0,1,2],96);binary.set(png,100);
  const part={attributes:{POSITION:0,NORMAL:1,TEXCOORD_0:2},indices:3,material:0};
  const json=Buffer.from(JSON.stringify({
    asset:{version:'2.0'},buffers:[{byteLength:binary.length}],
    bufferViews:[[0,36],[36,36],[72,24],[96,3],[100,png.length]]
      .map(([byteOffset,byteLength])=>({buffer:0,byteOffset,byteLength})),
    accessors:['VEC3','VEC3','VEC2','SCALAR'].map((type,i)=>({
      type,count:3,bufferView:i,componentType:i===3?5121:5126})),
    meshes:[{primitives:[part,part]}],nodes:[{mesh:0,translation:[4,-3,7]}],scenes:[{nodes:[0]}],
    images:[{bufferView:4,mimeType:'image/png'}],textures:[{source:0}],
    materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0}}}]
  }));
  const size=(json.length+3)&~3,blob=Buffer.alloc(size+28+binary.length,0x20);
  [0x46546c67,2,blob.length,size,0x4e4f534a].forEach((n,i)=>blob.writeUInt32LE(n,4*i));
  json.copy(blob,20);
  blob.writeUInt32LE(binary.length,20+size);blob.writeUInt32LE(0x004e4942,24+size);
  binary.copy(blob,28+size);
  return blob;
}
const glb=sign(),stats=inspectGLB(glb);
const uri='data:model/gltf-binary;base64,'+glb.toString('base64');
const asset={slot:2,uri,metallic:7,roughness:3};
const item={id:10,anchor:31,group:'Props/Bridge',x:6,z:-17,height:4,yaw:90,slot:2,tint:'#ff3366'};
const second={...item,id:11,x:-8,height:2,yaw:0,tint:undefined};
assert.equal(validateProp(item,stats).bounds.min[1],0);
for(const patch of [{x:4},{x:-4},{x:13},{x:-13},{height:11},{yaw:0},{yaw:360},{tint:'#abc'}])
  assert.throws(()=>validateProp({...item,...patch},stats));
const wide={bounds:{...stats.bounds,width:6}};
assert.doesNotThrow(()=>validateProp(item,wide)); // 12 m total depth
assert.throws(()=>validateProp({...item,height:5},wide),/depth/);

let opened=0,closed=0;
globalThis.createImageBitmap=async()=>{
  opened++;
  return {width:1,height:1,close(){closed++;}};
};
const scene=new Node();
const empty=await createProps(scene,{instances:[{id:31,group:'Track/Bridge'}]});
empty.update(null,true);empty.dispose();assert.equal(scene.children.length,0);
const data={instances:[item,second,{id:31,group:'Track/Bridge'}],assets:[asset]};
const layer=await createProps(scene,data);
const root=scene.children[0],draw=root.children[0];
assert.ok(draw instanceof Instances);
assert.equal(root.children.length,2);assert.equal(opened,1);
assert.equal(draw.capacity,16);assert.equal(draw.count,0);assert.equal(layer.count,0);
assert.equal(draw.material.roughness,.3);assert.equal(draw.material.metallic,.7);
assert.ok(draw.castShadow&&draw.receiveShadow);
const rows=Array.from({length:8},(_,i)=>({sourceId:31,direction:i%2?-1:1,distance:32+40*i}));
layer.update({distance:3,rows},false);
assert.equal(layer.count,16);assert.equal(draw.count,16);
assert.deepEqual(draw.data,root.children[1].data);
function vertex(instance,x,y,z){
  const a=draw.data,j=19*instance;
  return [0,1,2].map(k=>a[j+k]*x+a[j+4+k]*y+a[j+8+k]*z+a[j+12+k]);
}
function near(actual,expected){
  assert.ok(actual.every((v,i)=>Math.abs(v-expected[i])<1e-6),actual+' differs from '+expected);
}
for(let i=0;i<8;i++){
  const d=rows[i].direction,z=3-rows[i].distance,j=2*i;
  // Check actual vertices, including pivot correction, floor and yaw.
  near(vertex(j,4,-3,7),[6*d,0,z+2*d]);
  near(vertex(j,5,-1,7),[6*d,4,z]);
  near(vertex(j+1,5,-3,7),[-8*d,0,z]);
  assert.deepEqual(draw.data.slice(j*19+16,j*19+19),new Float32Array(rgb(0xff3366)));
}
layer.update({distance:0,rows:[rows[0]]},false);
assert.equal(layer.count,2);assert.equal(draw.count,2);
near(vertex(0,5,-1,7),[6,4,-32]);
layer.update(null,true);assert.equal(draw.count,0);assert.equal(layer.count,0);
assert.equal(root.visible,false);
layer.update({distance:0,rows:[{sourceId:42}]},false);assert.equal(layer.count,0);
assert.throws(()=>layer.update({distance:0,rows:[...rows,rows[0]]}),/row window/);
assert.throws(()=>layer.update({distance:0,rows:[{...rows[0],direction:0}]}),/row transform/);
layer.dispose();layer.dispose();layer.update({distance:0,rows});
assert.equal(layer.count,0);assert.equal(closed,1);
assert.equal(scene.children.length,0);
for(const patch of [{assets:[]},{assets:[asset,asset]},{instances:[item,item]},
  {instances:[{...item,anchor:0}]},{assets:[{...asset,uri:'other.glb'}]},
  {instances:[{...item,x:0}]},{assets:[asset,{slot:3,uri:'bad'}],instances:[item,{...second,slot:3}]}]){
  await assert.rejects(createProps(scene,{...data,...patch}));
  assert.equal(scene.children.length,0);assert.equal(closed,opened);
}
delete globalThis.createImageBitmap;
console.log('Props passed 8-row mirrored repeats, guide matching, track clearance, transforms, tint, material, retry and release.');
