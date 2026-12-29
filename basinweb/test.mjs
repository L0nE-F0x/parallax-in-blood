// A second, independent consumer of the numerical API. See BASIN.md.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const [binary='bin/basin', modulePath='bin/basin.wasm'] = process.argv.slice(2);
const mod = new WebAssembly.Module(readFileSync(modulePath));
assert.deepEqual(WebAssembly.Module.imports(mod), []);
const e = new WebAssembly.Instance(mod).exports;
e.__wasm_call_ctors?.();
const abi = e.px_basin_abi;
assert.deepEqual([0,2,3,4,5,6,7,8].map(i => abi(i)), [1,8,4,64,147532,12,10,0]);
assert.ok(abi(1) <= 192 * 1024 && abi(1) > 0);
const live = [];
function alloc(n) {
  const p = e.blood_alloc(n,16);
  assert.ok(p && p % 16 === 0);
  live.push([p,n]);
  return p;
}
const p=alloc(abi(1)), copy=alloc(abi(1)), io=alloc(abi(5)), body=alloc(32), floatCopy=alloc(32);
const grid=alloc(64*64*4*4), sample=alloc(80), stats=alloc(96);
const bytes=(at,n)=>new Uint8Array(e.memory.buffer,at,n);
const doubles=(at,n)=>new Float64Array(e.memory.buffer,at,n);
const hex=(at)=>Buffer.from(bytes(at,8)).readBigUInt64LE().toString(16).padStart(16,'0');
const sha=(data)=>createHash('sha256').update(data).digest('hex');
const ok=(op,...args)=>assert.equal(e['px_basin_'+op](...args),1,op);
const refuse=(op,...args)=>assert.equal(e['px_basin_'+op](...args),0,op);
const save=state=>{
  const n=e.px_basin_save(state,io,abi(5));
  assert.ok(n>0 && n<=abi(5));
  return Buffer.from(bytes(io,n));
};
const getStats=()=>{
  ok('stats',p,stats,12);
  return Array.from(doubles(stats,12));
};

function reservoir() {
  ok('init',p,32,18,.5);
  for (let z=0; z<18; z++) {
    for (let x=0; x<32; x++) {
      const bank=x===24 && (z<7 || z>11);
      ok('cell',p,x,z,bank ? 1.5 : x===20 ? .125 : 0,x<13 ? 2 : 0,+bank);
    }
    ok('gate',p,12,z,1,1);
  }
  doubles(body,4).set([2.7,0,.75,.4]);
}

function advance(state,t) {
  if (t===120) for (let z=4; z<10; z++) ok('gate',state,12,z,1,0);
  if (t===300) ok('impulse',state,15,6,.4,-.8);
  if (t===480) for (let z=4; z<7; z++) ok('gate',state,12,z,1,1);
  if (t>=480 && t<720 && t%12===0) ok('impulse',state,4,12,.12,.15);
  ok('step',state,1);
}

function compare(t,state) {
  const run=(...args)=>execFileSync(resolve(binary),[String(t),...args],{timeout:15000,maxBuffer:256*1024});
  const expected=run('--bytes');
  const report=JSON.parse(run());
  const actual=save(state);
  assert.equal(actual.length,76+36*32*18);
  assert.equal(actual.length,expected.length);
  const diff=actual.findIndex((v,i)=>v!==expected[i]);
  assert.equal(diff,-1,'tick '+t+' first different state byte '+diff);
  assert.equal(report.buoy.y_bits,hex(body));
  assert.equal(report.buoy.vy_bits,hex(body+8));
  ok('grid',p,grid,32*18*4);
  assert.equal(sha(bytes(grid,32*18*16)),report.grid_sha256);
  ok('sample',p,8.25,3.25,sample,10);
  const [bed,depth,height,vx,vz,nx,ny,nz,wet,wall]=doubles(sample,10);
  assert.deepEqual([depth,vx,vz],[report.at.depth,report.at.vx,report.at.vz]);
  assert.equal(height,bed+depth);
  assert.ok(Math.abs(nx*nx+ny*ny+nz*nz-1)<1e-12 && ny>0);
  assert.equal(wet,+(depth>1e-5));
  assert.equal(wall,0);
  const s=getStats();
  assert.deepEqual(s.slice(0,5),[32,18,.5,t,report.wet]);
  assert.deepEqual(s.slice(5),[report.volume_m3,report.error_m3,report.max_depth_m,
                              report.max_speed_mps,report.substeps,report.clamped,report.state_bytes]);
  assert.ok(Math.abs(s[5]-117)<1e-9 && Math.abs(s[6])<1e-9);
  if (t===120) assert.equal(s[4],234);
  if (t>=720) assert.equal(s[4],563);
  console.log('tick',t,'wet',s[4],'volume',s[5],'body Y',report.buoy.y,'state',sha(expected).slice(0,16));
  return expected;
}

function boundaries() {
  const original=save(p);
  for (const x of [NaN,Infinity,-100,1e20]) {
    refuse('sample',p,x,.25,sample,10);
    refuse('cell',p,1,1,0,x,0);
    refuse('impulse',p,1,1,x,0);
    refuse('init',p,2,2,x);
  }
  refuse('init',p,-1,-1,1);
  refuse('init',p,65,1,1);
  refuse('step',p,0);
  refuse('step',p,121);
  refuse('gate',p,31,1,1,0);
  refuse('gate',p,0,0,2,0);
  refuse('cell',p,3,3,0,1,2);
  refuse('float',p,12.25,.25,body,4);
  refuse('float',p,.25,.25,body,3);
  refuse('load',p,io,original.length-1);
  bytes(io,original.length)[100]^=1;
  refuse('load',p,io,original.length);
  bytes(grid,256).fill(91);
  refuse('save',p,grid,64);
  refuse('grid',p,grid,32*18*4-1);
  refuse('sample',p,1,1,grid,9);
  refuse('stats',p,grid,11);
  assert.ok(bytes(grid,256).every(v=>v===91));
  assert.ok(original.equals(save(p)));
}

