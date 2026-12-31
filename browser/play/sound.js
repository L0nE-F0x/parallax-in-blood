// Sound effects and music made from oscillators and noise. The sound files of a
// game are in mixer.js. Nothing plays before a player's gesture.
import {EVENT_NAMES} from './host.js';
import {Mixer} from './mixer.js';
import {limiter} from './limit.js';

const ratio=n=>440*2**((n-69)/12);

// Five moods: beats per minute, key, scale steps, chord roots in scale steps,
// and which layers play. One step is a sixteenth note.
const moods=[null,
  {bpm:74,key:60,scale:[0,2,4,7,9],full:[0,2,4,5,7,9,11],chords:[0,5,3,4],lead:'sine',leadGain:.1,density:.26,pad:.055,bass:[1,0,0,0,0,0,0,0,.6,0,0,0,0,0,0,0],kick:0,hat:0,snare:0,echo:.42},
  {bpm:112,key:57,scale:[0,2,4,7,9],full:[0,2,4,5,7,9,10],chords:[0,6,3,0],lead:'triangle',leadGain:.12,density:.5,pad:.032,bass:[1,0,0,.6,0,0,.8,0,1,0,0,.6,0,0,.8,0],kick:[1,0,0,0,0,0,.5,0,1,0,0,0,0,0,0,0],hat:.35,snare:[0,0,0,0,1,0,0,0,0,0,0,0,1,0,0,.3],echo:.26},
  {bpm:128,key:52,scale:[0,3,5,7,10],full:[0,1,3,5,7,8,10],chords:[0,0,5,1],lead:'sawtooth',leadGain:.05,density:.32,pad:.03,bass:[1,0,.7,0,.9,0,.7,.4,1,0,.7,0,.9,0,.7,.5],kick:[1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,.5],hat:.5,snare:[0,0,0,0,.7,0,0,0,0,0,0,0,.7,0,.35,0],echo:.2},
  {bpm:124,key:62,scale:[0,2,4,7,9],full:[0,2,4,5,7,9,11],chords:[0,4,5,3],lead:'square',leadGain:.045,density:.62,pad:.026,bass:[1,0,0,0,0,0,.8,0,0,0,1,0,0,0,.7,0],kick:[1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0],hat:.45,snare:[0,0,0,0,1,0,0,0,0,0,0,0,1,0,0,0],echo:.22},
  {bpm:86,key:57,scale:[0,2,3,7,8],full:[0,2,3,5,7,8,11],chords:[0,5,1,4],lead:'sine',leadGain:.11,density:.36,pad:.05,bass:[1,0,0,0,0,0,0,0,0,0,0,.5,0,0,0,0],kick:0,hat:0,snare:0,echo:.5}
];

