// Parallax guest campaigns. The index contains sizes and content addresses,
// never executable URLs. Keep the last playable session until the new surface
// has rendered successfully. Exactly one preparation may own resources.
const limit=65*1024*1024,uploadLimit=2*1024*1024;
const assert=(ok,message)=>{if(!ok)throw new Error(message);};
const path=/^assets\/([a-f0-9]{64})\.(glb|wasm|json|mp3)$/;
const caps={glb:32*1024*1024,wasm:4*1024*1024,json:128*1024,mp3:12*1024*1024};

function validate(level){
  assert(level&&typeof level.title==='string'&&typeof level.scene==='string'&&
    level.scene.endsWith('.json')&&level.sizes&&Object.hasOwn(level.sizes,level.scene),
    'Invalid level descriptor');
  let total=0;
  for(const [name,size] of Object.entries(level.sizes)){
    const match=path.exec(name);
    assert(match&&Number.isSafeInteger(size)&&size>0&&size<=caps[match[2]],'Invalid level file');
    total+=size;
  }
  assert(total<=limit&&Object.keys(level.sizes).length<=12,'Level exceeds its asset budget');
}

// Reject oversized responses before buffering. A compressed HTTP response can
// have a different Content-Length, so account for actual decoded bytes.
async function read(name,level,signal){
  assert(typeof name==='string'&&Object.hasOwn(level.sizes,name),'Undeclared level asset');
  const size=level.sizes[name];
  assert(globalThis.crypto?.subtle,'Use HTTPS or localhost to verify level assets');
  const response=await fetch(name,{signal,mode:'same-origin',redirect:'error'});
  assert(response.ok&&response.body,'Level asset unavailable (HTTP '+response.status+')');
  const result=new Uint8Array(size),reader=response.body.getReader();
  let offset=0,complete=false;
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done){complete=true;break;}
      assert(offset+value.length<=size,'Oversized level asset');
      result.set(value,offset);offset+=value.length;
    }
  }finally{
    if(!complete)await reader.cancel().catch(()=>{});
    reader.releaseLock();
  }
  assert(offset===size,'Incomplete level asset');
  const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',result));
  const digest=Array.from(hash,x=>x.toString(16).padStart(2,'0')).join('');
  assert(path.exec(name)[1]===digest,'Level asset digest mismatch');
  signal.throwIfAborted();
  return new Response(result);
}

function nextFrame(signal){
  return new Promise((resolve,reject)=>{
    const abort=()=>{cancelAnimationFrame(id);reject(signal.reason);};
    const id=requestAnimationFrame(()=>{
      signal.removeEventListener('abort',abort);
      resolve();
    });
    signal.addEventListener('abort',abort,{once:true});
  });
}

function retire(session){
  try{session?.dispose();}
  catch(error){console.warn('Level cleanup failed',error);}
}

export class LevelStream{
  constructor(levels,{prepare,install,report}){
    assert(Array.isArray(levels)&&levels.length>=2&&levels.length<=12,'Expected 2 to 12 levels');
    levels.forEach(validate);
    this.levels=levels;
    this.prepare=prepare;this.install=install;this.report=report;
    this.current=-1;this.selected=0;this.pending=-1;this.active=null;this.task=null;this.closed=false;
    this.stats={swaps:0,cancelled:0,failed:0};
  }

  select(index){
    if(this.closed)return;
    assert(Number.isInteger(index)&&index>=0&&index<this.levels.length,'Unknown level');
    if(index===this.pending)return;
    this.cancel();
    this.selected=index;
    if(index===this.current)return;
    this.pending=index;
    this.report('Opening '+this.levels[index].title+'…');
    if(!this.task)this.pump();
  }

  cancel(){
    if(this.pending<0){this.report('');return;}
    this.pending=-1;this.stats.cancelled++;
    this.task?.abort();
    this.report('');
  }

  async pump(){
    // Coalesce retargeting while an uncancellable operation (e.g. image
    // decoding or GPU device creation) drains. No queue of detached canvases.
    while(!this.closed&&this.pending>=0){
      const index=this.pending,level=this.levels[index];
      const controller=this.task=new AbortController(),{signal}=controller;
      const deadline=setTimeout(()=>controller.abort(new Error('Level load timed out')),45000);
      const start=performance.now(),stats={bytes:0,yields:0,uploadBytes:0,largest:0};
      let slice=start,spent=0,session;
      const pulse=async(bytes=0)=>{
        signal.throwIfAborted();
        assert(bytes<=uploadLimit,'Upload exceeds the slice budget');
        if(performance.now()-slice>=4||spent+bytes>uploadLimit){
          await nextFrame(signal);
          signal.throwIfAborted();
          stats.yields++;spent=0;slice=performance.now();
        }
        stats.uploadBytes+=bytes;
        stats.largest=Math.max(stats.largest,bytes);
        spent+=bytes;
      };
      pulse.limit=uploadLimit;
      const load=async name=>{
        signal.throwIfAborted();
        const value=await read(name,level,signal);
        if(this.task===controller){
          stats.bytes+=level.sizes[name];
          this.report('Preparing '+level.title+'  ·  '+Math.ceil(stats.bytes/1024)+' KiB');
          await pulse();
        }
        return value;
      };
      try{
        const project=await (await load(level.scene)).json();
        signal.throwIfAborted();
        assert(['custom','vale'].includes(project.mode),'Unsupported level type');
        session=await this.prepare(project,load,pulse);
        signal.throwIfAborted();
        const old=this.active;
        this.install(session,index);
        this.current=index;this.pending=-1;
        this.active={session,controller};
        session=undefined;
        Object.assign(this.stats,stats,{ms:performance.now()-start,swaps:this.stats.swaps+1});
        if(old){old.controller.abort();retire(old.session);}
        this.report('');
      }catch(error){
        if(!signal.aborted||signal.reason?.name!=='AbortError'){
          this.pending=-1;this.stats.failed++;
          const message=String(signal.reason?.message??error?.message??error).slice(0,100);
          this.report(message+(this.current<0?' · Press Enter to retry':' · Retry with the arrows'));
        }
        controller.abort();
        retire(session);
      }finally{
        clearTimeout(deadline);this.task=null;
      }
    }
  }

  dispose(){
    if(this.closed)return;
    this.closed=true;this.cancel();
    this.active?.controller.abort();
    retire(this.active?.session);
    this.active=null;
  }

  detail(){
    const s=this.stats;
    return 'Level '+(this.current+1)+' / '+this.levels.length+'   ·   '+Math.round(s.ms)+' ms to swap'+
      '\n'+Math.ceil(s.bytes/1024)+' KiB read   ·   '+s.yields+' yields'+
      '\n'+Math.ceil(s.uploadBytes/1024)+' KiB staged   ·   '+Math.ceil(s.largest/1024)+' KiB largest'+
      '\n'+s.swaps+' loaded   ·   '+s.cancelled+' cancelled   ·   '+s.failed+' failed';
  }
}
