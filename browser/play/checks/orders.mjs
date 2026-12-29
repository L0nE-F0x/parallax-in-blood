// Agents compare pictures, so a seek must give the same one however it is
// reached. This runs the real View against a graphics context that does
// nothing and compares every buffer it would send. No browser, no GPU.
// usage: node browser/play/checks/orders.mjs   (needs bin/play: make bin/play)
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {game,levels} from './demo.mjs';
import {sample,samples} from './samples.mjs';
import {initPlay,PLAYING,WON} from '../host.js';
import {moment,Run} from '../levels.js';
import {player,readPlan,readRun} from '../plan.js';
import {View} from '../view.js';

let maxSide=16;
const answers={getError:'NO_ERROR',isContextLost:false,checkFramebufferStatus:'FRAMEBUFFER_COMPLETE',getShaderParameter:true,getUniformBlockIndex:0,getExtension:null};
const gl=new Proxy({},{get(_,key){
  if(typeof key!=='string')return undefined;
  if(/^[A-Z0-9_]+$/.test(key))return key;
  if(key==='getProgramParameter')return (_,name)=>name==='LINK_STATUS'?true:0;
  if(key==='getParameter')return name=>name==='MAX_TEXTURE_SIZE'?maxSide:16;
  if(key in answers)return ()=>answers[key];
  return key.startsWith('create')?()=>({}):()=>undefined;
}});
// Only the size of an image is checked, so read it from the header.
globalThis.createImageBitmap=async blob=>{
  const d=new DataView(await blob.arrayBuffer());let width=1,height=1;
  if(d.getUint32(0)===0x89504e47){width=d.getUint32(16);height=d.getUint32(20);}
  else for(let at=2;at<d.byteLength;at+=2+d.getUint16(at+2)){
    const mark=d.getUint8(at+1);
    if(mark>=0xc0&&mark<=0xcf&&![0xc4,0xc8,0xcc].includes(mark)){height=d.getUint16(at+5);width=d.getUint16(at+7);break;}
  }
  return {width,height,close(){}};
};
const load=async uri=>{const d=Buffer.from(uri.slice(uri.indexOf(',')+1),'base64');return {ok:true,arrayBuffer:async()=>d.buffer.slice(d.byteOffset,d.byteOffset+d.length)};};
const hash=a=>{let x=2166136261;for(const v of new Uint8Array(a.buffer,a.byteOffset,a.byteLength))x=Math.imul(x^v,16777619);return (x>>>0).toString(16);};
const wasm=readFileSync(new URL('../play.wasm',import.meta.url)),TICK=1/120;
const walk=[{ticks:120,z:-100},{ticks:60,x:80,z:-60,dash:true},{ticks:400,x:-100,z:-20},{ticks:600,x:60,z:-100}];

