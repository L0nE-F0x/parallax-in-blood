// Compare a real, private replay folder with its desktop trace. No server
// or project scripts. Inputs: parent directory with replay/ and expect.json.
const assert=require('node:assert/strict');
const {existsSync,mkdirSync,readFileSync,writeFileSync}=require('node:fs');
const {join,resolve}=require('node:path');
const {createHash}=require('node:crypto');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,base,out]=process.argv,root=resolve(base,'replay');
const json=path=>JSON.parse(readFileSync(path));
const expected=json(join(base,'expect.json')),manifest=json(join(root,'parallax-web.json'));
const origin='https://parallax.invalid/';
const copy=process.env.PARALLAX_GPU_CAPTURE==='1';
assert.ok(/^assets\/[0-9a-f]{64}\.json$/.test(manifest.scene)&&Object.hasOwn(manifest.files,manifest.scene));
const lighting=json(join(root,manifest.scene)).look==='cinematic'?'gathered':'plain';
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const observations=[],reference=new Map();
const fileHash=bytes=>createHash('sha256').update(bytes).digest('hex');
const report={args,copy,lighting,manifest:fileHash(readFileSync(join(root,'parallax-web.json'))),observations,passed:false};

async function test(browser,mode){
  const live=mode==='live';
  const folder=live?resolve(base,'live'):root;
  const files=live?json(join(folder,'parallax-web.json')).files:manifest.files;
  const absent=mode==='absent',probe=mode==='shader-failure',gl=mode==='webgl2';
  const page=await browser.newPage({offline:true,viewport:{width:800,height:450}});
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.message.slice(0,360));});
  page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,360));});
  await page.route('**/*',route=>{
    const u=route.request().url(),path=u.slice(origin.length).split('?')[0];
    if(!u.startsWith(origin)||!Object.hasOwn(files,path)||!/^[-\w./]+$/.test(path)||path.includes('..')){
      errors.push('Unexpected resource');return route.abort();
    }
    return route.fulfill({path:join(folder,path)});
  });
  await page.addInitScript(({missing,broken})=>{
    if(missing)Object.defineProperty(navigator,'gpu',{value:{requestAdapter:async()=>null}});
    else if(window.GPUAdapter){
      const request=GPUAdapter.prototype.requestDevice;
      GPUAdapter.prototype.requestDevice=async function(...args){
        const device=await request.call(this,...args);
        window.dropGPU=()=>device.destroy();
        const {maxTextureDimension2D,maxStorageBufferBindingSize,maxBufferSize}=device.limits;
        window.capabilities={maxTextureDimension2D,maxStorageBufferBindingSize,maxBufferSize,
          preferredFormat:navigator.gpu.getPreferredCanvasFormat()};
        if(broken){
          const compile=device.createShaderModule.bind(device);
          device.createShaderModule=spec=>compile(spec.label==='Play surfaces'?{...spec,code:'@invalid'}:spec);
        }
        return device;
      };
    }
    window.__pxObserve=({tick,status,score,digest,actors,stats,backend})=>{
      window.last=JSON.parse(JSON.stringify({tick,status,score,digest,actors,stats,backend}));
    };
  },{missing:absent,broken:probe});
  await page.goto(origin+'index.html?backend='+(gl?'webgl2':'webgpu')
    // The cinematic WebGL picture includes indirect light and glow. Comparing
    // it to the plain WebGPU picture measures a change of lighting.
    +(mode==='webgpu'?'&light='+lighting:'')+(copy&&!gl&&!probe?'&present=readback':''));
  await page.waitForFunction(live=>(live?document.body.dataset.mode==='menu':window.parallaxPlay)||document.body.dataset.mode==='error',live,{timeout:60000});
  const display=()=>page.evaluate(()=>({...document.getElementById('view').dataset,
    error:document.body.dataset.mode==='error'?document.getElementById('load').textContent:null}));
  const meta=await display();
  console.log(mode,meta);
  assert.equal(meta.error,null);
  assert.equal(meta.backend,gl||absent||probe?'webgl2':'webgpu',JSON.stringify(meta));
  if(absent||probe)assert.ok(meta.fallback);
  if(probe)assert.match(meta.fallback,/Play shader line/);
  if(mode==='webgpu'){
    assert.equal(meta.light,lighting,JSON.stringify(meta));
    report.capabilities=await page.evaluate(()=>window.capabilities);
  }
  if(!gl&&!absent&&!probe)assert.equal(meta.presentation,copy?'readback':process.env.PARALLAX_GPU_PRESENT??'direct');
  if(live){
    // Lose the device in actual play with Start held. Reconnecting the pad
    // must be unnecessary. A held button must not automatically unpause.
    await page.evaluate(()=>{
      window.pressed=false;window.polled=0;
      Object.defineProperty(navigator,'getGamepads',{value:()=>{
        window.polled++;
        return [{connected:true,axes:[],buttons:Array.from({length:10},(_,i)=>({pressed:i===9&&window.pressed}))}];
      }});
      dispatchEvent(new Event('gamepadconnected'));
    });
    await page.keyboard.press('Enter');
    await page.waitForFunction(()=>document.body.dataset.mode==='play'&&window.last?.tick>=20&&window.polled);
    await page.evaluate(()=>{window.pressed=true;window.dropGPU();});
    await page.waitForFunction(()=>document.body.dataset.mode==='paused'&&window.last.backend==='webgl2');
    const snapshot=()=>page.evaluate(()=>({tick:window.last.tick,digest:window.last.digest,mode:document.body.dataset.mode}));
    const paused=await snapshot();
    const waitForPoll=async()=>page.waitForFunction(n=>window.polled>=n+3,await page.evaluate(()=>window.polled),{timeout:10000});
    await waitForPoll();
    assert.deepEqual(await snapshot(),paused);
    await page.evaluate(()=>window.pressed=false);
    await waitForPoll();
    assert.deepEqual(await snapshot(),paused);
    await page.evaluate(()=>window.pressed=true);
    await page.waitForFunction(t=>document.body.dataset.mode==='play'&&window.last.tick>t,paused.tick);
    report.live={paused,resumed:await snapshot(),fallback:await display()};
    assert.ok(report.live.fallback.fallback);
    assert.deepEqual(errors,[]);
    await page.close();
    return;
  }
  async function frame(label,row){
    const state=await page.evaluate(t=>window.parallaxPlay.seek(t),row.tick);
    const latest=await page.evaluate(()=>window.last);
    const backend=await display();
    assert.equal(state.tick,row.tick);assert.equal(state.digest,row.digest);
    assert.equal(latest.digest,state.digest);
    if(label==='webgpu')assert.equal(backend.backend,'webgpu');
    const file=label+'-'+row.tick+'.png';
    const png=await page.screenshot({path:join(out,file)});
    if(gl)reference.set(row.tick,{png,actors:latest.actors});
    const ref=reference.get(row.tick);
    assert.deepEqual(latest.actors,ref.actors);
    const diff=await page.evaluate(async images=>{
      const canvas=document.createElement('canvas');canvas.width=800;canvas.height=450;
      const ctx=canvas.getContext('2d',{willReadFrequently:true}),pixels=[];
      for(const data of images){
        const img=new Image();img.src='data:image/png;base64,'+data;await img.decode();
        ctx.drawImage(img,0,0);pixels.push(ctx.getImageData(0,0,800,450).data);
      }
      let sum=0,outliers=0,y=0,y2=0;
      const [a,b]=pixels,n=a.length/4;
      for(let i=0;i<a.length;i+=4){
        const l=(b[i]+b[i+1]+b[i+2])/3;y+=l;y2+=l*l;
        const r=Math.abs(a[i]-b[i]),g=Math.abs(a[i+1]-b[i+1]),v=Math.abs(a[i+2]-b[i+2]);
        sum+=r+g+v;if(Math.max(r,g,v)>32)outliers++;
      }
      return {mae:sum/(3*n),over32:outliers/n,contrast:Math.sqrt(y2/n-(y/n)**2)};
    },[ref.png,png].map(v=>v.toString('base64')));
    const shot={label,file,...state,...backend,stats:latest.stats,sha256:fileHash(png),...diff};
    observations.push(shot);
    console.log(file,state.digest,diff.mae,diff.over32,latest.stats.scenery,latest.stats.skinned);
    assert.ok(diff.contrast>10,'Empty frame');
    if(label==='restored'||label==='absent'||probe){
      assert.equal(backend.backend,'webgl2');assert.ok(backend.fallback);
      assert.ok(diff.mae<1,'Fallback diverged on '+file);
    }
  }
  for(const row of absent||probe?expected.frames.slice(0,1):expected.frames)await frame(mode,row);
  if(mode==='webgpu'){
    await page.evaluate(()=>dropGPU());
    await page.waitForFunction(()=>document.getElementById('view').dataset.backend==='webgl2');
    const loss=await display();assert.ok(loss.fallback);
    await frame('restored',expected.frames[0]);
  }
  assert.deepEqual(errors,[]);
  await page.close();
}
(async()=>{
  mkdirSync(out);
  const browser=await chromium.launch({headless:true,chromiumSandbox:true,executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--disable-background-networking',...args]});
  report.browser=browser.version();
  try{
    for(const mode of ['webgl2','webgpu','absent','shader-failure'])await test(browser,mode);
    for(const r of observations)if(r.label==='webgpu')assert.ok(r.mae<6&&r.over32<.06,'Inspect '+r.file);
    if(existsSync(resolve(base,'live','parallax-web.json')))await test(browser,'live');
    report.passed=true;
  }finally{
    writeFileSync(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
