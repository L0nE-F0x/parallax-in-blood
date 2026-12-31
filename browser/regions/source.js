// Where a world comes from. An export joins 8 by 8 regions into one file, so
// a static host serves tens of files and not thousands. Each region is still
// checked against its own hash in Wasm before it is used.
import {decodeModel} from './models.js';
export const SECTOR=8,FIRST=-32;
const sectorOf=(rx,rz)=>`${Math.floor((rx-FIRST)/SECTOR)}_${Math.floor((rz-FIRST)/SECTOR)}`;

export class WorldSource {
  // Reads world.json and the index next to it.
  static async open(url){
    const base=new URL(url,globalThis.location?.href);
    const response=await fetch(base);
    if(!response.ok)throw new Error(`The world could not be loaded (${response.status}).`);
    const manifest=await response.json();
    if(manifest?.schema!==2||typeof manifest.sectors!=='object'||!Array.isArray(manifest.models))throw new Error('This world was exported by another version. Export it again.');
    const source=new WorldSource(base,manifest);
    source.index=await source.bytes(manifest.index);
    return source;
  }
  // `read` replaces fetch where there is no page.
  constructor(base,manifest,keep=12,read=null){
    this.read=read;this.base=base;this.manifest=manifest;this.keep=keep;
    this.sectors=new Map();this.fetched=0;this.requests=0;
  }
  async bytes(file,signal){
    if(typeof file!=='string'||!/^(data:|(assets\/)?[A-Za-z0-9._-]+$)/.test(file))throw new Error('Invalid world file name.');
    this.requests++;
    if(this.read)return this.read(file);
    const response=await fetch(new URL(file,this.base),{signal});
    if(!response.ok)throw new Error(`${file.slice(0,90)} could not be loaded (${response.status}).`);
    const bytes=new Uint8Array(await response.arrayBuffer());
    this.fetched+=bytes.length;
    return bytes;
  }
  // Regions follow the order of the index inside a sector.
  bind(rows){
    const next=new Map();
    this.places=rows.map(({rx,rz,bytes})=>{
      const sector=sectorOf(rx,rz),start=next.get(sector)??0;
      next.set(sector,start+bytes);
      return {sector,start,end:start+bytes};
    });
    this.lengths=next;
  }
  async region(row){
    const place=this.places[row];
    let s=this.sectors.get(place.sector);
    if(!s){
      const control=new AbortController();
      s={control,waiting:new Set(),done:false};
      s.data=this.bytes(this.manifest.sectors[place.sector],control.signal).then(bytes=>{
        if(bytes.length!==this.lengths.get(place.sector))throw new Error(`Sector ${place.sector} has another size. Export the world again.`);
        s.done=true;return bytes;
      });
      s.data.catch(()=>{if(this.sectors.get(place.sector)===s)this.sectors.delete(place.sector);});
      this.trim();
    }else this.sectors.delete(place.sector);
    this.sectors.set(place.sector,s);   // most recently used last
    // Rendering and the simulation can need the same row independently.
    const reader={row};
    s.waiting.add(reader);
    try{return (await s.data).subarray(place.start,place.end);}finally{s.waiting.delete(reader);}
  }
  // The last reader to leave stops a download that nobody needs.
  cancel(row){
    const s=this.sectors.get(this.places[row].sector);
    if(!s||s.done)return;
    for(const reader of s.waiting)if(reader.row===row){
      s.waiting.delete(reader);
      if(!s.waiting.size){s.control.abort();this.sectors.delete(this.places[row].sector);}
      return;
    }
  }
  trim(){
    for(const [key,s] of this.sectors){
      if(this.sectors.size<this.keep)return;
      if(s.done&&!s.waiting.size)this.sectors.delete(key);
    }
  }
  forget(){for(const s of this.sectors.values())s.control.abort();this.sectors.clear();}
  startModels(rules,wasm){
    this.rules=rules;this.jobs=new Map();this.next=1;
    try{
      const worker=this.worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});
      worker.onmessage=({data})=>{
        const job=worker===this.worker&&this.jobs.get(data.id);
        if(!job){for(const i of data.model?.images??[])i?.close();return;}
        this.jobs.delete(data.id);
        data.error?job.reject(new Error(data.error)):job.resolve(data.model);
      };
      worker.onerror=()=>{if(this.worker===worker)this.fallBack();};
      this.worker.postMessage({index:this.index,wasm:new URL(wasm,globalThis.location.href).href});
    }catch{this.worker=null;}
  }
  // Without a worker the page decodes. Loading is less smooth, never stuck.
  fallBack(){
    this.worker?.terminate();this.worker=null;
    for(const job of this.jobs.values())this.local(job.slot,job.look,job.signal).then(job.resolve,job.reject);
    this.jobs.clear();
  }
  local(slot,look,signal){const m=this.manifest.models[slot];return decodeModel(this.rules,slot,new URL(m.file,this.base).href,m.sha256,look,signal,this.later(m,look));}
  // Read the files of a few small models while the scene still loads. A world with
  // more of them waits until it knows which ones are near.
  prepare(most=6e6){
    const rows=this.manifest.models.filter(m=>m?.bytes&&!m.shared);
    if(this.read||rows.reduce((n,m)=>n+m.bytes,0)>most)return;
    this.ahead=new Map(rows.map(m=>[m.file,fetch(new URL(m.file,this.base),{priority:'low'}).then(r=>r.ok?r.arrayBuffer():null).catch(()=>null)]));
  }
  // The real pictures of a model that came with small ones.
  later(m,look){return look?.sharp&&m.sharp?m.sharp.map(({image,uri})=>({image,url:new URL(uri,this.base).href,sha256:/[0-9a-f]{64}/.exec(uri)[0]})):[];}
  model(slot,look,signal){
    const m=this.manifest.models[slot];
    if(!m)return Promise.reject(new Error(`Model ${slot} is missing from the export.`));
    if(!this.worker)return this.local(slot,look,signal);
    return new Promise((resolve,reject)=>{
      const id=this.next++,worker=this.worker;
      this.jobs.set(id,{slot,look,signal,resolve,reject});
      signal?.addEventListener('abort',()=>worker.postMessage({cancel:id}),{once:true});
      const send=given=>{if(!signal?.aborted&&worker===this.worker)worker.postMessage({id,slot,url:new URL(m.file,this.base).href,sha256:m.sha256,look,sharp:this.later(m,look),given},given?[given]:[]);};
      // Each file is given away once. After that the browser has it.
      const ahead=this.ahead?.get(m.file);
      if(ahead){this.ahead.delete(m.file);ahead.then(send);}else send(null);
    });
  }
  dispose(){this.forget();this.worker?.terminate();this.worker=null;this.jobs?.clear();}
}
