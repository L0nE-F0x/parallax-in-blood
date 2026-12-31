// node browser/play/checks/light.mjs
// Which lamps throw shadows, what stands in their light and where it lands.
import assert from 'node:assert/strict';
import {choose,near,sideMatrix,boxOf,LAYERS,LampShade} from '../lampshade.js';
import {LOOK_FLOATS,SHINING} from '../programs.js';
import {playLighting} from '../wgsl.js';

function frame(lamps,focus=[0,0,0],spot=0){
  const f=new Float32Array(392);
  f.set(focus,72);f[LOOK_FLOATS+SHINING*12]=lamps.length;f[LOOK_FLOATS+SHINING*12+1]=spot;
  lamps.forEach(([x,y,z,reach,light=1],i)=>f.set([x,y,z,reach,light,light,light],LOOK_FLOATS+i*12));
  return f;
}
const all=()=>true;
// The order of the lamps in the scene decides nothing, their place does.
const six=[[9,1,0,5],[1,1,0,5],[3,1,0,5],[2,1,0,5],[4,1,0,5],[30,1,0,5]];
assert.deepEqual(choose(frame(six),all,LAYERS).map(l=>l.index),[1,3,2,4]);
assert.deepEqual(choose(frame(six),all,2).map(l=>l.index),[1,3]);
// Dark lamps, those out of sight and the one with a map of its own take no place.
assert.deepEqual(choose(frame([[1,1,0,5,0],[2,1,0,5]]),all,4).map(l=>l.index),[1]);
assert.deepEqual(choose(frame(six,[0,0,0],2),x=>x<4,4).map(l=>l.index),[3,2]);
// While the focus walks past a row of lamps no shadow comes or goes at once.
{
  const row=Array.from({length:9},(_,i)=>[i*3,1,0,6]);
  let before=null;
  for(let x=0;x<24;x+=.02){
    const now=new Map(choose(frame(row,[x,0,0]),all,4).map(l=>[l.index,l.weight]));
    if(before)for(let i=0;i<9;i++)assert.ok(Math.abs((now.get(i)??0)-(before.get(i)??0))<.12,`lamp ${i} jumps at ${x.toFixed(2)}`);
    before=now;
  }
}
// A flicker changes the light, not which lamps have shadows.
assert.deepEqual(choose(frame(six.map(l=>[...l,.2])),all,4).map(l=>l.index),[1,3,2,4]);

// Cubes one metre wide at the given places.
const box=boxOf([{geometry:{p:[-.5,0,-.5,.5,1,.5]}}]);
assert.deepEqual(box.mid,[0,.5,0]);
function batch(places,size=1){
  const data=new Float32Array(21*8);
  places.forEach(([x,y,z],i)=>data.set([size,0,0,x,0,size,0,y,0,0,size,z],i*21));
  return {data,box,count:places.length,capacity:8};
}
const lamp={x:0,y:.5,z:0,reach:5};
// The bearer holds the lamp inside itself. The fourth is too far away.
assert.deepEqual(near(batch([[0,0,0],[2,0,0],[3,0,0],[9,0,0],[0,0,4]]),21,lamp),[1,2,4,1]);
// A wide floor below the lamp counts although its middle is far away.
assert.deepEqual(near(batch([[14,-10,0]],10),21,lamp),[]);
assert.deepEqual(near(batch([[7,-11,0]],10),21,lamp),[0,1]);

// Every direction falls on exactly one side, inside its margin, and the depth
// that the shader compares is the depth that the side has drawn.
const far=lamp.reach,close=far/160;
const sideOf=q=>{ // lampSide() in wgsl.js
  const [x,y,z]=q,a=q.map(Math.abs);
  if(a[0]>=a[1]&&a[0]>=a[2])return x>0?[z,y,a[0],0]:[-z,y,a[0],1];
  if(a[1]>=a[2])return y>0?[x,z,a[1],2]:[-x,z,a[1],3];
  return z>0?[-x,y,a[2],4]:[x,y,a[2],5];
};
const seen=new Set();
for(let i=0;i<400;i++){
  const t=i*2.399963,h=1-2*(i+.5)/400,r=Math.sqrt(1-h*h),reach=.2+4.5*(i*.618%1);
  const q=[r*Math.cos(t)*reach,h*reach,r*Math.sin(t)*reach],[u,v,w,side]=sideOf(q);
  const m=sideMatrix(new Float64Array(16),0,lamp,side),p=[lamp.x+q[0],lamp.y+q[1],lamp.z+q[2],1];
  const clip=[0,1,2,3].map(k=>p.reduce((s,c,j)=>s+m[j*4+k]*c,0)),k=1-4/256;
  assert.ok(Math.abs(clip[0]/clip[3]-u/w*k)<1e-9&&Math.abs(clip[1]/clip[3]-v/w*k)<1e-9,'side '+side);
  assert.ok(Math.abs(clip[0]/clip[3])<=1&&Math.abs(clip[1]/clip[3])<=1);
  // The vertex shader maps GL depth to 0..1.
  assert.ok(Math.abs((clip[2]/clip[3]+1)/2-(far-close*far/w)/(far-close))<1e-9,'depth of side '+side);
  seen.add(side);
}
assert.equal(seen.size,6);
// The copy of lampSide() above is the one in the shader.
for(const line of ['select(vec4f(-q.z,q.y,a.x,1.),vec4f(q.z,q.y,a.x,0.),q.x>0.)','select(vec4f(-q.x,q.z,a.y,3.),vec4f(q.x,q.z,a.y,2.),q.y>0.)',
  'select(vec4f(q.x,q.y,a.z,5.),vec4f(-q.x,q.y,a.z,4.),q.z>0.)','(s.w-s.z*s.w/side.z)/(s.w-s.z)'])assert.ok(playLighting.includes(line),line);
// A layer is drawn again when something in its light moves or takes another
// pose, and for nothing else.
{
  globalThis.GPUTextureUsage={TEXTURE_BINDING:1,RENDER_ATTACHMENT:2};globalThis.GPUBufferUsage={UNIFORM:1};
  const texture=()=>({createView:()=>({}),destroy(){}});
  const pass={setViewport(){},setBindGroup(){},end(){}},encoder={beginRenderPass:()=>pass};
  const b=batch([[2,0,0],[3,0,0]]),slots=new Float32Array(LAYERS*4),f=frame([[0,.5,0,5]]);
  b.data[20]=4;
  const stage={gl:{device:{createTexture:texture,queue:{writeBuffer(){}}}},uniform:new Float32Array(408),batches:[b],moved:false,
    buffer:()=>({destroy(){}}),bindCaster:()=>({}),sees:all,drawRuns(){}};
  const shade=new LampShade(stage),draws=()=>shade.cast(encoder,f,slots,4);
  assert.ok(draws());assert.ok(!draws());
  assert.deepEqual([...slots.subarray(0,2)],[1,1]);
  b.data[12]=.7;assert.ok(!draws(),'a tint draws shadows again');
  b.data[20]=5;assert.ok(draws(),'a figure in a crowd keeps its old shadow');
  b.data[3]+=.01;assert.ok(draws());assert.ok(!draws());
  stage.moved=true;assert.ok(!draws());b.posed=true;assert.ok(draws());
}
console.log('Lamp shadows choose, fade, cull and project as the shader reads them.');
