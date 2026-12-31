// node browser/play/checks/rows.mjs
// The same cases as play_extras_tests.blood, for the browser's reader.
import assert from 'node:assert/strict';
import {EXTRA,EXTRAS,Rows} from '../rows.js';
import {Batch,ROW} from '../stage.js';
import {Cast} from '../../skin/cast.js';

const table=(tick,...ids)=>({tick,count:ids.length,id:Uint32Array.from(ids)});
const row=(x,q,like,own)=>[x,.5,-2,...q,1,like,own,0,0],still=[0,0,0,1],r=Math.SQRT1_2;
const take=(rows,t,...list)=>rows.take(Float32Array.from(list.flat()),list.length,t);

{
  const rows=new Rows(),t=table(1,7,8,1073741830);
  take(rows,t,row(0,still,8,8),row(1,still,-3,-3),row(2,still,7,500),row(3,still,99,501));
  assert.deepEqual([rows.own(0),rows.own(1),rows.own(2)],[-1,0,1]);
  assert.deepEqual([...rows.like.subarray(0,4)],[-1,-1,0,-1]);
  assert.equal(rows.count,4);assert.equal(rows.id(2),500);assert.equal(rows.id(1),0);
}
{
  const rows=new Rows();
  take(rows,table(1,7),row(1,still,7,500));take(rows,table(2,7),row(2,[0,0,-r,-r],7,500));
  const p=rows.pose(0,.5);
  assert.equal(p.x,1.5);assert(Math.abs(Math.abs(p.qz)-Math.sin(Math.PI/8))<1e-6);
  assert(Math.abs(Math.hypot(p.qx,p.qy,p.qz,p.qw)-1)<1e-6);
  take(rows,table(3,7),row(5,still,7,500));assert.equal(rows.pose(0,.5).x,5);
  take(rows,table(4,7),row(5.5,still,7,501));assert.equal(rows.pose(0,.5).x,5.5);
  // A seek or a restart is not one tick later.
  take(rows,table(9,7),row(5.6,still,7,501));assert(Math.abs(rows.pose(0,.5).x-5.6)<1e-6);
  // An object keeps its motion when a row before it goes away.
  take(rows,table(10,7,8),row(0,still,7,7),row(1,still,8,8));take(rows,table(11,7,8),row(2,still,8,8));
  assert.equal(rows.pose(rows.own(1),.5,1).x,1.5);
}
{
  const rows=new Rows(),all=new Float32Array(EXTRA*EXTRAS);
  for(let i=0;i<EXTRAS;i++)all.set(row(i,still,7,1000+i),i*EXTRA);
  rows.take(all,EXTRAS,table(1,7));
  assert.equal(rows.count,EXTRAS);assert.equal(rows.pose(EXTRAS-1,0).x,EXTRAS-1);
  const batch=new Batch([],150);batch.ids=new Uint32Array(300);batch.data[ROW*150-1]=3;
  while(batch.capacity<EXTRAS+128)batch.grow();
  assert.equal(batch.data.length,batch.capacity*ROW);assert.equal(batch.data[ROW*150-1],3);assert.equal(batch.ids.length,batch.capacity*2);
}
{
  // One resting pose serves all rows of a model and outlives the objects.
  const take=()=>({ticks:120,steps:1,first:0,mode:0,stride:1}),rig={joints:1,takes:Array.from({length:9},take),frames:new Float32Array(24).fill(1)};
  const cast=new Cast(3).add(2,rig),at=cast.rest(2);
  cast.pose(2,40,0,0,0,1);cast.end();cast.end();
  assert.equal(cast.rest(2),at);assert.equal(cast.list.size,1);assert.equal(cast.row(40),-1);
}
{
  // As in play_extras_tests.blood: a figure changes its gait and turns back the same way.
  const rows=new Rows(),asked=[],cast={rest:()=>7,gait:(...v)=>(asked.push(v),9)},person=(gait,far,id=-4000001)=>[0,0,0,...still,1,7,id,gait,far];
  let tick=0;const go=(gait,far,id)=>take(rows,table(++tick,7),person(gait,far,id));
  go(1,0);
  for(let i=0;i<6;i++)go(2,i*.01);
  assert.equal(rows.figure(0,.5,cast,2,2),9);
  assert.deepEqual(asked[0].slice(0,4),[2,2,1,5/18]);assert(Math.abs(asked[0][4]-.0225)<1e-6);assert.equal(asked[0][6],6.5);
  go(1,.05);rows.figure(0,0,cast,2,2);assert.deepEqual(asked[1].slice(1,4),[1,2,12/18]);
  go(2,.05,-4000002);rows.figure(0,0,cast,2,2);assert.deepEqual(asked[2].slice(1,4),[2,2,1]);
  go(0,0);assert.equal(rows.figure(0,0,cast,2,2),7);
}
console.log('rows: ok');