function stress() {
  // Uneven beds, wall islands and near-limit impulses. Check regular dry
  // films and the speed limiter while repeating distinct seeded sequences.
  const width=16;
  let clamps=0, drift=0;
  for (let seed=1;seed<=32;seed++) {
    let state=seed;
    const rand=()=>((state=(Math.imul(state,1664525)+1013904223)>>>0)/4294967296);
    ok('init',p,width,width,.5);
    for (let z=0;z<width;z++) for (let x=0;x<width;x++) {
      const bed=rand()*8-4, h=rand()*8, wall=rand()<.1;
      ok('cell',p,x,z,bed,wall?0:h,+wall);
      if (!wall) {
        const angle=rand()*2*Math.PI;
        ok('impulse',p,x,z,11.99*Math.cos(angle),11.99*Math.sin(angle));
      }
    }
    for (let t=0;t<600;t++) {
      // A pulse can be rejected at a wall or if the resulting speed is high.
      if (t%12===0) for (let k=0;k<10;k++)
        e.px_basin_impulse(p,Math.floor(width*rand()),Math.floor(width*rand()),rand()*16-8,rand()*16-8);
      ok('step',p,1);
      const s=getStats();
      assert.ok(s.every(Number.isFinite) && s[8]<=12.0000001);
      drift=Math.max(drift,Math.abs(s[6]));
      clamps+=s[10];
      if (t%10===0) {
        ok('grid',p,grid,4*width*width);
        const data=new Float32Array(e.memory.buffer,grid,4*width*width);
        for (let j=0;j<data.length;j++) assert.ok(Number.isFinite(data[j]) && (j%4!==1 || data[j]>=0));
      }
    }
  }
  assert.ok(clamps>0 && drift<1e-9);
  console.log('32 seeded basins, 19200 ticks, clamps',clamps,'max absolute drift',drift,'m³');
}

function measure(nx,nz) {
  ok('init',p,nx,nz,.5);
  for (let z=0;z<nz;z++) for (let x=0;x<nx;x++) ok('cell',p,x,z,0,x<nx/2?2:1,0);
  const step=[], read=[];
  let slow=0;
  for (let i=0;i<1320;i++) {
    const a=performance.now();
    const advanced=e.px_basin_step(p,1);
    const b=performance.now();
    const drawn=e.px_basin_grid(p,grid,nx*nz*4);
    const c=performance.now();
    assert.ok(advanced===1 && drawn===1);
    if (i>=120) {
      step.push(Math.round((b-a)*1e6));
      read.push(Math.round((c-b)*1e6));
      if (c-a>1000/120) slow++;
    }
  }
  function percentiles(a) {
    a.sort((x,y)=>x-y);
    return {median:a[600],p95:a[1140],p99:a[1188],worst:a[1199]};
  }
  console.log(JSON.stringify({host:'node-wasm',nx,nz,ticks:1200,step_ns:percentiles(step),
    grid_ns:percentiles(read),over_8_33_ms:slow,error_m3:getStats()[6]}));
}

function capacity() {
  ok('init',p,64,64,.5);
  for (let z=0; z<64; z++) for (let x=0; x<64; x++) ok('cell',p,x,z,0,x<32?2:1,0);
  ok('step',p,120);
  const largest=save(p);
  assert.equal(largest.length,abi(5));
  ok('load',copy,io,largest.length);
  ok('step',copy,120);
  for (let i=0; i<120; i++) ok('step',p,1);
  assert.ok(save(p).equals(save(copy)));
  const resident=e.memory.buffer.byteLength;
  for (let i=0; i<32; i++) {
    ok('step',p,1);
    ok('grid',p,grid,64*64*4);
    const len=e.px_basin_save(p,io,abi(5));
    assert.equal(len,abi(5));
    ok('load',copy,io,len);
  }
  assert.equal(e.memory.buffer.byteLength,resident,'repeated checkpoint growth');
  console.log('64x64 checkpoint',largest.length,'bytes, Wasm linear memory',resident);
}

try {
  reservoir();
  boundaries();
  const points=new Set([0,120,121,300,301,480,481,720,1200]);
  for (let t=0; t<=1200; t++) {
    if (points.has(t)) {
      const snapshot=compare(t,p);
      if (t===300) {
        // Resume from bytes produced by the native process.
        bytes(io,snapshot.length).set(snapshot);
        ok('load',copy,io,snapshot.length);
        // Bodies are consumer state. Restore this one alongside the basin.
        bytes(floatCopy,32).set(bytes(body,32));
      }
      if (t>=300) {
        assert.ok(save(copy).equals(snapshot),'resumed at '+t);
        assert.deepEqual(bytes(floatCopy,32),bytes(body,32),'resumed buoy at '+t);
      }
    }
    if (t===1200) break;
    advance(p,t);
    if (t>=300) {
      advance(copy,t);
      ok('float',copy,8.25,3.25,floatCopy,4);
    }
    ok('float',p,8.25,3.25,body,4);
  }
  capacity();
  stress();
  if (process.argv.includes('--measure')) {
    measure(32,18);
    measure(64,64);
  }
  console.log('Native, Wasm and resumed runs match.');
} finally {
  for (const [ptr,n] of live.reverse()) e.blood_free(ptr,n);
}
