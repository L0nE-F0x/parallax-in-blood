// node browser/play/checks/light.cjs REPLAY_FOLDER NEW_OUTPUT TICK [TICK...]
// Compares the light between surfaces with the plain picture on WebGPU. The
// folder is a private replay export. Rules must not notice, a seek must give
// the same picture again and a device without the shaders must still play.
const assert=require('node:assert/strict');
const {mkdirSync,readFileSync,writeFileSync}=require('node:fs');
const {join,resolve}=require('node:path');
const {createHash}=require('node:crypto');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,folder,out,...list]=process.argv,ticks=list.map(Number);
assert.ok(folder&&out&&ticks.length&&ticks.every(t=>Number.isInteger(t)&&t>0),'usage: light.cjs REPLAY_FOLDER NEW_OUTPUT TICK [TICK...]');
const root=resolve(folder),origin='https://parallax.invalid/';
const {files}=JSON.parse(readFileSync(join(root,'parallax-web.json')));
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const hash=b=>createHash('sha256').update(b).digest('hex').slice(0,16);

async function shots(browser,name,query,want,broken=false){
  const page=await browser.newPage({offline:true,viewport:{width:800,height:450}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error'||/WebGPU|WGSL|validation/i.test(m.text()))errors.push(m.text().slice(0,400));});
  await page.route('**/*',route=>{
    const path=route.request().url().slice(origin.length).split('?')[0];
    if(!Object.hasOwn(files,path)||path.includes('..')){errors.push('Unexpected resource '+path);return route.abort();}
    return route.fulfill({path:join(root,path)});
  });
  if(broken)await page.addInitScript(()=>{
    const request=GPUAdapter.prototype.requestDevice;
    GPUAdapter.prototype.requestDevice=async function(...args){
      const device=await request.call(this,...args),compile=device.createShaderModule.bind(device);
      device.createShaderModule=spec=>compile(spec.label==='Play gathering'?{...spec,code:'@invalid'}:spec);
      return device;
    };
  });
  await page.goto(origin+'index.html?backend=webgpu&present=readback'+query);
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:60000});
  const view=await page.evaluate(()=>({...document.getElementById('view').dataset}));
  assert.equal(view.backend,'webgpu',JSON.stringify(view));
  if(want)assert.equal(view.light,want);else assert.match(view.light,/invalid|error/i);
  await page.addStyleTag({content:'body>*:not(#view){display:none!important}'});
  const seen=[];
  for(const tick of [...ticks,ticks[0]]){
    const {digest}=await page.evaluate(t=>window.parallaxPlay.seek(t),tick);
    const png=await page.screenshot(seen.length<ticks.length?{path:join(out,`${tick}-${name}.png`)}:{});
    seen.push({tick,digest,picture:hash(png)});
  }
  await page.close();
  if(!broken)assert.deepEqual(errors,[]);
  assert.equal(seen.at(-1).picture,seen[0].picture,name+' depends on what was shown before');
  return {view,seen};
}
(async()=>{
  mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({headless:true,args,ignoreDefaultArgs:['--enable-unsafe-swiftshader'],
    ...(process.env.PARALLAX_CHROME?{executablePath:process.env.PARALLAX_CHROME}:{})});
  try{
    const lit=await shots(browser,'gathered','','gathered'),plain=await shots(browser,'plain','&light=plain','plain');
    const broken=await shots(browser,'broken','',null,true);
    lit.seen.forEach((a,i)=>{
      assert.equal(a.digest,plain.seen[i].digest);assert.equal(a.digest,broken.seen[i].digest);
      assert.notEqual(a.picture,plain.seen[i].picture,'nothing changed at '+a.tick);
      assert.equal(broken.seen[i].picture,plain.seen[i].picture,'a failed shader changes the plain picture at '+a.tick);
    });
    writeFileSync(join(out,'report.json'),JSON.stringify({args,lit,plain,broken},null,1));
    console.log('Light between surfaces: same digests, same picture after a seek, plain when it fails.',lit.view.adapter);
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
