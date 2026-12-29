// node browser/play/checks/motion.cjs CASE NEW_DIRECTORY END_TICK FRAMES [REPEATS]
// The case has a private replay/ export plus native trace rows in expect.json.
// Run serially on a quiet machine. Render before capturing, never in a screenshot loop.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const {mkdirSync,readFileSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const {createHash}=require('node:crypto');
const assert=require('node:assert/strict');
const [,,base,out,endText,countText,repeatsText='1']=process.argv;
const end=Number(endText),count=Number(countText),repeats=Number(repeatsText);
assert.ok(base&&out&&Number.isInteger(end)&&Number.isInteger(count)&&count>=1&&count<=240&&end>=2*count);
assert.ok(Number.isInteger(repeats)&&repeats>=1&&repeats<=8);
const json=f=>JSON.parse(readFileSync(f));
const root=join(base,'replay'),manifest=json(join(root,'parallax-web.json'));
const expected=json(join(base,'expect.json')).frames.find(r=>r.tick===end);
assert.ok(expected,'Include the ending tick in the native trace');
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const origin='https://parallax.invalid/',viewport={width:800,height:450};
const hash=b=>createHash('sha256').update(b).digest('hex');
// Keep the default benchmark identical. Compare the two WebGPU paths in
// alternating order only for the same world, replay, device and presentation.
const compare=process.env.PARALLAX_COMPARE_CULL==='1';
const target=Number(process.env.PARALLAX_VISIBLE_ID||0);
assert.ok(Number.isInteger(target)&&target>=0&&target<=2147483646);
const report={args,viewport,from:end-2*count,end,count,repeats,compare,target,
  source:hash(readFileSync(join(root,'parallax-web.json'))),runs:[],passed:false};

async function run(browser,variant,round){
  const camera=variant==='camera',refine=camera||variant==='refined',backend=refine?'webgpu':variant;
  const page=await browser.newPage({offline:true,viewport});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message.slice(0,300)));
  await page.route('**/*',route=>{
    const url=route.request().url(),path=url.slice(origin.length).split('?')[0];
    if(!url.startsWith(origin)||!Object.hasOwn(manifest.files,path)||!/^[-\w./]+$/.test(path)||path.includes('..')){
      errors.push('Unexpected resource');return route.abort();
    }
    return route.fulfill({path:join(root,path)});
  });
  const effects=backend==='webgpu'&&process.env.PARALLAX_GPU_EFFECTS==='1';
  await page.goto(origin+'index.html?profile=1&backend='+backend+(effects?'&effects=compute':'')+(compare?'&cull='+(camera?'camera':refine?'gpu':'off'):''));
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:60000});
  const display=()=>page.evaluate(()=>({...document.getElementById('view').dataset}));
  const initial=await display();
  assert.equal(initial.backend,backend,JSON.stringify(initial));
  if(backend==='webgpu'&&process.env.PARALLAX_GPU_PRESENT)
    assert.equal(initial.presentation,process.env.PARALLAX_GPU_PRESENT);
  const result=await page.evaluate(([end,n])=>window.parallaxPlay.motion(end,n),[end,count]);
  assert.deepEqual(await display(),initial);
  const {motion:m}=result;
  assert.equal(result.tick,end);assert.equal(result.digest,expected.digest);
  assert.equal(m.from,end-2*count);assert.equal(m.frames,count);
  assert.equal(m.width,viewport.width);assert.equal(m.height,viewport.height);assert.equal(m.tier,0);
  assert.equal(m.costs.cpuMs.n,count);assert.equal(m.costs.intervalMs?.n??0,count-1);
  assert.ok(m.uploads.instanceBytes<=m.uploads.fullInstanceBytes);
  assert.ok(m.uploads.cacheBytes<=5*1024*1024);
  assert.ok(m.uploads.instanceWrites<=count*18);
  assert.equal(m.gpu.unmeasured+m.gpu.samples,count);
  assert.equal(m.gpu.samples,m.costs.sceneMs?.n??0);
  // Diagnostic readback and capture are outside the window.
  if(compare){
    const start=performance.now();
    const v=await page.evaluate(id=>window.parallaxPlay.visibility(id),target);
    m.visibilityReadMs=+(performance.now()-start).toFixed(3);
    assert.equal(v.mode,refine?'gpu':'blood',v.reason||JSON.stringify(v));
    assert.equal(v.tick,end);
    assert.equal(v.submitted+v.culled,v.candidates);
    assert.equal(v.byLod.reduce((n,x)=>n+x,0),v.submitted);
    assert.equal(v.candidatesByLod.reduce((n,x)=>n+x,0),v.candidates);
    if(target)assert.equal(v.target.id,target);
    if(!refine)assert.equal(v.culled,0);
    if(backend==='webgpu'){
      const s=v.shadows;
      assert.equal(s.mode,variant==='refined'?'gpu':'blood');
      assert.ok(s.tick<=v.tick);
      for(const tile of [s.near,s.far])assert.equal(tile.submitted+tile.culled,s.candidates);
    }
    result.visibility=v;
  }
  const name=variant+'-'+round+'.png',before=performance.now();
  const image=await page.screenshot({path:join(out,name),animations:'disabled'});
  m.captureMs=+(performance.now()-before).toFixed(3);
  if(effects){
    assert.equal(m.effects.enabled,true);
    const from=end-2*count;
    if(from>=2){
      // Inherit a busy patch at exactly the first tick, then repeat.
      const next=await page.evaluate(async([end,count,from])=>{
        await window.parallaxPlay.motion(from,Math.min(30,Math.floor(from/2)));
        return window.parallaxPlay.motion(end,count);
      },[end,count,from]);
      assert.equal(next.digest,result.digest);
      assert.deepEqual(next.motion.effects,m.effects);
      assert.equal(next.motion.uploads.computeBytes,m.uploads.computeBytes);
      assert.equal(hash(await page.screenshot({animations:'disabled'})),hash(image));
    }
  }
  assert.deepEqual(errors,[]);
  report.runs.push({round,variant,...initial,...result,name,sha256:hash(image)});
  console.log(variant,round,result.digest,m.uploads.instanceBytes,m.uploads.fullInstanceBytes,
    m.costs.cpuMs.median,m.costs.intervalMs?.p95,m.costs.sceneMs?.median,m.gpu.samples,m.gpu.reason);
  await page.close();
}

(async()=>{
  mkdirSync(out);
  const browser=await chromium.launch({headless:true,chromiumSandbox:true,
    executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--disable-background-networking',...args]});
  report.browser=browser.version();
  try{
    const order=compare?['webgl2','webgpu','camera','refined']:['webgl2','webgpu'];
    for(let i=1;i<=repeats;i++){
      for(const backend of order)await run(browser,backend,i);
      if(compare){
        const pair=report.runs.filter(r=>r.round===i&&r.backend==='webgpu');
        assert.equal(pair.length,3);
        const reference=pair.find(r=>r.variant==='webgpu');
        for(const refined of pair){
          assert.equal(reference.presentation,refined.presentation);
          assert.deepEqual(reference.visibility.candidatesByLod,refined.visibility.candidatesByLod);
          assert.equal(reference.sha256,refined.sha256,refined.variant+' refinement changed endpoint pixels');
        }
      }
      order.reverse();
    }
    report.passed=true;
  }finally{
    writeFileSync(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
