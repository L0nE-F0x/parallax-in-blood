// node browser/play/checks/gputime.mjs
// Fake queries, clock and submissions exercise the real Play render path.
import assert from 'node:assert/strict';
import {playDevice} from '../gputime.js';
import {SceneStage} from '../stage.js';
import {WebGPUStage} from '../webgpu.js';

globalThis.GPUBufferUsage={QUERY_RESOLVE:1,COPY_SRC:2,COPY_DST:4,MAP_READ:8};
globalThis.GPUMapMode={READ:1};
let now=0,clockReads=0;
Object.defineProperty(globalThis,'performance',{value:{now(){clockReads++;return now;}}});

const feature='timestamp-query';
function fake({capable=true,deny=false,throwAt=-1,invalid=false}={}){
  const resources=[],scopes=[],requested=[],jobs=[],commands=[];
  const features=new Set(capable?[feature]:[]);
  function resource(obj){
    if(resources.length===throwAt)throw Error('Storage exhausted');
    obj.destroy=()=>{assert.ok(!obj.destroyed);obj.destroyed=true;};
    resources.push(obj);return obj;
  }
  const device={
    features,
    pushErrorScope:type=>scopes.push(type),
    popErrorScope:async()=>scopes.pop()==='validation'&&invalid?Error('invalid'):null,
    createQuerySet(spec){
      assert.deepEqual(spec,{type:'timestamp',count:18});
      return resource(spec);
    },
    createBuffer({size,usage}){
      assert.equal(size,144);
      if(usage===3)return resource({size});
      assert.equal(usage,12);
      return resource({
        size,
        mapAsync(mode,offset,size){
          assert.equal(mode,1);assert.equal(offset,0);
          assert.equal(size,this.sizeRead);
          assert.ok(!this.busy&&!this.destroyed);this.busy=true;
          return new Promise((resolve,reject)=>jobs.push({
            finish:ns=>{
              this.data=new BigUint64Array(ns.map(n=>2n**60n+BigInt(n)));
              assert.equal(this.data.byteLength,size);
              resolve();
            },
            reject:()=>{this.busy=false;reject(Error('cancelled'));}
          }));
        },
        getMappedRange(offset,size){
          assert.ok(this.busy&&!this.destroyed);
          assert.equal(size,this.data.byteLength);assert.equal(offset,0);
          return this.data.buffer;
        },
        unmap(){assert.ok(this.busy);this.busy=false;}
      });
    },
    createCommandEncoder(){
      const phases=[];
      function pass({timestampWrites}){
        if(timestampWrites){
          const {querySet,beginningOfPassWriteIndex:a,endOfPassWriteIndex:b}=timestampWrites;
          assert.equal(a,phases.length*2);assert.equal(b,a+1);
          assert.ok(!querySet.destroyed&&b<querySet.count);
          phases.push(querySet);
        }
        return {setBindGroup(){},setPipeline(){},draw(){},end(){}};
      }
      return {
        clearBuffer(){},
        beginRenderPass:pass,beginComputePass:pass,
        resolveQuerySet(q,first,count,out,offset){
          assert.equal(first,0);assert.equal(offset,0);assert.equal(count,phases.length*2);
          assert.ok(phases.every(value=>value===q));
          this.result=out;
        },
        copyBufferToBuffer(from,at,to,dest,size){
          assert.equal(from,this.result);assert.equal(at,0);assert.equal(dest,0);
          assert.equal(size,phases.length*16);assert.ok(size<=to.size&&!to.busy);
          to.sizeRead=size;
        },
        finish(){return phases.length;}
      };
    },
    queue:{writeBuffer(){},submit:n=>commands.push(...n)}
  };
  const adapter={features,async requestDevice(spec){
    requested.push(spec);
    if(deny)throw Error('Request failed');
    return device;
  }};
  return {adapter,requested,scopes,resources,jobs,commands};
}

