// Standalone CPU-side regression checks. Run node browser/engine/test_scene.mjs.
import assert from 'node:assert/strict';
import {Instances,Mesh,Node,lookAt,multiply,normalize,perspective,rgb,transform,vertexData} from './scene.js';
import {Renderer} from './renderer.js';

const mat=()=>new Float32Array(16);
function close(actual,expected,tolerance=2e-6){
  assert.equal(actual.length,expected.length);
  actual.forEach((v,i)=>assert.ok(Math.abs(v-expected[i])<=tolerance,
    'component '+i+' was '+v+', expected '+expected[i]));
}
function apply(m,[x,y,z,w=1]){
  return [0,1,2,3].map(i=>m[i]*x+m[i+4]*y+m[i+8]*z+m[i+12]*w);
}

// Rotate a point by one axis at a time. This independently verifies both
// Euler orders without copying the optimized matrix coefficients.
function rotate(point,axis,angle){
  const a=(axis+1)%3,b=(axis+2)%3,v=point.slice();
  v[a]=Math.cos(angle)*point[a]-Math.sin(angle)*point[b];
  v[b]=Math.sin(angle)*point[a]+Math.cos(angle)*point[b];
  return v;
}
for(const order of ['XYZ','ZXY']){
  const obj=new Node(),angles=[.73,-.49,.11];
  obj.position.set(1,3,-2);
  obj.rotation.set(...angles,order);
  obj.scale.set(.5,2,4);
  const matrix=transform(mat(),obj);
  let point=[1,6,-4];
  for(const letter of [...order].reverse()){
    const axis='XYZ'.indexOf(letter);
    point=rotate(point,axis,angles[axis]);
  }
  close(apply(matrix,[2,3,-1]),[point[0]+1,point[1]+3,point[2]-2,1]);
  close(apply(matrix,[2,3,-1,0]),[...point,0]);
  const camera=lookAt([7,1,2],[0,0,0]);
  const composed=multiply(mat(),camera,matrix);
  close(apply(composed,[1,2,3]),apply(camera,apply(matrix,[1,2,3])));
  const left=camera.slice(),right=matrix.slice();
  multiply(left,left,matrix);multiply(right,camera,right);
  close(left,composed);close(right,composed);
}
const bad=new Node();
bad.rotation.set(0,1,0,'BAD');
assert.throws(()=>transform(mat(),bad),/order/);

// A camera looks along local -Z. The fallback up vector must remain stable
// when the optical axis is vertical.
for(const eye of [[0,8,0],[0,-8,0],[1,3,7]]){
  const view=lookAt(eye,[0,0,0]);
  close(apply(view,eye),[0,0,0,1]);
  close(apply(view,[0,0,0]),[0,0,-Math.hypot(...eye),1]);
}
const p=perspective(90,2,1,11);
for(const [z,clip] of [[1,-1],[11,1]]){
  const [x,y,d,w]=apply(p,[z*2,z,-z]);
  close([x/w,y/w,d/w],[1,1,clip]);
}
for(const args of [[0,1],[179,1],[60,0],[60,1,-1,3],[60,1,1,1],[60,1,.1,Infinity],[60,Infinity]])
  assert.throws(()=>perspective(...args));
assert.throws(()=>lookAt([1,2,3],[1,2,3]));
assert.throws(()=>lookAt([1,2,NaN],[1,2,3]));
assert.throws(()=>normalize([Infinity,1,2]));
close(rgb(0x808080),[.2158605,.2158605,.2158605]);
close(rgb(0xff0000),[1,0,0]);