// The composed music of one mood. The mixer fades it like any other piece.
class Tune{
  constructor(sound,settings,out){
    this.sound=sound;this.out=out;this.mood=moods[settings.music];this.tempo=(settings.tempo||100)/100;
    this.seed=settings.music*977+settings.tempo;this.step=0;this.next=0;
    const c=sound.context,delay=c.createDelay(1),back=c.createGain(),wet=c.createGain(),soft=c.createBiquadFilter();
    delay.delayTime.value=Math.min(.9,45/(this.mood.bpm*this.tempo));back.gain.value=.38;wet.gain.value=this.mood.echo;
    soft.type='lowpass';soft.frequency.value=2400;
    this.echo=c.createGain();this.echo.connect(delay);delay.connect(soft).connect(back).connect(delay);soft.connect(wet).connect(out);
  }
  begin(t){this.next=t+.06;}
  // Notes are placed a little ahead on the audio clock.
  pump(t){
    if(this.sound.muted)return;
    const beat=60/(this.mood.bpm*this.tempo)/4;
    if(this.next<t)this.next=t+.06;
    while(this.next<t+.28){this.#sixteenth(this.mood,this.step++,this.next,beat);this.next+=beat;}
  }
  end(){this.echo.disconnect();}
  #random(n){let t=Math.imul(this.seed+n*0x9e3779b1^n>>>15,0x85ebca6b);t=Math.imul(t^t>>>13,0xc2b2ae35);return ((t^t>>>16)>>>0)/4294967296;}
  #sixteenth(m,n,at,beat){
    const s=n%16,bar=n>>4,part=bar>>2,chord=m.chords[bar%4],out=this.out,deg=i=>m.key+12*Math.floor(i/7)+m.full[(i%7+7)%7];
    if(s===0&&m.pad)for(const i of [0,2,4])this.sound.voice('triangle',ratio(deg(chord+i)),ratio(deg(chord+i)),at,beat*17,m.pad,{out,attack:beat*3,pan:(i-2)*.2,echo:this.echo});
    const low=m.bass[s];
    if(low&&(bar>0||m.kick===0))this.sound.voice('triangle',ratio(deg(chord)-24),ratio(deg(chord)-24),at,beat*2.3,.24*low,{out,cut:700});
    if(bar>=1){
      if(m.kick&&m.kick[s])this.sound.voice('sine',135,44,at,.17,.36*m.kick[s],{out});
      if(m.snare&&m.snare[s]&&bar>=2){this.sound.voice('noise',1900,1300,at,.13,.17*m.snare[s],{out});this.sound.voice('triangle',210,150,at,.08,.09*m.snare[s],{out});}
      if(m.hat&&(s%2===0||this.#random(n)>.7))this.sound.voice('noise',8200,7600,at,.04,.06*m.hat*(s%4===2?1.6:1),{out,pan:.25});
    }
    // The tune repeats A A B A, so it sounds written and not random.
    const phrase=[0,0,1,0][part%4]+(part>>3)*2,slot=(bar%4)*16+s;
    if(s%2===0&&bar>=1&&this.#random(phrase*131+slot*7+3)<m.density*(s%4===0?1.35:.7)){
      const pick=Math.floor(this.#random(phrase*57+slot*13+11)*m.scale.length),high=this.#random(phrase+slot*5)>.62?12:0;
      const f=ratio(m.key+m.scale[pick]+(m.key>58?0:12)+high),long=beat*(2+2*Math.floor(this.#random(slot+phrase*3)*3));
      this.sound.voice(m.lead,f,f,at,long,m.leadGain,{out,cut:m.lead==='sine'?0:3200,echo:this.echo,pan:-.15+.3*this.#random(slot),attack:.012});
    }
  }
}

export class Sound{
  // `sounds` and `cues` are the files of the game, see PLAY.md section 15.
  constructor(settings,{muted=false,sounds=[],cues={},load}={}){
    this.muted=muted;this.load=load;this.sounds=sounds;
    this.cues=EVENT_NAMES.map(name=>cues[name]);
    this.cues[25]=cues.thunder; // A host cue. It never takes a gameplay event slot.
    this.context=this.mixer=null;this.last=new Float64Array(32);this.step=0;
    this.source=this.room=null;this.volumes=[1,1,1,1];this.held=false;this.chosen=0;
    this.level(settings);
  }
  // Each level has its own music, and its own room.
  level(settings,room=null){this.settings=settings;this.room=room;this.#furnish();}
  #furnish(){
    if(!this.mixer||!this.room)return;
    this.mixer.source=this.source;this.mixer.room(this.room,this.source?.echo);
  }
  // Volumes of music, effects, voices and ambience, 0 to 1.
  fade(values){
    this.volumes=values;
    if(!this.context)return;
    const t=this.context.currentTime;
    this.effects.gain.setTargetAtTime(.9*values[1],t,.02);this.mixer.fade(values,t);
  }
  // Only call this from a click, key or touch.
  unlock(){
    if(!globalThis.AudioContext||this.muted)return;
    if(!this.context){
      try{
        const c=this.context=new AudioContext({latencyHint:'interactive'});
        // Zero is a real trigger time. A fresh clock has no previous cues.
        this.last.fill(-Infinity);
        this.master=c.createGain();this.master.gain.value=.8;
        const limit=c.createDynamicsCompressor();limit.threshold.value=-14;limit.ratio.value=6;limit.release.value=.18;
        this.effects=c.createGain();this.effects.gain.value=.9;this.effects.connect(this.master);
        this.band=c.createGain();this.band.gain.value=.95;this.band.connect(this.master);
        this.extra=c.createGain();
        const all=limiter(c,c.destination);
        this.master.connect(limit).connect(all);this.extra.connect(all);
        this.hiss=c.createBuffer(1,c.sampleRate,c.sampleRate);
        const d=this.hiss.getChannelData(0);let s=9;
        for(let i=0;i<d.length;i++){s=Math.imul(s,1664525)+1013904223|0;d[i]=s/2147483648;}
        this.mixer=new Mixer(c,this.extra,this.band,this.sounds,this.load);
        this.mixer.screen(this.step,this.held,c.currentTime);
        const tap=c.createGain();
        tap.gain.value=.8;this.effects.connect(tap).connect(this.mixer.wet);
        this.#furnish();this.fade(this.volumes);
      }catch{this.context=this.mixer=null;return;}
    }
    if(this.context.state==='suspended')this.context.resume().catch(()=>{});
  }
  mute(value){
    this.muted=value;
    if(!value)this.unlock();
    if(!this.context)return;
    this.master.gain.setTargetAtTime(value?0:.8,this.context.currentTime,.02);
    this.extra.gain.setTargetAtTime(value?0:1,this.context.currentTime,.02);
  }
  voice(type,from,to,at,length,gain,{pan=0,attack=.005,out=this.effects,cut=0,echo=null}={}){
    const c=this.context,noise=type==='noise',source=noise?c.createBufferSource():c.createOscillator(),env=c.createGain();
    let tail=source;
    if(noise){
      source.buffer=this.hiss;source.loop=true;
      const f=c.createBiquadFilter();f.type='bandpass';f.Q.value=.9;
      f.frequency.setValueAtTime(from,at);f.frequency.exponentialRampToValueAtTime(to,at+length);tail=source.connect(f);
    }else{
      source.type=type;source.frequency.setValueAtTime(from,at);
      if(to!==from)source.frequency.exponentialRampToValueAtTime(to,at+length);
      if(cut){const f=c.createBiquadFilter();f.type='lowpass';f.frequency.setValueAtTime(cut,at);f.frequency.exponentialRampToValueAtTime(Math.max(120,cut*.35),at+length);tail=source.connect(f);}
    }
    env.gain.setValueAtTime(0,at);env.gain.linearRampToValueAtTime(gain,at+attack);env.gain.exponentialRampToValueAtTime(.0001,at+Math.max(attack+.01,length));
    tail=tail.connect(env);
    if(pan&&c.createStereoPanner){const p=c.createStereoPanner();p.pan.value=Math.max(-.8,Math.min(.8,pan));tail=tail.connect(p);}
    tail.connect(out);if(echo)tail.connect(echo);
    source.start(at);source.stop(at+length+.03);
  }
  // One cue per event code in PLAY.md section 8. `step` raises a streak.
  cue(code,pan=0,step=0){
    const c=this.context;
    if(!c||this.muted||c.state!=='running')return;
    const t=c.currentTime;
    if(t-this.last[code]<.045)return;
    this.last[code]=t;
    const v=(type,a,b,length,gain,delay=0)=>this.voice(type,a,b,t+delay,length,gain,{pan});
    const up=2**(Math.min(step,12)/12),file=this.cues[code];
    // A file in its place, or 0 for silence.
    if(file===0||file&&this.mixer.play(file,{pan:Math.max(-.8,Math.min(.8,pan)),speed:code===2?up:1},t))return;
    switch(code){
      case 1:v('noise',900,2600,.2,.3);v('sine',240,120,.16,.12);break;
      case 2:v('sine',880*up,880*up,.09,.16);v('sine',1318*up,1318*up,.22,.15,.06);v('triangle',2637*up,2637*up,.16,.04,.06);break;
      case 3:v('noise',1300,180,.3,.5);v('sawtooth',220,70,.26,.17);v('sine',120,46,.3,.4);break;
      case 4:v('noise',2400,300,.26,.34);v('square',420,90,.2,.1);v('sine',180,60,.24,.34);v('triangle',660,1320,.14,.1,.07);break;
      case 5:v('square',190,150,.05,.14);v('sine',620,930,.16,.16,.05);break;
      case 6:[523,659,784,1047,1319].forEach((f,i)=>{v('triangle',f,f,.5,.17,i*.11);v('sine',f/2,f/2,.5,.1,i*.11);});v('noise',3000,7000,.9,.05,.4);break;
      case 7:[392,349,311,233].forEach((f,i)=>v('triangle',f,f*.985,.55,.19,i*.19));v('sine',98,49,1.2,.3,.5);break;
      case 8:v('square',980,240,.1,.075);v('noise',3200,900,.07,.16);break;
      case 9:v('sine',260,620,.17,.2);v('triangle',520,1100,.12,.05);break;
      case 10:v('sine',130,62,.1,.32);v('noise',420,160,.09,.2);break;
      case 11:v('noise',260,120,.6,.34);v('sine',74,58,.55,.3);[392,587,784].forEach((f,i)=>v('triangle',f,f,.32,.1,.2+i*.09));break;
      case 12:[440,660,880].forEach((f,i)=>v('sine',f,f,.42,.15,i*.09));break;
      case 13:[1175,1568,2093].forEach((f,i)=>v('triangle',f,f,.26,.1,i*.07));break;
      case 14:v('sawtooth',220,880,.34,.055);[660,880,1320].forEach((f,i)=>v('sine',f,f*1.01,.3,.13,i*.07));break;
      case 15:v('sine',90,330,.26,.22);v('noise',500,1700,.24,.12);break;
      case 16:v('noise',5200,2100,.07,.2);v('square',1500,700,.05,.04);break;
      case 17:v('sine',740,740,.09,.1);v('sine',988,988,.16,.09,.09);break;
      case 18:v('noise',240,150,.13,.2);break;
      case 19:v('sine',220,880,.5,.15);v('noise',700,3200,.45,.08);break;
      case 20:v('sine',620,500,.06,.12);break;            // menu
      case 21:v('square',880,880,.05,.05);break;          // last seconds
      case 25:v('noise',480,86,.185,.38);v('noise',105,42,.92,.34,.034);v('sine',73,47,.81,.14,.16);break;
      case 26:v('sine',1480,1480,.08,.13);v('sine',1976,1976,.26,.15,.062);v('triangle',3951,3951,.18,.03,.062);break; // bought or chosen
    }
  }
  // How loud the music is on this screen, and whether the game waits behind it.
  screen(step,held){
    this.step=step;this.held=held;
    this.mixer?.screen(step,held,this.context.currentTime);
  }
  // Another run or level begins. The music goes on.
  quiet(){
    this.chosen=0;
    // Reset gameplay retriggers even on a quick restart. The menu click
    // (20) can cross this transition and still needs its own debounce.
    this.last.fill(-Infinity,1,20);
    this.last.fill(-Infinity,21);
    this.mixer?.quiet(this.context.currentTime);
  }
  // A sound file of a rule, once.
  play(id,how){if(this.#on)this.mixer.play(id,how,this.context.currentTime);}
  halt(id){this.mixer?.stop(id,this.context.currentTime);}
  // What the rules want to hear now, see `heard` in host.js. `place` gives the
  // place of a row of the game, `stays` that of a sound which began somewhere.
  hear(numbers,place,stays){
    this.chosen=numbers[0];
    if(!this.#on)return;
    this.mixer.repeat(numbers,place,this.context.currentTime);
    if(stays)this.mixer.follow(stays,this.context.currentTime);
  }
  // The beds of the scene, see airs in ears.js.
  airs(values){if(this.#on)this.mixer.airs(values,this.context.currentTime);}
  // A hidden page is silent, whatever still plays.
  sleep(on){
    if(!this.context)return;
    (on?this.context.suspend():this.context.resume()).catch(()=>{});
  }
  get #on(){return !!this.context&&!this.muted&&this.context.state==='running';}
  // Call every frame.
  pump(){
    const c=this.context,s=this.settings;
    if(!c||c.state!=='running')return;
    this.mixer.music(this.chosen||s.soundtrack||0,moods[s.music]?{key:'tune '+s.music+' '+s.tempo,open:out=>new Tune(this,s,out)}:null);
    this.mixer.pump(c.currentTime);
  }
  dispose(){this.context?.close().catch(()=>{});this.context=this.mixer=null;}
}