const collect=gl=>WebGPUStage.prototype.collectProfile.call({gl});
function scene(gpu,presentation='bitmap'){
  const stage=new SceneStage({width:640,height:360});
  stage.gl={...gpu,presentation,pipelines:{},sceneGroup:{},context:{
    getCurrentTexture:()=>({createView(){}}),
    present(){now+=1.25;}
  }};
  stage.uniform=WebGPUStage.frameData();
  stage.targets=stage.drawModels=()=>{};
  stage.groundMesh=[4,1];
  return (tick,epoch=1,regions=false,effects=false)=>{
    stage.effectTick=tick;
    stage.effectEpoch=epoch;
    stage.lastLand=stage.land=regions?{
      stats:{draws:1,triangles:1},count:{},land:new Float32Array(4),
      castGPU(enc,v,p,frame,sample){
        if(effects)enc.beginComputePass({timestampWrites:sample?.stamp('shadowVisibility')}).end();
        enc.beginRenderPass({timestampWrites:sample?.stamp('land')}).end();
      },paintGPU(){},
      projector:effects?{encode(enc,sample){enc.beginComputePass({timestampWrites:sample?.stamp('visibility')}).end();return 0;}}:null
    }:null;
    stage.extras=effects?{
      step(enc){enc.clearBuffer({});enc.beginComputePass({}).end();},draw(){},stats:{draws:0,triangles:0}
    }:null;
    return WebGPUStage.prototype.render.call(stage).profile;
  };
}

// Disabled play requests no optional feature, reads no clock and allocates
// no timestamp resources. A non-boolean cannot silently enable profiling.
for(const option of [undefined,false,'true']){
  const f=fake();
  const gpu=await playDevice(()=>f.adapter,option);
  assert.equal(gpu.timer,null);
  assert.equal(scene(gpu)(0),undefined);
  assert.deepEqual(f.requested,[undefined]);
  assert.deepEqual(f.commands,[0]);assert.equal(f.resources.length,0);
  assert.equal(clockReads,0);
  assert.deepEqual(collect(gpu),[]);
}
await assert.rejects(playDevice(()=>null,true),/No WebGPU adapter/);
{
  // The first adapter may be void when its device is asked for. A second failure counts.
  const device={},bad={async requestDevice(){throw Error('void');}},good={async requestDevice(){return device;}};
  let list=[bad,good];
  const got=await playDevice(()=>list.shift());
  assert.equal(got.adapter,good);assert.equal(got.device,device);assert.equal(got.timer,null);
  list=[bad,bad,good];
  await assert.rejects(playDevice(()=>list.shift()),/void/);
}
for(const options of [{capable:false},{throwAt:4},{invalid:true}]){
  const f=fake(options),gpu=await playDevice(()=>f.adapter,true);
  assert.equal(f.scopes.length,0);
  assert.ok(f.resources.every(r=>r.destroyed));
  const s=scene(gpu)(1);
  assert.equal(s.supported,false);assert.ok(s.reason);
  assert.deepEqual(collect(gpu),[]);
  assert.equal(s.bitmapPresentCpuMs,1.25);assert.equal(s.last,null);
  assert.deepEqual(f.commands,[0]);
  assert.equal(f.requested[0]?.requiredFeatures[0],options.capable===false?undefined:feature);
  gpu.timer.dispose();
}
{
  const failed=fake({deny:true}),plain=fake();
  const adapters=[failed.adapter,plain.adapter];
  const gpu=await playDevice(()=>adapters.shift(),true);
  assert.deepEqual(failed.requested,[{requiredFeatures:[feature]}]);
  assert.deepEqual(plain.requested,[undefined]);
  assert.equal(gpu.adapter,plain.adapter);
  assert.equal(scene(gpu,'readback')(4).bitmapPresentCpuMs,null);
  assert.equal(gpu.timer.stats.supported,false);
}

