// Unit checks for the browser player, on the real rules. No browser needed.
// usage: node browser/play/checks/test.mjs   (needs bin/play: make bin/play)
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {existsSync,mkdtempSync,readFileSync,readdirSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {ACTION,aim,CARRY,DASH,EVENT_NAMES,Game,initPlay,JUMP,PLAYING,readPayload,ROLES,SETTINGS,stand} from '../host.js';
import {format,hasher,pack,ripe,several,sha256,single,unpack,vault,verifyResume,verifyPair} from '../save.js';
import {moment,MOST,onward,outset,Run,split,total} from '../levels.js';
import {readSave,writeSave} from '../savefile.mjs';
import {player,readPlan,readRun} from '../plan.js';
import {Pace} from '../pace.js';
import {Effects,GLOW} from '../effects.js';
import {startTick,sample as motionSample,summarize} from '../motion.js';
import {offerLabel,offerWords} from '../shop.js';
import {countdown,finalHint,gainPosition,gateLabel,goalTally,goals,helpText,openingHint,records,result,streakBefore} from '../ui.js';
import {replay} from '../replay.mjs';
import {bind,encode,game,levels,names} from './demo.mjs';
import {sample,samples,series} from './samples.mjs';

const folder=join(dirname(fileURLToPath(import.meta.url)),'..'),root=join(folder,'../..');
const start=initPlay(readFileSync(join(folder,'play.wasm')));
let passed=0;
function test(name,fn){
  try{fn();passed++;console.log('ok    '+name);}
  catch(error){console.error('FAIL  '+name+'\n'+error.stack);process.exitCode=1;}
}
test('only trailing dots fade at the lens, even after recycling a particle slot',()=>{
  const fx=new Effects(),red=[1,.1,.2],eye=[0,1,0];
  const sample=(eye,calm=false)=>{
    const rows=[];
    fx.draw(null,{add(...row){rows.push(row);}},eye,calm);
    return rows.map(a=>[a[2],a[7],a[10]]);
  };
  fx.emit(0,1,.5,0,0,0,.01,1,1,red,1,GLOW);
  fx.emit(0,1,1,0,0,0,.2,1,1,red,1,GLOW);
  for(const z of [1.5,2.25,3])fx.trail(0,1,z,.4,red);
  fx.advance(.02);
  const state=fx.state;
  assert.deepEqual(sample(null),[[3,.5,0],[1,1,0],[1.5,.5,0],[2.25,.5,0]]);
  assert.deepEqual(sample(eye),[[3,.5,0],[1,1,0],[2.25,.25,0]]);
  assert.deepEqual(sample(eye,true),[[1,1,0]]);
  assert.equal(fx.state,state);
});

test('motion windows bound work and match delayed GPU samples to the original frame',()=>{
  assert.equal(startTick(480,240,480),0);
  for(const args of [[482,241,482],[1,1,10],[5,1,4],[10,0,10],[10,1.25,10],['10',5,10]])
    assert.throws(()=>startTick(...args));
  const rows=[2,4,6].map((tick,i)=>motionSample(tick,{profile:{renderId:i+8,epoch:2,supported:true}},null,
    {cpuMs:i?i+1:5,intervalMs:[null,34,16][i]}));
  const good={tick:4,renderId:9,epoch:2,sceneMs:0};
  const m=summarize(rows,[null,good,good,{...good,epoch:1,sceneMs:7},{...good,tick:2,sceneMs:5},
    {...good,renderId:11},{tick:6,renderId:10,epoch:2,sceneMs:1.25}]);
  assert.deepEqual(m.costs.sceneMs,{n:2,median:0,p95:1.25,p99:1.25,max:1.25});
  assert.equal(m.gpu.unmeasured,1);assert.equal(m.costs.mainMs,null);
  assert.equal(m.costs.intervalMs.n,2);assert.equal(m.over33ms,1);assert.equal(m.worstCpuTick,2);
  assert.equal(summarize(rows,[]).costs.sceneMs,null);
  assert.equal(summarize(rows,[]).gpu.slowest,null);
});

test('motion reports the original model and upload counts at the slowest measured GPU tick',()=>{
  const stats={profile:{renderId:11,epoch:3,supported:true},modelTriangles:700,fullTriangles:5000,modelCalls:6,upload:1440};
  const rows=[motionSample(2,stats,null,{cpuMs:.25})];
  // Renderer counters are reused and can change before a GPU result arrives.
  Object.assign(stats,{modelTriangles:900,modelCalls:8,upload:1800});
  stats.profile.renderId=12;
  rows.push(motionSample(4,stats,null,{cpuMs:3}));
  const first={tick:2,renderId:11,epoch:3,sceneMs:4.43291},last={tick:4,renderId:12,epoch:3,sceneMs:1.04};
  const m=summarize(rows,[last,{...last,epoch:2,sceneMs:20},first,{...first,tick:4,sceneMs:90}]);
  assert.deepEqual(m.gpu.slowest,{tick:2,sceneMs:4.4329,cpuMs:.25,triangles:700,full_triangles:5000,calls:6,stageBytes:1440});
  assert.deepEqual(m.models,{minTriangles:700,peakTriangles:900,peakCalls:8});
  assert.equal(m.gpu.slowest.sceneMs,m.costs.sceneMs.max);
  assert.equal(m.worstCpuTick,4);
  assert.equal(summarize(rows,[last,{...first,sceneMs:last.sceneMs}]).gpu.slowest.tick,2);
  assert.equal(summarize(rows,[{...first,sceneMs:0}]).gpu.slowest.sceneMs,0);
  assert.equal(summarize(rows,[{...last,sceneMs:NaN}]).gpu.slowest,null);
});

const scenes=new Map(names.map(n=>[n,game(n).payload]));
// Without the packer half of this file would test nothing and still pass.
if(!existsSync(join(root,'bin/play'))){console.error('FAIL  bin/play is missing. Build it with make bin/play.');process.exit(1);}
for(const n of samples)scenes.set(n,sample(n,Buffer.alloc(0)).payload);
const open=(name,from=start)=>new Game(from,scenes.get(name),1);
// The real module with one export replaced.
const patched=change=>()=>{const api=start();return {...api,...change(api)};};

test('inventory words are read by Blood and never alter a run',()=>{
  const game=open('meadow'),before=game.digest();
  const line='[D>=2?Light the fire|Find another log]';
  assert.equal(game.guidance(line),'Find another log');
  for(const item of ['','[Up]','[E>=2?A|B]','[A>=1?A|B|C]','[A>=1?A|B]x','[A>=1?A|é]','['+'A'.repeat(80)]){
    assert.equal(game.guidance(item),item);
  }
  assert.equal(game.digest(),before);
  const older=open('meadow',patched(()=>({px_guidance:undefined})));
  assert.equal(older.guidance(line),line);
  older.dispose();game.dispose();
});
test('an offer splits into a name and what it does, and says why it cannot be had',()=>{
  assert.deepEqual(offerLabel('Potion: heals one heart'),['Potion','heals one heart']);
  assert.deepEqual(offerLabel('Old map'),['Old map','']);
  assert.deepEqual(offerLabel('Key: for the gate: north'),['Key','for the gate: north']);
  assert.deepEqual(offerLabel(undefined),['','']);
  const goods=['Coins','B','C','D'],offer={number:4,slot:0,price:3,missing:2,state:1};
  assert.deepEqual(offerWords(offer,'Potion: heals',goods),['Potion','heals','3 Coins','Need 2 more']);
  assert.deepEqual(offerWords({...offer,state:2},'Potion',goods),['Potion','','Sold','']);
  assert.deepEqual(offerWords({...offer,state:3},'Potion',goods),['Potion','','3 Coins','No use now']);
  assert.deepEqual(offerWords({...offer,slot:-1,state:0},'',goods),['Offer 4','','Free','']);
  assert.deepEqual(offerWords({...offer,slot:-1,state:2},'Rest',goods),['Rest','','Chosen','']);
});
test('a game without offers has no shop and no bag, also with an older module',()=>{
  const game=open('meadow'),before=game.digest();
  assert.equal(game.shop,0);assert.equal(game.bag,false);assert.deepEqual(game.offers(0),[]);
  assert.equal(game.digest(),before);
  const older=open('meadow',patched(()=>({px_shop:undefined,px_bag:undefined,px_offer:undefined})));
  assert.equal(older.shop,0);assert.equal(older.bag,false);assert.deepEqual(older.offers(0),[]);
});
test('the menu is a single read from Blood with translated prices and no game changes',()=>{
  const rows=[{id:1,role:'player',model:'box',x:0,z:0,yaw:0,height:2},{id:2,role:'pickup',model:'box',x:9,z:9,yaw:0,height:1}];
  const file=encode({rows,settings:{win:2,time_limit:0},rules:[[1,0,0,35,0,4,0],[24,0,3,36,0,1,6],[33,0,0,6,0,5,7]]},['box'],[[5000,5000]]).bytes;
  const game=new Game(start,file,1),texts=Array(100).fill('');
  Object.assign(texts,{6:'Map: the long road',7:'Accept',37:'Coins',49:'English',56:'Peta: jalan jauh',87:'Koin',92:'Tas',93:'Tutup',96:'Gratis',97:'Kurang # lagi',99:'Indonesia'});
  for(let t=0;t<4;t++)game.advance(0,0,0);
  const before=game.digest(),a=game.choicePage(0,texts),b=game.choicePage(0,texts,true);
  assert.equal(a.heading,'Bag');assert.equal(a.other,'Indonesia');assert.equal(b.other,'English');
  assert.equal(b.purse,'Koin 4   B 0');assert.equal(b.heading,'Tas');assert.equal(b.close,'Tutup');
  assert.deepEqual(a.offers[0].words,['Map','the long road','3 Coins','']);
  assert.deepEqual(b.offers[0].words,['Peta','jalan jauh','3 Koin','']);
  assert.deepEqual(b.offers[1].words,['Accept','','Gratis','']);
  assert.deepEqual(b.offers.map(({words,...row})=>row),game.offers(0));
  assert.throws(()=>game.choicePage(0,['a\nb']),/invalid choice text/);
  assert.throws(()=>game.choicePage(0,['x'.repeat(41)]),/rejected/);
  assert.equal(game.digest(),before);assert.equal(game.pick(1),true);
  assert.equal(game.choicePage(0,texts,true).offers[0].words[3],'Kurang 2 lagi');
  const old=open('meadow',patched(()=>({px_choices:undefined})));
  assert.equal(old.choicePage(0,texts),null);
});
test('one choice is one tick with the offer and one without, and a plan takes the same way',()=>{
  const rows=[{id:1,role:'player',model:'box',x:0,z:0,yaw:0,height:2},{id:2,role:'pickup',model:'box',x:9,z:9,yaw:0,height:1}];
  // Four coins at the start, a potion for three in the bag and one free gift.
  const file=encode({rows,settings:{win:2,time_limit:0},rules:[[1,0,0,35,0,4,0],[24,0,3,36,0,1,6],[33,0,0,6,0,5,7]]},['box'],[[5000,5000]]).bytes;
  const game=new Game(start,file,1);
  while(game.tick<4)game.advance(0,0,0);
  assert.equal(game.bag,true);assert.equal(game.shop,0);
  const [potion,gift]=game.offers(0);
  assert.deepEqual([potion.number,potion.slot,potion.price,potion.state,potion.once],[1,0,3,0,false]);
  assert.deepEqual([gift.number,gift.slot,gift.state,gift.once],[2,-1,0,true]);
  assert.equal(game.pick(1),true);assert.equal(game.tick,6);
  assert.deepEqual([game.offers(0)[0].state,game.offers(0)[0].missing],[1,2]);
  assert.equal(game.pick(2),true);assert.equal(game.offers(0)[1].state,2);
  const plan={steps:[{ticks:4},{ticks:1,pick:1},{ticks:1},{ticks:1,pick:2},{ticks:1}]};
  assert.equal(replay(start,file,plan).report.digest,game.digest());
  // Snapping the drawing to the newest pose after picking cannot put
  // an extra simulation tick on the clock when play resumes.
  const checkpoint=game.save();
  for(const rate of [30,60,144]){
    const run=new Game(start,file,1);
    while(run.tick<4)run.advance(0,0,0);
    run.pick(1);run.pick(2);
    assert.equal(run.part,1);
    assert.deepEqual(run.save(),checkpoint);
    let steps=0;
    for(let frame=0;frame<rate;frame++){
      steps+=run.step(1/rate,0,0,0);
      assert.equal(steps,Math.floor((frame+1)*120/rate),'after a choice at '+rate+' Hz, frame '+(frame+1));
    }
    assert.equal(run.step(.7,0,0,0),30);
    assert.equal(run.tick,158);
    assert.equal(run.digest(),replay(start,file,{steps:[...plan.steps,{ticks:150}]}).report.digest);
    run.dispose();
  }
  for(const pick of [0,32,1.5,'1'])assert.throws(()=>readPlan({steps:[{ticks:1,pick}]}),/pick must be 1..31/);
});
test('title camera clears non-solid scenery in both layouts without changing gameplay',()=>{
  const rows=[{id:3,role:'player',model:'hero',x:0,z:0,height:2,yaw:0},
    {id:57,role:'scenery',model:'rail',x:3,z:2,height:1,yaw:0}];
  const payload=encode({rows,settings:{}},['hero','rail'],[[4500,3200],[50000,1200]]).bytes;
  const g=new Game(start,payload),old=new Game(patched(()=>({px_portrait:undefined})),payload);
  try{
    const first=g.digest(),p=g.portrait();
    assert.equal(p.blocker,57);assert.ok(p.before>0&&p.before<=72);assert.equal(p.remaining,0);assert.equal(p.after,0);
    assert.ok(p.lift>0||p.yaw!==0);
    for(const aspect of [.5,.95,1.78,2.4]){
      const a=[...g.titleCamera(p,aspect,-1)],b=g.titleCamera(p,aspect,1);
      assert.equal(a.length,6);assert.ok(a.every(Number.isFinite)&&b.every(Number.isFinite));
      assert.ok(a[0]<p.yaw&&p.yaw<b[0]);
      assert.equal(a[5],aspect<.95?44:38);assert.equal(a[2],b[2]);assert.ok(a[3]>a[4]);
    }
    assert.equal(g.digest(),first);assert.deepEqual(g.portrait(),p);
    assert.equal(old.portrait(),null);assert.equal(old.titleCamera(null,1.78,0),null);
    for(const game of [old,g])game.step(1/30,20,-70,0);
    assert.equal(g.digest(),old.digest());
  }finally{g.dispose();old.dispose();}
});

test('title camera handles every starter without advancing time or changing a save',()=>{
  for(const name of scenes.keys()){
    const g=open(name);
    try{
      const before=g.save(),p=g.portrait();
      assert.ok(p&&p.before<=72&&p.after<=72,name);
      assert.equal(!p.after,!p.remaining,name);assert.equal(!p.before,!p.blocker,name);
      assert.deepEqual(g.save(),before,name);assert.equal(g.tick,0,name);
    }finally{g.dispose();}
  }
});

test('optional points remain on the score tally after meeting the goal',()=>{
  assert.equal(goalTally(3,4,true),'3 / 4');
  assert.equal(goalTally(4,4,true),'4 / 4');
  assert.equal(goalTally(5,4,true),'5 / 4');
  assert.equal(goalTally(5,4,false),'4 / 4');
  assert.equal(goalTally(2147483646,1000000,true),'2,147,483,646 / 1,000,000');
});
test('names match play/schema.blood and PLAY.md',()=>{
  const text=readFileSync(join(root,'play/schema.blood'),'utf8');
  const list=name=>JSON.parse('['+text.match(new RegExp('pub const '+name+':[^=]+= \\[([^\\]]+)\\]'))[1]+']');
  assert.deepEqual(ROLES,list('ROLES'));
  assert.deepEqual(SETTINGS,list('SETTING_NAMES').filter(Boolean));
  const events=readFileSync(join(root,'PLAY.md'),'utf8').match(/^Event codes: (.+)$/m)[1];
  EVENT_NAMES.slice(1).forEach((n,i)=>n&&assert.match(events,new RegExp('\\b'+(i+1)+' '+n+'\\b')));
});
test('an exit explains real contact, keeps authored directions and opens on the last pickup',()=>{
  const rows=['player','goal','pickup','pickup'].map((role,i)=>({role,id:i+1,x:[0,0,3,6][i],z:0,height:1,yaw:0,model:'box'}));
  const payload=win=>encode({rows,settings:{win}},['box'],[[5000,5000]]).bytes;
  const old=new Game(patched(()=>({px_gate:undefined,px_guide:undefined})),payload(3)),g=new Game(start,payload(3));
  const label=()=>gateLabel(g,'Gems','Head north');
  assert.equal(old.guide,null);
  assert.equal(g.guide,3);
  assert.equal(label(),'');
  const advance=x=>{
    for(const game of [old,g])game.advance(x,0,0);
    assert.equal(old.gate,0);assert.equal(old.digest(),g.digest());
  };
  advance(0);
  assert.equal(label(),'Gate closed · 2 Gems left');
  assert.equal(gateLabel(g,''),'Gate closed · 0 of 2');
  for(let i=0;i<130&&!g.collected;i++)advance(100);
  assert.equal(label(),'Gate closed · 1 of 2');assert.equal(g.guide,4);
  for(let i=0;i<130&&!g.goalOpen;i++)advance(100);
  assert.equal(label(),'Gate open · Head north');assert.equal(g.guide,2);
  assert.equal(gateLabel(g,''),'Gate open');
  g.restart();assert.equal(label(),'');assert.equal(g.guide,3);
  const free=new Game(start,payload(2));
  assert.equal(free.gate,0);
  for(const game of [old,g,free])game.dispose();
});
test('rain is optional for old modules and bounded in every payload',()=>{
  const rain=value=>{
    const bytes=Uint8Array.from(scenes.get('meadow'));
    new DataView(bytes.buffer,bytes.byteOffset).setInt32(4*(6+SETTINGS.indexOf('rain')),value,true);
    return bytes;
  };
  for(const value of [-1,101])assert.throws(()=>readPayload(rain(value)),/rain/);
  const older=patched(({px_look,memory})=>({px_look:(at,n,s,l,e,sun,cloud)=>{
    const ok=px_look(at,n,s,l,e,sun,cloud);
    new Float32Array(memory.buffer,at,n)[59]=0;
    return ok;
  }}));
  const dry=new Game(older,rain(0),1),wet=new Game(start,rain(100),1);
  assert.equal(dry.look()[59],0);assert.equal(wet.look()[59],1);
  assert.equal(dry.digest(),wet.digest());
  dry.dispose();wet.dispose();
  assert.throws(()=>new Game(older,rain(40),1),/predates rain/);
  const carry=new Uint8Array(CARRY),run=new Game(older,rain(0),1,carry),before=run.digest();
  assert.throws(()=>run.enter(rain(40),carry),/predates rain/);
  assert.equal(run.restart().digest(),before);
  run.dispose();
});
test('only starter help follows touch input and the actions currently available',()=>{
  const words={how:'Press Space.',starterControls:true};
  const dash=[['#i-dash','Space','Dash']];
  assert.equal(helpText(words,false,0,dash),words.how);
  assert.equal(helpText(words,true,0,dash),'Drag the stick to move. Tap Dash.');
  assert.equal(helpText(words,true,2,[]),'Drag left or right to steer.');
  assert.equal(helpText({...words,starterControls:false},true,0,dash),words.how);
  assert.equal(helpText({goal:'Find the arch.'},true,0,dash),'Find the arch.');
});

test('an optional touch hint falls back to the unchanged keyboard line',()=>{
  const author={hint:'Use the arrows.',touchHint:'Drag to move.'};
  assert.equal(openingHint(author,true),'Drag to move.');
  assert.equal(openingHint(author,false),'Use the arrows.');
  assert.equal(openingHint({hint:'Jump!'},true),'Jump!');
  assert.equal(openingHint({hint:'Jump!',touchHint:''},true),'Jump!');
});
test('comparing plans checks both initial states and bounds tick evidence',()=>{
  const bytes=scenes.get('meadow'),plan=readPlan({steps:[{ticks:2}]}),sample=open('meadow');
  const first=sample.digest();
  sample.dispose();
  const check=(left,right)=>verifyPair(start,bytes,1,plan,plan,player(plan),player(plan),{left,right});
  assert.deepEqual(check(first,first),{through:0,first_input_tick:null,left_digest:first,right_digest:first});
  for(const bad of ['','9','a'.repeat(16*4098),'!'.repeat(16)])assert.throws(()=>check(bad,bad),/prefix/);
  assert.throws(()=>check(first,first+first),/prefix/);
  const changed=check('f'.repeat(16),first);
  assert.equal(changed.host_mismatch,'left');
  assert.equal(changed.through,0);
  assert.equal(stand(single(bytes).unpack(changed.snapshot)).tick,0);
  assert.deepEqual(check(first,first),{through:0,first_input_tick:null,left_digest:first,right_digest:first});
});

test('a preview checks a separate game at a control change, then restarts with its seed',()=>{
  const bytes=scenes.get('meadow'),plan=readPlan({steps:[{ticks:20,x:62},{ticks:50,z:-88},{ticks:17}],seed:41});
  const check=at=>verifyResume(start,bytes,41,plan.ticks,player(plan),at);
  assert.throws(()=>verifyResume(start,bytes,41,plan.ticks,player(plan),20,{squares:null}),/world squares/);
  const held=open('meadow'),first=held.digest();
  for(const tick of [1,20,21,86]){
    const r=check(tick);
    assert.equal(r.tick,tick);assert.equal(r.before,r.restored);
    assert.equal(r.initial,r.restart);assert.equal(r.end,r.after);assert.equal(r.through,87);
    assert.match(r.sha256,/^[0-9a-f]{64}$/);
    assert.deepEqual(r,check(tick));
  }
  for(const at of [-1,0,1.5,87,88])assert.throws(()=>check(at),/before the last tick/);
  assert.equal(held.digest(),first);held.dispose();
});
test('SHA-256 matches Node at every padding edge',()=>{
  for(const n of [0,1,55,56,63,64,65,119,120,1000,65536]){
    const b=Uint8Array.from({length:n},(_,i)=>i*7+n&255);
    assert.equal(Buffer.from(sha256(b)).toString('hex'),createHash('sha256').update(b).digest('hex'),String(n));
  }
});
test('record each damaging rule across a same-tick heal, including a final hit at expiry',()=>{
  const make=(...rules)=>{
    const src=scenes.get('meadow'),size=src.length-new DataView(src.buffer,src.byteOffset).getUint32(16,true)*28;
    const file=new Uint8Array(size+rules.length*28);
    file.set(src.subarray(0,size));
    const d=new DataView(file.buffer);
    d.setUint32(16,rules.length,true);
    d.setUint32((6+14)*4,5,true);d.setUint32((6+17)*4,2,true);d.setUint32((6+18)*4,0,true);
    rules.forEach(([action,value],i)=>[9,0,2,action,0,value,0].forEach((v,k)=>d.setInt32(size+28*i+4*k,v,true)));
    return file;
  };
  const file=make([8,1],[7,1],[8,9]),plan={steps:[{ticks:60}]};
  const {report:r,saved}=replay(start,file,plan,{saveAt:23});
  assert.deepEqual(r.hurt.map(h=>[h.rule,h.tick,h.health_before,h.health_after,h.died]),[[0,24,5,4,false],[2,24,5,0,true]]);
  assert.equal(r.loss_reason,'damage');assert.equal(r.damage_taken,6);assert.equal(r.deaths,1);
  assert.deepEqual(replay(start,file,plan,{resume:saved}).report,r);
  assert.equal(replay(start,make(),plan).report.loss_reason,'time');
  assert.equal(replay(start,make([10,0]),plan).report.loss_reason,'scripted');
  const g=new Game(start,make());
  for(let t=0;t<24;t++)g.advance(0,0,0);
  const tips={35:'Try a jump.',36:'Take the shortcut.'};
  assert.equal(g.lossReason(),'Time ran out.');assert.equal(g.lossReason(tips),tips[36]);
  g.restart();assert.equal(g.lossReason(tips),'');g.dispose();
  for(const [payload,expected] of [[file,tips[35]],[make([10,0]),'']]){
    const other=new Game(start,payload);
    for(let i=0;i<24;i++)other.advance(0,0,0);
    assert.equal(other.lossReason(tips),expected);
    other.dispose();
  }
});
test('safe water follows ticks, resets on continue and tolerates older modules',()=>{
  const raw=Uint8Array.from(scenes.get('meadow'));
  new DataView(raw.buffer).setInt32((6+33)*4,4,true);
  const wet=new Game(start,raw),old=new Game(patched(()=>({px_wake:undefined,px_wake_size:undefined})),raw);
  const blank=new Float32Array(64);
  assert.deepEqual(wet.wake,blank);
  for(let t=0;t<24;t++){wet.advance(100,0,0);old.advance(100,0,0);}
  assert.equal(wet.digest(),old.digest());
  assert.ok(wet.wake[0]<wet.wake[2]&&wet.wake.every(Number.isFinite));
  assert.deepEqual(old.wake,blank);
  const saved=wet.save();
  assert.ok(wet.load(saved));assert.deepEqual(wet.wake,blank);
  wet.advance(100,0,0);assert.ok(wet.wake[7]>0);
  wet.restart();assert.deepEqual(wet.wake,blank);
  wet.dispose();old.dispose();
  assert.throws(()=>new Game(patched(()=>({px_wake_size:()=>8196})),raw),/history size/);
});
test('Ripples packs a fixed window only on safe water and never changes a tick digest',()=>{
  const run=(ground,wake)=>{
    const bytes=Uint8Array.from(scenes.get('meadow')),view=new DataView(bytes.buffer);
    view.setInt32(4*(6+33),ground,true);
    view.setInt32(4*(6+45),wake,true);
    return new Game(start,bytes);
  };
  const plain=run(4,0),waves=run(4,-2),dry=run(2,-2),blank=new Float32Array(64);
  assert.deepEqual(waves.wake,blank);
  for(let t=1;t<=100;t++){
    for(const g of [plain,waves,dry])g.advance(t<=60?-100:0,t<=60?0:100,0);
    assert.equal(waves.digest(),plain.digest());
    assert.deepEqual(dry.wake,blank);
    if(t>8){
      assert.equal(waves.wake[63],1);
      assert.equal(plain.wake[63],0);
      assert.ok(waves.wake.subarray(4,54).every(word=>Number.isInteger(word)&&word>0&&word<65536));
    }
  }
  const saved=waves.save();
  waves.restart();assert.deepEqual(waves.wake,blank);
  assert.ok(waves.load(saved));assert.deepEqual(waves.wake,blank);
  for(const g of [plain,waves,dry])g.dispose();
});
test('story lighting uses the current level, handles a delayed sound and restores a fade silently',()=>{
  const rows=[{id:1,role:'player',model:'box',x:0,z:0,yaw:0,height:2},{id:2,role:'pickup',model:'box',x:9,z:9,yaw:0,height:1}];
  const make=rules=>encode({rows,settings:{win:2,time_limit:0},rules},['box'],[[5000,5000]]).bytes;
  const plain=make([]),file=make([[1,0,0,45,0,5,0],[1,0,0,48,0,0,0],[9,0,3,48,0,0,0],[9,0,8,41,0,0,0]]);
  const carry=new Uint8Array(CARRY),api=start(),g=new Game(()=>api,plain,1,carry);
  const cue=[0,60,3,75,45,35,8],none=new Int32Array(7),out=new Float32Array(64),safe=new Float32Array(64);
  assert.equal(g.storyLight(),null);assert.equal(g.takeThunder(),0);
  assert.equal(api.px_mood(4,1),0x0b1230);assert.equal(api.px_mood(7,4),-1);
  g.enter(file,carry);assert.deepEqual(g.storyLight(),{from:0,to:0,share:1000,flash:0});
  assert.ok(g.weather(none,out));assert.deepEqual(out.slice(0,60),g.look());
  const initial=out.slice();
  g.advance(0,0,0);
  assert.ok(g.weather(none,out));assert.ok(g.weather(none,safe,{},true));
  assert.equal(out[11],2*safe[11]);assert.equal(g.storyLight().flash,1000);assert.equal(g.storyLight(true).flash,0);
  assert.equal(g.weather([0,0,0,0,1,0,0],out),false);assert.equal(g.weather(none,out,{exposure:-2147483648}),false);
  assert.equal(g.weather(none,out,{cover:0x100000000}),false);
  while(g.tick<24)g.advance(0,0,0);
  assert.equal(g.takeThunder(),0);const save=g.save();
  for(let i=0;i<7;i++)g.advance(0,0,0);
  assert.equal(g.takeThunder(),25);assert.equal(g.takeThunder(),0);
  assert.deepEqual(g.storyLight(true),{from:0,to:4,share:500,flash:180});
  assert.ok(g.weather(cue,out));assert.ok(out[60]>0&&out[60]<1&&out[61]>0&&out[61]<75);
  assert.ok(g.load(save));
  while(g.tick<31)g.advance(0,0,0);
  assert.equal(g.takeThunder(),0);assert.equal(g.storyLight().flash,0);
  assert.ok(g.weather(cue,safe));assert.deepEqual(safe,out);
  while(g.tick<61)g.advance(0,0,0);
  assert.equal(g.storyLight().flash,0);assert.ok(g.weather(none,out));assert.equal(out[60],1);
  while(g.tick<96)g.advance(0,0,0);
  assert.ok(g.weather(none,out));assert.deepEqual(out,initial);
  g.enter(plain,carry);assert.equal(g.storyLight(),null);assert.equal(g.takeThunder(),0);
  g.enter(file,carry);assert.equal(g.storyLight().to,0);g.dispose();
  const legacy=new Game(patched(()=>({px_story_tick:undefined})),plain,1,carry);
  assert.throws(()=>legacy.enter(file,carry),/Story lighting needs/);legacy.dispose();
  assert.throws(()=>new Game(patched(()=>({px_story_size:()=>8196})),file),/history size/);
});
test('weather uses the saved tick and never enters simulation or save bytes',()=>{
  const wet=open('meadow'),dry=open('meadow');
  const cue=[60,120,2,75,45,35,8],out=new Float32Array(64);
  assert.equal(wet.weatherSupport,true);assert.ok(wet.weather(cue,out));
  assert.deepEqual(out.slice(0,60),wet.look());
  assert.deepEqual([...out.slice(60)],[0,0,0,1]);
  for(let i=0;i<120;i++){
    wet.advance(0,0,0);dry.advance(0,0,0);
    assert.ok(wet.weather(cue,out));
  }
  assert.deepEqual([...out.slice(60)],[.5,38,500,2]);
  const saved=wet.save(),mid=out.slice();
  assert.deepEqual(saved,dry.save());
  for(let i=0;i<60;i++)wet.advance(0,0,0);
  assert.ok(wet.weather(cue,out));assert.deepEqual([...out.slice(60)],[1,75,1000,3]);
  assert.ok(wet.load(saved));assert.ok(wet.weather(cue,out));assert.deepEqual(out,mid);
  assert.equal(wet.digest(),dry.digest());
  for(const bad of [[0,0,0,0,0,0,0],[0,1,2,101,0,0,0],[0,1,0,0,0,0,4294967296],cue.slice(1)]){
    assert.equal(wet.weather(bad,out),false);assert.deepEqual(out,mid);
  }
  const old=new Game(patched(()=>({px_weather:undefined})),scenes.get('meadow'));
  assert.equal(old.weatherSupport,false);assert.equal(old.weather(cue,out),false);
  assert.deepEqual(old.look(),dry.look());
  old.dispose();wet.dispose();dry.dispose();
});

test('opt-in obstacle snapshots preserve exact IDs through a replay and never change a save',()=>{
  const rows=[
    {id:1,role:'player',model:'box',x:-5,z:4,yaw:0,height:2},
    {id:2,role:'goal',model:'box',x:4,z:-3,yaw:0,height:2},
    {id:3,role:'wall',model:'box',x:4,z:0,yaw:0,height:2,motion:'patrol'},
    {id:4,role:'wall',model:'box',x:2,z:0,yaw:0,height:2,radius:4},
    {id:16777217,role:'door',model:'box',x:0,z:0,yaw:30,height:2}
  ];
  const rules=[[9,0,7,34,1,2,0],[9,0,8,1,16777217,0,0]];
  const payload=encode({rows,settings:{win:2},rules},['box'],[[5000,500]]).bytes;
  const g=new Game(start,payload,1),plain=new Game(start,payload,1);
  assert.equal(g.boxes,null);assert.equal(g.boxSupport,true);
  g.watchBoxes(true);
  const snap=t=>g.boxes.rows.slice(t%88*100,t%88*100+16);
  for(let t=1;t<=117;t++){
    g.advance(0,0,0);plain.advance(0,0,0);
    if(t===85){
      const f=snap(t);
      assert.deepEqual([...f.slice(0,4)],[1,2,0,85]);
      assert.equal(f[12]+65536*f[13],16777217);
      assert.ok(Math.abs(f[7]-.5)<1e-5&&Math.abs(f[10]-.1)<1e-6);
    }
  }
  assert.equal(snap(115)[0],1); // Opening, still solid at 19 of 40 ticks.
  assert.equal(snap(117)[0],0);
  assert.equal(g.boxes.ticks[117%88],117);
  assert.deepEqual(g.save(),plain.save());
  assert.ok(g.load(g.save()));assert.ok(!g.boxes.ticks.some(Boolean));
  g.restart();assert.equal(g.tick,0);assert.ok(!g.boxes.ticks.some(Boolean));
  g.watchBoxes(false);assert.equal(g.boxes,null);
  const old=new Game(patched(()=>({px_burst_boxes:undefined})),payload,1);
  old.watchBoxes(true);assert.equal(old.boxes,null);assert.equal(old.boxSupport,false);
  g.dispose();plain.dispose();old.dispose();
});

test('authored particles survive a level change, pause in place and reset on resume',()=>{
  const old=scenes.get('meadow'),next=new Uint8Array(old.length+28);
  next.set(old);
  const view=new DataView(next.buffer);
  view.setInt32(4*4,view.getInt32(4*4,true)+1,true);
  [1,0,0,34,0,3,0].forEach((v,i)=>view.setInt32(old.length+4*i,v,true));
  const carry=new Uint8Array(CARRY);
  const g=new Game(start,old,1,carry);
  assert.equal(g.particles(false),null);assert.equal(g.emissions(),null);
  g.enter(next,carry);
  g.advance(100,0,0);
  const {data,count}=g.particles(false);
  assert.equal(count,15);
  const rows=data.slice(0,count*10);
  assert.ok(rows.every(Number.isFinite));
  const sources=g.emissions().slice();
  const player=g.info.placements.find(p=>g.info.components.get(p.id)?.roleName==='player').id;
  const index=g.info.rules.length-1,i=g.find(player);
  assert.deepEqual([...sources.slice(0,9)],[1,1,1,0,0,index,1,3,player]);
  assert.deepEqual([...sources.slice(10,14)],[g.now.x[i],g.now.y[i],g.now.z[i],88]);
  assert.ok(sources[9]>0&&sources.slice(14).every(x=>x===0));
  const saved=g.save();
  g.settle();g.settle();
  assert.deepEqual(g.particles(false).data.slice(0,count*10),rows);
  assert.equal(g.particles(true).count,1);
  assert.deepEqual(g.emissions(),sources);
  assert.deepEqual(g.save(),saved);
  assert.ok(g.load(saved));assert.equal(g.particles(false),null);
  assert.ok(g.emissions().slice(1).every(x=>x===0));
  g.advance(100,0,0);assert.equal(g.particles(false),null);
  g.restart();g.advance(100,0,0);
  assert.deepEqual(g.particles(false).data.slice(0,count*10),rows);
  assert.deepEqual(g.emissions(),sources);
  g.enter(old,carry);assert.equal(g.particles(false),null);
  assert.ok(g.emissions().every(x=>x===0));
  g.dispose();
  const sprites=new Game(patched(()=>({px_burst_sources:undefined})),next,1,carry);
  sprites.advance(100,0,0);
  assert.equal(sprites.emissions(),undefined);
  assert.deepEqual(sprites.particles(false).data.slice(0,count*10),rows);
  sprites.dispose();
  const legacy=new Game(patched(()=>({px_burst_tick:undefined})),old,1,carry);
  assert.throws(()=>legacy.enter(next,carry),/Particle burst needs/);
  legacy.advance(0,0,0);assert.equal(legacy.tick,1);legacy.dispose();
});
test('a water hit emits one bounded spray with no stale rows on continue',()=>{
  const raw=Uint8Array.from(scenes.get('meadow'));
  new DataView(raw.buffer).setInt32((6+33)*4,4,true);
  // Deliberately leave invalid numbers past the sampler's end. An allocator
  // may reuse scratch memory and the renderer must only see active rows.
  const wet=new Game(patched(api=>({px_spray:(p,at,len,value)=>{
    new Float32Array(api.memory.buffer,at,len).fill(NaN);
    return api.px_spray(p,at,len,value);
  }})),raw);
  for(let t=0;t<230&&!wet.drops;t++)wet.advance(40,-92,0);
  assert.ok(wet.drops>0&&wet.drops<=32);
  assert.ok(wet.spray.every(Number.isFinite)&&!wet.spray.slice(wet.drops*8).some(Boolean));
  assert.equal(wet.tick,wet.lastHitTick);
  const saved=wet.save(),at=wet.tick,first=wet.spray.slice();
  wet.settle();wet.settle();assert.deepEqual(wet.spray,first);
  for(let i=0;i<36;i++)wet.advance(0,0,0);
  assert.equal(wet.lastHitTick,at);assert.equal(wet.drops,0);
  assert.ok(wet.load(saved));assert.equal(wet.drops,0);
  wet.advance(0,0,0);assert.equal(wet.drops,0);
  wet.dispose();
});
test('the payload reader refuses every truncation and bad counts',()=>{
  const payload=scenes.get('meadow');
  for(let n=0;n<payload.length;n+=4)assert.throws(()=>readPayload(payload.slice(0,n)),/payload/);
  for(const [word,value] of [[0,1],[1,2],[2,129],[2,-1],[3,500],[4,65],[5,25]]){
    const bad=payload.slice();new DataView(bad.buffer).setInt32(word*4,value,true);
    assert.throws(()=>readPayload(bad),/payload/,'word '+word);
  }
});
test('payloads from bin/play read back',()=>{
  for(const n of samples){
    const info=readPayload(scenes.get(n)),ids=new Set(info.placements.map(p=>p.id));
    assert.equal([...info.components.values()].filter(c=>c.roleName==='player').length,1,n);
    for(const c of info.components.keys())assert.ok(ids.has(c),n+' '+c);
  }
  assert.equal(readPayload(scenes.get('rich')).rules.length,8);
});
test('the same time gives the same ticks at any frame rate',()=>{
  const run=(hz,seconds=4)=>{const g=open('meadow');for(let i=0;i<hz*seconds;i++)g.step(1/hz,60,80,0);const r=[g.tick,g.digest()];g.dispose();return r;};
  const first=run(120);assert.equal(first[0],480);
  for(const hz of [24,30,60,90,144,240])assert.deepEqual(run(hz),first,hz+' Hz');
});
test('a slow frame is bounded and a short tap still counts once',()=>{
  const g=open('meadow');assert.equal(g.step(9,0,0,0),30);g.dispose();
  const seen=[],h=open('meadow',patched(({px_tick})=>({px_tick:(s,x,z,b)=>{seen.push(b);return px_tick(s,x,z,b);}})));
  // At 240 Hz the tap can arrive in a frame that runs no tick.
  h.step(1/240,0,0,0,DASH);assert.equal(seen.length,0);h.step(1/240,0,0,0);h.step(1/60,0,0,0);
  assert.deepEqual(seen,[DASH,0,0]);h.dispose();
});
test('a gamepad button seen for one fast frame is used once and pause cancels pending input',()=>{
  const seen=[],g=open('meadow',patched(({px_tick})=>({px_tick:(s,x,z,b)=>{seen.push(b);return px_tick(s,x,z,b);}})));
  assert.equal(g.step(1/144,0,0,DASH),0);
  assert.equal(g.step(1/60,0,0,0),2);
  assert.deepEqual(seen,[DASH,0]);
  g.settle();
  g.step(1/144,0,0,0,DASH);
  const before=g.part;
  g.releaseButtons();
  assert.equal(g.part,before,'clearing input moved the camera');
  assert.equal(g.step(1/144,0,0,0),1);
  assert.deepEqual(seen,[DASH,0,0]);g.dispose();
});
test('a full frame event queue cannot hide the tick of a checkpoint',()=>{
  const {payload}=levels(undefined,([,cave])=>{
    cave.rows.find(r=>r.role==='checkpoint').z=cave.rows.find(r=>r.role==='player').z;
  });
  const g=new Game(start,split(payload)[1]),seen=[];
  try{
    g.eventCount=g.events.length;
    g.onCheckpoint=()=>seen.push(stand(g.save()).tick);
    assert.equal(g.step(.25,0,0,0),30);
    assert.equal(g.eventCount,g.events.length);
    assert.deepEqual(seen,[1]);
  }finally{g.dispose();}
});
test('a checkpoint after 32 pickups survives a full tick of events',()=>{
  let flag;
  const {payload}=levels(undefined,([edge,cave])=>{
    const player=edge.rows.find(r=>r.role==='player'),gem=edge.rows.find(r=>r.role==='pickup');
    for(let i=0;i<32;i++)edge.rows.push({...gem,id:edge.rows.length+1,x:player.x,z:player.z});
    flag=edge.rows.length+1;
    edge.rows.push({...cave.rows.find(r=>r.role==='checkpoint'),id:flag,x:player.x,z:player.z});
  });
  const g=new Game(start,split(payload)[0]),seen=[];
  try{
    g.onCheckpoint=()=>seen.push(stand(g.save()));
    assert.equal(g.step(1/120,0,0,0),1);
    assert.equal(g.eventCount,32);
    assert.equal(g.checkpoint,flag);
    assert.equal(g.events.slice(0,g.eventCount).some(e=>e.code===12),false);
    const expected=stand(g.save());
    assert.equal(g.step(2/120,0,0,0),2);
    assert.deepEqual(seen,[expected]);
  }finally{g.dispose();}
});
test('a malformed state stops the game, and restart recovers',()=>{
  const spoil={
    'NaN':f=>{f[9]=NaN;},'infinity':f=>{f[10]=Infinity;},'far away':f=>{f[11]=1e9;},'negative scale':f=>{f[13]=-1;},
    'too many objects':(f,u)=>{u[7]=129;},'too many events':(f,u)=>{u[8]=33;},'unknown status':(f,u)=>{u[1]=3;},'a skipped tick':(f,u)=>{u[0]+=1;}
  };
  for(const [name,harm] of Object.entries(spoil)){
    let armed=true;
    const g=open('meadow',patched(({px_tick,memory})=>({px_tick:(s,x,z,b)=>{
      const r=px_tick(s,x,z,b);
      if(armed)harm(new Float64Array(memory.buffer,s,1033),new Uint32Array(memory.buffer,s,2066));
      return r;
    }})));
    assert.throws(()=>g.advance(0,0,0),/Parallax play/,name);assert.throws(()=>g.advance(0,0,0),/restart required/,name);
    armed=false;g.restart();g.advance(0,0,0);assert.equal(g.tick,1,name);g.dispose();
  }
  const other=patched(({px_abi})=>({px_abi:i=>i===0?3:px_abi(i)}));
  assert.throws(()=>open('meadow',other),/incompatible game module/);
});
const path=t=>[t%200<100?70:-70,t%260<130?-60:60,t%90===0?DASH|JUMP|ACTION:0];
test('a save continues exactly in every scene',()=>{
  for(const n of scenes.keys()){
    const a=open(n),b=open(n);
    for(let t=0;t<200&&a.status===PLAYING;t++)a.advance(...path(t));
    assert.equal(b.load(a.save()),true,n);assert.equal(b.digest(),a.digest(),n);assert.equal(b.tick,a.tick);assert.equal(b.score,a.score);
    for(let t=200;t<700&&a.status===PLAYING;t++){a.advance(...path(t));b.advance(...path(t));}
    assert.equal(b.digest(),a.digest(),n);a.dispose();b.dispose();
  }
});
test('a damaged save is refused and leaves the running game alone',()=>{
  const g=open('meadow'),other=open('night');
  for(let t=0;t<120;t++){g.advance(...path(t));other.advance(0,0,0);}
  const good=g.save(),before=g.digest();let refused=0;
  const bad=[good.slice(0,-8),new Uint8Array(0),new Uint8Array(good.length),good.map(()=>255),other.save()];
  for(let at=0;at<good.length;at+=997){const b=good.slice();b[at]^=128;bad.push(b);}
  for(const b of bad){
    if(!g.load(b)){refused++;assert.equal(g.digest(),before);}
    else{for(let t=0;t<60&&g.status===PLAYING;t++)g.advance(...path(t));assert.ok(g.load(good));}
  }
  // A flipped bit in a free number, such as the score, can still be a valid state.
  assert.ok(refused>bad.length*.5,refused+' of '+bad.length);
  for(const b of bad.slice(0,5))assert.equal(g.load(b),false);
  g.dispose();other.dispose();
});
test('save files have the PXSAVE02 layout and refuse damage',()=>{
  const payload=scenes.get('meadow'),g=open('meadow');
  for(let t=0;t<90;t++)g.advance(...path(t));
  const state=g.save(),bytes=pack(payload,state),work=mkdtempSync(join(tmpdir(),'px-web-'));
  // The size from before optional systems. A game without them keeps it, whatever the State in memory takes.
  assert.equal(bytes.length,40+41512);
  assert.equal(Buffer.from(bytes.subarray(0,8)).toString(),'PXSAVE02');
  assert.deepEqual(Buffer.from(bytes.subarray(8,40)),createHash('sha256').update(payload).update(state).digest());
  for(const at of [0,7,8,39,40,9000,bytes.length-1]){const bad=bytes.slice();bad[at]^=1;assert.equal(unpack(payload,bad),null,'byte '+at);}
  assert.equal(unpack(payload,bytes.subarray(0,40)),null);
  // The format before the state was covered is refused, not misread.
  const old=bytes.slice();old[7]=49;assert.equal(unpack(payload,old),null);
  try{
    const file=join(work,'a.save');writeSave(file,payload,state);
    assert.deepEqual(new Uint8Array(readFileSync(file)),bytes);assert.deepEqual(readSave(file,payload),state);
    assert.throws(()=>readSave(file,scenes.get('night')),/does not belong/);
    assert.throws(()=>writeSave(file,payload,state),/EEXIST/,'an existing file is never replaced');
    writeFileSync(join(work,'b.save'),bytes.subarray(0,30));assert.throws(()=>readSave(join(work,'b.save'),payload),/damaged/);
  }finally{rmSync(work,{recursive:true,force:true});}
  g.dispose();
});
// A file with levels, built here word by word from PLAY.md section 14.
// Bytes as a hash. A failing deepEqual on 41512 numbers takes over 1 GB to explain itself.
const brief=v=>v instanceof Uint8Array?v.length+' '+createHash('sha256').update(v).digest('hex').slice(0,16):
  v&&typeof v==='object'?Object.fromEntries(Object.entries(v).map(([k,x])=>[k,brief(x)])):v;
const alike=(a,b,why)=>assert.deepEqual(brief(a),brief(b),why);
const placed=(level,ticks,score,mark=1)=>({level,ticks,score,carried:new Uint8Array(CARRY).fill(mark)});

test('hashing in two parts gives the same as in one',()=>{
  const all=new Uint8Array(400).map((_,i)=>i*7);
  for(const cut of [0,1,55,56,63,64,65,128,200,399,400]){
    const seal=hasher(all.subarray(0,cut)),want=createHash('sha256').update(all).digest('hex');
    // Twice, since the first part is kept for the next save.
    for(let i=0;i<2;i++)assert.equal(Buffer.from(seal(all.subarray(cut))).toString('hex'),want,'cut at '+cut);
  }
});
test('a file with levels gives every payload back unchanged',()=>{
  const a=scenes.get('meadow'),b=a.slice();b[24]^=1;
  alike(split(a),[a],'one level stays the plain payload');
  const parts=split(bind([a,b,a]));
  assert.deepEqual(parts.map(p=>Buffer.compare(p,a)===0),[true,false,true]);alike(parts[1],b);
  assert.equal(split(bind(Array(12).fill(a))).length,12);
  // The rules take a part as it is.
  const g=new Game(start,split(bind([b,a]))[1],1),alone=open('meadow');assert.equal(g.digest(),alone.digest());g.dispose();alone.dispose();
});
test('a file with a wrong length, count, version or model is refused',()=>{
  const a=scenes.get('meadow'),good=bind([a,a]),more=n=>{const b=new Uint8Array(good.length+n);b.set(good.subarray(0,b.length));return b;};
  const refuse=(file,why,name)=>assert.throws(()=>split(file),e=>e.message.startsWith('Parallax play: ')&&why.test(e.message),name);
  for(const n of [0,4,8,12,16,20,good.length-4])refuse(good.slice(0,n),/payload/,'cut to '+n);
  refuse(more(4),/damaged/,'longer');refuse(more(1),/size/,'not whole words');refuse('text',/size/,'no bytes');
  refuse(bind([a,a],{version:2}),/version 1/);refuse(bind([a,a],{magic:1}),/version 1/);
  refuse(bind([a]),/damaged/,'one level is a plain payload');refuse(bind(Array(13).fill(a)),/damaged/,'13 levels');
  refuse(bind([a,a],{count:3}),/payload|level/);refuse(bind([a,a],{lengths:[a.length-4,a.length+4]}),/level 1/);
  refuse(bind([a,a],{lengths:[a.length,0xfffffffc]}),/damaged/,'a huge length');
  const broken=a.slice();broken[0]=0;refuse(bind([a,broken]),/level 2: /);
  const models=a.slice();models[4*(6+48)]^=1;refuse(bind([a,models]),/level 2 was packed with other models/);
});
test('a run is saved as PXSAVE03 and refused when a bit or its place is wrong',()=>{
  const file=bind([scenes.get('meadow'),scenes.get('meadow'),scenes.get('meadow')]),form=several(file,3),g=open('meadow');
  for(let t=0;t<90;t++)g.advance(...path(t));
  const state=g.save(),run={...placed(2,1200,340,9),state},bytes=form.pack(run),view=new DataView(bytes.buffer);
  assert.equal(bytes.length,41696);assert.equal(Buffer.from(bytes.subarray(0,8)).toString(),'PXSAVE03');
  assert.deepEqual(Buffer.from(bytes.subarray(8,40)),createHash('sha256').update(file).update(bytes.subarray(40)).digest());
  assert.deepEqual([40,44,48,52].map(at=>view.getUint32(at,true)),[2,1200,340,0]);
  alike(bytes.subarray(56,184),run.carried);alike(bytes.subarray(184),state);
  alike(form.unpack(bytes),run);
  for(const at of [0,7,8,39,40,44,48,52,56,60,64,100,183,184,300,41695]){const bad=bytes.slice();bad[at]^=1;alike(form.unpack(bad),null,'byte '+at);}
  assert.equal(form.unpack(bytes.subarray(0,184)),null);assert.equal(form.unpack(null),null);
  alike(several(bind([scenes.get('meadow'),scenes.get('meadow')]),2).unpack(bytes),null,'another game');
  // The word that has no meaning yet stays 0, also under a right hash.
  const sealed=word=>{const b=bytes.slice();b[52]=word;b.set(createHash('sha256').update(file).update(b.subarray(40)).digest(),8);return form.unpack(b);};
  alike(sealed(0),run);alike(sealed(1),null,'the reserved word');
  // The two kinds are never mixed up.
  alike(form.unpack(single(file).pack(state)),null);alike(single(file).unpack(bytes),null);
  // A right hash does not make up for a place that cannot be.
  const zero=new Uint8Array(CARRY),at=(...a)=>({...placed(...a),state});
  for(const bad of [at(0,0,0),at(4,9,9),at(1,0,0),at(2,MOST+1,0),at(2,0,MOST+1),{...at(2,9,9),carried:zero},{...at(1,9,0),carried:zero},{...at(1,0,9),carried:zero}])
    alike(form.unpack(form.pack(bad)),null,JSON.stringify([bad.level,bad.ticks,bad.score]));
  for(const good of [at(3,MOST,MOST),{...outset(),state}])alike(form.unpack(form.pack(good)),good);
  g.dispose();
});
test('an agent can resume a campaign from an offset Node buffer without retaining its backing store',()=>{
  const file=levels().payload,run=new Run(start,file,1),codec=several(file,3);
  try{
    run.start(1);
    const record=run.record,bytes=codec.pack(record);
    const slab=Buffer.alloc(bytes.length+23,0xa5),view=slab.subarray(11,11+bytes.length);
    view.set(bytes);
    const loaded=codec.unpack(view);
    assert.ok(loaded,'a valid slice should start at its own byte offset');
    slab.fill(0);
    alike(loaded,record);
    assert.ok(run.load(loaded));
  }finally{run.dispose();}
});
test('a run adds up its levels',()=>{
  const next=onward(onward(outset(),{tick:60,score:7},placed(1,0,0).carried),{tick:80,score:3},placed(1,0,0,4).carried);
  assert.deepEqual([next.level,next.ticks,next.score,next.carried[0]],[3,140,10,4]);
  assert.deepEqual(total(next,{tick:5,score:1}),{ticks:145,score:11});
  assert.deepEqual(total(placed(2,MOST-1,MOST),{tick:5,score:1}),{ticks:MOST,score:MOST});
});
test('settings follow the rules, a save and the next level',()=>{
  for(const [name,payload] of scenes){const g=new Game(start,payload,1);assert.equal(g.settings,g.info.settings,name);assert.equal(g.learn(),false,name);g.dispose();}
  const walk=(g,until)=>{const seen=[];while(g.status===PLAYING&&g.tick<until){g.advance(0,-1000,0);if(g.learn())seen.push([g.settings.jump,g.settings.health,g.settings.attack]);}return seen;};
  const g=new Game(start,game('boots').payload,1);
  assert.deepEqual(walk(g,150),[[25,3,0],[25,5,0]]);
  const save=g.save();assert.deepEqual(walk(g,900),[[25,5,3],[0,5,3]]);assert.equal(g.status,1);
  g.restart(1);assert.equal(g.settings.jump,0);assert.equal(g.settings.health,3);
  assert.ok(g.load(save));assert.deepEqual([g.settings.jump,g.settings.health,g.settings.attack],[25,5,0]);assert.equal(g.info.settings.jump,0);
  g.dispose();
  const run=new Run(start,levels().payload,1);walk(run.game,900);run.next();
  assert.deepEqual(run.game.levelEntry(),{health:3,lives:1,settings:{jump:20,health:4}});
  assert.deepEqual([run.game.settings.jump,run.game.settings.health,run.game.info.settings.health],[20,4,2]);
  run.start(1);assert.equal(run.game.settings.jump,0);run.dispose();
});
test('records read like the desktop and leave out what is missing',()=>{
  const say=(p,b)=>records({best:0,wins:0,bestTime:0,...p},b).map(([w,fresh])=>w+(fresh?'!':'')).join(' / ');
  assert.equal(say({best:1240,wins:3,bestTime:4584}),'Best 1,240 / 3 wins / Best time '+result(4584));
  assert.equal(say({best:1240,wins:1,bestTime:4584},{best:true,time:true}),'New best 1,240! / 1 win / New best time '+result(4584)+'!');
  assert.equal(say({}),'');assert.equal(say({best:30},{best:true,time:false}),'New best 30!');assert.equal(say({wins:2,bestTime:120}),'2 wins / Best time '+result(120));
});
test('a score shows only in games with points',()=>{
  const gives={pickup:1,key:1,ally:1,enemy:1,turret:1},own=payload=>{
    const {components,rules,settings}=readPayload(payload);
    return !!(settings.win&8)||rules.some(r=>r[3]===6&&r[5]>0)||[...components.values()].some(c=>c.value>0&&(gives[c.roleName]||c.roleName==='wall'&&c.health>0));
  };
  const seen=new Map([...scenes].map(([name,payload])=>{const run=new Run(start,payload,1);assert.equal(run.points,own(payload),name);run.dispose();return [name,run.points];}));
  assert.equal(seen.get('stroll'),false);assert.equal(seen.get('meadow'),true);
  // The first two levels without points, the last one with.
  const quiet=split(levels().payload).map((part,i)=>{
    const bytes=part.slice(),view=new DataView(bytes.buffer),[objects,components]=[view.getInt32(8,true),view.getInt32(12,true)],slots=view.getInt32(20,true);
    for(let c=0;c<components&&i<2;c++)view.setInt32(4*(6+48+slots*2+objects*6+c*15+9),0,true);
    return bytes;
  });
  assert.deepEqual(quiet.map(own),[false,false,true]);
  const run=new Run(start,bind(quiet),1);assert.equal(run.game.points,false);assert.equal(run.points,true);run.dispose();
});
test('a moment names its level',()=>{
  assert.deepEqual(moment('2-600',5),{at:'2-600',level:2,tick:600});assert.deepEqual(moment('12-0',12),{at:'12-0',level:12,tick:0});
  assert.deepEqual(moment('4-card',5),{at:'4-card',level:4,card:true});assert.deepEqual(moment('end',5),{at:'end'});
  for(const bad of [600,'600','0-5','2-','2-05','02-5','2--5','2-5 ','2-1.5','card',null,undefined,{}])assert.throws(()=>moment(bad,5),/LEVEL-TICK/,String(bad));
  assert.throws(()=>moment('6-1',5),/no level 6/);assert.throws(()=>moment('5-card',5),/last one/);
});
test('earned points clear the player, HUD and frame at different CSS sizes',()=>{
  const pos=(h,calm=false,avoid=[])=>gainPosition({x:.5,y:.5,visible:true},0,960,h,60,24,avoid,calm);
  assert.deepEqual(pos(540),{x:480,y:216,scale:1.12,visible:true});
  assert.equal(pos(300).y,114);assert.equal(pos(1200).y,528);
  assert.equal(pos(540,true).scale,1);assert.equal(pos(80).visible,false);
  const box={width:100,height:100,left:430,right:530,top:96,bottom:196};
  assert.equal(pos(540,false,[box]).visible,false);
  assert.equal(pos(540,true,[box]).visible,true);
  assert.equal(pos(540,false,[{...box,width:0}]).visible,true);
});
test('a final impact retires old prompts while preserving authored last words',()=>{
  const g={tick:355,status:0,message:7,messageTick:232};
  assert.equal(finalHint(g),'live');
  for(const status of [1,2]){
    assert.equal(finalHint({...g,status}),'clear');
    assert.equal(finalHint({...g,status,messageTick:355}),'last');
    assert.equal(finalHint({...g,status,messageTick:355,message:0}),'clear');
  }
});
test('the page names goals, results and messages like the desktop',()=>{
  const host=readFileSync(join(root,'play_host.blood'),'utf8'),words=host.slice(host.indexOf('fn goal_text'),host.indexOf('fn host_words'));
  assert.equal(goals({win:0,time_wins:0,time_limit:0}),'');
  const all=goals({win:15,target_score:50,time_wins:1,time_limit:900});
  const native=[...words.matchAll(/parts\.push\("([^"]+)"\)/g)].map(m=>m[1].replace(/\$\{[^}]+\}/,'50')).join(', then ');
  assert.equal(all,native);assert.ok(all.split(', then ').length===5);
  assert.equal(goals({win:6,time_wins:0,time_limit:900}),'Defeat every enemy, then Reach the goal');
  const ui=readFileSync(join(folder,'ui.js'),'utf8');
  const [,win,lose]=host.match(/ending=if h\.state\.status==play\.WON \{ "([^"]+)" \} else \{ "([^"]+)" \}/);assert.ok(ui.includes("||'"+win+"'")&&ui.includes("||'"+lose+"'"),win+' / '+lose);
  const [,ticks]=host.match(/SAY_TICKS:i32 *= *(\d+)/);assert.ok(ui.includes('age<'+ticks+')'),'messages stay '+ticks+' ticks');
});
test('a new run replaces an older one by the rule of the desktop',()=>{
  const early={tick:300,checkpoint:0},marked={tick:300,checkpoint:7};
  for(const [run,past,yes] of [
    [{tick:10,checkpoint:0},early,false],[{tick:300,checkpoint:0},early,false],[{tick:301,checkpoint:0},early,true],[{tick:10,checkpoint:7},early,true],
    [{tick:9999,checkpoint:0},marked,false],[{tick:10,checkpoint:7},marked,true]])
    assert.equal(ripe(run,past),yes,JSON.stringify([run,past]));
  // The same two numbers, read from a real save.
  const g=open('meadow');for(let t=0;t<90;t++)g.advance(...path(t));
  assert.deepEqual(stand(g.save()),{tick:90,checkpoint:0,timeLeft:0});
  const flag=[...g.info.components.values()].find(c=>c.roleName==='checkpoint').id,state=g.save();
  new DataView(state.buffer).setUint32(8264+32,flag,true);
  assert.equal(stand(state).checkpoint,flag);assert.equal(g.load(state)&&g.checkpoint,flag);g.dispose();
});
test('two tabs keep the best of both records',()=>{
  const payload=scenes.get('meadow'),map=new Map(),good={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};
  const open=()=>vault('x',single(payload),()=>good),read=()=>JSON.parse(map.get('parallax.play.x.profile'));
  const old=open(),young=open();
  young.profile.best=900;young.profile.wins=2;young.profile.bestTime=700;young.remember();
  // The older tab only turns its sound off.
  old.profile.muted=true;old.remember();
  assert.deepEqual(read(),{best:900,wins:2,bestTime:700,muted:true});
  assert.equal(old.profile.best,900,'the older tab shows the new record');
  // Both win once more. Three plus one, not the last writer.
  old.profile.wins++;old.profile.best=950;old.remember();young.profile.wins++;young.remember();
  assert.deepEqual(read(),{best:950,wins:4,bestTime:700,muted:true});
  // The sound of the younger tab was never touched, so it neither writes nor changes.
  assert.equal(young.profile.muted,false);
  old.profile.muted=false;old.remember();assert.equal(read().muted,false);
  // Cleared storage takes nothing from a tab that still knows.
  map.clear();old.profile.wins++;old.remember();assert.equal(read().wins,5);assert.equal(read().best,950);
});
test('a failed records read cannot let mute replace another tab’s scores',()=>{
  const key='parallax.play.x.profile',map=new Map();
  let unreadable=false;
  const local={getItem(k){if(unreadable&&k===key)throw Error('blocked');return map.get(k)??null;},setItem:(k,v)=>map.set(k,v)};
  const v=vault('x',single(scenes.get('meadow')),()=>local);
  const remote={best:910,wins:4,bestTime:270,muted:false};
  map.set(key,JSON.stringify(remote));
  unreadable=true;
  v.profile.muted=true;
  v.remember();
  assert.deepEqual(JSON.parse(map.get(key)),remote);
  assert.match(v.recordWarning,/storage/i);
  unreadable=false;
  assert.ok(v.remember());
  assert.deepEqual(JSON.parse(map.get(key)),{...remote,muted:true});
  assert.equal(v.recordWarning,'');
});
test('mute changed twice while saving failed still records the final choice',()=>{
  const key='parallax.play.x.profile',map=new Map();
  let full=false;
  const local={getItem:k=>map.get(k)??null,setItem(k,v){if(full)throw Error('full');map.set(k,v);}};
  const open=()=>vault('x',single(scenes.get('meadow')),()=>local),a=open(),b=open();
  full=true;a.profile.muted=true;assert.equal(a.remember(),false);
  full=false;b.profile.muted=true;b.profile.wins++;assert.ok(b.remember());
  a.profile.muted=false;assert.ok(a.remember());
  assert.deepEqual(JSON.parse(map.get(key)),{best:0,wins:1,bestTime:0,muted:false});
  // A later score retry must leave a newer sound setting alone.
  full=true;a.profile.wins++;assert.equal(a.remember(),false);
  full=false;const c=open();c.profile.muted=true;assert.ok(c.remember());
  assert.ok(a.remember());assert.equal(open().profile.muted,true);assert.equal(open().profile.wins,2);
});
test('a pending win survives quota, rereads and another tab winning exactly once',()=>{
  const key='parallax.play.x.profile',map=new Map();
  let full=false;
  const local={getItem:k=>map.get(k)??null,setItem(k,v){if(full)throw Error('full');map.set(k,v);}};
  const open=()=>vault('x',single(scenes.get('meadow')),()=>local);
  const a=open(),b=open();
  a.profile.wins++;a.profile.best=800;a.profile.bestTime=400;
  full=true;
  a.remember();a.refresh();a.remember();
  assert.equal(map.has(key),false);
  full=false;
  b.profile.wins++;b.profile.best=150;b.profile.bestTime=300;b.profile.muted=true;b.remember();
  a.refresh();a.refresh();a.remember();a.remember();
  assert.deepEqual(JSON.parse(map.get(key)),{best:800,wins:2,bestTime:300,muted:true});
  assert.equal(a.recordWarning,'');
});
test('missing, full or poisoned storage never stops a game',()=>{
  const payload=scenes.get('meadow'),map=new Map(),good={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};
  const v=vault('x',single(payload),()=>good),state=new Uint8Array(41512).map((_,i)=>i);
  assert.equal(v.read(),null);assert.equal(v.write(state),true);alike(v.read(),state);
  v.profile.best=70;v.remember();assert.equal(vault('x',single(payload),()=>good).profile.best,70);
  const file=bind([payload,payload]),runs=vault('levels',several(file,2),()=>good),run={...placed(2,60,7),state};
  assert.equal(runs.write(run),true);alike(runs.read(),run);
  alike(vault('levels',single(payload),()=>good).read(),null,'a game that had no levels before');
  for(const poison of ['','%%%','AAAA','{}']){map.set('parallax.play.x.save',poison);assert.equal(v.read()||null,null);}
  for(const poison of ['','null','[]','{"best":-4,"wins":"9","muted":1}','{"best":1e99}']){
    map.set('parallax.play.x.profile',poison);
    assert.deepEqual(vault('x',single(payload),()=>good).profile,{best:0,wins:0,bestTime:0,muted:false},poison);
  }
  assert.deepEqual(v.volumes,[10,10,10,10]);v.keepVolumes([0,10,5,7]);assert.deepEqual(vault('y',single(payload),()=>good).volumes,[0,10,5,7],'every game shares the volumes');
  for(const poison of ['','1 2 3','1 2 3 11','1 2 3 -1','[1,2,3,4]']){map.set('parallax.play.volumes',poison);assert.deepEqual(vault('x',single(payload),()=>good).volumes,[10,10,10,10],poison);}
  // A save that cannot be opened moves aside, and no later save touches it.
  const main='parallax.play.x.save',kept=()=>[...map.keys()].filter(k=>k.startsWith(main+'.kept.')).map(k=>map.get(k));
  map.set(main,'first broken');assert.equal(v.read(),null);assert.equal(v.setAside(),true);assert.equal(map.has(main),false);assert.deepEqual(kept(),['first broken']);
  assert.equal(v.setAside(),false,'nothing left to keep');
  assert.equal(v.write(state),true);v.clear();assert.deepEqual(kept(),['first broken']);
  for(let i=0;i<3;i++){map.set(main,'second broken');assert.equal(v.read(),null);assert.equal(v.setAside(),true);}
  assert.deepEqual(kept(),['first broken','second broken'],'the same bytes are kept once');
  // Only the newest five stay, and saving goes on.
  for(let i=1;i<=6;i++){map.set(main,'number '+i);assert.equal(v.read(),null);assert.equal(v.setAside(),true);}
  assert.deepEqual(kept().sort(),[2,3,4,5,6].map(i=>'number '+i));assert.equal(v.write(state),true);
  // Without room for the move the save stays, and this visit saves nothing.
  for(const k of [...map.keys()])map.delete(k);
  map.set(main,'no room');
  const tight=vault('x',single(payload),()=>({...good,setItem(k,t){if(k!==main)throw new Error('quota');map.set(k,t);}}));
  assert.equal(tight.read(),null);assert.equal(tight.setAside(),true);assert.equal(tight.write(state),false);tight.clear();assert.equal(map.get(main),'no room');
  for(const broken of [()=>{throw new Error('blocked');},()=>undefined,()=>({getItem(){throw 1;},setItem(){throw 1;},removeItem(){throw 1;}})]){
    const b=vault('x',single(payload),broken);assert.equal(b.read(),null);assert.equal(b.write(new Uint8Array(4)),false);b.remember();b.clear();assert.equal(b.setAside(),false);
  }
});
test('a refused save survives interruption at every write and removal, even with five earlier saves',()=>{
  const key='parallax.play.trial.save',spares=Array.from({length:5},(_,i)=>key+'.kept.'+(i+1)),form=single(scenes.get('meadow'));
  // A fresh tab after each fault has only the stored bytes. Resume an
  // interrupted shift without losing a second save or keeping duplicates.
  for(const n of [0,2,5])for(let stop=1;stop<=(n===5?6:2);stop++){
    const map=new Map([[key,'earlier run']]),old=spares.slice(0,n).map((_,i)=>'earlier '+i);
    old.forEach((v,i)=>map.set(spares[i],v));
    let calls=0,blocked=true;
    const fault=()=>{if(blocked&&++calls>=stop)throw Error('quota');};
    const storage={getItem:k=>map.get(k)??null,setItem(k,v){fault();map.set(k,v);},removeItem(k){fault();map.delete(k);}};
    const open=()=>vault('trial',form,()=>storage),v=open();
    assert.equal(v.read(),null);
    assert.equal(v.setAside(),true);
    assert.equal(map.get(key),'earlier run','source still present at '+n+'/'+stop);
    const expected=[...old,'earlier run'].slice(-5);
    for(const text of expected)assert.ok([...map.values()].includes(text),'lost '+text+' at '+n+'/'+stop);
    blocked=false;
    assert.equal(v.write(new Uint8Array([1])),false);v.clear();
    assert.equal(map.get(key),'earlier run','autosave cannot replace an unarchived run');
    const again=open();
    assert.equal(again.read(),null);assert.equal(again.setAside(),true);
    assert.equal(map.has(key),false);
    assert.deepEqual(spares.map(k=>map.get(k)).filter(Boolean),expected);
    assert.equal(again.write(new Uint8Array([2])),true);
    alike(again.read(),new Uint8Array([2]));
  }
});
test('a stale tab cannot replace, remove or archive a changed save',()=>{
  const key='parallax.play.trial.save',map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};
  const open=()=>vault('trial',single(scenes.get('meadow')),()=>storage),a=open(),b=open();
  const first=new Uint8Array([1]),second=new Uint8Array([2]);
  assert.equal(a.read(),null);assert.equal(b.write(first),true);
  assert.equal(a.write(second),false,'a run appeared');a.clear();alike(a.read(),first);
  assert.equal(b.write(second),true);assert.equal(a.write(first),false);
  assert.match(a.warning,/changed/);a.clear();alike(a.read(),second);
  assert.equal(a.warning,'');
  b.clear();assert.equal(a.write(first),false,'a completed run stays completed');
  map.set(key,'damaged');assert.equal(a.read(),null);
  map.delete(key);assert.equal(b.write(second),true);
  a.setAside();assert.equal(map.size,1);alike(a.read(),second);
  assert.equal(a.write(first),true,'after reviewing the latest run');
});
test('failed reads protect progress and transient write failures can be retried',()=>{
  const key='parallax.play.trial.save',map=new Map([[key,'earlier run']]);
  let denyRead=true,denyWrite=true;
  const storage={
    getItem(k){if(denyRead&&k===key)throw Error('blocked');return map.get(k)??null;},
    setItem(k,v){if(denyWrite)throw Error('quota');map.set(k,v);},removeItem:k=>map.delete(k)
  };
  const v=vault('trial',single(scenes.get('meadow')),()=>storage),state=new Uint8Array([1]);
  assert.equal(v.read(),null);assert.match(v.warning,/storage/);
  denyRead=false;v.setAside();v.clear();assert.equal(v.write(state),false);
  assert.equal(map.get(key),'earlier run');
  denyWrite=false;assert.equal(v.read(),null);assert.equal(v.setAside(),true);
  assert.equal(v.write(state),true);const before=map.get(key);
  denyWrite=true;assert.equal(v.write(new Uint8Array([2])),false);
  assert.match(v.warning,/storage/);assert.equal(map.get(key),before);
  denyWrite=false;assert.equal(v.write(new Uint8Array([3])),true);assert.equal(v.warning,'');
});
test('drawing between ticks blends, and jumps snap',()=>{
  const g=open('meadow'),i=g.find(1);
  for(let t=0;t<60;t++)g.advance(100,0,0);
  const a=g.before.x[i],b=g.now.x[i];assert.notEqual(a,b);
  g.settle();assert.equal(g.sample(i).x,a);g.settle(true);assert.equal(g.sample(i).x,b);
  g.settle();g.before.x[i]=b-1.9;assert.equal(g.sample(i).x,b-1.9);g.before.x[i]=b-2.1;assert.equal(g.sample(i).x,b);g.dispose();
});
test('sticks turn with the camera only when walking',()=>{
  const at=(x,z,control,camera_yaw)=>{const o=aim(x,z,{control,camera_yaw});return [o.x,o.z];};
  assert.deepEqual(at(0,-1,0,0),[0,-100]);assert.deepEqual(at(0,-1,0,90),[-100,0]);assert.deepEqual(at(3,0,0,0),[100,0]);
  assert.deepEqual(at(1,1,0,0),[71,71]);assert.deepEqual(at(1,0,1,90),[100,0]);assert.deepEqual(at(1,0,2,90),[100,0]);
});
test('explicit stick plans settle through browser aim and preserve keyboard flags and level boundaries',()=>{
  const work=mkdtempSync(join(tmpdir(),'px-stick-')),file=join(work,'input.json');
  const convert=input=>{
    const before=JSON.stringify(input);
    writeFileSync(file,before);
    const raw=execFileSync(join(root,'bin/play'),['stick',file],{stdio:'pipe',maxBuffer:2<<20});
    assert.equal(readFileSync(file,'utf8'),before);
    return JSON.parse(raw);
  };
  try{
    const settings={control:0,camera_yaw:0},percent=({x,z})=>aim(x/100,z/100,settings);
    const pairs=[];
    for(let x=-100;x<=100;x++)for(let z=-100;z<=100;z++)pairs.push({ticks:1,x,z});
    for(let start=0;start<pairs.length;start+=10000){
      const raw=pairs.slice(start,start+10000);
      const {steps}=convert({steps:raw});
      assert.equal(steps.length,raw.length);
      steps.forEach((step,i)=>{
        const expected=percent(percent(raw[i]));
        assert.deepEqual(step,{ticks:1,...expected});
        assert.deepEqual(percent(step),expected);
      });
    }
    const a={x:-95,z:-33,ticks:5,dash:true,turn:4095,tilt:-1024},b={x:18,z:99,ticks:5,action:true,jump:true};
    const goals={status:'won',min_score:7,seed:4294967295};
    const before={levels:[{steps:[a]},{steps:[]},{steps:[b]}],...goals};
    const out=convert(before);
    assert.deepEqual(out,{levels:[{steps:[{...a,x:-94}]},{steps:[]},{steps:[{...b,z:98}]}],...goals});
    assert.deepEqual(convert(out),out);
    assert.deepEqual(convert({steps:[a],...goals}),{steps:[{...a,x:-94}],...goals});
    for(const bad of [{steps:[]},{steps:[{...a,x:-101}]},{steps:[a],extra:0},{steps:[a],seed:-1},
      {levels:[]},{levels:[{steps:[]}],steps:[a]},{steps:[{ticks:72000},{ticks:1}]}]){
      assert.throws(()=>convert(bad),err=>err.status===2&&err.stdout.length===0&&err.stderr.length>0);
    }
  }finally{rmSync(work,{recursive:true,force:true});}
});
test('plans are checked field by field and play in order',()=>{
  const ok=readPlan({steps:[{ticks:2,x:5},{ticks:1,jump:true,z:-100}]}),c=player(ok);
  assert.deepEqual([0,1,2,3].map(t=>{const r=c(t);return [r.x,r.z,r.buttons];}),[[5,0,0],[5,0,0],[0,-100,JUMP],[0,0,0]]);
  assert.equal(c(0).x,5);
  for(const bad of [null,[],{},{steps:[]},{steps:[{}]},{steps:[{ticks:0}]},{steps:[{ticks:1.5}]},{steps:[{ticks:1,x:101}]},{steps:[{ticks:1,fire:true}]},
    {steps:[{ticks:1,dash:1}]},{steps:[{ticks:72000},{ticks:1}]},{steps:[{ticks:1}],seed:-1},{steps:[{ticks:1}],more:1}])
    assert.throws(()=>readPlan(bad),/^Error: Plan: /,JSON.stringify(bad));
});
test('replays repeat, and a resumed replay ends the same',()=>{
  const plan={steps:Array.from({length:12},(_,i)=>({ticks:75,x:[0,80,-60][i%3],z:[-70,40][i%2],jump:i%2===0,dash:i%4===1,action:true}))};
  for(const [n,payload] of scenes){
    const one=replay(start,payload,plan,{trace:75,saveAt:75}),two=replay(start,payload,plan,{trace:75});
    assert.deepEqual(two.report,one.report,n);assert.ok(one.report.trace.length>1,n);
    assert.equal(replay(start,payload,plan,{resume:one.saved}).report.digest,one.report.digest,n);
    assert.notEqual(replay(start,payload,{steps:[{ticks:900}]}).report.digest,one.report.digest,n);
  }
  const {saved}=replay(start,scenes.get('meadow'),{steps:[{ticks:9}]},{saveAt:3});
  assert.throws(()=>replay(start,scenes.get('night'),{steps:[{ticks:9}]},{resume:saved}),/does not belong/);
  assert.equal(replay(start,scenes.get('meadow'),{steps:[{ticks:5}],status:'won'}).report.as_planned,false);
});
test('reports and save files move freely between bin/play and this page',()=>{
  const work=mkdtempSync(join(tmpdir(),'px-web-')),at=name=>join(work,name);
  const native=(...args)=>JSON.parse(execFileSync(join(root,'bin/play'),['replay',at('game'),at('plan'),...args],{stdio:['ignore','pipe','pipe']}));
  const steps=Array.from({length:20},(_,i)=>({ticks:40,x:[0,80,-60,-100,100][i%5],z:[-70,30,-100][i%3],jump:i%2===0,dash:i%4===1,action:i%3===0}));
  try{
    for(const [name,payload] of scenes){
      const plan={steps,status:'won',min_score:10};
      writeFileSync(at('game'),payload);writeFileSync(at('plan'),JSON.stringify(plan));
      const full=native('--trace','200'),{left,...report}=full;
      assert.deepEqual(replay(start,payload,plan,{trace:200}).report,report,name);
      native('--save-at','100','--state',at(name+'.native'));
      const {saved}=replay(start,payload,plan,{saveAt:100});
      assert.deepEqual(new Uint8Array(readFileSync(at(name+'.native'))),saved,name+' save');
      writeFileSync(at(name+'.web'),saved);
      assert.equal(native('--resume',at(name+'.web')).digest,full.digest,name+' continued by bin/play');
      assert.equal(replay(start,payload,plan,{resume:new Uint8Array(readFileSync(at(name+'.native')))}).report.digest,full.digest,name+' continued here');
    }
  }finally{rmSync(work,{recursive:true,force:true});}
});
// Three samples as one game, and the controls with which bin/play's test player wins it.
const trio=series(['climb','rich','waves'],['The climb','The yard','The waves'],Buffer.alloc(0)).payload;
test('a run through three levels is the one of bin/play, also from a save',()=>{
  const work=mkdtempSync(join(tmpdir(),'px-web-')),at=name=>join(work,name);
  const native=(...args)=>JSON.parse(execFileSync(join(root,'bin/play'),args.map(String),{stdio:['ignore','pipe','pipe'],maxBuffer:1<<26}));
  // `left` needs the rules' own bookkeeping, which hosts do not read.
  const known=({levels,...run})=>({...run,levels:levels.map(({left,...level})=>level)});
  try{
    writeFileSync(at('game'),trio);
    const won=native('pilot',at('game'),'--seed',4,'--plan-out',at('won')),{levels}=JSON.parse(readFileSync(at('won')));
    assert.deepEqual([won.status,won.level],['won',3]);
    const plans={won:{levels,status:'won',min_score:300},two:{levels:levels.slice(0,2)},none:{levels:[levels[0],{steps:[]}],status:'won'},
      idle:{levels:[levels[0],levels[1],{steps:Array.from({length:40},()=>({ticks:1800}))}]}};
    const seen=[];
    for(const [name,plan] of Object.entries(plans)){
      writeFileSync(at(name+'.json'),JSON.stringify(plan));
      const args=[at('game'),at(name+'.json'),'--seed',4],theirs=known(native('replay',...args,'--trace',250)),{report}=replay(start,trio,plan,{seed:4,trace:250});
      assert.deepEqual(report,theirs,name);seen.push([report.status,report.level]);
      if(name==='won'){
        const cli=execFileSync(process.execPath,[join(folder,'replay.mjs'),join(folder,'play.wasm'),...args.map(String),'--trace','250']);
        assert.deepEqual(JSON.parse(cli),theirs,'Wasm CLI includes the inherited settings');
      }
      for(const save of ['1-0','1-90','2-0'].concat(name==='won'?['2-500','3-0','3-700']:[])){
        native('replay',...args,'--save-at',save,'--state',at(name+save));
        const {saved}=replay(start,trio,plan,{seed:4,saveAt:save});
        alike(saved,new Uint8Array(readFileSync(at(name+save))),name+' saved at '+save);
        writeFileSync(at(name+save+'.web'),saved);
        assert.deepEqual(replay(start,trio,plan,{resume:saved}).report,known(native('replay',...args,'--resume',at(name+save+'.web'))),name+' from '+save);
      }
    }
    // Won, won two of three, stood in level 2, and lost level 3 by standing still.
    assert.deepEqual(seen,[['won',3],['playing',3],['playing',2],['lost',3]]);
  }finally{rmSync(work,{recursive:true,force:true});}
});
test('a run goes on, starts a level again and refuses a wrong save',()=>{
  const run=new Run(start,trio,4),{game}=run,work=mkdtempSync(join(tmpdir(),'px-web-'));let levels;
  try{
    writeFileSync(join(work,'game'),trio);
    execFileSync(join(root,'bin/play'),['pilot',join(work,'game'),'--seed','4','--plan-out',join(work,'plan')],{stdio:'pipe'});
    ({levels}=JSON.parse(readFileSync(join(work,'plan'))));
  }finally{rmSync(work,{recursive:true,force:true});}
  const {parts}=readRun({levels},3),win=()=>{const c=player(parts[run.at.level-1]);while(game.status===PLAYING){const k=c(game.tick);game.advance(k.x,k.z,k.buttons);}};
  assert.throws(()=>run.next(),/no next level yet/);assert.throws(()=>run.ahead(),/no next level yet/);
  const begun=game.digest();
  win();
  // The next level is saved while the won one is still on screen.
  const shown=game.digest(),ahead=run.ahead(),first=run.total;assert.equal(game.digest(),shown);assert.equal(run.at.level,1);
  assert.deepEqual([ahead.level,ahead.ticks,ahead.score],[2,first.ticks,first.score]);
  run.next();alike(run.record,ahead,'the card saved what really follows');assert.equal(game.seed,4);
  assert.deepEqual(game.levelEntry(),{health:3,lives:1,settings:{}});
  const entered=game.digest();
  for(let t=0;t<300;t++)game.advance(60,-60,0);
  assert.throws(()=>game.levelEntry(),/tick zero/);
  const later=run.record,digest=game.digest();assert.notEqual(digest,entered);
  run.again();assert.equal(game.digest(),entered,'the level as it was entered');assert.deepEqual([run.at.level,run.total.score],[2,first.score]);
  assert.equal(run.load(later),true);assert.equal(game.digest(),digest);
  // Whatever is wrong with a save, the run goes on as if nothing had happened.
  for(const [why,bad] of [['another level',{...later,level:3}],['level 1',{...later,level:1}],['no level 4',{...later,level:4}],['nothing carried',{...later,carried:new Uint8Array(CARRY)}],
    ['a later version',{...later,carried:later.carried.map((b,i)=>i?b:9)}],['a short state',{...later,state:later.state.slice(8)}]]){
    assert.equal(run.load(bad),false,why);assert.equal(game.digest(),digest,why);assert.deepEqual([run.at.level,run.at.score],[2,first.score],why);
  }
  for(let t=0;t<30&&game.status===PLAYING;t++)game.advance(0,0,0);
  run.start(4);assert.equal(game.digest(),begun);assert.deepEqual([run.at.level,run.at.ticks],[1,0]);
  // A trap closes the module. The level still starts again.
  run.load(later);run.again();assert.equal(game.digest(),entered);
  run.dispose();
  // A level the rules refuse is found before the first one starts.
  const parts_=split(trio).map(p=>p.slice()),player_=readPayload(parts_[1]).components;
  const at=4*(6+48+readPayload(parts_[1]).extents.length*2+readPayload(parts_[1]).placements.length*6);
  new DataView(parts_[1].buffer).setInt32(at+4,0,true);assert.ok(player_.size);
  assert.throws(()=>new Run(start,bind(parts_)),/rejected level 2/);
});
test('plans for levels are checked level by level',()=>{
  const ok=readRun({levels:[{steps:[{ticks:2,x:5}]},{steps:[]}],seed:3},3);
  assert.deepEqual(ok.parts.map(p=>p.ticks),[2,0,0]);assert.equal(ok.seed,3);
  for(const [bad,why] of [[{steps:[{ticks:1}]},/has levels/],[{levels:[]},/1 to 2/],[{levels:[{steps:[]},{steps:[]},{steps:[]}]},/1 to 2/],[{levels:[{}]},/level 1 /],[null,/object/],
    [{levels:[{steps:[]},{steps:[{ticks:0}]}]},/level 2 step 1/],[{levels:[{steps:[{ticks:72000},{ticks:1}]}]},/72000/],[{levels:[{steps:[],seed:1}]},/unknown field/]])
    assert.throws(()=>readRun(bad,2),e=>e.message.startsWith('Plan: ')&&why.test(e.message),JSON.stringify(bad));
  assert.throws(()=>readPlan({levels:[{steps:[{ticks:1}]}]}),/unknown field levels/);
});
test('quality drops only when that makes frames faster',()=>{
  const run=(cost,frames)=>{const p=new Pace(false),seen=[];for(let i=0;i<frames;i++)if(p.sample(cost(p)))seen.push(p.level);return {p,seen};};
  assert.deepEqual(run(()=>16.7,2000).seen,[]);
  // A slow GPU gains from fewer pixels.
  assert.ok(run(p=>Math.max(16.7,26*[1,.75,.62,.5,.4,.3][p.level]),6000).p.level>0);
  // A slow processor does not, so the picture stays sharp nearly always.
  let full=0,total=0;run(p=>{total++;if(p.level===0)full++;return 33;},6000);assert.ok(full/total>.9,String(full/total));
  assert.equal(new Pace().sample(NaN),false);
  for(const touch of [false,true]){const r=new Pace(touch).ratio(3840,2160,3);assert.ok(3840*2160*r*r<=(touch?1.36e6:3.71e6));}
});
test('times read the same as in the desktop player',()=>{
  // A countdown rounds up, so 0:00 means over. Results round down to tenths.
  assert.deepEqual([0,1,120,121,7200,7201].map(countdown),['0:00','0:01','0:01','0:02','1:00','1:01']);
  assert.deepEqual([0,11,12,863,864,7199,7200,72000].map(result),['0:00.0','0:00.0','0:00.1','0:07.1','0:07.2','0:59.9','1:00.0','10:00.0']);
});
test('popups show the points a combo really gave',()=>{
  // Every score step in the storm scene must equal the base worth times the streak.
  const g=open('storm'),worth=new Map([...g.info.components.values()].map(c=>[c.id,c.value]));
  let score=0,last=0,steps=0;
  for(let t=0;t<1100&&!g.status;t++){
    const dz=2-g.now.z[g.find(1)];
    g.advance(0,t<200&&Math.abs(dz)>.3?Math.sign(dz)*100:0,ACTION);
    const gains=[];
    for(let i=0;i<g.eventCount;i++){const e=g.events[i];if([2,4].includes(e.code)&&worth.get(g.now.source[g.find(e.id)]))gains.push(worth.get(g.now.source[g.find(e.id)]));}
    g.eventCount=0;
    if(gains.length){const from=streakBefore(last,g.streak,gains.length);assert.equal(gains.reduce((sum,v,i)=>sum+v*Math.min(9,from+i+1),0),g.score-score);steps++;}
    last=g.streak;score=g.score;
  }
  assert.ok(steps>5&&g.score>200,'the scene scores');
  assert.deepEqual([[0,1,1],[3,5,2],[8,9,3],[9,9,1],[9,2,2]].map(a=>streakBefore(...a)),[0,3,8,9,0]);
});
test('a camera that the player turns steers the stick and never the rules',()=>{
  const g=open('behind'),plain=open('meadow');
  assert.ok(g.turns&&!plain.turns);
  // Before anybody touches it, up on the stick is up in the picture, as with a fixed yaw.
  assert.deepEqual(aim(0,-1,g.settings,{},g.yaw),{x:0,z:-100});
  const before=g.yaw;
  g.gaze({dx:300,dy:0,x:0,y:0},.01);
  // Turned to the right, away from -Z the way is now also +X.
  const {x,z}=aim(0,-1,g.settings,{},g.yaw);
  assert.ok(x>50&&z<-50&&g.yaw!==before,x+' '+z);
  // The bits of a frame are those a plan has for the same look.
  const seen=[],spy=new Game(patched(a=>({px_tick:(s,x,z,b)=>{seen.push(b>>>0);return a.px_tick(s,x,z,b);}})),scenes.get('behind'),1);
  spy.gaze({dx:300,dy:-40},.01);spy.step(1/60,0,0,JUMP);
  const bits=seen.at(-1),turn=bits>>>9&4095,tilt=(bits|0)>>21;
  assert.equal(bits&511,256|JUMP);
  assert.equal(readPlan({steps:[{ticks:1,jump:true,turn,tilt}]}).rows[0].buttons>>>0,bits);
  const twin=open('behind');twin.watch(bits);assert.equal(twin.yaw,spy.yaw);
  for(const bad of [{turn:4096},{turn:-1},{tilt:3},{turn:1,tilt:1024},{turn:.5}])assert.throws(()=>readPlan({steps:[{ticks:1,...bad}]}),/turn|tilt/);
  // The rules do not see it: the same run with and without.
  for(let t=0;t<400;t++){g.advance(t%90-40,-100,t%50<3?DASH:0);twin.advance(t%90-40,-100,(t%50<3?DASH:0)|256|t*77777<<9);}
  assert.equal(g.digest(),twin.digest());
  // A wall behind the player brings the camera nearer, open ground does not.
  const far=twin.camera(0,0,12,2,1),free=Math.hypot(far.high,far.away);
  assert.ok(Math.abs(free-Math.hypot(2.2,5.2))<.02,String(free));
  twin.restart();const wall=twin.camera(0,0,-7.2,2,1);
  assert.ok(Math.hypot(wall.high,wall.away)<free*.6,'the row of walls holds it back');
});
test('in first person the camera is in the eyes and a model lies in the hand',()=>{
  const g=open('eyes'),near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,a+' is not '+b);
  const v=g.camera(0,0,4,2,1);
  near(v.rise,1.76);assert.deepEqual([v.high,v.away,v.tilt],[0,0,0]);
  // The player is turned to -Z in the scene, and so is the first look.
  near(Math.sin(g.yaw),0);near(Math.cos(g.yaw),1);
  const [x,y,z,yaw,pitch,size]=g.hand(0,1.76,4,0);
  // Right of somebody who looks along -Z is +X.
  assert.ok(x>.05&&y<1.7&&z<3.9&&size<1);near(Math.cos(yaw),-1);near(pitch,0);
  // The shot follows the look and the plan can say it.
  const plan=(turn,tilt)=>readPlan({steps:[{ticks:200,action:true,turn,tilt}]}).rows[0].buttons;
  const shoot=(turn,tilt)=>{const g=open('eyes');for(let t=0;t<200;t++)g.advance(0,0,plan(turn,tilt));return g.score;};
  assert.ok(shoot(2048,0)>0);assert.equal(shoot(2048,300),0);
});
test('page code stays offline, seeded and packable',()=>{
  for(const name of readdirSync(folder).filter(f=>f.endsWith('.js'))){
    const code=readFileSync(join(folder,name),'utf8').replace(/^\s*\/\/.*$/gm,'');
    assert.match(name,/^[a-z]+\.js$/);
    assert.doesNotMatch(code,/https?:|Math\.random|Date\.now|import\(|\beval\b|new Function|XMLHttpRequest|WebSocket|sendBeacon/,name);
    for(const [,to] of code.matchAll(/^(?:import|export)\b[^;]*?\bfrom\s*['"]([^'"]+)['"]/gm)){
      assert.match(to,/^\.\.?\/([a-z]+\/)?[a-zA-Z0-9_-]+\.js$/,name+' '+to);assert.ok(existsSync(join(folder,to)),name+' '+to);
    }
  }
  const html=readFileSync(join(folder,'index.html'),'utf8'),css=readFileSync(join(folder,'style.css'),'utf8');
  assert.equal(html.split('<link rel="stylesheet" href="./style.css">').length,2);
  assert.equal(html.split('<script type="module" src="./main.js"></script>').length,2);
  // A game belongs to its maker: no link and no name of ours in any page that is exported.
  assert.doesNotMatch(html,/https?:/);
  for(const page of ['play','gallery','vale','arcade'])for(const f of ['index.html','style.css','main.js'].filter(f=>existsSync(join(root,'browser',page,f))))
    assert.doesNotMatch(readFileSync(join(root,'browser',page,f),'utf8'),/apexforge/i,page+'/'+f);
  assert.doesNotMatch(readFileSync(join(root,'desktop.c'),'utf8'),/credit|Built by/,'the desktop player');
  for(const [,f] of css.matchAll(/url\(([^)]+)\)/g))assert.ok(existsSync(join(folder,'../arcade',f)),f);
  const ids=new Set([...html.matchAll(/ id="([^"]+)"/g)].map(m=>m[1]));
  for(const name of ['main.js','ui.js'])for(const [,id] of readFileSync(join(folder,name),'utf8').matchAll(/\$\('([a-z-]+)'\)/g))assert.ok(ids.has(id),name+' uses #'+id);
});
console.log(passed+' passed'+(process.exitCode?', some failed':''));
