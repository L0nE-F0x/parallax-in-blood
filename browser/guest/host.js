// Parallax Guest ABI v1. Trusted, reviewed freestanding Blood modules only.
// The host checks the wire representation. It cannot interrupt arbitrary Wasm.
const VERSION = 1, LIMIT = 128, CAPACITY = 32, EVENT_SIZE = 32, OBJECT_SIZE = 56;
const OBJECTS = 72, EVENTS = OBJECTS + OBJECT_SIZE*LIMIT;
const MIN_STATE = EVENTS + EVENT_SIZE*CAPACITY, MAX_STATE = 65536;
const names = [null,'player','firefly','shrine','wisp','rock'];
const events = [null,'dash','collect','hit','banish','light','win','lose'];
const states = ['playing','won','lost'];
const verified = new WeakSet();

function check(ok, message) {
  if (!ok) throw new Error('Parallax guest: '+message);
}
function uint(x, min = 0, max = 0xffffffff) {
  check(Number.isInteger(x) && x>=min && x<=max, 'integer out of range');
  return x;
}
function number(x, max=100000) {
  check(Number.isFinite(x) && Math.abs(x)<=max, 'coordinate or control out of range');
  return x;
}
function scale(x) {
  check(number(x,10000)>0,'invalid scale');
  return x;
}
function flag(x) {
  check(typeof x==='boolean', 'button must be boolean');
  return x;
}
function scene(rows) {
  check(Array.isArray(rows) && rows.length<=LIMIT,'expected at most 128 objects');
  const ids = new Set(), result = [];
  for (const p of rows) {
    check(p && typeof p==='object','expected an object');
    const {x,y=0,z,yaw=0,scale:size=1,id,kind} = p;
    check(!ids.has(id),'duplicate object ID');
    ids.add(id);
    result.push({x:number(x),y:number(y),z:number(z),yaw:number(yaw),scale:scale(size),
      id:uint(id,1),kind:uint(typeof kind==='string'?names.indexOf(kind):kind,1,255)});
  }
  return result;
}

function instance(module) {
  const api = new WebAssembly.Instance(module).exports;
  for (const [name,arity] of [['blood_alloc',2],['blood_free',2],['px_abi',1],['px_start',4],['px_tick',5]]) {
    check(typeof api[name]==='function' && api[name].length===arity, 'invalid export '+name);
  }
  check(api.memory instanceof WebAssembly.Memory,'missing Wasm memory');
  api.__wasm_call_ctors?.();
  const abi = api.px_abi, size = abi(1);
  check(abi(0)===VERSION && abi(2)===OBJECT_SIZE && abi(3)===EVENT_SIZE &&
    [8,16].includes(abi(4)) && Number.isInteger(size) && size>=MIN_STATE &&
    size<=MAX_STATE && size%8===0, 'incompatible ABI v1 layout');
  return {api,size};
}

export function initGuest(bytes) {
  check((bytes instanceof ArrayBuffer || bytes instanceof Uint8Array) &&
    bytes.byteLength>0 && bytes.byteLength<=4*1024*1024,'expected 1 byte to 4 MiB of trusted Wasm');
  const module = new WebAssembly.Module(bytes);
  check(!WebAssembly.Module.imports(module).length,'modules cannot import services');
  instance(module);
  verified.add(module);
  return module;
}

function view(session) {
  const {api,address,bytes} = session;
  const buffer = api.memory.buffer;
  check(buffer instanceof ArrayBuffer && buffer.byteLength<=64*1024*1024 &&
    address>0 && address%16===0 && address+bytes<=buffer.byteLength,'invalid memory window');
  return new DataView(buffer,address,bytes);
}

function open(module, rows, seed) {
  const {api,size} = instance(module);
  const bytes = size + OBJECT_SIZE*rows.length;
  const address = uint(api.blood_alloc(bytes,16),1);
  const session = {api,address,bytes};
  const v = view(session);
  rows.forEach((p,i)=>{
    const k = size+i*OBJECT_SIZE;
    v.setFloat64(k,p.x,true);
    v.setFloat64(k+8,p.y,true);
    v.setFloat64(k+16,p.z,true);
    v.setFloat64(k+24,p.yaw,true);
    v.setFloat64(k+32,p.scale,true);
    v.setUint32(k+40,p.id,true);
    v.setUint32(k+44,p.kind,true);
    v.setUint32(k+48,0,true);
  });
  check(api.px_start(address,address+size,rows.length,seed)===1,'game rejected scene');
  return session;
}

