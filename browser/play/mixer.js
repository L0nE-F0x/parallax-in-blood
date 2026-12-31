// The sound files of a game beside the sounds that sound.js makes: effects,
// voices, loops and music. PLAY.md section 15 says how they sound, and the
// desktop player does the same. Everything here is placed on the clock of the
// audio context, so a test can render it without a device.
const LEVEL=.35,SHOTS=16,SAME=4,CLICK=.01,GLIDE=.043;
// Long music is decoded in pieces of a few seconds, each with a margin on both
// sides that the decoder may spoil. In 1/25 s every rate has whole frames.
const PIECE=4,MARGIN=1/25,OVERLAP=.01,AHEAD=6,LONG=20;
// Decoded effects and voices that stay in memory.
const BUDGET=96<<20;
const NEW=0,LOADING=1,READY=2,BROKEN=3;

// Full volume up to 4 m, silence from 40 m, or what the sound says itself.
export const near=(metres,from=4,to=40)=>{const v=Math.max(0,1-Math.max(0,metres-from)/(to-from));return v*v;};
// The curve of a crossfade: two pieces in the middle of it keep their power.
const soft=f=>f*(2-f);

// A value that follows something that moves, half of the way in 30 ms.
class Glide{
  constructor(param,value){this.param=param;param.value=value;this.to=value;}
  go(value,t){if(Math.abs(value-this.to)<1e-4&&value!==0||value===this.to)return;this.to=value;this.param.setTargetAtTime(value,t,GLIDE);}
}

// A volume that moves in straight lines and knows where it is. A new line starts
// from there, also in browsers that cannot hold a value on the audio clock.
export class Ramp{
  constructor(param,value,shape=null){this.param=param;this.shape=shape;param.value=value;this.from=this.to=value;this.start=this.end=0;}
  at(t){return t>=this.end?this.to:t<=this.start?this.from:this.from+(this.to-this.from)*(t-this.start)/(this.end-this.start);}
  go(value,seconds,t){
    if(value===this.to)return;
    const now=this.at(t),p=this.param;
    this.from=now;this.to=value;this.start=t;this.end=t+seconds;
    p.cancelScheduledValues(t);
    if(!this.shape){p.setValueAtTime(now,t);p.linearRampToValueAtTime(value,this.end);return;}
    p.setValueAtTime(this.shape(now),t);
    for(let i=1;i<=12;i++)p.linearRampToValueAtTime(this.shape(now+(value-now)*i/12),t+seconds*i/12);
  }
  // Stay at the value of this moment.
  hold(t){
    if(t>=this.end)return;
    const now=this.at(t);
    this.from=this.to=now;this.start=this.end=t;
    this.param.cancelScheduledValues(t);this.param.setValueAtTime(now,t);
  }
}

// A sound file in the one form that exports write: 44 bytes, then 16 bit PCM.
export function form(head,size,least=PIECE*2){
  const v=new DataView(head),word=i=>v.getUint32(i,false);
  const channels=v.getUint16(22,true),rate=v.getUint32(24,true),frames=(size-44)/(2*channels);
  if(head.byteLength!==44||word(0)!==0x52494646||word(8)!==0x57415645||word(36)!==0x64617461||v.getUint16(20,true)!==1||
    v.getUint16(34,true)!==16||channels<1||channels>2||rate%25||!Number.isInteger(frames)||!frames||frames<rate*least)throw new Error('not a sound file of an export');
  return {channels,rate,frames};
}
// Which parts of the file hold `count` frames of endless music from frame `from`.
export function parts({channels,frames},from,count){
  const list=[],wide=2*channels;
  for(let at=(from%frames+frames)%frames;count>0;at=0){
    const run=Math.min(count,frames-at);
    list.push([44+at*wide,44+(at+run)*wide]);count-=run;
  }
  return list;
}
function header({channels,rate},bytes){
  const v=new DataView(new ArrayBuffer(44)),wide=2*channels;
  [[0,0x52494646],[8,0x57415645],[12,0x666d7420],[36,0x64617461]].forEach(([i,n])=>v.setUint32(i,n,false));
  [[4,36+bytes],[16,16],[24,rate],[28,rate*wide],[40,bytes]].forEach(([i,n])=>v.setUint32(i,n,true));
  [[20,1],[22,channels],[32,wide],[34,16]].forEach(([i,n])=>v.setUint16(i,n,true));
  return v.buffer;
}
// `seconds` of endless sound from `start` on, with a margin on both sides.
function cut(context,{blob,form},start,seconds){
  const {rate}=form;
  return decode(context,blob,form,parts(form,Math.round((start-MARGIN)*rate),Math.round((seconds+2*MARGIN)*rate)));
}
const piece=(context,file,k)=>cut(context,file,k*PIECE,PIECE+OVERLAP);
async function decode(context,blob,form,ranges){
  const size=ranges.reduce((n,[a,b])=>n+b-a,0);
  return context.decodeAudioData(await new Blob([header(form,size),...ranges.map(([a,b])=>blob.slice(a,b))]).arrayBuffer());
}

