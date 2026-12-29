// node browser/gallery/test.mjs [directory containing grid primitives]
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {buildGrid,gridY,lighting} from './grid.js';
import {rgb} from '../engine/scene.js';

const empty={name:'Grid',world:'grid',instances:[],assets:[]};
const result=await buildGrid(empty);
assert.equal(result.triangles,0);
assert.equal(result.bounds.center[1],gridY);
assert.equal(result.scene.children.length,0);
result.dispose();
const a=lighting({exposure:-10},result.bounds),b=lighting({exposure:10},result.bounds);
assert.equal(a.sun[0]*4,b.sun[0]);
assert.throws(()=>lighting({cover:11},result.bounds),/light settings/);

const first={id:1,slot:0,x:4,z:5,yaw:90,height:2,tint:'#ff334d'};
const one={...empty,instances:[first]};
await assert.rejects(buildGrid({...empty,world:'coast'}),/grid project/);
await assert.rejects(buildGrid(one),/missing asset/);
await assert.rejects(buildGrid({...one,instances:[first,first]}),/object ID/);
await assert.rejects(buildGrid({...one,assets:[{slot:0,uri:'https://invalid.invalid/test.glb'}]}),/embedded GLB/);
await assert.rejects(buildGrid({...one,assets:[{slot:0,metallic:11}]}),/override/);
await assert.rejects(buildGrid({...one,assets:[{slot:0,uri:'data:model/gltf-binary;base64,QQ=='}]}),/GLB: file size/);

if(process.argv[2]){
  const uri='data:model/gltf-binary;base64,'+readFileSync(join(process.argv[2],'wall.glb')).toString('base64');
  const two={...one,assets:[{slot:0,uri,roughness:7,metallic:2}],
    instances:[first,{...first,id:2,yaw:0,z:-4,tint:undefined}]};
  const grid=await buildGrid(two);
  assert.equal(grid.items.length,2);
  assert.equal(grid.scene.children.length,1);
  assert.equal(grid.triangles,24);
  const draw=grid.scene.children[0];
  assert.equal(draw.count,2);assert.equal(draw.material.roughness,.7);assert.equal(draw.material.metallic,.2);
  assert.deepEqual(draw.data.slice(16,19),new Float32Array(rgb(0xff334d)));
  assert.deepEqual(draw.data.slice(35,38),new Float32Array([1,1,1]));
  assert.ok(Math.abs(draw.data[0])<1e-6&&draw.data[2]<0);
  // True scene vertices must land exactly on the Studio floor.
  for(let i=0;i<draw.count;i++){
    const ext=grid.items[i].bounds;
    const at=i*19,p=draw.geometry.p;
    for(let k=0;k<3;k++){
      const world=[];
      for(let j=0;j<p.length;j+=3)world.push(draw.data[at+k]*p[j]+draw.data[at+4+k]*p[j+1]+draw.data[at+8+k]*p[j+2]+draw.data[at+12+k]);
      assert.ok(Math.abs(Math.min(...world)-ext.min[k])<1e-5&&Math.abs(Math.max(...world)-ext.max[k])<1e-5);
    }
    assert.equal(ext.min[1],gridY);assert.equal(ext.max[1],gridY+2);
  }
  assert.deepEqual(grid.bounds.min,[2,gridY,-4.125]);
  assert.deepEqual(grid.bounds.max,[6,gridY+2,7]);
  grid.dispose();
  await assert.rejects(buildGrid({...two,instances:[{...first,tint:'#789'}]}),/six-digit/);
  await assert.rejects(buildGrid({...two,instances:[{...first,yaw:360}]}),/transform/);
  console.log('Two placements share one draw. GLB floor, yaw, bounds, tint and material overrides passed.');
}
console.log('Empty grid, lighting and invalid-input checks passed.');