// Scene ownership, reparenting, cloning and immutable shared mesh data.
const triangle={p:[0,0,0, 2,0,0, 0,1,0]};
const root=new Node(),a=new Node(),b=new Node(),leaf=new Mesh(triangle,{unlit:true});
root.add(a,b);a.add(leaf);b.add(leaf,leaf);
assert.equal(a.children.length,0);
assert.equal(b.children.length,1);
assert.equal(leaf.parent,b);
assert.throws(()=>leaf.add(root),/cycle/);
assert.throws(()=>root.add(root),/cycle/);
assert.throws(()=>a.add({}),TypeError);
assert.equal(root.parent,null);
assert.equal(b.parent,root);
const visit=[];
root.traverse(n=>visit.push(n));
assert.deepEqual(visit,[root,a,b,leaf]);
leaf.position.set(1,0,0);leaf.castShadow=true;
b.position.set(5,1,3);b.rotation.z=Math.PI/2;
const copy=b.clone();
assert.equal(copy.children[0].geometry,triangle);
assert.equal(copy.children[0].material,leaf.material);
assert.ok(copy.children[0].castShadow);
copy.children[0].position.x=9;
assert.equal(leaf.position.x,1);
assert.equal(copy.children[0].parent,copy);
root.remove(a);
assert.equal(a.parent,null);

// Packed vertex stride is eleven floats. Missing normals accumulate adjacent
// triangle areas. Magnitude is normalized later in the vertex shader.
const {vertices,indices}=vertexData(triangle);
assert.equal(vertices.length,33);
assert.ok(indices instanceof Uint16Array);
assert.deepEqual([...indices],[0,1,2]);
for(let i=0;i<33;i+=11){
  close(normalize([...vertices.slice(i+3,i+6)]),[0,0,1]);
  close(vertices.slice(i+6,i+11),[1,1,1,0,0]);
}
const wedge=vertexData({p:[...triangle.p,0,0,1],i:[0,1,2,0,2,3]});
close(normalize([...wedge.vertices.slice(3,6)]),normalize([1,0,2]));
const normals=[0,0,1,0,0,1,0,0,1];
const authored=vertexData({...triangle,n:normals,c:[1,.2,.3,0,0,0,.9,.8,.7],uv:[1,0,0,1,1,1]});
close(authored.vertices.slice(3,11),[0,0,1,1,.2,.3,1,0]);
const wide=vertexData({p:new Float32Array(65537*3),i:[1,65535,65536]});
assert.ok(wide.indices instanceof Uint32Array);
assert.equal(wide.indices[2],65536);
for(const patch of [{p:[]},{p:[1,2,3]},{p:[...triangle.p,0]},{p:[NaN,...triangle.p.slice(1)]},
                    {p:[1e200,...triangle.p.slice(1)]},{i:[]},{i:[0,1]},{i:[0,1,3]},{i:[0,1,-1]},
                    {i:[0,.5,1]},{i:[0,,2],n:normals},{n:[1]},{uv:[0]},{c:[1,2,3]}])
  assert.throws(()=>vertexData({...triangle,...patch}));

// Gather uses no GL calls. Check visibility, empty and malformed batches
// without requiring a browser or sharing any live context.
const renderer=Object.assign(Object.create(Renderer.prototype),{opaque:[],transparent:[]});
const gather=()=>{
  renderer.opaque.length=renderer.transparent.length=0;
  renderer.gather(root,null);
};
gather();assert.equal(renderer.opaque[0],leaf);
close(apply(leaf.world,[0,0,0]),[5,2,3,1]);
b.visible=false;
const batch=new Instances(triangle,{transparent:true},2);
root.add(batch);
batch.set(0,b,[1,.5,.125]);batch.set(1,leaf);
close(batch.data.slice(0,16),transform(mat(),b));
close(batch.data.slice(16,19),[1,.5,.125]);
close(batch.data.slice(19,35),transform(mat(),leaf));
close(batch.data.slice(35),[1,1,1]);
const clone=batch.clone();
batch.set(0,leaf);
assert.notEqual(clone.data,batch.data);
close(clone.data.slice(16,19),[1,.5,.125]);
gather();
assert.equal(renderer.opaque.length,0);
assert.equal(renderer.transparent[0],batch);
batch.count=0;gather();assert.equal(renderer.transparent.length,0);
for(const size of [0,-1,.5,65537])assert.throws(()=>new Instances(triangle,{},size),RangeError);
for(const index of [-1,.5,2,Infinity])assert.throws(()=>batch.set(index,leaf),RangeError);
for(const size of [-1,.5,3,NaN]){
  batch.count=size;
  assert.throws(gather,RangeError);
}
console.log('Parallax scene passed transforms, camera, ownership, mesh bounds, normals and instancing.');
