'use strict';
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const folder=process.argv[2],read=name=>fs.readFileSync(path.join(folder,name));
const routes=JSON.parse(read('routes.json'));
function run([encoded,route]){
  const wasm=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const api=new WebAssembly.Instance(new WebAssembly.Module(wasm)).exports;
  api.__wasm_call_ctors?.();
  const size=api.px_tide_size();
  if(!size||size>262144)throw Error('Unexpected study size');
  let state=api.blood_alloc(size,16),next=api.blood_alloc(size,16);
  const buf=api.blood_alloc(9984,16);
  const [strength,commands,release,,,resumes]=route;
  let tick=0;
  const check=(ok,what)=>{if(!ok)throw Error(what+' at tick '+tick);};
  const data=new Uint8Array(721*9984+resumes.length*7320);
  const save=()=>{
    check(api.px_tide_save(state,buf,7320)===7320,'save');
    return new Uint8Array(api.memory.buffer,buf,7320);
  };
  try{
    check(api.px_tide_reset(state,strength),'reset');
    for(;tick<=720;tick++){
      if(tick)check(api.px_tide_step(state,commands.find(([until])=>tick<=until)?.[1]??0,
        Number(tick===release)),'step');
      if(resumes.includes(tick)){
        const before=save().slice();
        check(!api.px_tide_restore(state,buf,7319),'truncation');
        new Uint8Array(api.memory.buffer)[buf+817]^=16;
        check(!api.px_tide_restore(state,buf,7320),'damage');
        check(!api.px_tide_step(state,4,0),'invalid gate');
        check(save().every((v,i)=>v===before[i]),'recovery');
        new Uint8Array(api.memory.buffer,next,size).fill(0);
        check(api.px_tide_restore(next,buf,7320),'restore');
        [state,next]=[next,state];
        data.set(save(),721*9984+resumes.indexOf(tick)*7320);
      }
      check(api.px_tide_read(state,buf,1248)===1248,'observation');
      data.set(new Uint8Array(api.memory.buffer,buf,9984),tick*9984);
    }
    let text='';
    for(let j=0;j<data.length;j+=8192)text+=String.fromCharCode(...data.subarray(j,j+8192));
    return btoa(text);
  }finally{
    api.blood_free(buf,9984);api.blood_free(state,size);api.blood_free(next,size);
  }
}
function verify(host,k,encoded){
  const expected=read('run-'+k+'.bin'),actual=Buffer.from(encoded,'base64');
  if(actual.length!==expected.length)throw Error(host+' length mismatch');
  const diff=expected.findIndex((v,i)=>v!==actual[i]);
  if(diff<0)return;
  if(diff>=721*9984)throw Error(host+' route '+k+' save byte '+(diff-721*9984));
  const tick=Math.floor(diff/9984),j=Math.floor((diff%9984)/8);
  const field=j>=128?'cell '+Math.floor((j-128)/7)+' field '+(j-128)%7:
    j>=92?'joint '+(10+Math.floor((j-92)/18))+' field '+(j-92)%18:
    j>=56?'body slot '+Math.floor((j-56)/18)+' field '+(j-56)%18:'header '+j;
  throw Error(host+' route '+k+' tick '+tick+' '+field);
}
(async()=>{
  const inputs=routes.map(r=>[read('testtide.wasm').toString('base64'),r]);
  for(const [k,data] of inputs.entries())verify('Node',k,run(data));
  console.log('Node',721*routes.length,'complete observations and selected saves');
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--disable-background-networking','--disable-gpu','--no-first-run']});
  try{
    const p=await browser.newPage({offline:true});
    for(const [k,data] of inputs.entries())verify('Chrome',k,await p.evaluate(run,data));
    console.log('Chrome',browser.version(),721*routes.length,'complete observations and selected saves');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
