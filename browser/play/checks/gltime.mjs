// node browser/play/checks/gltime.mjs
// Drive Stage without a GPU. All timestamps and query availability are synthetic.
import assert from 'node:assert/strict';
import {Stage,ROW,INK} from '../stage.js';

function mock(mode='normal'){
  const timer={TIME_ELAPSED_EXT:1,GPU_DISJOINT_EXT:2};
  const gl={
    mode,queries:[],reads:0,extensionChecks:0,events:[],active:null,lost:false,disjoint:false,
    getExtension(name){
      if(name!=='EXT_disjoint_timer_query_webgl2')return null;
      this.extensionChecks++;
      return this.mode==='missing'?null:timer;
    },
    getParameter(key){return key===timer.GPU_DISJOINT_EXT?this.disjoint:4;},
    getShaderParameter:()=>true,
    getProgramParameter:(_,key)=>key==='ACTIVE_UNIFORMS'?0:true,
    checkFramebufferStatus:()=>'FRAMEBUFFER_COMPLETE',
    isContextLost(){return this.lost;},
    createQuery(){
      if(this.mode==='no slots')return null;
      const q={};this.queries.push(q);return q;
    },
    deleteQuery(q){assert(!q.deleted);q.deleted=true;},
    beginQuery(key,q){
      assert.equal(key,timer.TIME_ELAPSED_EXT);assert(!q.deleted&&!this.active);
      this.active=q;q.ready=false;this.events.push('begin');
    },
    endQuery(key){
      assert.equal(key,timer.TIME_ELAPSED_EXT);assert(this.active);
      this.active=null;this.events.push('end');
    },
    getQueryParameter(q,key){
      assert(!q.deleted&&q!==this.active);
      if(key==='QUERY_RESULT_AVAILABLE')return q.ready;
      assert.equal(key,'QUERY_RESULT');assert(q.ready&&!this.disjoint);
      this.reads++;return q.result;
    },
    clear(){this.events.push('clear');},
    blitFramebuffer(){this.events.push('blit');},
    finish(){assert.fail('Synchronous GPU wait');}
  };
  return new Proxy(gl,{get:(obj,key)=>key in obj?obj[key]:/^[A-Z_0-9]+$/.test(key)?key:()=>({})});
}
const canvas=gl=>({width:16,height:16,getContext:()=>gl});
const complete=(gl,i,result)=>Object.assign(gl.queries[i],{ready:true,result});