function snapshot(session,tick) {
  // Reacquire after each call. Wasm may grow memory and detach old views.
  const v = view(session);
  const u = k=>v.getUint32(k,true);
  const f = k=>number(v.getFloat64(k,true));
  const timer = k=>{const value=f(k);check(value>=0,'negative timer');return value;};
  const xyz = k=>({x:f(k),y:f(k+8),z:f(k+16)});
  const status = states[u(4)], count = u(28), numEvents = u(32);
  check(u(0)===tick && status && count<=LIMIT && numEvents<=CAPACITY,'invalid snapshot header');
  const ids = new Set(), objects = [], signals = [];
  for (let i=0;i<count;i++) {
    const k = OBJECTS + OBJECT_SIZE*i;
    const id = uint(u(k+40),1), kind = uint(u(k+44),1,255);
    check(!ids.has(id),'duplicate output ID');
    ids.add(id);
    objects.push({...xyz(k),yaw:f(k+24),scale:scale(f(k+32)),id,kindId:kind,kind:names[kind]??kind,flags:u(k+48)});
  }
  for (let i=0;i<numEvents;i++) {
    const k = EVENTS + EVENT_SIZE*i, code = uint(u(k+28),1,255);
    signals.push({...xyz(k),id:u(k+24),type:events[code]??code});
  }
  const state = {tick,time:tick/120,status,health:u(8),score:u(12),collected:u(16),total:u(20),
    phase:u(24),cooldown:timer(48),dash:timer(56),invulnerable:timer(64),objects};
  return {state,signals};
}

export class Guest {
  #module;
  #rows;
  #session;
  #pending;
  #dash;
  #action;

  constructor(module, instances, seed=1) {
    check(verified.has(module),'initialize with initGuest first');
    this.#module = module;
    this.#rows = scene(instances);
    this.initial = Object.freeze(this.#rows.map(p=>Object.freeze({...p,kindId:p.kind,kind:names[p.kind]??p.kind})));
    this.restart(seed);
  }

  restart(seed=this.seed) {
    check(this.#module,'game disposed');
    const next = open(this.#module,this.#rows,uint(seed));
    const {state,signals} = snapshot(next,0);
    this.#release();
    this.#session = next;
    this.#pending = 0;
    this.#dash = this.#action = false;
    this.seed = seed;
    this.events = signals;
    Object.assign(this,state);
    return this;
  }

  step(dt, controls={}) {
    check(this.#session,'restart required or game disposed');
    check(Number.isFinite(dt) && dt>=0,'invalid elapsed time');
    const {x=0,z=0,dash=false,action=false} = controls;
    number(x,1); number(z,1); flag(dash); flag(action);
    if (this.status!=='playing' || dt===0) return this;
    this.#pending += Math.min(.25,dt)*120;
    // Keep taps received on sub-tick frames. Subsequent ticks see the held state.
    this.#dash ||= dash;
    this.#action ||= action;
    if (this.#pending+1e-9<1) return this;
    const {api,address} = this.#session;
    try {
      while (this.#pending+1e-9>=1 && this.status==='playing') {
        check(api.px_tick(address,x,z,+this.#dash,+this.#action)===1,'tick rejected');
        const {state,signals} = snapshot(this.#session,this.tick+1);
        Object.assign(this,state);
        this.events.push(...signals);
        if (this.events.length>96) this.events.splice(0,this.events.length-96);
        this.#pending -= 1;
        this.#dash = dash;
        this.#action = action;
      }
    } catch (error) {
      // A trap or malformed output invalidates this instance. Retain the last
      // complete snapshot. A restart always gets a new zeroed Wasm memory.
      this.#session = undefined;
      throw error;
    }
    this.#dash = this.#action = false;
    return this;
  }

  #release() {
    if (this.#session) {
      const {api,address,bytes} = this.#session;
      this.#session = undefined;
      api.blood_free(address,bytes);
    }
  }

  dispose() {
    this.#module = this.#rows = undefined;
    this.#release();
  }
}