const f=fake(),gpu=await playDevice(()=>f.adapter,true);
const draw=scene(gpu),s=gpu.timer.stats;
assert.equal(s.supported,true);
assert.equal(f.resources.length,9);
const first=draw(7);
draw(8,1,true,true);
draw(9,1,true,false);
const saturated=draw(10,1,false,true);
assert.equal(saturated.pending,3);assert.equal(saturated.skipped,1);
assert.deepEqual(f.commands,[2,6,3,0]);
assert.equal(f.jobs.length,3);
assert.equal(saturated.renderId,4);
assert.equal(saturated.bitmapPresentCpuMs,1.25);
assert.equal(saturated.last,null);
// Simulate an out-of-order completion with an overlapping pass and a
// quantized zero interval. The span is independent of the sum of the parts.
f.jobs[1].finish([0,50000,50000,300000,300000,380000,380000,380000,300000,900000,800000,2000001]);
await Promise.resolve();
assert.deepEqual(s.last,{renderId:2,tick:8,epoch:1,shadowVisibilityMs:.05,landMs:.25,visibilityMs:.08,effectsMs:0,shadowMs:.6,lampsMs:null,nearMs:null,gatherMs:null,mainMs:1.200001,sceneMs:2.000001});
assert.equal(first.last,null);
f.jobs[0].finish([0,1,2,3]);
await Promise.resolve();
assert.equal(s.last.renderId,2);assert.equal(s.stale,0);
assert.deepEqual(collect(gpu).map(item=>item.renderId),[2,1]);
assert.deepEqual(collect(gpu),[]);
assert.equal(s.completed,2);
assert.equal(draw(11).last.renderId,2);
assert.equal(draw(12,2).last,null);
f.jobs[2].finish([0,1,2,3,4,5]);
f.jobs[3].reject();
f.jobs[4].finish([0,1,2,1]);
await Promise.resolve();
assert.equal(s.stale,1);assert.equal(s.rejected,2);
assert.deepEqual(collect(gpu),[]);
assert.equal(s.pending,0);assert.equal(s.last,null);
draw(13,2);
f.jobs[5].finish([0,1,2,3000000]);
await Promise.resolve();
assert.equal(s.completed,3);assert.equal(s.last.sceneMs,3);
assert.equal(s.last.effectsMs,null);assert.equal(s.last.landMs,null);
draw(14,2);
assert.equal(draw(7,2).last,null);
f.jobs[6].finish([0,1,2,3]);
await Promise.resolve();
assert.equal(s.stale,2);
assert.deepEqual(collect(gpu),[]);
draw(8,2);
assert.equal(s.pending,2);
gpu.timer.dispose();gpu.timer.dispose();
assert.ok(f.resources.every(r=>r.destroyed));
f.jobs[7].reject();
f.jobs[8].finish([0,1,2,3]);
await Promise.resolve();
assert.equal(s.pending,0);assert.equal(s.last,null);assert.equal(s.rejected,2);
assert.equal(s.completed,3);assert.equal(s.supported,false);
assert.deepEqual(collect(gpu),[]);

// No extra draw, presentation or clock read is necessary to harvest the final
// frame. Leaving profiling on without a consumer retains just eight samples.
{
  const f=fake(),gpu=await playDevice(()=>f.adapter,true),draw=scene(gpu);
  async function complete(tick,epoch){
    const frame=draw(tick,epoch);
    f.jobs.at(-1).finish([0,1,2,3]);
    await Promise.resolve();
    return frame.renderId;
  }
  const final=await complete(2,1);
  assert.deepEqual(collect(gpu).map(item=>item.renderId),[final]);
  assert.equal(f.commands.length,1);
  for(let tick=3;tick<=14;tick++)await complete(tick,1);
  assert.deepEqual(collect(gpu).map(item=>item.tick),[7,8,9,10,11,12,13,14]);
  await complete(15,1);
  await complete(16,2);
  assert.deepEqual(collect(gpu).map(item=>item.tick),[16]);
  await complete(17,2);
  gpu.timer.dispose();
  assert.deepEqual(collect(gpu),[]);
}
console.log('Play GPU timing passed feature selection, partial setup, phase attribution, saturation, bounded sample collection, stale and invalid results, rejection, recovery and disposal.');
