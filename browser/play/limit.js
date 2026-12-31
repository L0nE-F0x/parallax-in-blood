// The last step before the speaker, the same few lines as soundfile/limit.blood:
// below the ceiling nothing changes, and a peak above it turns the whole mix
// down in a straight line before it arrives.
export class Limiter{
  constructor(){this.late=new Float32Array(320);this.slot=0;this.need=new Float32Array(6).fill(1);this.gain=1;}
  // Two channels, in whole pieces of 32 frames.
  run(l,r){
    const f=Math.fround,LOW=f(.95),n=this.need;
    for(let at=0;at+32<=l.length;at+=32){
      let peak=0;
      for(let i=at;i<at+32;i++)peak=Math.max(peak,Math.abs(l[i]),Math.abs(r[i]));
      n.copyWithin(0,1);n[5]=peak>LOW?LOW/peak:1;
      let to=n[0];
      for(let k=1;k<6;k++)to=Math.min(to,1-(1-n[k])*(1-.2*(k-1)));
      to=f(Math.min(to,this.gain>.9999?1:this.gain+(1-this.gain)*.006));
      const by=(to-this.gain)/32,late=this.late,from=this.slot;
      for(let i=0;i<32;i++){
        const g=to===1&&this.gain===1?1:this.gain+by*(i+1),a=late[from+2*i],b=late[from+2*i+1];
        late[from+2*i]=l[at+i];late[from+2*i+1]=r[at+i];l[at+i]=a*g;r[at+i]=b*g;
      }
      this.slot=(from+64)%320;this.gain=to;
    }
  }
}
const WORKLET=`${Limiter}
registerProcessor('parallax-limit',class extends AudioWorkletProcessor{
  constructor(){super();this.limit=new Limiter();}
  process([[l,r=l]],[[a,b]]){
    if(l){a.set(l);b.set(r);}
    this.limit.run(a,b);return true;
  }
});`;
// Nothing changes up to half of full scale, then it gets ever flatter. For the
// first moment, and for pages where a worklet may not run.
function bend(c){
  const RANGE=8,N=8193,down=c.createGain(),shape=c.createWaveShaper(),curve=new Float32Array(N);
  for(let i=0;i<N;i++){const v=(i/(N-1)*2-1)*RANGE,over=Math.abs(v)-.5;curve[i]=over<=0?v:Math.sign(v)*(.5+over/(1+2*over));}
  shape.curve=curve;down.gain.value=1/RANGE;down.connect(shape);
  return [down,shape];
}
// A node that goes to `out` through the limiter. `ready` is for tests that wait.
export function limiter(c,out){
  const all=c.createGain(),[down,shape]=bend(c);
  all.connect(down);shape.connect(out);
  const swap=async()=>{
    // A page that was opened as a file may not read a blob here.
    await c.audioWorklet.addModule('data:text/javascript,'+encodeURIComponent(WORKLET));
    const node=new AudioWorkletNode(c,'parallax-limit',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2],channelCount:2,channelCountMode:'explicit'});
    node.connect(out);all.connect(node);all.disconnect(down);shape.disconnect();
    return node;
  };
  all.ready=c.audioWorklet?swap().catch(()=>null):Promise.resolve(null);
  return all;
}
