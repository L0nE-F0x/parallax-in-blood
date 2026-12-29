'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [folder,checkpoints]=process.argv.slice(2);
const payload=fs.readFileSync(path.join(folder,'lift.wasm')).toString('base64');
const native=fs.readFileSync(path.join(folder,'native.f32'));

function play([encoded,resumes]){
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const api=new WebAssembly.Instance(new WebAssembly.Module(bytes)).exports;
  api.__wasm_call_ctors?.();
  if(api.px_sweep_turn(0)!==12||api.px_sweep_turn(1)!==5)throw Error('Gate query disagrees');
  function run(start,y,v){
    const count=(7680-start)*6;
    const ptr=api.blood_alloc(count*4,16);
    try{
      if(api.px_sweep_trace(start,y,v,ptr,count)!==7680-start)throw Error('Truncated trace');
      return new Float32Array(api.memory.buffer,ptr,count).slice();
    }finally{api.blood_free(ptr,count*4);}
  }
  const all=run(0,4,-580);
  for(const t of resumes){
    const steps=run(t,all[(t-1)*6+1],all[(t-1)*6+2]);
    for(let i=0;i<steps.length;i++)if(steps[i]!==all[t*6+i])
      throw Error('Resume '+t+' changed tick '+(1+t+Math.floor(i/6)));
  }
  const trace=new Uint8Array(all.buffer);
  let text='';
  for(let i=0;i<trace.length;i+=8192)text+=String.fromCharCode(...trace.subarray(i,i+8192));
  return btoa(text);
}

function compare(result,host){
  const data=Buffer.from(result,'base64');
  assert.equal(data.length,native.length);
  const word=Math.floor(data.findIndex((v,i)=>v!==native[i])/4);
  if(word>=0)throw Error(host+' first differs at tick '+(1+Math.floor(word/6))+
    ' field '+['tick','y','velocity','collider','fraction','impulse'][word%6]);
  console.log(host,'matches the native trace and all resumes');
}

(async()=>{
  const input=[payload,JSON.parse(checkpoints)];
  compare(play(input),'Node');
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--disable-background-networking','--no-first-run']});
  try{
    const page=await browser.newPage();
    await page.context().setOffline(true);
    compare(await page.evaluate(play,input),'Chrome '+browser.version());
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
