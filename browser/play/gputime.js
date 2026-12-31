// Optional GPU timestamps for Play. A slot owns all the queries of one
// scene. Reading a completed frame never waits in the animation callback.
const feature='timestamp-query',capacity=3,passes=9,bytes=passes*2*8;

export async function playDevice(requestAdapter,profile=false){
  const select=async()=>{
    const adapter=await requestAdapter();
    if(!adapter)throw Error('No WebGPU adapter.');
    return adapter;
  };
  let adapter=await select();
  if(profile!==true){
    let device;
    // A browser that has just started may restart its graphics process between
    // the two questions. Then the adapter is void, and the next one is good.
    try{device=await adapter.requestDevice();}
    catch{adapter=await select();device=await adapter.requestDevice();}
    return {adapter,device,timer:null};
  }
  const timer=new SceneClock();
  if(adapter.features?.has(feature)){
    let device;
    try{device=await adapter.requestDevice({requiredFeatures:[feature]});}
    catch{
      // A failed device request may have consumed the adapter.
      timer.stats.reason='Timestamp request declined.';
      adapter=await select();
    }
    if(device){
      if(device.features?.has(feature))await timer.open(device);
      return {adapter,device,timer};
    }
  }
  return {adapter,device:await adapter.requestDevice(),timer};
}

class SceneClock{
  constructor(){
    this.slots=[];
    this.ready=[];
    this.next=0;
    this.generation=0;
    this.stats={renderId:0,tick:0,epoch:0,bitmapPresentCpuMs:null,blitSubmitCpuMs:null,
      supported:false,reason:'Timestamp queries unavailable.',pending:0,skipped:0,
      rejected:0,stale:0,completed:0,last:null};
  }
  async open(device){
    // Catch validation and allocation errors here, before opening the
    // renderer. Failure to collect metrics must leave ordinary play usable.
    let scopes=0,failed=false;
    try{
      for(const kind of ['validation','out-of-memory']){
        device.pushErrorScope(kind);
        scopes++;
      }
      for(let i=0;i<capacity;i++){
        const slot=new Slot(this);
        this.slots.push(slot);
        slot.open(device);
      }
    }catch{failed=true;}
    while(scopes>0){
      scopes--;
      try{if(await device.popErrorScope())failed=true;}
      catch{failed=true;}
    }
    if(failed)this.dispose('Timestamp storage unavailable.');
    else{this.stats.supported=true;this.stats.reason=null;}
  }
  start(encoder,tick=0,epoch=0){
    const s=this.stats;
    if(s.epoch!==epoch||tick<s.tick){
      s.last=null;
      this.ready.length=0;
      this.generation++;
    }
    s.renderId++;
    s.tick=tick;s.epoch=epoch;
    if(!s.supported)return null;
    for(let i=0;i<capacity;i++){
      const slot=this.slots[this.next];
      this.next=(this.next+1)%capacity;
      if(slot.busy)continue;
      slot.begin(encoder,s);
      return slot;
    }
    s.skipped++;
    return null;
  }
  // Several maps may settle between draws or during the last presentation.
  // Preserve every new result for a short window, in completion order. F3
  // keeps showing the newest render even when an older map arrives late.
  publish(sample){
    const s=this.stats;
    if(sample.renderId>(s.last?.renderId??0))s.last=sample;
    s.completed++;
    if(this.ready.length===8)this.ready.shift();
    this.ready.push(sample);
  }
  collectProfile(){return this.ready.splice(0);}
  dispose(reason='Timestamp queries closed.'){
    this.stats.supported=false;this.stats.reason=reason;
    this.stats.pending=0;this.stats.last=null;
    this.ready.length=0;
    for(const slot of this.slots)slot.dispose();
    this.slots.length=0;
  }
}

// Subtract before converting to preserve precision on long-running clocks.
// Equal readings are valid on a timer coarser than the pass duration.
function duration(data,start,end){
  const ns=Number(data[end]-data[start]);
  if(!Number.isSafeInteger(ns)||ns<0)throw Error('Invalid GPU interval.');
  return ns/1e6;
}

class Slot{
  constructor(clock){this.clock=clock;}
  open(device){
    const B=GPUBufferUsage;
    this.queries=device.createQuerySet({type:'timestamp',count:passes*2});
    this.results=device.createBuffer({size:bytes,usage:B.QUERY_RESOLVE|B.COPY_SRC});
    this.read=device.createBuffer({size:bytes,usage:B.COPY_DST|B.MAP_READ});
    this.writes=Array.from({length:passes},(_,n)=>({querySet:this.queries,
      beginningOfPassWriteIndex:n*2,endOfPassWriteIndex:n*2+1}));
  }
  begin(encoder,{renderId,tick,epoch}){
    this.encoder=encoder;
    this.frame={renderId,tick,epoch};
    this.generation=this.clock.generation;
    this.count=0;
    this.land=this.shadowVisibility=this.visibility=this.effects=this.shadow=this.lamps=this.near=this.gather=this.main=-1;
  }
  stamp(pass){
    if(this[pass]>=0||this.count>=passes)return;
    this[pass]=this.count*2;
    return this.writes[this.count++];
  }
  // Narrow encoder interface for the effects compute pass.
  // Absent passes consume no query indices.
  beginComputePass(descriptor){
    return this.encoder.beginComputePass({...descriptor,timestampWrites:this.stamp('effects')});
  }
  clearBuffer(buffer){this.encoder.clearBuffer(buffer);}
  resolve(){
    this.encoder.resolveQuerySet(this.queries,0,this.count*2,this.results,0);
    this.encoder.copyBufferToBuffer(this.results,0,this.read,0,this.count*16);
    this.encoder=null;
  }
  // Call after submission. Each read buffer remains exclusive until unmap.
  async collect(){
    const s=this.clock.stats;
    this.busy=true;
    s.pending++;
    try{
      await this.read.mapAsync(GPUMapMode.READ,0,this.count*16);
      if(!s.supported)return;
      try{
        if(this.generation!==this.clock.generation){s.stale++;return;}
        const data=new BigUint64Array(this.read.getMappedRange(0,this.count*16));
        const elapsed=i=>i<0?null:duration(data,i,i+1);
        // Span from the first recorded pass through the main MSAA resolve.
        // Excludes queue uploads, query resolution, readback and presentation.
        this.clock.publish(Object.freeze({...this.frame,sceneMs:duration(data,0,this.main+1),
          shadowVisibilityMs:elapsed(this.shadowVisibility),landMs:elapsed(this.land),
          visibilityMs:elapsed(this.visibility),effectsMs:elapsed(this.effects),
          shadowMs:elapsed(this.shadow),lampsMs:elapsed(this.lamps),nearMs:elapsed(this.near),gatherMs:elapsed(this.gather),mainMs:elapsed(this.main)}));
      }finally{this.read.unmap();}
    }catch{
      if(s.supported)s.rejected++;
    }finally{
      if(s.supported)s.pending--;
      this.busy=false;
    }
  }
  dispose(){
    this.queries?.destroy();
    this.results?.destroy();
    this.read?.destroy();
    this.encoder=null;
  }
}
