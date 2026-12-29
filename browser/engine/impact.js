// Short collision cues for game hosts. The caller unlocks audio with a
// gesture. Keep the primitive independent of play state and never queue a
// delayed hit after suspension or a switch to a different level.
export class ImpactBus{
  constructor(){
    this.enabled=true;this.voices=new Set();this.peak=0;this.fired=0;
  }
  unlock(){
    if(!this.enabled||!globalThis.AudioContext)return;
    if(!this.ctx||this.ctx.state==='closed'){
      this.ctx=new AudioContext();
      const c=this.ctx;
      this.out=c.createGain();this.out.gain.value=.45;
      this.out.connect(c.destination);
      this.noise=c.createBuffer(1,Math.ceil(c.sampleRate*.35),c.sampleRate);
      let seed=0x293ff;
      const wave=this.noise.getChannelData(0);
      for(let i=0;i<wave.length;i++){
        seed=(Math.imul(1664525,seed)+1013904223)>>>0;
        wave[i]=seed/2147483648-1;
      }
    }
    if(this.ctx.state==='suspended')this.ctx.resume().catch(()=>{});
  }
  setEnabled(on){this.enabled=on;if(!on)this.stop();}
  stop(){
    for(const v of this.voices){v.source.stop();v.finish();}
  }
  close(){
    this.stop();
    if(this.ctx)this.ctx.close().catch(()=>{});
    this.ctx=null;
  }
  // p is horizontal position relative to the listener, -1 left to +1 right.
  // Intensity, duration and filter limits bound all calls including bad inputs.
  play(material,p=0,intensity=1){
    const c=this.ctx;
    if(!this.enabled||c?.state!=='running'||!Number.isFinite(p)||!Number.isFinite(intensity)||intensity<=0)return false;
    const recipe=material==='wood'?[168,.18,.75,1900]:material==='metal'?[814,.29,.26,4600]:
      material==='water'?[92,.34,.49,830]:material==='spring'?[305,.19,.40,3200]:null;
    if(!recipe)return false;
    const [pitchHz,span,gain,cutoff]=recipe,now=c.currentTime;
    const left=Math.max(-1,Math.min(1,p));
    for(const rough of [true,false]){
      if(this.voices.size>=12){
        const oldest=this.voices.values().next().value;
        oldest.source.stop();oldest.finish();
      }
      const source=rough?c.createBufferSource():c.createOscillator();
      const filter=c.createBiquadFilter(),env=c.createGain(),stereo=c.createStereoPanner();
      stereo.pan.value=left;
      filter.type='lowpass';filter.frequency.value=cutoff;
      if(rough)source.buffer=this.noise;
      else{
        source.type=material==='metal'?'sine':'triangle';
        source.frequency.setValueAtTime(pitchHz,now);
        source.frequency.exponentialRampToValueAtTime(pitchHz*(material==='metal'?.92:.28),now+span);
      }
      env.gain.setValueAtTime(.00001,now);
      env.gain.exponentialRampToValueAtTime(Math.max(.00001,(rough?.48:1)*gain*Math.min(intensity,1)),now+.004);
      env.gain.exponentialRampToValueAtTime(.00001,now+span);
      source.connect(filter);filter.connect(env);env.connect(stereo);stereo.connect(this.out);
      const voice={source,finish:()=>{
        if(!this.voices.delete(voice))return;
        for(const node of [source,filter,env,stereo])node.disconnect();
      }};
      source.onended=voice.finish;
      this.voices.add(voice);source.start(now);source.stop(now+span+.005);
      this.peak=Math.max(this.peak,this.voices.size);
    }
    this.fired++;
    return true;
  }
}
