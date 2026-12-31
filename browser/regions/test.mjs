// Region rules in Node: the same bytes and the same digests as native code.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {Game,initPlay} from '../play/host.js';
import {replay} from '../play/replay.mjs';
import {encode} from '../play/checks/demo.mjs';
import {execFileSync,spawn} from 'node:child_process';
import {mkdtempSync,readFileSync,readdirSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {loadRules,Rules,LOAD,PLACE,MODEL_LOAD} from './rules.js';
import {WorldSource} from './source.js';
import {decodeModel} from './models.js';
import {FRAME_FLOATS,RegionLayer} from './layer.js';
import {inspectVisibility,meshBox,unavailable,Visibility} from './visibility.js';
import {GPURegionLayer} from './gpulayer.js';
import shader from './shader.js';
import {FRAME_FLOATS as gameFloats,groundFragment} from '../play/programs.js';

const root=fileURLToPath(new URL('../../',import.meta.url));
execFileSync('node',[join(root,'browser/regions/embed.mjs'),'--check'],{stdio:'inherit'});
// The game draws regions with its own Frame. Missing lamp rows used to
// leave the houses and road dark while the player was fully lit.
assert.equal(FRAME_FLOATS,gameFloats,'standalone viewer needs a full Frame');
for(const line of ['layout(std140) uniform Frame','#define LIGHT ','#define LIGHTS ']){
  const declaration=groundFragment.split('\n').find(s=>s.startsWith(line));
  assert(declaration&&shader.split('\n').includes(declaration),'regions must share '+line+' with the game');
}
// Model GPU writes as byte-addressed storage. Both real upload methods run,
// including their typed-array source offsets. Keep the mock destination
// entirely separate from the layer's own copies and the borrowed Wasm views.
function instanceLayer(Backend,most){
  const gpu=Backend===GPURegionLayer,uploads=[];
  function send(buffer,offset,data,start,n){
    assert.equal(offset%4,0);
    assert(n>0&&start+n<=data.length);
    buffer.data.set(data.subarray(start,start+n),offset/4);
    uploads.push(n*4);
  }
  const gl={
    BUFFER_SIZE:0x8764,checks:0,
    bindVertexArray(){},
    bindBuffer(_,b){this.current=b;},
    bufferData(_,size){this.current.data=new Uint32Array(size/4);},
    getBufferParameter(_,p){
      assert.equal(p,this.BUFFER_SIZE);
      this.checks++;
      return this.current.data.byteLength;
    },
    isContextLost(){return false;},
    bufferSubData(_,offset,...range){send(this.current,offset,...range);},
    device:{queue:{writeBuffer:send}}
  };
  class Probe extends Backend {
    build(){
      this.buffers=[{},{}];
      if(gpu)for(const b of this.buffers)b.data=new Uint32Array(most*10);
      const one=[{first:0,count:3,paint:null}];
      this.kinds=[{ready:true,parts:[{count:3}],draws:[[one],[one]]}];
      this.lights=null;
      this.stats.bytes=0;
    }
    drawShadows(){}
    // Read both attribute streams using the offsets passed to the draw,
    // including a nonzero firstInstance in a batch.
    check(which,data){
      const count=data.length/10;
      if(!count)return;
      const first=count>3?3:0,runs=[first,count-first];
      const buffer=this.buffers[which],words=buffer.data;
      let a,b;
      if(gpu){
        this.paintRuns({
          setVertexBuffer(slot,storage,offset,size){
            if(!slot)return;
            assert.equal(storage,buffer);
            assert(offset+size<=words.byteLength);
            if(slot===1)a=offset/4+first*8;
            if(slot===2)b=offset/4+first*2;
          },
          setIndexBuffer(){},setBindGroup(){},
          drawIndexed(_,n,x,y,i){assert.deepEqual([n,i],[count-first,first]);}
        },runs,which);
      }else{
        gl.vertexAttribPointer=(slot,n,type,normalized,stride,offset)=>{
          assert.equal(gl.current,buffer);
          assert.equal(stride,slot===5?8:32);
          if(slot===3)a=offset/4;
          if(slot===4)assert.equal(offset/4,a+4);
          if(slot===5)b=offset/4;
        };
        gl.drawElementsInstanced=(_,size,type,offset,n)=>assert.equal(n,count-first);
        this.batches(runs,which,null);
      }
      assert.equal(a,first*8);
      assert(b>=count*8+first*2);
      const actual=new Uint32Array(data.length);
      for(let row=0;row<count;row++){
        for(let k=0;k<8;k++)actual[row*10+k]=words[a+(row-first)*8+k];
        actual[row*10+8]=words[b+(row-first)*2];
        actual[row*10+9]=words[b+(row-first)*2+1];
      }
      assert.deepEqual(actual,new Uint32Array(data.buffer,data.byteOffset,data.length));
    }
    submit(which,data){
      this.writeInstances(which,data);
      this.check(which,data);
      assert(uploads.length<=9,'at most eight transform spans plus fade and tone');
      return uploads.splice(0).reduce((sum,n)=>sum+n,0);
    }
    checkStats(full){
      assert.equal(this.stats.instanceFullBytes,full);
      assert.equal(this.stats.instanceWrites,uploads.length);
      assert.equal(this.stats.instanceBytes,uploads.splice(0).reduce((sum,n)=>sum+n,0));
    }
  }
  return new Probe(gl,{most,restart(){}},{bind(){}});
}
for(const Backend of [RegionLayer,GPURegionLayer]){
  const layer=instanceLayer(Backend,512);
  const source=new Float32Array(513*10+3),data=source.subarray(3,3+64*10);
  for(let i=0;i<data.length;i++)data[i]=i;
  const first=data.slice();
  assert.equal(layer.submit(0,data),data.byteLength);
  assert.equal(layer.submit(0,data),0);
  assert.equal(layer.submit(1,data),data.byteLength);
  data[8]=-.3;
  assert.equal(layer.submit(0,data),8);
  data[9]=.3;
  assert.equal(layer.submit(0,data),8);
  data[0]=-0;
  data[46*10+7]+=.1;
  assert.equal(layer.submit(0,data),64);
  // Each cull replaces the previous list in place. A shorter set can
  // reuse a prefix, then restore the full list with its old tail.
  assert.equal(layer.submit(0,data.subarray(0,30)),0);
  assert.equal(layer.submit(0,data.subarray(0,0)),0);
  assert.equal(layer.submit(0,data),0);
  assert.equal(layer.submit(1,first),0);
  const more=source.subarray(3,3+512*10);
  assert.equal(layer.submit(0,more),more.byteLength);
  assert.equal(layer.stats.instanceCacheBytes,(512+64)*40);
  for(let i=0;i<512;i+=13)more[i*10+2]+=1;
  more[509*10+8]=1;
  assert(layer.submit(0,more)<more.byteLength);
  assert.equal(layer.submit(0,more),0);
  // The owned copy has been modified by the time the device sees it.
  // An interrupted update cannot serve as evidence of a successful write.
  more[7]=3;
  layer.sendInstances=()=>{throw new Error('interrupted');};
  assert.throws(()=>layer.submit(0,more),/interrupted/);
  delete layer.sendInstances;
  assert.equal(layer.submit(0,more),more.byteLength);
  assert.throws(()=>layer.writeInstances(0,source.subarray(3)),/budget/);
  assert.throws(()=>layer.writeInstances(1,more.subarray(1)),/budget/);
  layer.contextLost();
  assert.equal(layer.stats.instanceCacheBytes,0);
  layer.contextRestored();
  assert.equal(layer.submit(0,more),more.byteLength);
  assert.equal(layer.submit(1,first),first.byteLength);
}
// Silent WebGL allocation failure. Even a retry at the old size must
// reserve fresh storage and replay the whole set. Query only on growth.
{
  const layer=instanceLayer(RegionLayer,128),gl=layer.gl;
  const data=new Float32Array(1280).fill(.25),small=data.subarray(0,640);
  assert.equal(layer.submit(0,small),small.byteLength);
  assert.equal(layer.submit(0,small),0);
  assert.equal(gl.checks,1);
  const allocate=gl.bufferData;
  gl.bufferData=function(){this.current.data=new Uint32Array(0);};
  assert.throws(()=>layer.writeInstances(0,data),/could not allocate 5120 bytes/);
  assert(!layer.lost);
  assert.equal(layer.stats.instanceCacheBytes,small.byteLength);
  gl.bufferData=allocate;
  assert.equal(layer.submit(0,small),small.byteLength);
  assert.equal(layer.submit(0,data),data.byteLength);
  assert.equal(layer.stats.bytes,data.byteLength);
  assert.equal(gl.checks,4);
  // Loss can precede the browser's notification. Stop until restore.
  const query=gl.getBufferParameter;
  gl.isContextLost=()=>true;gl.getBufferParameter=()=>null;
  layer.writeInstances(1,data);
  assert(layer.lost);
  assert.equal(layer.stats.instanceCacheBytes,0);
  gl.getBufferParameter=query;gl.isContextLost=()=>false;
  layer.contextRestored();
  assert.equal(layer.submit(0,data),data.byteLength);
}
// Failed shadow uploads and draws both require a redraw on the very
// next frame, even with unchanged cascades and low-tier throttling.
for(const Backend of [RegionLayer,GPURegionLayer]){
  const layer=instanceLayer(Backend,64),data=new Float32Array(640).fill(.25);
  layer.low=true;layer.count={loads:1,drops:0,live:1,modelsLive:1};
  Object.assign(layer.rules,{changeRevision:1,cascades:()=>new Float32Array(32).fill(1),
    cull:()=>({data,runs:new Uint32Array([0,64])})});
  let draws=0;
  const cast=()=>layer.shadows({detail:220},null);
  const draw=layer.drawShadows=(_,runs,lights)=>{assert.equal(lights[0],1);draws++;};
  cast();assert.equal(draws,1);
  layer.rules.changeRevision++;layer.count.loads++;data[0]=2;
  layer.sendInstances=()=>{throw new Error('interrupted');};
  assert.throws(cast,/interrupted/);
  assert.equal(layer.lights,null);assert.equal(layer.castRevision,1);assert.equal(layer.settled,'1,0,1,1');
  delete layer.sendInstances;
  cast();assert.equal(draws,2);assert.equal(layer.castRevision,2);layer.check(1,data);
  layer.rules.changeRevision++;
  layer.drawShadows=()=>{throw new Error('draw failed');};
  assert.throws(cast,/draw failed/);
  assert.equal(layer.lights,null);assert.equal(layer.castRevision,2);
  layer.drawShadows=draw;
  cast();cast();assert.equal(draws,3);assert.equal(layer.castRevision,3);
}
// A failure in the far tile must not leave the frame bound to the atlas.
{
  const layer=instanceLayer(RegionLayer,64),gl=layer.gl,port=[0,0,800,450];
  Object.assign(gl,{
    getParameter:()=>7,bindFramebuffer(_,id){this.target=id;},
    viewport(...box){this.port=box;},activeTexture(){},bindTexture(){},
    POLYGON_OFFSET_FILL:1,SCISSOR_TEST:2,scissor(...box){this.cut=box;},cleared:[],clear(){assert(this.cutting);this.cleared.push(this.cut[0]);},
    enable(k){this[k===1?'offset':'cutting']=true;},disable(k){this[k===1?'offset':'cutting']=false;},polygonOffset(){}
  });
  layer.side=1024;layer.target=3;layer.use=()=>{};
  layer.batches=()=>{if(gl.port[0])throw new Error('far tile');};
  assert.throws(()=>RegionLayer.prototype.drawShadows.call(layer,port,[],new Float32Array(32)),/far tile/);
  assert.equal(gl.target,7);assert.deepEqual(gl.port,port);assert.equal(gl.offset,false);assert.equal(gl.cutting,false);
  // One tile alone leaves the other as it was.
  layer.batches=()=>{};
  for(const [tiles,cleared] of [[1,[0]],[2,[1024]],[3,[0,1024]]]){
    gl.cleared=[];RegionLayer.prototype.drawShadows.call(layer,port,[],new Float32Array(32),64,tiles);
    assert.deepEqual(gl.cleared,cleared);
  }
}
// A walking camera redraws one tile a frame, with the old matrix for the other.
for(const Backend of [RegionLayer,GPURegionLayer]){
  const layer=instanceLayer(Backend,64),data=new Float32Array(640),seen=[];
  let step=0;
  layer.count={loads:1,drops:0,live:1,modelsLive:1};layer.sight=420;
  Object.assign(layer.rules,{changeRevision:1,cull:c=>({data,sight:seen.sight=c.sight,runs:new Uint32Array([0,64]),count:64}),
    cascades:()=>new Float32Array(32).map((_,i)=>i<16?step:Math.floor(step/2))});
  layer.drawShadows=(_,runs,lights,count,tiles)=>{assert.equal(count,64);seen.push([tiles,lights[0],lights[16],seen.sight]);};
  for(step of [0,1,1,2,2,2])layer.shadows({detail:220},null);
  assert.deepEqual(seen.map(s=>[...s]),[[3,0,0,420],[1,1,0,206],[2,1,1,420],[1,2,1,206]]);
}
// Deliver stale requests after a return to the same slot. Neither the old
// image nor its failure belongs to the new visit. No GPU is needed for this.
{
  const requests=[],reads=[];
  class Headless extends RegionLayer {build(){} release(){}}
  const source={bind(){},cancel(){},
    region:row=>new Promise((resolve,reject)=>reads.push({row,resolve,reject})),
    model:(slot,shrink,signal)=>new Promise((resolve,reject)=>requests.push({slot,signal,resolve,reject}))};
  const layer=new Headless(null,{arrive:()=>true,modelLost:()=>assert.fail('stale model failure')},source);
  const drain=()=>new Promise(resolve=>setImmediate(resolve));
  layer.read(3);layer.forget();layer.read(5);layer.forget();layer.read(3);
  reads[1].reject(new Error('old district'));
  reads[0].resolve('old');await drain();
  assert.equal(layer.waiting.size,0);
  reads[2].resolve('current');await drain();
  assert.equal(layer.waiting.get(3),'current');
  for(let i=0;i<12;i++)layer.fetchModel(i);
  for(let i=0;i<12;i++)layer.dropModel(i);
  assert(requests.every(r=>r.signal.aborted));
  for(let i=0;i<20;i++){layer.fetchModel(30);layer.dropModel(30);}
  layer.fetchModel(3);
  assert.equal(layer.pending.length,1);assert.equal(requests.length,12);
  requests[0].reject(new Error('stale failure'));await drain();
  assert.equal(requests.length,13);
  let closed=0;
  const image=()=>({close:()=>closed++});
  requests[3].resolve({images:[image(),image()]});await drain();
  assert.equal(closed,2);assert.equal(layer.uploads.length,0);
  requests[12].resolve({images:[image(),null]});await drain();
  assert.equal(layer.uploads.length,1);assert.equal(layer.uploads[0].slot,3);
  layer.dropModel(3);
  assert.equal(closed,3);assert.equal(layer.uploads.length,0);
  for(const r of requests)r.reject(new Error('canceled'));
  await drain();
  assert.equal(layer.decoding,0);assert.equal(layer.problem,'');
}
// GPU refinement is optional. Insufficient limits select the existing
// renderer before allocating, and a partial allocation releases ownership.
{
  const limits={maxStorageBuffersPerShaderStage:4,maxComputeWorkgroupSizeX:64,maxComputeInvocationsPerWorkgroup:64,
    maxComputeWorkgroupsPerDimension:1536,maxComputeWorkgroupStorageSize:8,maxBufferSize:2621440,maxStorageBufferBindingSize:2621440};
  const rules={most:65536,batches:1536};
  assert.equal(unavailable({limits},rules),'');
  for(const key in limits)assert.ok(unavailable({limits:{...limits,[key]:limits[key]-1}},rules),key);
  assert.ok(unavailable({limits},{...rules,most:65537}));
  assert.ok(unavailable({limits},{...rules,batches:1537}));
  const vertices=new Float32Array([-2,5,-4,0,0,0,0,0,4,8,2,0,0,0,0,0]);
  assert.deepEqual([...meshBox(vertices)],[1,6.5,-1,0,3,1.5,3,0]);
  vertices[0]=NaN;
  assert.throws(()=>meshBox(vertices),/Non-finite/);
  assert.throws(()=>meshBox(vertices.subarray(1)),/eight/);
  globalThis.GPUBufferUsage={STORAGE:1,COPY_DST:2,VERTEX:4,INDIRECT:8,COPY_SRC:16};
  let made=0,freed=0;
  const d={limits,createComputePipeline(){},createShaderModule(){},createBuffer(){
    if(made===2)throw Error('allocation failure');
    made++;return {destroy(){freed++;}};
  }};
  assert.throws(()=>new Visibility(d,rules,{}),/allocation failure/);
  assert.equal(freed,2);

  // The second light may fail after the first one acquired its storage.
  // Leave neither half live. A retry, growth and final disposal release each
  // allocation once and reuse the original compute pipeline throughout.
  const pipeline={getBindGroupLayout(){}};
  let failAt=6,passes=0,dispatches=0;
  const device={limits,queue:{writeBuffer(){}},createBindGroup(){},createBuffer({size}){
    if(made===failAt)throw Error('shadow allocation failure');
    made++;
    let live=true;
    return {size,destroy(){assert.ok(live);live=false;freed++;}};
  }};
  const light=Object.assign(Object.create(GPURegionLayer.prototype),{
    gl:{device},rules,instances:[null,{capacity:64}],buffers:[null,{}],shadowFilters:[],shadowCapacity:0,
    stats:{bytes:24,shadowVisibilityBytes:0},projector:{pipeline},kinds:[{parts:[{count:3,box:new Float32Array(8)}],draws:[[],[[{first:0,count:3,paint:null}]]]}]
  });
  const encoder={beginComputePass(){passes++;return {
    setPipeline(p){assert.equal(p,pipeline);},setBindGroup(){},
    dispatchWorkgroups(n){assert.equal(n,1);dispatches++;},end(){}
  };}};
  const lights=new Float32Array(32);
  const draw=()=>light.filterShadows(encoder,null,[0,1],lights,1);
  assert.throws(draw,/shadow allocation failure/);
  assert.equal(made,freed);assert.equal(light.stats.bytes,24);assert.equal(passes,0);
  failAt=-1;
  draw();draw();
  assert.equal(passes,2);assert.equal(dispatches,4);
  assert.equal(made,12);assert.equal(freed,6);
  assert.equal(light.stats.shadowVisibilityBytes,4*(20+12+5)*4);
  light.instances[1].capacity=128;
  draw();
  assert.equal(made,18);assert.equal(freed,12);
  assert.equal(light.shadowCapacity,128);
  light.releaseFilters();light.releaseFilters();
  assert.equal(light.stats.bytes,24);assert.equal(made,freed);
  delete globalThis.GPUBufferUsage;
  // ID reports describe submitted rows. One retained LOD is sufficient
  // for a partially rejected instance to stay on the submitted list.
  const layer={stats:{visible:3},runs:[0,1,1,2],kinds:[{parts:[{count:6},{count:12}]}],
    rules:{cullIds:()=>[16,16,17]},instances:[{words:new Uint32Array(30)}],
    projector:{retained:async()=>[0,1,0]}};
  const snapshot=await inspectVisibility(layer,400,16);
  assert.equal(snapshot.target.status,'submitted');
  assert.deepEqual(snapshot.target.instances.map(p=>p.submitted),[false,true]);
  assert.deepEqual(snapshot.ids,[16]);assert.deepEqual(snapshot.culledIds,[17]);
  assert.equal(snapshot.triangles,4);assert.equal(snapshot.trianglesCulled,6);
  assert.equal((await inspectVisibility(layer,400,17)).target.status,'culled');
  assert.equal((await inspectVisibility(layer,400,18)).target.status,'outside-candidates');
  layer.rules.gameRemoval=id=>id===18?{square:[2,-1],rule:3}:null;
  assert.deepEqual((await inspectVisibility(layer,400,18)).target.removed,{square:[2,-1],rule:3});
  assert.equal((await inspectVisibility(layer,400,19)).target.removed,undefined);
  assert.equal((await inspectVisibility(null,400,16)).target.status,'unavailable');
  for(const id of [-1,1.5,2147483647,NaN,'12',null])await assert.rejects(inspectVisibility(layer,1,id),/placement ID/);
  const stale=inspectVisibility(layer,400,17);
  layer.runs=layer.runs.slice();
  await assert.rejects(stale,/Scene changed/);
  const pending=inspectVisibility(layer,400,17);
  layer.count={live:1};
  await assert.rejects(pending,/Scene changed/);
  await assert.rejects(inspectVisibility(layer,400,17),/Draw the scene/);
  layer.drawnCount=layer.count;
  layer.rules.changeRevision=27;
  await assert.rejects(inspectVisibility(layer,400,17),/Draw the scene/);
  layer.drawnRevision=27;
  layer.lights=new Float32Array(32);
  layer.shadowInfo={mode:'blood',tick:396,candidates:2,triangles:13};
  const atlas=(await inspectVisibility(layer,400)).shadows;
  assert.equal(atlas.cached,true);assert.equal(atlas.tick,396);
  assert.deepEqual(atlas.near,atlas.far);
  assert.deepEqual(atlas.near,{submitted:2,culled:0,triangles:13,trianglesCulled:0});
  const expired=inspectVisibility(layer,400);
  layer.shadowInfo=null;
  await assert.rejects(expired,/Scene changed/);
}

// Meadows: the same plants from Wasm, without an ID, and none in the shadows.
function meadow(rules,index,files){
  const line='meadow Tufts 4 100 40 30 60 0 0 0 0 0 1 1 0\n';
  const grown=new Rules(rules.e);
  grown.open(new Uint8Array([...index,...new TextEncoder().encode(line)]),64);
  assert.equal(grown.each,64);
  for(let n=0;n<200;n++)for(const [kind,at,cell] of grown.step({x:0,z:0,sight:200,loads:32,memory:4194304,time:1e6})){
    if(kind===LOAD)assert(grown.arrive(at));
    if(kind===MODEL_LOAD)assert(grown.modelReady(at));
    if(kind===PLACE)assert.equal(grown.place(at,cell,files[at]),0);
  }
  const c={eye:[0,3,0],right:[1,0,0],up:[0,1,0],forward:[0,0,-1],tanX:1,tanY:.6,sight:200};
  const ids=n=>[...grown.cullIds(n)];
  const seen=grown.cull(c),moods=[];
  for(let i=0;i<seen.count;i++)moods.push(seen.data[i*10+9]);
  const plants=ids(seen.count).filter(id=>!id).length;
  assert(plants>400,`only ${plants} plants`);
  assert.equal(moods.filter(tone=>tone>=2).length,plants,'wind moves the plants and nothing else');
  assert(ids(grown.cull({...c,disc:true}).count).every(id=>id>0),'plants cast no shadow');
  grown.dispose();
}

const wasm=readFileSync(new URL('./regions.wasm',import.meta.url));
const temp=mkdtempSync(join(process.env.TMPDIR||tmpdir(),'px-regions-'));
const world=join(temp,'world');
try{
  execFileSync('python3',['-I','-B',join(root,'tools/regions.py'),'generate',world,'--side','12','--seed','11'],{stdio:'ignore'});
  const read=name=>new Uint8Array(readFileSync(join(world,'scene.world',name)));
  const index=read('index.pxr');
  const rules=new Rules(await loadRules(wasm));
  const info=rules.open(index,4096);
  assert.equal(info.regions,readdirSync(join(world,'scene.world')).filter(n=>n.endsWith('.pxs')).length);

  // Load everything through commands, checking each file in Wasm.
  const all={x:0,z:0,all:true,loads:32,memory:4194304,time:1e6};
  const files=rules.rows.map(r=>read(`${r.rx}_${r.rz}.pxs`));
  assert.equal(rules.solids(0,0,30),-1,'solids must wait for data');
  assert.equal(rules.ready(0,0,30),false);
  assert.equal(rules.walk(0,0,.1,0,.45),null,'a step must wait for data');
  meadow(rules,index,files);
  while(rules.counters().live<info.regions){
    for(const [kind,at,cell] of rules.step(all)){
      if(kind===LOAD)assert(rules.arrive(at));
      if(kind===MODEL_LOAD)assert(rules.modelReady(at));
      if(kind===PLACE)assert.equal(rules.place(at,cell,files[at]),0);
    }
  }
  assert.equal(rules.counters().placements,info.placements);
  // Independent decoding of the fixture IDs and positions. A count alone
  // would not detect accidental cell order in place of batch order.
  const records=new Map();
  files.forEach((bytes,index)=>{
    const {rx,rz}=rules.rows[index];
    for(const line of new TextDecoder().decode(bytes).trim().split('\n').slice(2)){
      const [id,slot,x,y,z,height]=line.split(' ').map(Number);
      records.set(id,[slot,x+rx*12800,y,z+rz*12800,height]);
    }
  });
  assert.equal(records.size,info.placements);
  assert.throws(()=>rules.cullIds(-1),/count/);
  assert.throws(()=>rules.cullIds(rules.most+1),/count/);
  assert.equal(rules.cullIds(0).length,0);
  // Real Blood camera motion, including the two complementary LOD fades.
  // No timing assumptions. Compare every submitted word to the unmodified
  // cull and account for bytes and calls as reported by the layer.
  for(const Backend of [RegionLayer,GPURegionLayer]){
    const layer=instanceLayer(Backend,rules.most);
    const view=new Float32Array([1,0,0,0,0,1,0,0,0,0,1,0,0,-5,-18,1]);
    const projection=new Float32Array([1,0,0,0,0,1/.59]);
    const frame=new Float32Array(FRAME_FLOATS);
    frame.set([-.5,.77,.40],36);
    layer.rules=rules;layer.shown=640;layer.side=2048;layer.count=rules.counters();
    let bytes=0,full=0,writes=0,expected=0;
    const upload=layer.writeInstances.bind(layer);
    layer.writeInstances=(which,data)=>{
      expected+=data.byteLength;
      upload(which,data);
      layer.check(which,data);
    };
    for(let i=0;i<120;i++){
      view[12]=-i*.04;frame[72]=-view[12];frame[74]=18;
      expected=0;
      layer.prepare(view,projection,frame);
      layer.checkStats(expected);
      const s=layer.stats;
      if(i%20===0){
        const ids=rules.cullIds(s.visible);
        assert.equal(ids.length,s.visible);
        const data=new Float32Array(layer.instances[0].words.buffer);
        for(let k=0;k<layer.runs.length;k+=2){
          for(let j=0;j<layer.runs[k+1];j++){
            const at=layer.runs[k]+j;
            const record=records.get(ids[at]);
            assert.equal(record[0],Math.floor(k/6));
            for(let col=0;col<4;col++){
              assert.equal(data[at*8+col],Math.fround(record[col+1]*Math.fround(.01)));
            }
          }
        }
      }
      assert(s.instanceWrites<=18&&s.instanceBytes<=s.instanceFullBytes);
      assert(s.instanceCacheBytes<=2*65536*40);
      bytes+=s.instanceBytes;full+=s.instanceFullBytes;writes+=s.instanceWrites;
    }
    assert(full>0&&bytes<full*.65,'panning should skip at least 35% of instance bytes');
    expected=0;
    layer.prepare(view,projection,frame);
    layer.checkStats(expected);
    assert.equal(layer.stats.instanceWrites,0);
    assert.equal(layer.stats.instanceBytes,0);
    console.log(`${Backend.name}: 120 views, ${bytes}/${full} instance bytes, ${writes} writes, ${layer.stats.instanceCacheBytes} cache bytes.`);
  }
  assert(rules.solids(0,0,60)>4);
  // Walk through the village. Every step ends outside every solid.
  let at=[0,0],slid=0;
  for(let i=0;i<4000;i++){
    const a=i*.004,next=rules.walk(...at,Math.sin(a)*.1,Math.cos(a)*.1,.45);
    if(Math.hypot(next[0]-at[0],next[1]-at[1])<.0999)slid++;
    at=next;
    const n=rules.solids(...at,1);
    if(i>50&&n)assert(Math.hypot(...rules.pushOut(n,...at,.449).map((v,k)=>v-at[k]))<1e-9);
  }
  assert(slid>20,'the way must meet something solid');

  // Native code prints the same three numbers for the same world.
  const native=execFileSync(join(root,'bin/parallax'),['--world',world,'--rehearse'],{encoding:'utf8'}).trim().split(' ').map(BigInt);
  let seen=0n;
  const mix=(h,n)=>BigInt.asUintN(64,(h^n)*1099511628211n);
  for(let i=0;i<24;i++){const d=rules.survey(i*150,3600);seen=mix(mix(seen,d&0xffffffffn),d>>32n);}
  assert.deepEqual([rules.rehearse(3600,3),rules.rehearse(3600,40),seen],native,'browser and desktop disagree');
  assert.notEqual(native[0],native[1]);

  // A removed village building leaves the walk query, picture and shadow
  // list at the same time. Its checkpoint is portable in both directions.
  {
    const row=rules.rows.findIndex(({rx,rz})=>!rx&&!rz);
    const [id,,x,,z]=new TextDecoder().decode(files[row]).split('\n')[2].split(' ').map(Number);
    const original=rules.saveChanges(),reader={region:async i=>files[i]};
    const bodies=()=>rules.solids(x/100,z/100,1);
    const picture=disc=>rules.cull({eye:[x/100,3,z/100+20],right:[1,0,0],up:[0,1,0],forward:[0,0,-1],
      tanX:1,tanY:.59,sight:128,disc}).count;
    const submitted=()=>rules.cullIds(picture(false)).includes(id);
    assert.ok(submitted());
    const present=[bodies(),picture(false),picture(true)];
    const check=()=>[bodies(),picture(false),picture(true)];
    // Two Wasm modules with separate memory and independent residency.
    // Restore a fired rule into a cold game. Never write it into PXRMOV01.
    const open=initPlay(readFileSync(join(root,'browser/play/play.wasm')));
    const rows=['player','goal'].map((role,i)=>({role,id:i+1,x:i*14,z:0,height:1,yaw:0,model:'box'}));
    const {bytes}=encode({rows,settings:{win:2},rules:[[1,0,0,39,id,2080,0]]},['box'],[[5000,5000]]);
    const payload=new Uint8Array(bytes.length+32);
    payload.set(bytes);new DataView(payload.buffer).setUint32(4,2,true);
    payload.set(createHash('sha256').update(index).digest(),bytes.length);
    const land={index,squares:files},worlds=new Map([[payload,land]]);
    // Compare all ticks and save bytes with the native player. Force a
    // cold Land every second and require a fresh read before play continues.
    const plan={steps:[{ticks:2521}]},exe=join(root,'bin/play');
    const blob=join(temp,'game.bin'),input=join(temp,'plan.json'),state=join(temp,'native.sav');
    writeFileSync(blob,payload);writeFileSync(input,JSON.stringify(plan));
    const play=(...extra)=>JSON.parse(execFileSync(exe,['replay','--world','1='+join(world,'scene.world'),
      blob,input,'--seed','1','--trace','1',...extra],{encoding:'utf8'}));
    const truth=play('--save-at','120','--state',state);
    let trims=0,waits=0;
    const coldStart=()=>{
      const api=open();
      return {...api,
        px_land_trim(handle,limit){api.px_land_trim(handle,0);trims++;},
        px_land_wanted(handle,pointer,count){waits++;return api.px_land_wanted(handle,pointer,count);}
      };
    };
    const uninterrupted=replay(coldStart,payload,plan,{seed:1,worlds:[land],trace:1,saveAt:120});
    assert.equal(trims,21);assert(waits>=21);
    assert.deepEqual(uninterrupted.report.trace,truth.trace);
    const checkpoint=new Uint8Array(readFileSync(state));
    assert.deepEqual(uninterrupted.saved,checkpoint);
    const resumed=replay(coldStart,payload,plan,{seed:1,worlds:[land],trace:1,resume:checkpoint});
    assert.deepEqual(resumed.report.trace,truth.trace.filter(row=>row.tick>120));
    assert.equal(resumed.report.digest,truth.digest);
    const game=new Game(open,payload,1,null,worlds);
    const initial=game.save();
    assert.equal(game.removals().count,0);
    assert(game.advance(0,0,0));
    const projected=game.removals();
    const mirror={count:projected.count,data:projected.data.slice()};
    assert.equal(projected.count,1);
    assert.deepEqual(Array.from(projected.data.slice(0,3)),[2080,id,0]);
    rules.projectGame(projected);
    const fired=rules.changeRevision;
    assert.deepEqual(rules.gameRemoval(id),{square:[0,0],rule:0});
    assert(!submitted());
    assert(check().every((n,i)=>n>=0&&n<present[i]));
    assert.deepEqual(rules.saveChanges(),original);
    assert.throws(()=>rules.projectGame({count:1,data:new Uint32Array(2)}),/removal/);
    assert.throws(()=>rules.projectGame({count:129,data:new Uint32Array(387)}),/removal/);
    assert.throws(()=>rules.projectGame({count:1,data:Uint32Array.of(4096,id,0)}),/placement ID/);
    const cold=new Game(open,payload,1,null,worlds);
    assert(cold.load(game.save()));
    rules.projectGame(cold.removals());
    assert.equal(rules.changeRevision,fired);
    for(let i=0;i<40;i++){
      assert(game.advance(40,0,0)&&cold.advance(40,0,0));
      assert.equal(cold.digest(),game.digest());
    }
    game.restart();rules.projectGame(game.removals());
    assert.equal(rules.gameRemoval(id),null);
    assert(submitted());assert.deepEqual(check(),present);
    rules.projectGame(cold.removals());assert(!submitted());
    assert(cold.load(initial));rules.projectGame(cold.removals());
    assert(submitted());assert.deepEqual(check(),present);
    game.dispose();cold.dispose();
    const rev=rules.setRemoved(0,0,id,true);
    assert.equal(rules.setRemoved(0,0,id,true),rev);
    const missing=check();
    assert.ok(!submitted());
    assert(missing.every((n,i)=>n>=0&&n<present[i]),'removal affects collision, visibility and shadows');
    assert.throws(()=>rules.setRemoved(0,0,id+2**32,true),/integer/);
    assert.throws(()=>rules.setRemoved(0,0,2147483647,true),/placement ID/);
    const changed=rules.saveChanges(),damaged=changed.slice();
    assert.equal(changed.length,84);
    damaged[48]^=1;
    await assert.rejects(rules.restoreChanges(damaged,reader),/checksum/);
    await assert.rejects(rules.restoreChanges(changed,{region:async()=>new Uint8Array()}),/length/);
    assert.deepEqual(rules.saveChanges(),changed);
    const pending=rules.restoreChanges(changed,reader);
    rules.setRemoved(0,0,id,false);
    await assert.rejects(pending,/no longer match/);
    assert.deepEqual(rules.saveChanges(),original);
    assert.deepEqual(check(),present);
    const cli=(...args)=>execFileSync(join(root,'bin/parallax'),['--world',world,...args],{stdio:['ignore','pipe','pipe']});
    const desktop=join(temp,'desktop.pxrm'),web=join(temp,'browser.pxrm'),undo=join(temp,'undo.pxrm');
    cli('--remove-placement',`0,0,${id}`,'--save-changes',desktop);
    const saved=new Uint8Array(readFileSync(desktop));
    assert.deepEqual(changed,saved);
    await rules.restoreChanges(saved,reader);
    assert.deepEqual(check(),missing);
    writeFileSync(web,rules.saveChanges());
    cli('--changes',web,'--restore-placement',`0,0,${id}`,'--save-changes',undo);
    assert.deepEqual(new Uint8Array(readFileSync(undo)),original);
    const stream=new Rules(rules.e);
    stream.open(index,64);
    await stream.restoreChanges(saved,reader);
    for(let i=0;i<21;i++){
      if(i===10){
        // Exchange the viewer edit for the fired rule while unloaded.
        await stream.restoreChanges(original,reader);
        stream.projectGame(mirror);
        stream.restart();
      }
      assert.equal(stream.solids(x/100,z/100,1),-1);
      for(let f=0;f<60;f++){
        for(const [kind,at,cell] of stream.step({x:0,z:0,sight:128})){
          if(kind===LOAD)assert(stream.arrive(at));
          if(kind===MODEL_LOAD)assert(stream.modelReady(at));
          if(kind===PLACE)assert.equal(stream.place(at,cell,files[at]),0);
        }
        if(stream.counters().holes===0)break;
      }
      assert.equal(stream.solids(x/100,z/100,1),missing[0]);
      assert.deepEqual(stream.saveChanges(),i<10?changed:original);
      if(i>=10)assert.deepEqual(stream.gameRemoval(id),{square:[0,0],rule:0});
      stream.step({x:20000,z:20000,sight:128});
      assert.equal(stream.counters().live,0);
    }
    stream.dispose();
    await rules.restoreChanges(original,reader);
    assert.deepEqual(check(),present);
    console.log(`Placement #${id}: [solids, camera, shadows] ${present} -> ${missing}. Portable checkpoint, 20 returns and undo passed.`);
  }

  // Damaged input is refused with words.
  const bad=index.slice(),digit=bad.lastIndexOf(32)-1;   // the end of the last hash
  bad[digit]=bad[digit]===48?49:48;
  const other=new Rules(rules.e);
  assert.throws(()=>other.open(bad.slice(0,-1)),/line \d+: /);
  other.open(bad,16);
  const last=info.regions-1;
  for(let i=0;i<9&&other.counters().live===0;i++)for(const [kind,at,cell] of other.step({...all,all:false,x:rules.rows[last].rx*128,z:rules.rows[last].rz*128})){
    if(kind===LOAD)other.arrive(at);
    if(kind===PLACE&&at===last){assert.match(other.reason(other.place(at,cell,files[at])),/hash/i);i=9;}
  }
  assert.equal(other.step({x:NaN,z:0}),null);
  assert.match(other.problem,/position/);
  const untouched=other.counters();
  for(const vx of [NaN,Infinity,-1000.1]){
    assert.equal(other.step({x:0,z:0,vx}),null);
    assert.match(other.problem,/velocity/);
  }
  assert.equal(other.step({x:0,z:0,sight:1e9}),null);
  assert.match(other.problem,/sight/);
  assert.deepEqual(other.counters(),untouched);
  assert.equal(other.tourSeconds(),6);
  assert(other.step({x:0,z:0,vx:-1000,vz:1000}));
  assert.equal(other.problem,'');
  other.dispose();

  // Models use the native importer and its levels of detail.
  const manifest=JSON.parse(readFileSync(join(world,'parallax.json'),'utf8'));
  const cottage=new Uint8Array(readFileSync(join(world,manifest.model)));
  const m=rules.model(0,cottage);
  assert.equal(m.paints.length,32);assert.equal(m.images.length,4);
  assert.deepEqual([...m.paints.subarray(15,18)],m.meshes.map(k=>k.indices.length));
  assert.equal(m.paints[11],0);
  assert(m.meshes[0].indices.length>m.meshes[1].indices.length&&m.meshes[1].indices.length>m.meshes[2].indices.length);
  for(const {vertices,indices} of m.meshes){let top=0;for(const i of indices)top=Math.max(top,i);assert(top<vertices.length/8);}
  assert.equal(m.images[0][0],0x89);
  assert.throws(()=>rules.model(5,cottage),/changed/);
  assert.throws(()=>rules.model(0,cottage.slice(0,900)),/not a supported/);

  // The export gives every region back byte for byte, from a few files.
  const web=join(temp,'web'),tool=join(root,'tools/regions.py');
  execFileSync('python3',['-I','-B',tool,'web',world,'--out',web],{stdio:'ignore'});
  const server=spawn('python3',['-I','-B',tool,'serve',web],{stdio:['ignore','pipe','inherit']});
  try{
    const url=await new Promise((done,fail)=>{server.stdout.once('data',d=>done(String(d).trim()));server.once('exit',fail);});
    const source=await WorldSource.open(url+'world/world.json');
    assert.deepEqual(source.index,index);
    source.bind(rules.rows);
    const sectors=Object.keys(source.manifest.sectors).length;
    const got=await Promise.all(files.map((_,row)=>source.region(row)));
    got.forEach((data,row)=>assert.deepEqual(new Uint8Array(data),files[row]));
    assert.equal(source.requests,2+sectors-1,'each sector is asked for once');
    // The last reader to leave stops the download, and a new one starts again.
    source.forget();
    const gone=source.region(0);source.cancel(0);
    await assert.rejects(gone,{name:'AbortError'});
    assert.deepEqual(new Uint8Array(await source.region(0)),files[0]);
    // Two readers share one download. One of them may leave.
    source.forget();
    const mate=source.places.findIndex((p,i)=>i&&p.sector===source.places[0].sector);
    const [first,second]=[source.region(0),source.region(mate)];
    source.cancel(0);
    assert.deepEqual(new Uint8Array(await second),files[mate]);await first;
    // The renderer can leave while physics still waits for this very row.
    source.forget();
    const drawing=source.region(0),simulation=source.region(0);
    source.cancel(0);
    assert.deepEqual(new Uint8Array(await simulation),files[0]);await drawing;
    await assert.rejects(source.bytes('../index.html'),/file name/);
    const entry=source.manifest.models[0];
    await assert.rejects(decodeModel(rules,0,new URL(entry.file,source.base).href,'0'.repeat(64)),/does not match/);
    source.manifest.sectors[source.places[0].sector]='missing.pxw';source.forget();
    await assert.rejects(source.region(0),/404/);
  }finally{server.kill();}

  // Nothing above keeps memory: the heap stops growing.
  for(let i=0;i<20;i++)rules.model(0,cottage);
  const before=rules.e.memory.buffer.byteLength;
  for(let i=0;i<200;i++)rules.model(0,cottage);
  assert.equal(rules.e.memory.buffer.byteLength,before);
  rules.dispose();
  console.log(`Region rules: ${info.regions} regions, ${info.placements} placements, native parity ${native.join(' ')}`);
}finally{rmSync(temp,{recursive:true,force:true});}
