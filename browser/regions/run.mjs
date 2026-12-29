// Open an exported world in Chrome and take pictures or measurements.
// node browser/regions/run.mjs WEB_FOLDER [--shot FILE] [--query "flight=60"] [--size 1600x900] [--slow MS] [--phone]
// --phone is desktop Chrome with a phone's viewport and touch, not a device.
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync,readFileSync,statSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const [folder,...rest]=process.argv.slice(2);
const value=(key,fallback)=>{const i=rest.indexOf(key);return i<0?fallback:rest[i+1];};
const query=value('--query',''),params=new URLSearchParams(query);
const measuring=params.has('flight')||params.has('cycles');
if(rest.includes('--verify-removal')){
  if(measuring)throw new Error('Use a stationary pose to verify a removal.');
  if(!/^-?\d+,-?\d+,\d+$/.test(value('--verify-removal')))
    throw new Error('Use --verify-removal rx,rz,id for one placement in view.');
}

// Use a visible, solid placement in the initial view. Geometry should change
// immediately, then survive a trip away and a WebGL device reset.
async function verifyRemoval(page,location){
  const [rx,rz,id]=location.split(',').map(Number);
  const proof=value('--proof'),checkpoint=value('--checkpoint');
  if(proof)mkdirSync(proof);
  const sample=async label=>{
    const frame=await page.evaluate(()=>window.worldFrames??0);
    await page.waitForFunction(f=>{
      const {layer:l,rules:r}=world;
      return worldFrames>f+4&&!l.lost&&!l.count.holes&&!l.count.blocked&&l.shown>=l.sight&&
        l.castRevision===r.changeRevision;
    },frame);
    const result=await page.evaluate(()=>{
      const {gl,layer:l,state:s,rules:r,source}=world;
      const gpu=gl.getExtension('WEBGL_debug_renderer_info');
      return {pose:[s.x,s.y,s.z,s.yaw,s.pitch],draws:l.stats.draws,triangles:l.stats.triangles,
        visible:l.stats.visible,removed:Array.from(r.saveChanges()),error:gl.getError(),
        renderer:gpu?gl.getParameter(gpu.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),
        size:[gl.drawingBufferWidth,gl.drawingBufferHeight],worker:!!source.worker};
    });
    assert.equal(result.error,0);
    if(proof||rest.includes('--exact')){
      const bytes=await page.screenshot(proof?{path:join(proof,label+'.png')}:{});
      if(rest.includes('--exact'))result.png=createHash('sha256').update(bytes).digest('hex');
    }
    console.log(JSON.stringify({label,...result,removed:result.removed.length}));
    return result;
  };
  const before=await sample('before');
  await page.evaluate(key=>{world.rules.setRemoved(...key,true);},[rx,rz,id]);
  const gone=await sample('gone');
  assert(gone.visible<before.visible&&gone.triangles<before.triangles,'point the camera at the chosen placement');
  const bytes=Buffer.from(gone.removed);
  if(checkpoint){
    assert.equal(statSync(checkpoint).size,bytes.length);
    assert.deepEqual(readFileSync(checkpoint),bytes,'native and Wasm checkpoints must match');
  }
  if(proof)writeFileSync(join(proof,'gone.pxrm'),bytes);
  await page.evaluate(()=>Object.assign(world.state,{x:6000,z:6000}));
  await page.waitForFunction(()=>world.layer.count.live===0);
  await page.evaluate(([x,y,z])=>Object.assign(world.state,{x,y,z}),before.pose);
  assert.deepEqual(await sample('returned'),gone);
  await page.evaluate(()=>{
    window.resetGPU=world.gl.getExtension('WEBGL_lose_context');
    if(!resetGPU)throw new Error('WEBGL_lose_context unavailable');
    resetGPU.loseContext();
  });
  await page.waitForFunction(()=>world.layer.lost);
  await page.keyboard.down('w');
  await page.evaluate(()=>resetGPU.restoreContext());
  assert.deepEqual(await sample('recovered'),gone);
  await page.keyboard.up('w');
  await page.evaluate(key=>{world.rules.setRemoved(...key,false);},[rx,rz,id]);
  assert.deepEqual(await sample('undo'),before);
  await page.evaluate(bytes=>world.rules.restoreChanges(Uint8Array.from(bytes),world.source),gone.removed);
  assert.deepEqual(await sample('reopened'),gone);
}
const {chromium,devices}=await import(pathToFileURL((process.env.PARALLAX_PLAYWRIGHT??'playwright')+'/index.mjs').href).catch(()=>import('playwright'));
const tool=fileURLToPath(new URL('../../tools/regions.py',import.meta.url));
const server=spawn('python3',['-I','-B',tool,'serve',folder,'--slow',value('--slow','0')],{stdio:['ignore','pipe','inherit']});
let code=0,browser;
try{
  const url=await new Promise((done,fail)=>{server.stdout.once('data',d=>done(String(d).trim()));server.once('exit',()=>fail(new Error('The server did not start.')));});
  browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME??'/usr/bin/google-chrome-stable',headless:!rest.includes('--headed'),
    args:[...(value('--angle')?['--use-angle='+value('--angle')]:[]),'--enable-gpu','--ignore-gpu-blocklist','--enable-precise-memory-info','--js-flags=--expose-gc','--disable-background-timer-throttling']});
  const [width,height]=value('--size','1600x900').split('x').map(Number);
  const context=await browser.newContext(rest.includes('--phone')?devices[value('--device','Pixel 7')]:{viewport:{width,height},deviceScaleFactor:1});
  const page=await context.newPage(),errors=[];
  if(rest.includes('--local-models'))await page.addInitScript(()=>Object.defineProperty(globalThis,'Worker',{value:undefined}));
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(['error','warning'].includes(m.type()))errors.push(m.text());});
  await page.goto(`${url}?${query}`);
  await page.waitForFunction(m=>m?window.worldResult:(window.worldReady||window.worldResult),measuring,{timeout:1200000,polling:250});
  const result=await page.evaluate(()=>window.worldResult);
  if(result)console.log(JSON.stringify({chrome:browser.version(),slow_ms:+value('--slow','0'),...result}));
  if(result?.error)code=1;
  if(!result&&value('--verify-removal'))await verifyRemoval(page,value('--verify-removal'));
  if(value('--shot')){
    if(!measuring)await page.waitForTimeout(600);
    await page.screenshot({path:value('--shot')});
    if(!result)console.log(JSON.stringify(await page.evaluate(()=>({...world.layer.count,...world.layer.stats}))));
  }
  if(errors.length){console.error([...new Set(errors)].slice(0,8).join('\n'));code=1;}
}finally{await browser?.close();server.kill();}
process.exitCode=code;