// An effect, a voice or a loop that sounds now.
class Clip{
  // `send` takes what the room answers. `loud` stands in for a distance.
  constructor(context,out,file,how,t,send=null){
    const c=context,s=this.source=c.createBufferSource(),amp=c.createGain(),split=c.createChannelSplitter(2),join=this.join=c.createChannelMerger(2);
    const {speed=1,around=false}=how;
    this.file=file;this.at=how.at??null;this.speed=speed;this.held=this.ending=this.over=false;
    // Both sides are there for a file with one channel too.
    amp.channelCount=2;amp.channelCountMode='explicit';
    s.buffer=file.buffer;s.loop=around;s.playbackRate.value=speed;
    const from=file.ring?MARGIN:0;
    if(from){s.loopStart=from;s.loopEnd=from+file.form.frames/file.form.rate;}
    let tail=s.connect(amp);
    const {sides,sent,hertz}=this.#worth(how);
    if(how.dull!==undefined){
      // The treble that walls keep. Q is in decibels here: a plain slope.
      const f=c.createBiquadFilter();
      f.type='lowpass';f.Q.value=-3.0103;this.veil=new Glide(f.frequency,hertz);tail=tail.connect(f);
    }
    tail.connect(split);
    this.sides=sides.map((v,i)=>{const g=c.createGain();split.connect(g,i);g.connect(join,0,i);return new Glide(g.gain,v);});
    if(send){this.wet=c.createGain();this.sent=new Glide(this.wet.gain,sent);tail.connect(this.wet).connect(send);}
    this.amp=new Ramp(amp.gain,1);
    join.connect(out);
    s.onended=()=>{this.over=true;join.disconnect();this.wet?.disconnect();};
    // The attack belongs to the file, so nothing fades in.
    s.start(t,from);
  }
  #worth({pan=0,metres=0,dull=0,loud}){
    const f=this.file,all=f.volume/100,d=loud??near(metres,f.near,f.far),k=all*d*(1-.6*dull);
    return {sides:[k*(1-pan),k*(1+pan)],sent:all*Math.sqrt(d)*(1-.35*dull),hertz:20000*.035**dull};
  }
  place(how,t){
    const {sides,sent,hertz}=this.#worth(how);
    this.sides.forEach((s,i)=>s.go(sides[i],t));this.sent?.go(sent,t);this.veil?.go(hertz,t);
  }
  // A held sound stands still where it is and goes on from there.
  hold(on,t){
    if(on===this.held||this.ending)return;
    this.held=on;
    const p=this.source.playbackRate;
    p.cancelScheduledValues(t);p.setValueAtTime(this.speed,t);
    if(on)p.setValueAtTime(0,t+CLICK);
    this.amp.go(on?0:1,CLICK,t);
  }
  end(seconds,t){
    if(this.ending)return;
    this.ending=true;
    if(!this.held)this.amp.go(0,seconds,t);
    this.source.stop(this.held?t:t+seconds);
  }
}

