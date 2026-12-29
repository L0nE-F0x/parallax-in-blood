// Five alternating cold process launches per renderer. Compare warm draws.
// Run via make measure to set up the cache, compiler and release binaries.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { cpus } from 'node:os';
import { strict as assert } from 'node:assert';

const run = (exe,...args) => execFileSync(exe,args,{encoding:'utf8',stdio:['ignore','pipe','inherit']});
const read = name => JSON.parse(readFileSync(name,'utf8'));
const median = a => [...a].sort((x,y)=>x-y)[Math.floor(a.length/2)];
const summary = series => Object.fromEntries(Object.keys(series[0]).map(k => [k,median(series.map(r=>r[k]))]));
const result = { host:cpus()[0].model, node:process.version, web:[], native:[], dense:[], serial:[], pool:[] };
const web=()=>{
  run(process.execPath,'tools/original.mjs');
  const v=read('bin/original.json');
  assert.doesNotMatch(v.renderer,/swiftshader|llvmpipe|software/i);
  result.webRenderer=v.renderer;
  result.browser=v.chromium;
  result.web.push({medianMs:v.medianMs,p95Ms:v.p95Ms});
};
function draw(n, rows) {
  const output=run('./bin/parallax','--stars',String(n),'--bench','120');
  const [,median,p95,p99,max]=output.match(/(\d+) ns median \| (\d+) ns p95 \| (\d+) ns p99 \| (\d+) ns max/);
  rows.push({medianMs:median/1e6,p95Ms:p95/1e6,p99Ms:p99/1e6,maxMs:max/1e6});
}
for(let i=0;i<5;i++) {
  if(i%2===0) web();
  draw(150000,result.native);
  if(i%2!==0) web();
  draw(1000000,result.dense);
}
for(let i=0;i<5;i++) {
  const report=run('./bin/parallax','--physics','120','--stars','1000000');
  const rows=[...report.matchAll(/(\d+) ns generation \| (\d+) ns physics .* checksum (\d+)/g)];
  assert.equal(rows.length,2);
  result.checksum ??= rows[0][3];
  rows.forEach(([,gen,sim,checksum],j)=>{
    assert.equal(checksum,result.checksum);
    (j?result.pool:result.serial).push({generateMs:gen/1e6,physicsMs:sim/1e6});
  });
  result.poolWidth=Number(report.match(/pool width (\d+)/)[1]);
}
result.summary=Object.fromEntries(['web','native','dense','serial','pool'].map(k=>[k,summary(result[k])]));
result.graph=run(process.execPath,'tools/graph.mjs').trim().split('\n');
console.log(result.graph.join('\n'));
console.table(result.summary);
writeFileSync('bin/results.json',JSON.stringify(result,null,2)+'\n');
