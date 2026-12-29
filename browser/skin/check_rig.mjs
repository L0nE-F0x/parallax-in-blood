// Used by tools/test_rig.py. Replay the same input rows as cast_view poses
// with the actual browser character importer and cast. Return matrix samples.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {Cast} from './cast.js';
import {readCharacter} from './character.js';

const [asset,script,out]=process.argv.slice(2);
const web=readCharacter(readFileSync(asset));
const cast=new Cast().add(0,{joints:web.joints,frames:web.frames,takes:web.motions});
const input=readFileSync(script,'utf8').trim().split(/\s+/).map(Number);
assert.equal(input.length%6,0);
const stride=web.joints*12,frames=new Float32Array(input.length/6*stride);
for(let i=0;i<input.length;i+=6){
  const [count,id,clip,tick,speed,height]=input.slice(i,i+6);
  assert.equal(count,1);
  cast.pose(0,id,clip,tick,speed,height);
  cast.end();
  assert.equal(cast.fill(frames.subarray(i/6*stride),stride),1);
}
writeFileSync(out,frames,{flag:'wx'});