// Music that fits into memory goes round by itself.
class Whole{
  constructor(context,out,file){this.context=context;this.out=out;this.file=file;}
  begin(t){
    const s=this.source=this.context.createBufferSource();
    s.buffer=this.file.buffer;s.loop=true;s.loopEnd=Math.min(s.buffer.duration,this.file.seconds||Infinity);
    s.connect(this.out);s.start(t);
  }
  pump(){}
  end(){this.source?.stop();}
}
// Long music. The pieces overlap a little, and there both hold the same sound.
class Pieces{
  constructor(context,out,file,wait){this.context=context;this.out=out;this.file=file;this.wait=wait;this.next=1;this.busy=this.over=false;this.live=new Set();}
  begin(t){this.zero=t;this.#play(this.file.first,0);}
  pump(t){
    if(this.busy||this.over)return;
    // After a long stop of the page the missed pieces are left out.
    this.next=Math.max(this.next,Math.floor((t-this.zero)/PIECE));
    if(this.zero+this.next*PIECE>t+AHEAD)return;
    this.busy=true;
    const k=this.next++;
    this.wait(piece(this.context,this.file,k).then(buffer=>{if(!this.over)this.#play(buffer,k);},()=>{}).finally(()=>{this.busy=false;}));
  }
  #play(buffer,k){
    const c=this.context,s=c.createBufferSource(),g=c.createGain(),at=this.zero+k*PIECE,late=Math.max(0,c.currentTime-at);
    if(late>=PIECE)return;
    s.buffer=buffer;s.connect(g).connect(this.out);
    if(k){g.gain.setValueAtTime(0,at+late);g.gain.linearRampToValueAtTime(1,at+late+OVERLAP);}
    g.gain.setValueAtTime(1,at+PIECE);g.gain.linearRampToValueAtTime(0,at+PIECE+OVERLAP);
    s.start(at+late,MARGIN+late,PIECE+OVERLAP-late);
    this.live.add(s);s.onended=()=>{this.live.delete(s);g.disconnect();};
  }
  end(){this.over=true;for(const s of this.live)s.stop();}
}

export class Mixer{
  // `out` takes the files and `tunes` the music that sound.js composes. A row of
  // `rows` is {id, uri, type, kind, volume, seconds}.
  constructor(context,out,tunes,rows=[],load=uri=>fetch(uri)){
    const c=this.context=context,gain=(value,to)=>{const g=c.createGain();g.gain.value=value;g.connect(to);return g;};
    this.ducks=[];this.ducked=.35;this.cross=1.5;
    const duck=to=>{const g=gain(1,to);this.ducks.push(new Ramp(g.gain,1));return g;};
    this.out=gain(LEVEL,out);this.end=out;
    // A fader for each part, in the order of `fade`.
    this.faders=[[gain(1,this.out),gain(1,tunes)],[gain(1,this.out)],[gain(1,this.out)],[gain(1,this.out)]];
    const [[files,composed],[effects],[voices],[ambience]]=this.faders;
    this.effects=effects;this.voices=voices;this.around=duck(effects);
    this.steps=[gain(0,duck(files)),gain(0,duck(composed)),gain(0,duck(ambience))];
    // What goes into the room. The built-in sounds come to `wet` as well.
    this.wet=c.createGain();
    const sends=gain(LEVEL,this.wet),part=i=>{const g=gain(1,sends);this.faders[i].push(g);return g;};
    this.sendEffects=part(1);this.sendVoices=part(2);this.sendAround=duck(this.sendEffects);
    this.space=0;this.hall=null;this.beds=new Map();this.source=null;
    this.load=load;this.files=new Map(rows.map(r=>[r.id,{...r,state:NEW,buffer:null,used:0}]));
    this.shots=[];this.loops=new Map();this.tracks=[];this.want=null;this.voice=null;this.held=false;this.clock=0;
    // What is being fetched or decoded, for tests that wait for it.
    this.waiting=new Set();
    this.wait(this.#prepare());
  }
  // The nine numbers of a scene's room. `echo(space,rate)` gives its answer to a click.
  room(words,echo){
    const c=this.context,t=c.currentTime;
    this.ducked=words[7]/100;this.cross=Math.max(.01,words[8]/10);
    if(words[0]!==this.space){
      this.space=words[0];
      if(this.hall){this.wet.disconnect(this.hall.fold);this.hall.level.disconnect();this.hall=null;}
      const v=this.space?echo?.(this.space,c.sampleRate):null;
      if(v){
        const fold=c.createConvolver(),level=c.createGain(),buffer=c.createBuffer(2,v[0].length,c.sampleRate);
        v.forEach((side,i)=>buffer.copyToChannel(side,i));
        fold.channelCount=1;fold.channelCountMode='explicit';fold.normalize=false;fold.buffer=buffer;
        this.wet.connect(fold).connect(level).connect(this.end);this.hall={fold,level};
      }
    }
    this.hall?.level.gain.setTargetAtTime(words[1]/100,t,.02);
  }
  // Volumes of music, effects, voices and ambience, 0 to 1.
  fade(values,t){this.faders.forEach((list,i)=>list.forEach(g=>g.gain.setTargetAtTime(values[i],t,.02)));}
  // Wind, rain, insects and water, 0 to 1, and the side of the water. Null ends all.
  airs(v,t){
    if(!v){for(const clip of this.beds.values())clip.end(.3,t);this.beds.clear();return;}
    for(let k=0;k<4;k++){
      let clip=this.beds.get(k);
      if(!clip){
        if(!(v[k]>0)||!this.source)continue;
        const key='air '+k;
        if(!this.files.has(key))this.files.set(key,{id:key,kind:'air',type:'audio/wav',ring:true,volume:100,state:NEW,buffer:null,used:0,make:()=>this.source.bed(k)});
        const f=this.files.get(key);
        if(!this.#ready(f))continue;
        this.beds.set(k,clip=new Clip(this.context,this.steps[2],f,{around:true,loud:0},t));
      }
      clip.place({loud:v[k],pan:k===3?v[4]:0},t);
    }
  }
  wait(promise){this.waiting.add(promise);promise.finally(()=>this.waiting.delete(promise));return promise;}
  // Effects first, then voices, as many as may stay in memory.
  async #prepare(){
    let sum=0;
    for(const kind of ['effect','voice'])for(const f of this.files.values()){
      const size=f.seconds*2*4*48000;
      if(f.kind!==kind||sum+size>BUDGET)continue;
      sum+=size;await this.#fetch(f);
    }
  }
  // A file that is missing or damaged stays silent and stops nothing.
  #fetch(f){
    if(f.state!==NEW)return f.done;
    f.state=LOADING;
    const read=async()=>{
      const r=f.make?{ok:true,blob:async()=>new Blob([f.make()])}:await this.load(f.uri);
      if(!r.ok)throw new Error('missing');
      if(f.kind==='music'&&f.type==='audio/wav'&&f.seconds>LONG){
        f.blob=await r.blob();f.form=form(await f.blob.slice(0,44).arrayBuffer(),f.blob.size);f.first=await piece(this.context,f,0);
      }else if(f.ring){
        f.blob=await r.blob();f.form=form(await f.blob.slice(0,44).arrayBuffer(),f.blob.size,0);
        f.buffer=await cut(this.context,f,0,f.form.frames/f.form.rate);f.blob=null;
      }else f.buffer=await this.context.decodeAudioData(await r.arrayBuffer());
    };
    return f.done=this.wait(read().then(()=>{f.state=READY;if(f.kind!=='music')this.#evict(f);else if(!this.tracks.some(k=>k.f===f))this.#drop(f);},()=>{f.state=BROKEN;}));
  }
  // A loop is decoded once more, with its end before its start and its start
  // behind its end. Without them the decoder softens both, and the seam ticks.
  #ring(id){
    const f=this.files.get(id),key='loop '+id;
    if(f?.kind!=='effect'||f.type!=='audio/wav')return f;
    if(!this.files.has(key))this.files.set(key,{...f,ring:true,state:NEW,buffer:null});
    return this.files.get(key);
  }
  #ready(f){f.used=++this.clock;if(f.state===NEW)this.#fetch(f);return f.state===READY;}
  // It is read again when it comes back.
  #drop(f){f.state=NEW;f.buffer=f.blob=f.first=null;}
  // The sounds that were not heard for the longest time make room.
  #evict(kept){
    const size=f=>f.buffer.length*f.buffer.numberOfChannels*4,busy=new Set([...this.shots,...this.loops.values()].map(c=>c.file));
    const all=[...this.files.values()].filter(f=>f.buffer&&f.kind!=='music'&&f.kind!=='air').sort((a,b)=>a.used-b.used);
    let sum=all.reduce((n,f)=>n+size(f),0);
    for(const f of all){
      if(sum<=BUDGET)return;
      if(f===kept||busy.has(f))continue;
      sum-=size(f);this.#drop(f);
    }
  }

  // An effect or a voice, once. False when it is left out because its file is
  // not here yet. A voice starts late instead.
  play(id,how,t){
    const f=this.files.get(id);
    if(!f||f.kind==='music'||f.state===BROKEN)return true;
    if(f.kind==='voice'){
      // One voice at a time.
      for(const s of this.shots)if(s.file.kind==='voice')s.end(.1,t);
      this.voice=null;
    }
    if(!this.#ready(f)){
      if(f.kind!=='voice')return false;
      this.voice={f,how};return true;
    }
    this.#shoot(f,how,t);
    return true;
  }
  #shoot(f,how,t){
    const live=this.shots.filter(s=>!s.ending&&!s.over);
    if(live.length>=SHOTS)live.find(s=>s.file.kind==='effect')?.end(CLICK,t);
    const same=f.kind==='effect'?live.filter(s=>s.file===f&&!s.ending):[];
    if(same.length>=SAME)same[0].end(.03,t);
    // Who speaks from everywhere is a narrator and in no room.
    const voice=f.kind==='voice';
    this.shots.push(new Clip(this.context,voice?this.voices:this.effects,f,how,t,voice?how.at?this.sendVoices:null:this.sendEffects));
  }
  // Sounds with a place stay there while the player moves on.
  follow(place,t){for(const s of this.shots)if(s.at&&!s.ending&&!s.over)s.place(place(s.at,s),t);}
  // End an effect or a voice that still runs. 0 ends all of them.
  stop(id,t){
    for(const s of this.shots)if(!id||s.file.id===id)s.end(CLICK,t);
    if(this.voice&&(!id||this.voice.f.id===id))this.voice=null;
  }
  // The loops that should sound now, as pairs behind the music in `numbers`:
  // the sound and 1 + the row of its object, 0 for everywhere.
  repeat(numbers,place,t){
    const wanted=new Map();
    for(let i=1;i+1<numbers.length;i+=2)if(numbers[i]>0)wanted.set(numbers[i]+' '+numbers[i+1],[numbers[i],numbers[i+1]]);
    for(const [key,clip] of this.loops)if(!wanted.has(key)){clip.end(CLICK,t);this.loops.delete(key);}
    for(const [key,[id,object]] of wanted){
      const f=this.#ring(id),clip=this.loops.get(key);
      if(f?.kind!=='effect'||!clip&&!this.#ready(f))continue;
      const at=object?place(object-1):{};
      if(clip)clip.place(at,t);else this.loops.set(key,new Clip(this.context,this.around,f,{...at,around:true},t,object?this.sendAround:null));
    }
  }
  // Another run or level begins. Only the music goes on.
  quiet(t){this.stop(0,t);for(const clip of this.loops.values())clip.end(CLICK,t);this.loops.clear();}
  // Behind a menu effects, voices and loops wait. Music goes on, but softer.
  screen(level,hold,t){
    for(const s of this.steps)s.gain.setTargetAtTime(level,t,.12);
    if(hold===this.held)return;
    this.held=hold;
    for(const clip of [...this.shots,...this.loops.values()])clip.hold(hold,t);
    if(hold)for(const d of this.ducks)d.hold(t);
  }

  // The music that should play: 0 is the composed tune, -1 silence, else a file.
  // `tune` is {key, open(out)}, or null for a scene without music.
  music(want,tune){
    const f=this.files.get(want),key=want?f?.kind==='music'?'file '+want:'':tune?.key??'';
    if(key===this.want)return;
    // The very first piece starts at full volume.
    const first=this.want===null;
    this.want=key;
    if(!key||this.tracks.some(k=>k.key===key))return;
    const node=this.context.createGain();
    node.connect(this.steps[want?0:1]);
    this.tracks.push({key,node,f:want?f:null,fade:new Ramp(node.gain,first?1:0,soft),player:want?null:tune.open(node),begun:false});
  }
  #open(k){
    const c=this.context,level=c.createGain();
    level.gain.value=k.f.volume/100;level.connect(k.node);
    return k.f.blob?new Pieces(c,level,k.f,p=>this.wait(p)):new Whole(c,level,k.f);
  }
  #turn(t){
    const next=this.tracks.find(k=>k.key===this.want);
    if(next&&!next.begun&&(!next.f||this.#ready(next.f))){
      next.player??=this.#open(next);next.begun=true;next.player.begin(t);
    }
    // The old piece goes on until the new one is here, or never comes.
    if(!next||next.begun||next.f.state===BROKEN)for(const k of this.tracks){
      const to=k===next?1:0;
      k.fade.go(to,this.cross*Math.abs(to-k.fade.at(t)),t);
    }
    this.tracks=this.tracks.filter(k=>{
      if(k===next||k.begun&&k.fade.at(t)>0)return true;
      k.player?.end();k.node.disconnect();
      if(k.f?.state===READY)this.#drop(k.f);
      return false;
    });
    for(const k of this.tracks)if(k.begun)k.player.pump(t);
  }
  // Call this every frame.
  pump(t){
    if(this.voice&&!this.held&&this.voice.f.state!==LOADING){
      const {f,how}=this.voice;
      this.voice=null;
      if(this.#ready(f))this.#shoot(f,how,t);
    }
    this.shots=this.shots.filter(s=>!s.over);
    if(!this.held){
      const to=this.shots.some(s=>s.file.kind==='voice'&&!s.ending)?this.ducked:1;
      for(const d of this.ducks)d.go(to,Math.abs(to-d.at(t))/Math.max(.01,1-this.ducked)*(to<1?.3:.8),t);
    }
    this.#turn(t);
  }
  // What sounds now, for tools and tests.
  get heard(){
    const live=this.shots.filter(s=>!s.ending&&!s.over);
    return {music:this.want,shots:live.map(s=>s.file.id),loops:[...this.loops.keys()],held:this.held};
  }
}