// The same steps as seek() in main.js.
async function pictures(name,seed,steps,order){
  const {payload,project}=name==='trail'?levels(wasm):samples.includes(name)?sample(name,wasm):game(name,wasm);
  const run=new Run(initPlay(wasm),payload,seed),g=run.game,parts=run.several?readRun({levels:steps,seed},run.count).parts:[readPlan({steps,seed})];
  const controls=parts.map(player),out={};
  const v=await View.open({width:0,height:0,getContext:()=>gl},project,g,{load,keep:true});
  v.aspect=960/540;v.stage.resize(960,540,1);
  let fresh=false,stage=1;
  const arrive=()=>{
    if(stage===run.at.level)v.reset();else v.level(project.levels[(stage=run.at.level)-1]);
    v.settings=g.settings;
  };
  const play=()=>{v.enter('play',true);v.blend=1;};
  const forward=to=>{
    const i=run.at.level-1;
    while(g.tick<to&&g.tick<parts[i].ticks&&g.status===PLAYING){
      const c=controls[i](g.tick);
      g.advance(c.x,c.z,c.buttons);g.settle(true);if(g.learn())v.settings=g.settings;v.advance(TICK);g.eventCount=0;
    }
  };
  const next=()=>{forward(Infinity);assert.equal(g.status,WON);run.next();arrive();play();};
  for(const at of order){
    const to=run.several?moment(at,run.count):Number.isInteger(at)?{level:1,tick:at}:{},ends=at==='end'||!!to.card;
    if(at==='title'||!fresh||to.level<run.at.level||to.level===run.at.level&&to.tick<g.tick){run.start(seed);arrive();}
    fresh=at!=='title'&&!ends;
    if(at==='title'){v.enter('menu',true);for(let i=0;i<120;i++)v.advance(TICK);}
    else{
      play();
      while(run.at.level<(to.level??run.count))next();
      forward(to.tick??Infinity);
      if(ends&&g.status!==PLAYING){v.enter(g.status===WON?'won':'lost');for(let i=0;i<130;i++)v.advance(TICK);}
    }
    g.settle(true);v.draw();
    const s=v.stage,sent={digest:g.digest(),frame:hash(s.frame),sky:hash(s.frame.subarray(36,68)),basis:hash(s.basis),weather:hash(s.weather)+hash(s.weatherInk)};
    sent.party=String(v.party[0]);
    v.models.forEach(({batch},i)=>{sent['model '+i]=batch.count+':'+hash(batch.data.subarray(0,batch.count*21));});
    for(const k of ['decals','sprites'])sent[k]=s[k].count+':'+hash(s[k].data.subarray(0,s[k].count*12));
    // Rows of the palette that no object uses keep old numbers. Nobody reads them.
    if(s.palette)for(const [id,{row}] of v.cast.list){const n=v.cast.joints*12;sent['pose of '+id]=row+':'+hash(s.palette.data.subarray(row*n,row*n+n));}
    out[at]=sent;
  }
  return out;
}

// The pack has a real 256 x 128 image. Keep the two failure paths
// separate from normal seek comparisons, including a failed GPU upload.
await assert.rejects(pictures('pack',2,walk,[0]),/outside this device's limits/);
maxSide=4096;
answers.getError='OUT_OF_MEMORY';
await assert.rejects(pictures('pack',2,walk,[0]),/WebGL error OUT_OF_MEMORY loading/);
answers.getError='NO_ERROR';

for(const [name,seed] of [['meadow',1],['rich',7],['cliff',3],['pack',2]]){
  const steps=name==='cliff'?walk.map(s=>({...s,jump:true,x:100})):walk;
  const first=await pictures(name,seed,steps,['title',0,1,150,400,99999,'end']);
  assert.notDeepEqual(first[150],first[400],name+' stands still');
  for(const order of [[400,'end',150,'title',1,99999,0],['end',150,0],[150],['title',150,150,149,150]]){
    const other=await pictures(name,seed,steps,order);
    for(const at of Object.keys(other))if(first[at])assert.deepEqual(other[at],first[at],name+' at '+at+' in the order '+order.join());
  }
}
// Levels: whatever was on screen before, a moment looks the same.
{
  const steps=Array(3).fill({steps:[{ticks:900,z:-100}]}),all=['title','1-60','1-card','2-0','2-100','2-card','3-90','end'];
  const first=await pictures('trail',5,steps,all);
  assert.notEqual(first['2-0'].sky,first['1-60'].sky,'both levels have the same sky');
  assert.equal(new Set(['1-card','2-card','end'].map(at=>first[at].party)).size,3,'confetti in the colour of another level');
  for(const order of [['3-90','1-60','2-100'],['end','2-0','title','1-card'],['2-card','2-card','2-0','2-100','2-0'],['2-100']]){
    const other=await pictures('trail',5,steps,order);
    for(const at of Object.keys(other))assert.deepEqual(other[at],first[at],'trail at '+at+' in the order '+order.join());
  }
}
console.log('PASS no buffer of the view depends on the way to a tick');