function check(){
  const plain=mock();
  const cast={limit:5,top:3,list:new Map([[1,0],[2,2]]),joints:4,dirty:true,
    fill(){this.dirty=false;return this.top;},height:5,fillSheets(){}};
  const game=new Stage(canvas(plain),{cast});
  game.batches.push({count:2,gpu:{parts:[],buffer:{}},data:new Float32Array(10*ROW)});
  game.decals.count=2;game.sprites.count=4;
  game.wake=new Float32Array(64);game.floor.u['wake[0]']={};
  const stats=game.render(),base=game.frame.byteLength+(2*ROW+6*INK)*4;
  assert.equal(stats.upload,base+game.wake.byteLength+3*4*12*4);
  assert.equal(stats.skinned,2);
  assert.equal(game.render().upload,base+game.wake.byteLength);
  assert.deepEqual(game.collectProfile(),[]);
  assert(!('profile' in stats));assert.equal(plain.extensionChecks,0);assert.equal(clock,0);
  game.land={count:{live:9,placements:420},stats:{bytes:1032,visible:40},
    cast(){this.stats.draws=2;this.stats.triangles=22;},bind(){},
    paint(){this.stats.draws+=3;this.stats.triangles+=31;}};
  game.render();
  assert.deepEqual([stats.scenery,stats.regions,stats.placements,stats.regionBytes],[40,9,420,1032]);
  assert.deepEqual([stats.upload,stats.shadowCalls,stats.triangles,stats.calls],[base,2,31,7]);
  game.land=null;game.render();
  assert.deepEqual([stats.scenery,stats.regions,stats.placements,stats.regionBytes],[0,0,0,0]);
  for(const mode of ['missing','no slots']){
    const gl=mock(mode),p=new Stage(canvas(gl),{profile:true}).render().profile;
    assert(!p.supported&&p.reason);assert.equal(p.last,null);assert.equal(p.pending,0);
    assert.equal(p.blitSubmitCpuMs,.25);assert.equal(p.bitmapPresentCpuMs,null);
  }

  const gl=mock(),screen=canvas(gl),stage=new Stage(screen,{profile:true});
  stage.effectTick=55;stage.effectEpoch=2;
  const p=stage.render().profile;
  assert.deepEqual(gl.events,['begin','clear','clear','blit','end']);
  assert.equal(p.pending,1);assert.equal(p.last,null);
  stage.effectTick=77;
  for(let n=0;n<10;n++)stage.render();
  assert.equal(p.pending,4);assert.equal(gl.queries.length,4);assert.equal(p.skipped,7);assert.equal(gl.reads,0);
  complete(gl,0,1250000);stage.render();
  assert.deepEqual(p.last,{renderId:1,tick:55,epoch:2,sceneMs:1.25,landMs:null,effectsMs:null,shadowMs:null,mainMs:null});
  complete(gl,1,0);stage.render();assert.equal(p.last.sceneMs,0);
  complete(gl,2,1000);stage.effectEpoch++;stage.render();
  assert.equal(p.stale,1);assert.equal(p.last,null);assert.equal(gl.reads,2);
  assert.deepEqual(stage.collectProfile(),[]);
  complete(gl,3,2000);gl.disjoint=true;stage.render();
  assert.equal(p.pending,0);assert.equal(p.rejected,4);assert.equal(gl.reads,2);
  gl.disjoint=false;stage.render();assert.equal(p.pending,1);
  gl.lost=true;assert.equal(stage.render(),null);assert.equal(p.pending,0);assert(!p.supported);
  const next=mock();screen.getContext=()=>next;stage.restore();
  assert(p.supported);assert.equal(p.last,null);stage.render();
  complete(next,0,NaN);stage.render();assert.equal(p.last,null);
  complete(next,1,500000);stage.render();assert.equal(p.last.sceneMs,.5);
  stage.land={cast(){throw Error('test fault');}};
  assert.throws(()=>stage.render(),/test fault/);assert.equal(next.active,null);
  stage.dispose();assert(next.queries.every(q=>q.deleted));
}

function collect(){
  const gl=mock(),stage=new Stage(canvas(gl),{profile:true});
  const p=stage.render().profile;
  assert.deepEqual(stage.collectProfile(),[]);
  complete(gl,0,250000);
  const [only]=stage.collectProfile();
  assert.equal(only.renderId,1);assert.equal(only.sceneMs,.25);
  assert.deepEqual(stage.collectProfile(),[]);assert.deepEqual(p.last,only);
  assert.equal(p.pending,0);assert.equal(p.renderId,1);
  for(let n=0;n<4;n++)stage.render();
  for(let n=0;n<4;n++)complete(gl,n,300000);
  assert.deepEqual(stage.collectProfile().map(x=>x.renderId),[2,3,4,5]);
  // An observer may be absent for an arbitrary number of frames.
  for(let id=6;id<=17;id++){stage.render();complete(gl,(id-1)%4,id*1000);}
  assert.deepEqual(stage.collectProfile().map(x=>x.renderId),[10,11,12,13,14,15,16,17]);
  assert.equal(p.completed,17);assert.equal(p.last.renderId,17);
  stage.render();complete(gl,1,100000);gl.disjoint=true;
  assert.deepEqual(stage.collectProfile(),[]);assert.equal(p.rejected,1);assert.equal(p.last,null);
  gl.disjoint=false;stage.render();gl.lost=true;
  assert.deepEqual(stage.collectProfile(),[]);assert(!p.supported);assert.equal(p.pending,0);
}

const real=globalThis.performance;
let clock=0;
try{
  globalThis.performance={now:()=>clock+=.25};
  check();collect();
  console.log('WebGL stage accounting and asynchronous timer lifecycle passed with a simulated context.');
}finally{globalThis.performance=real;}
