// The browser module of a project with its own code against its native program.
// Usage: node test_code.mjs PLAY MODULE.wasm PAYLOAD... Called by tools/test_game_code.py.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const [play,wasm,...payloads]=process.argv.slice(2);
const module=new WebAssembly.Module(readFileSync(wasm));
assert.deepEqual(WebAssembly.Module.imports(module),[],'a page needs to give it nothing');
const STATE=41512,RUN=STATE+16+65536;

function guest(){
  const api=new WebAssembly.Instance(module).exports;
  assert.ok(api.px_remaining instanceof WebAssembly.Global,'the custom page has a loop counter');
  api.__wasm_call_ctors?.();
  const size=api.px_abi(1),state=api.blood_alloc(size,16);
  const put=bytes=>{const at=api.blood_alloc(bytes.length,16);new Uint8Array(api.memory.buffer,at,bytes.length).set(bytes);return at;};
  return {size,
    start(data,seed){const at=put(data),ok=api.px_start(state,at,data.length,seed);api.blood_free(at,data.length);return ok;},
    tick(x,z,keys){
      const ok=api.px_tick(state,x,z,keys),remaining=api.px_remaining.value;
      assert.ok(remaining>0&&remaining<1_640_000,'each tick spends its own default allowance');
      return ok;
    },
    load(save,data){const a=put(save),b=put(data),ok=api.px_load(state,a,save.length,b,data.length);api.blood_free(a,save.length);api.blood_free(b,data.length);return ok;},
    digest:()=>[1,0].map(h=>(api.px_digest(state,h)>>>0).toString(16).padStart(8,'0')).join(''),
    // A save leaves out the optional systems that a game does not use.
    bytes(){
      const n=api.px_dump_size(state),at=api.blood_alloc(n,16);
      assert.equal(api.px_dump(state,at,n),n);
      const out=new Uint8Array(api.memory.buffer,at,n).slice();
      api.blood_free(at,n);
      return out;
    },
    used:()=>new DataView(api.memory.buffer).getUint32(state+size-65552,true)};
}

// The controls of `play trace`.
function* controls(seed,ticks){
  let dice=seed*2+1,x=0,z=0,keys=0;
  for(let t=0;t<ticks;t++){
    if(t%17===0){
      dice=Number(BigInt(dice)*48271n%2147483647n);
      x=dice%201-100;z=Math.floor(dice/211)%201-100;keys=Math.floor(dice/44521)%8;
    }
    yield [x,z,keys];
  }
}

const folder=mkdtempSync(join(tmpdir(),'px-code-'));
let ticks=0,most=0;
try{
  for(const name of payloads)for(const seed of [1,7]){
    const data=new Uint8Array(readFileSync(name)),want=JSON.parse(execFileSync(play,['trace',name,String(seed),'3000','100']));
    const g=guest(),got=[];
    assert.equal(g.start(data,seed),1);
    assert.equal(g.bytes().length,RUN);
    let steps=[],n=0,other=null;
    for(const [x,z,keys] of controls(seed,3000)){
      assert.equal(g.tick(x,z,keys),1,'tick '+n);
      if(other)assert.equal(other.tick(x,z,keys),1);
      const last=steps.at(-1);
      if(last&&last.x===x&&last.z===z&&last.k===keys)last.ticks++;else steps.push({ticks:1,x,z,k:keys});
      if(++n%100===0)got.push(g.digest());
      if(n===1000){
        // A save from the native program goes on in the page, and the memory is a dump.
        const plan=join(folder,'plan.json'),save=join(folder,'save');
        writeFileSync(plan,JSON.stringify({steps:steps.map(({ticks,x,z,k})=>({ticks,x,z,dash:(k&1)>0,action:(k&2)>0,jump:(k&4)>0}))}));
        const out=JSON.parse(execFileSync(play,['replay',name,plan,'--seed',String(seed)]));
        if(out.status==='playing'){
          execFileSync(play,['replay',name,plan,'--seed',String(seed),'--save-at','1000','--state',save]);
          const file=new Uint8Array(readFileSync(save)).slice(40);
          assert.deepEqual(file,g.bytes());
          other=guest();
          assert.equal(other.load(file,data),1);
          for(const at of [STATE,STATE+4,STATE+8,STATE+12,RUN-1]){
            const bad=file.slice();bad[at]^=0x81;
            assert.equal(guest().load(bad,data),0,'damaged at '+at);
          }
          assert.equal(guest().load(file.slice(0,STATE),data),0);
        }
      }
    }
    assert.deepEqual(got,want,name+' with seed '+seed);
    if(other)assert.deepEqual(other.bytes(),g.bytes());
    most=Math.max(most,g.used());
    ticks+=n;
  }
}finally{rmSync(folder,{recursive:true,force:true});}
assert.ok(most>0,'the code remembered something');
console.log(JSON.stringify({ticks,own_bytes:most,module:readFileSync(wasm).length}));
