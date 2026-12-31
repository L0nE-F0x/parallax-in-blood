// The rules of the mixer for sound files, on a clock that this script turns.
// How it really sounds is measured in Chrome, group `files` of check.cjs.
// usage: node browser/play/checks/mixer.mjs
import assert from 'node:assert/strict';
import {form,Mixer,near,parts,Ramp} from '../mixer.js';
import {Sound} from '../sound.js';
import {Limiter} from '../limit.js';
import {readFileSync} from 'node:fs';
import {initPlay} from '../host.js';

let passed=0;
async function test(name,fn){
  try{await fn();passed++;console.log('ok    '+name);}
  catch(error){console.error('FAIL  '+name+'\n'+error.stack);process.exitCode=1;}
}
const param=()=>({value:0,cancelScheduledValues(){},setValueAtTime(){},linearRampToValueAtTime(){},setTargetAtTime(v){this.value=v;}});
// Just enough of an audio context. A decoded buffer remembers its file.
class Context{
  currentTime=0;sources=[];
  #node(more={}){return {gain:param(),connect(to){return to;},disconnect(){},...more};}
  createGain(){return this.#node();}
  createChannelSplitter(){return this.#node();}
  createChannelMerger(){return this.#node();}
  createBiquadFilter(){return this.#node({frequency:param(),Q:param()});}
  createConvolver(){return this.#node();}
  createBuffer(channels,length){return {length,copyToChannel(){}};}
  createBufferSource(){
    const s=this.#node({playbackRate:param(),start:(...a)=>{s.started=a;},stop:t=>{s.stopped=t??this.currentTime;}});
    this.sources.push(s);return s;
  }
  async decodeAudioData(bytes){
    if(!bytes.seconds)throw new Error('damaged');
    return {duration:bytes.seconds,length:bytes.seconds*48000,numberOfChannels:bytes.channels??1,sampleRate:48000};
  }
}
const row=(id,kind,seconds=1,more={})=>({id,uri:'file '+id,type:'audio/mpeg',kind,volume:100,seconds,...more});
// `late` holds back files until the test lets them through.
function setup(rows,{late=[],missing=[],damaged=[]}={}){
  const c=new Context(),gates=new Map(),reads=[];
  for(const id of late)gates.set('file '+id,Promise.withResolvers());
  const load=async uri=>{
    reads.push(uri);await gates.get(uri)?.promise;
    const r=rows.find(r=>r.uri===uri);
    return {ok:!missing.includes(r.id),arrayBuffer:async()=>({seconds:damaged.includes(r.id)?0:r.seconds,channels:r.channels})};
  };
  const m=new Mixer(c,{},{},rows,load);
  const settle=async()=>{for(let i=0;i<60;i++)await null;};
  const pump=(t=c.currentTime)=>{
    c.currentTime=t;
    for(const s of c.sources)if(s.stopped<=t&&!s.done){s.done=true;s.onended?.();}
    m.pump(t);
  };
  return {c,m,reads,settle,pump,release:async id=>{gates.get('file '+id).resolve();await settle();}};
}
const tune=(key='tune 1')=>({key,open:()=>({begin(){},pump(){},end(){}})});
const here={pan:0},loud=(m,key)=>+m.tracks.find(k=>k.key===key)?.fade.at(m.context.currentTime).toFixed(3);

// The same mix goes through soundfile/limit.blood in desk_tests.blood, and both must
// give the numbers in this list.
await test('the limiter does what the desktop does',()=>{
  const lim=new Limiter(),got=[];let seed=77;
  for(let b=0;b<40;b++){
    const l=new Float32Array(512),r=new Float32Array(512),loud=b>=10&&b<20?3:.9;
    for(let i=0;i<1024;i++){
      seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;seed>>>=0;
      (i%2?r:l)[i>>1]=Math.fround(((seed>>>8)/8388608-1)*loud);
    }
    lim.run(l,r);
    assert.ok(Math.max(...l.map(Math.abs),...r.map(Math.abs))<=.9501);
    if(b%5===4)got.push(+l[300].toFixed(4),+r[77].toFixed(4));
  }
  const want=[0.8418,0.6295,-0.2742,-0.0226,0.7844,-0.4738,-0.4653,-0.3511,-0.3514,0.2534,0.2627,-0.2839,-0.5638,-0.3223,0.721,-0.3152];
  got.forEach((v,i)=>assert.ok(Math.abs(v-want[i])<.0003,i+': '+v));assert.equal(got.length,want.length);
});

await test('a fast restart has fresh gameplay cues without a second menu click',()=>{
  const s=new Sound({music:0},{cues:{hit:1}}),started=[];
  s.context={state:'running',currentTime:1};
  s.mixer={play:id=>{started.push(id);return true;},quiet(){}};
  s.voice=type=>started.push(type);
  const play=()=>{s.cue(3);s.cue(20);s.cue(21);};
  play();s.context.currentTime=1.01;play();
  assert.deepEqual(started,[1,'sine','square'],'ordinary duplicates stay suppressed');
  s.quiet();play();
  assert.deepEqual(started,[1,'sine','square',1,'square']);
  s.context.currentTime=1.08;play();
  assert.deepEqual(started.slice(5),[1,'sine','square']);
});
await test('loudness by distance',()=>{
  assert.deepEqual([0,4,22,40,41,1000].map(m=>near(m)),[1,1,.25,0,0,0]);
  assert.equal(near(10,10,70),1);assert.equal(near(40,10,70),.25);
});
await test('a volume knows where it is and turns round there',()=>{
  const r=new Ramp(param(),1);
  r.go(0,2,10);assert.equal(r.at(10),1);assert.equal(r.at(11),.5);assert.equal(r.at(13),0);
  r.go(1,1,11);assert.equal(r.at(11),.5);assert.equal(r.at(11.5),.75);
  r.hold(11.5);assert.equal(r.at(99),.75);r.go(1,1,20);assert.equal(r.at(20.5),.875);
});
await test('at most 16 effects and voices, the oldest effect goes',async()=>{
  const {m,settle,pump}=setup([row(1,'effect'),row(2,'voice',9),row(3,'effect'),row(4,'effect'),row(5,'effect')]);await settle();
  assert.equal(m.play(2,here,0),true);
  for(let i=0;i<15;i++)m.play([1,3,4,5][i%4],here,0);
  pump();assert.equal(m.heard.shots.length,16);
  const [voice,oldest,next]=m.shots;
  m.play(5,here,0);
  assert.equal(voice.ending,false,'the voice stays');assert.equal(oldest.ending,true);assert.equal(next.ending,false);
  assert.equal(m.heard.shots.length,16);
  // What has ended leaves room.
  for(const s of m.shots.slice(2,6))s.source.onended();
  m.play(1,here,.1);assert.equal(m.shots.filter(s=>s.ending).length,1);assert.equal(m.heard.shots.length,13);
  pump(.2);assert.equal(m.shots.length,13,'ended ones are cleared away');
});
await test('one voice at a time, and music makes room for it',async()=>{
  const {m,c,settle,pump}=setup([row(1,'voice',9),row(2,'voice',9),row(3,'effect',9)]);await settle();
  m.play(1,here,0);pump(0);const [first]=m.shots;
  pump(.15);assert.ok(Math.abs(m.ducks[0].at(.15)-.675)<1e-9);pump(.3);
  assert.ok(m.ducks.length>=4&&m.ducks.every(d=>Math.abs(d.at(.3)-.35)<1e-6));
  m.play(2,here,1);assert.equal(first.source.stopped,1.1,'the last one ends in 0.1 s');
  pump(1);assert.deepEqual(m.heard.shots,[2]);assert.equal(+m.ducks[0].at(1).toFixed(6),.35,'and the music stays down');
  m.stop(2,2);pump(2);assert.ok(Math.abs(m.ducks[0].at(2.4)-.675)<1e-9);pump(2.8);assert.equal(+m.ducks[0].at(2.8).toFixed(6),1);
  m.play(3,here,3);pump(3);assert.equal(m.ducks[0].to,1,'an effect ducks nothing');assert.equal(c.sources.length,3);
});
await test('a voice starts late, an effect is left out',async()=>{
  const {m,pump,settle,release}=setup([row(1,'effect'),row(2,'voice',9),row(3,'voice',9)],{late:[1,2,3]});
  assert.equal(m.play(1,here,0),false,'the built-in sound may take its place');
  assert.equal(m.play(2,here,0),true);pump(0);assert.deepEqual(m.heard.shots,[]);
  await release(1);await release(2);pump(1);assert.deepEqual(m.heard.shots,[2]);
  assert.equal(m.play(1,here,1),true);
  // A voice that was ended or followed by another never comes.
  m.play(3,here,2);m.stop(3,2);await release(3);pump(3);assert.equal(m.heard.shots.includes(3),false);
  const b=setup([row(3,'voice',9),row(2,'voice',9)],{late:[2]});await b.settle();
  b.m.play(2,here,0);b.m.play(3,here,0);await b.release(2);b.pump(1);
  assert.deepEqual(b.m.heard.shots,[3]);
});
await test('missing, damaged and unknown files are silent',async()=>{
  const {m,pump,settle,reads}=setup([row(1,'effect'),row(2,'effect'),row(3,'music',30)],{missing:[1,3],damaged:[2]});await settle();
  for(const id of [1,2,3,60])assert.equal(m.play(id,here,0),true,'no built-in sound for '+id);
  m.repeat([0,1,0,2,0,60,0],()=>here,0);assert.deepEqual(m.heard.loops,[]);
  m.music(0,tune());pump(0);m.music(3,tune());pump(1);await settle();pump(2);pump(3.5);
  assert.equal(m.tracks.some(k=>k.key==='tune 1'),false,'the old music ends');
  m.play(1,here,4);await settle();assert.equal(reads.filter(u=>u==='file 1').length,1,'and is not fetched again');
});
await test('loops follow the numbers of the rules',async()=>{
  const {m,c,settle}=setup([row(1,'effect'),row(2,'effect'),row(3,'voice')]);await settle();
  const at=i=>({pan:i/10,metres:4+36*(1-Math.SQRT1_2),dull:0}),n=(...loops)=>[0,...loops,...Array(16-loops.length).fill(0)];
  m.repeat(n(1,0,1,4,0,0,2,1),at,0);assert.deepEqual(m.heard.loops,['1 0','1 4','2 1']);
  const [everywhere,placed]=[...m.loops.values()];
  assert.deepEqual(everywhere.sides.map(s=>s.to),[1,1]);
  assert.deepEqual(placed.sides.map(s=>+s.to.toFixed(3)),[.35,.65],'row 3 of the game');assert.equal(placed.source.loop,true);
  m.repeat(n(1,4,3,0),()=>({pan:0,metres:22,dull:0}),1);
  assert.deepEqual(m.heard.loops,['1 4'],'a voice is no loop');assert.equal(everywhere.source.stopped,1.01);
  assert.deepEqual(placed.sides.map(s=>+s.to.toFixed(6)),[.25,.25]);assert.equal(c.sources.length,3,'the same loop goes on');
});
await test('behind a menu sounds wait and go on where they were',async()=>{
  const {m,settle,pump}=setup([row(1,'effect',9),row(2,'voice',9),row(3,'voice',9)],{late:[3]});await settle();
  m.play(1,{pan:0,speed:1.5},0);m.play(2,here,0);m.repeat([0,1,0],()=>here,0);pump(0);pump(.15);
  const rates=[],clip=m.shots[0];clip.source.playbackRate.setValueAtTime=(v,t)=>rates.push([v,+t.toFixed(3)]);
  m.screen(.32,true,.15);const duck=m.ducks[0].at(.15);
  assert.deepEqual(rates,[[1.5,.15],[0,.16]]);assert.ok([...m.shots,...m.loops.values()].every(s=>s.held&&s.amp.to===0));
  pump(5);assert.equal(m.ducks[0].at(5),duck,'the music stays as it was');
  m.screen(1,false,6);assert.deepEqual(rates.at(-1),[1.5,6]);assert.equal(clip.amp.to,1);
  // A new run ends them, also from a menu.
  m.screen(.81,true,7);m.quiet(8);assert.deepEqual(m.heard,{music:null,shots:[],loops:[],held:true});assert.equal(clip.source.stopped,8);
});
await test('a fifth equal effect ends the first of them',async()=>{
  const {m,settle}=setup([row(1,'effect'),row(2,'effect')]);await settle();
  m.play(2,here,0);for(let i=0;i<5;i++)m.play(1,here,0);
  assert.deepEqual(m.shots.map(s=>s.ending),[false,true,false,false,false,false]);
});
await test('walls, distances and places of a file',async()=>{
  const {m,settle}=setup([row(1,'effect',9,{near:10,far:70})]);await settle();
  m.play(1,{pan:0,metres:40,dull:0,at:[1,2,3]},0);const [clip]=m.shots;
  assert.deepEqual(clip.sides.map(s=>s.to),[.25,.25]);assert.equal(clip.veil.to,20000);assert.equal(clip.sent.to,.5);
  m.follow((at,key)=>{assert.deepEqual(at,[1,2,3]);assert.equal(key,clip);return {pan:0,metres:0,dull:1};},1);
  assert.ok(Math.abs(clip.sides[0].to-.4)<1e-9&&Math.abs(clip.veil.to-700)<1e-6&&Math.abs(clip.sent.to-.65)<1e-9);
});
await test('beds begin when a scene wants them, and faders and the room reach their parts',async()=>{
  const {m,settle}=setup([row(1,'voice',9)]);await settle();const made=[];
  m.source={bed:k=>{made.push(k);return new Uint8Array(44);}};
  m.airs([0,0,0,0,0],0);await settle();assert.deepEqual(made,[]);
  m.airs([.5,0,0,.2,-.3],0);await settle();assert.deepEqual(made,[0,3]);
  m.airs(null,1);assert.equal(m.beds.size,0);
  m.fade([.1,.2,.3,.4],0);assert.deepEqual(m.faders.map(l=>l.map(g=>g.gain.value)),[[.1,.1],[.2,.2],[.3,.3],[.4]]);
  const asked=[];m.room([4,50,100,0,0,0,0,80,30],(...a)=>{asked.push(a);return [new Float32Array(4),new Float32Array(4)];});
  assert.equal(asked[0][0],4);assert.equal(m.hall.level.gain.value,.5);assert.equal(m.cross,3);
  m.play(1,{},0);m.pump(0);assert.equal(m.ducks[0].to,.8);
  m.room([0,100,100,0,0,0,0,35,15],null);assert.equal(m.hall,null);
});
await test('music crosses in 1.5 s, and the first starts at once',async()=>{
  const {m,settle,pump,release}=setup([row(1,'music',30),row(2,'music',30)],{late:[2]});
  m.music(1,tune());pump(0);await settle();pump(.1);assert.equal(loud(m,'file 1'),1);
  m.music(2,tune());pump(1);pump(3);assert.equal(loud(m,'file 1'),1,'goes on until the next is here');
  await release(2);pump(4);pump(4.5);assert.equal(loud(m,'file 1'),.667);assert.equal(loud(m,'file 2'),.333);
  // Back in the middle: both turn round where they are.
  m.music(1,tune());pump(4.5);pump(4.75);assert.equal(loud(m,'file 1'),.833);assert.equal(loud(m,'file 2'),.167);
  pump(5);assert.equal(loud(m,'file 1'),1);assert.equal(m.tracks.length,1);assert.equal(m.files.get(2).buffer,null,'and its memory is free');
  m.music(0,tune());pump(6);pump(6.75);assert.equal(loud(m,'tune 1'),.5);
  m.music(-1,tune());pump(6.75);pump(8.3);assert.equal(m.tracks.length,0,'silence');
  m.music(0,null);pump(9);assert.equal(m.heard.music,'');
});
await test('music that nobody waits for any more is dropped',async()=>{
  const {m,settle,pump,release}=setup([row(1,'music',30)],{late:[1]});
  m.music(1,tune());pump(0);m.music(0,tune());pump(1);assert.deepEqual(m.tracks.map(k=>k.key),['tune 1']);
  await release(1);assert.equal(m.files.get(1).buffer,null);await settle();
});
await test('only so many decoded files stay',async()=>{
  // Five effects of 60 s in stereo are 115 MB, and 96 may stay.
  const {m,settle,pump}=setup([1,2,3,4,5].map(id=>row(id,'effect',60,{channels:2})));await settle();
  const kept=()=>[...m.files.values()].filter(f=>f.buffer).map(f=>f.id);
  assert.deepEqual(kept(),[1,2,3,4],'loaded ahead');
  m.play(1,here,0);m.play(3,here,0);m.shots[1].source.onended();pump(.1);
  assert.equal(m.play(5,here,1),false);await settle();assert.deepEqual(kept(),[1,3,4,5],'the one that was never heard goes first');
  assert.equal(m.play(2,here,2),false);await settle();assert.deepEqual(kept(),[1,2,3,5]);
  assert.equal(m.play(4,here,3),false);await settle();assert.deepEqual(kept(),[1,2,4,5],'the oldest one still sounds and stays');
});
await test('pieces of a long file go round its end',()=>{
  const f={channels:2,rate:8000,frames:100};
  assert.deepEqual(parts(f,10,20),[[84,164]]);
  assert.deepEqual(parts(f,-5,10),[[424,444],[44,64]]);
  assert.deepEqual(parts(f,390,20),[[404,444],[44,84]]);
  const head=(change=()=>{})=>{
    const v=new DataView(new ArrayBuffer(44));
    [[0,'RIFF'],[8,'WAVE'],[36,'data']].forEach(([i,s])=>[...s].forEach((ch,k)=>v.setUint8(i+k,ch.charCodeAt(0))));
    v.setUint16(20,1,true);v.setUint16(22,2,true);v.setUint32(24,44100,true);v.setUint16(34,16,true);change(v);return v.buffer;
  };
  const size=44+44100*4*30;
  assert.deepEqual(form(head(),size),{channels:2,rate:44100,frames:44100*30});
  for(const [why,change,n] of [['cut off',()=>{},size-1],['8 bit',v=>v.setUint16(34,8,true)],['three channels',v=>v.setUint16(22,3,true)],['no WAV',v=>v.setUint8(0,0)],['odd rate',v=>v.setUint32(24,44101,true)],['empty',()=>{},44]])
    assert.throws(()=>form(head(change),n??size),/not a sound file/,why);
});
await test('the module makes beds and rooms',()=>{
  const api=initPlay(readFileSync(new URL('../play.wasm',import.meta.url)))(),at=api.blood_alloc(4<<20,16);
  for(let k=0;k<4;k++){
    const size=api.px_bed(k,0,0),t=performance.now();
    assert.equal(api.px_bed(k,at,size),size);
    const took=performance.now()-t,raw=new Uint8Array(api.memory.buffer,at,size).slice(),v=new Int16Array(raw.buffer,44);
    form(raw.buffer.slice(0,44),size,5);
    const rms=Math.sqrt(v.reduce((s,x)=>s+x*x,0)/v.length)/32768;
    assert.ok(rms>.04&&rms<.14&&took<1500,'bed '+k+': '+rms+' in '+took+' ms');console.log('      bed '+k+' in '+took.toFixed(0)+' ms');
  }
  assert.equal(api.px_bed(4,0,0),0);assert.equal(api.px_echo(0,48000,0,0),0);assert.equal(api.px_echo(6,48000,0,0),0);
  const loud=[1,2,3,4,5].map(space=>{
    const n=api.px_echo(space,48000,0,0),t=performance.now();api.px_echo(space,48000,at,2*n);
    const took=performance.now()-t,v=new Float32Array(api.memory.buffer,at,2*n);assert.ok(took<1500);
    return Math.sqrt(v.reduce((s,x)=>s+x*x,0)/2);
  });
  [.15,.26,.30,.40,.58].forEach((want,i)=>assert.ok(Math.abs(loud[i]-want)<.03,'room '+(i+1)+': '+loud[i]));
});
console.log(passed+' passed'+(process.exitCode?', some failed':''));
