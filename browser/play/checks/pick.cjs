// Offline replay pixels on both renderers, including depth ties, same-batch
// identity, an animated rule change and recovery. Optionally supply the
// Valley replay folder to compare Blood and indirect scenery submissions.
// node browser/play/checks/pick.cjs NEW_OUTPUT [VALLEY/replay]
const assert=require('node:assert/strict');
const {mkdirSync,readFileSync,writeFileSync}=require('node:fs');
const {join,resolve}=require('node:path');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,out,folder]=process.argv;
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const root='https://parallax.invalid/',far=16777216,front=far+1;
const results={};
async function fixture(){
  const {encode,game}=await import('./demo.mjs'),{page}=await import('./bundle.mjs'),{readPayload}=await import('../host.js');
  const wasm=readFileSync(join(__dirname,'../play.wasm'));
  const {payload,project}=game('meadow',wasm),source=readPayload(payload);
  const crate=source.placements.find(p=>source.components.get(p.id)?.roleName==='crate').slot;
  // Adjacent IDs above 2^24 cannot share a float attribute. In this view
  // their model and instance batch are the same. A timed rule hides one.
  const rows=[{id:1,x:-4,z:0,yaw:0,height:2,role:'player',model:0},
    {id:far,x:0,z:-1,yaw:0,height:2,role:'scenery',model:crate,flags:1},
    {id:front,x:0,z:2,yaw:0,height:2,role:'scenery',model:crate,flags:1},
    ...[front+1,front+2].map(id=>({id,x:4,z:0,yaw:0,height:2,role:'scenery',model:crate,flags:1}))];
  const values={rows,settings:{camera:0,camera_height:40,camera_distance:110,camera_fov:50},
    rules:[[9,0,5,4,front,0,0]]};
  const {bytes,settings}=encode(values,source.extents.map((_,i)=>i),source.extents.map(v=>v.map(n=>Math.round(n*10000))));
  const placements=rows.map(({id,model:slot,height})=>({id,slot,height}));
  return page({...project,placements,settings,replay:{seed:1,steps:[{ticks:120}]},
    payload:'data:application/octet-stream;base64,'+Buffer.from(bytes).toString('base64')});
}
async function open(browser,mode,body,tier='high'){
  const page=await browser.newPage({offline:true,viewport:body?{width:960,height:540}:{width:800,height:450}});
  const files=body?null:JSON.parse(readFileSync(join(folder,'parallax-web.json'))).files;
  await page.route('**/*',route=>{
    const u=route.request().url(),name=u.slice(root.length).split('?')[0];
    if(!u.startsWith(root)||!/^[-\w./]+$/.test(name)||name.includes('..'))return route.abort();
    if(body&&name==='index.html')return route.fulfill({body,contentType:'text/html'});
    if(files&&Object.hasOwn(files,name))return route.fulfill({path:resolve(folder,name)});
    return route.abort();
  });
  page.on('pageerror',e=>console.error(e.message.slice(0,220)));
  page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,250));});
  await page.addInitScript(()=>{
    window.__pxObserve=({tick,digest,stats})=>{window.last={tick,digest,culling:stats.cullMode};};
    if(window.GPUAdapter){
      const request=GPUAdapter.prototype.requestDevice;
      GPUAdapter.prototype.requestDevice=async function(...args){
        const device=await request.call(this,...args);window.drop=()=>device.destroy();return device;
      };
    }
  });
  const backend=mode==='webgl2'?'webgl2':'webgpu';
  await page.goto(root+'index.html?backend='+backend+'&tier='+tier+(mode==='indirect'?'&cull=gpu':''));
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:45000});
  const meta=await page.evaluate(()=>({backend:document.querySelector('#view').dataset.backend,
    error:document.body.dataset.mode==='error'?document.querySelector('#load').textContent:null}));
  assert.equal(meta.error,null);assert.equal(meta.backend,backend);
  return page;
}
const seek=(page,t)=>page.evaluate(at=>window.parallaxPlay.seek(at),t);
const pick=(page,...point)=>page.evaluate(args=>window.parallaxPlay.pick(...args),point);
async function check(page,mode){
  const start=await seek(page,59),p=[480,235];
  const image=await page.screenshot({path:join(out,mode+'-before.png')});
  const blocked=await pick(page,...p,far);
  assert.equal(blocked.backend,mode);assert.equal(blocked.tick,59);assert.equal(blocked.supported,true);
  assert.deepEqual([blocked.width,blocked.height,blocked.x,blocked.y],[960,540,...p]);
  assert.equal(blocked.hit.kind,'object');assert.equal(blocked.hit.id,front);assert.equal(blocked.hit.source,front);
  assert.deepEqual(blocked.occluder,blocked.hit);assert.equal(blocked.target.status,'occluded');
  assert.ok(blocked.hit.depth<blocked.target.depth);
  const dark=await pick(page,562,293,0,true),sky=await pick(page,220,60,0,true);
  assert.equal(dark.hit.kind,'ground');assert.equal(dark.shadow.supported,true);
  assert.equal(dark.shadow.size,2048);assert.equal(dark.shadow.caster.id,front);
  assert.ok(dark.shadow.caster.depth<dark.shadow.receiverDepth);assert.ok(dark.shadow.visibility<.01);
  assert.equal(sky.hit.kind,'sky');assert.equal(sky.shadow.supported,false);
  await assert.rejects(pick(page,0,0,0,'1'),/shadow probe/);
  const near=await pick(page,...p,front,true);
  assert.equal(near.shadow.supported,true);assert.equal(near.shadow.caster.id,front);
  assert.equal(near.target.status,'visible');assert.equal(near.occluder,null);
  const tie=await pick(page,680,235,front+1);
  assert.equal(tie.target.status,'occluded');assert.equal(tie.occluder.id,front+2);
  assert.equal(tie.hit.depth,tie.target.depth);
  const miss=await pick(page,...p,1);assert.equal(miss.target.status,'miss');assert.equal(miss.occluder,null);
  const unknown=await pick(page,...p,2147483646);assert.equal(unknown.target.status,'not-submitted');
  const floor=await pick(page,100,480);assert.equal(floor.hit.kind,'ground');assert.equal(floor.target,null);
  for(const args of [[-1,1],[0,540],[960,1],[0,.1],[0,0,-1],[0,0,2147483647],[0,0,'3']])
    await assert.rejects(pick(page,...args),/draw-buffer pixel|game object ID/);
  assert.deepEqual(await pick(page,...p,far),blocked);
  assert.equal(await page.evaluate(()=>window.last.digest),start.digest);
  assert.ok(image.equals(await page.screenshot()),'Inspection changed the displayed frame');
  await seek(page,61);
  const light=await pick(page,562,293,0,true);
  assert.equal(light.hit.kind,'ground');assert.equal(light.shadow.visibility,1);
  assert.equal(light.shadow.caster,null);assert.equal(light.shadow.receiverDepth,dark.shadow.receiverDepth);
  const clear=await pick(page,...p,far);
  assert.equal(clear.hit.id,far);assert.equal(clear.target.status,'visible');assert.equal(clear.occluder,null);
  assert.equal(clear.hit.depth,blocked.target.depth);
  await page.screenshot({path:join(out,mode+'-after.png')});
  assert.equal((await pick(page,...p,front)).target.status,'not-submitted');
  assert.equal((await seek(page,59)).digest,start.digest);
  assert.deepEqual(await pick(page,...p,far),blocked);
  assert.deepEqual(await pick(page,562,293,0,true),dark);
  results[mode]={blocked,clear,miss,unknown,floor,tie,dark,light,near,sky,digest:start.digest};
  if(mode==='webgpu'){
    await page.evaluate(()=>window.drop());
    await page.waitForFunction(()=>document.querySelector('#view').dataset.backend==='webgl2');
    await seek(page,59);
    assert.deepEqual(await pick(page,...p,far),results.webgl2.blocked);
    assert.deepEqual(await pick(page,562,293,0,true),results.webgl2.dark);
  }
  console.log(mode,'occluded',blocked.hit.id,'→ visible',clear.hit.id);
}
async function spawned(page,mode){
  const wide=await seek(page,240);
  assert.equal((await pick(page,480,290,1)).target.status,'visible');
  await page.setViewportSize({width:390,height:844});
  await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  await assert.rejects(pick(page,195,154,1),/Renderer changed/);
  assert.equal((await seek(page,240)).digest,wide.digest);
  const id=1073741825;
  const keeper=await pick(page,195,154,id,true),template=await pick(page,195,154,2);
  assert.deepEqual([keeper.width,keeper.height],[390,844]);
  assert.equal(keeper.hit.kind,'object');assert.equal(keeper.hit.id,id);assert.equal(keeper.hit.source,2);
  assert.equal(keeper.target.status,'visible');assert.equal(template.target.status,'not-submitted');
  await page.screenshot({path:join(out,'pack-'+mode+'.png')});
  const before=await pick(page,217,177,0,true),sun=await pick(page,212,200,0,true);
  assert.equal(before.hit.kind,'ground');assert.equal(before.shadow.caster.id,id);
  assert.equal(before.shadow.caster.source,2);assert.equal(sun.shadow.visibility,1);
  await seek(page,360);
  const after=await pick(page,225,174,0,true),moved=await pick(page,212,200,0,true);
  assert.equal(after.hit.kind,'ground');assert.equal(after.shadow.caster.id,id+3);
  assert.equal(after.shadow.caster.source,2);assert.equal(moved.shadow.caster.id,id);
  assert.ok(moved.shadow.visibility<.01);
  await page.screenshot({path:join(out,'pack-'+mode+'-360.png')});
  assert.equal((await seek(page,240)).digest,wide.digest);
  assert.deepEqual(await pick(page,217,177,0,true),before);
  results['pack-'+mode]={keeper,template,before,sun,after,moved};
  console.log(mode,'portrait keeper',keeper.hit.id,'from',keeper.hit.source);
}
async function valley(page,mode){
  await seek(page,1);
  const visibility=()=>page.evaluate(()=>window.parallaxPlay.visibility(1000010));
  const before=await visibility(),home=await pick(page,415,130,1,true),fox=await pick(page,400,220,1);
  assert.equal(home.shadow.supported,false);assert.match(home.shadow.reason,/Streamed/);
  assert.equal(before.mode,mode==='indirect'?'gpu':'blood');
  assert.equal(home.hit.kind,'scenery');assert.equal(home.hit.id,1000010);
  assert.equal(fox.hit.kind,'object');assert.equal(fox.hit.id,1);assert.equal(fox.target.status,'visible');
  assert.deepEqual(await visibility(),before);
  await page.screenshot({path:join(out,'valley-'+mode+'.png')});
  results['valley-'+mode]={home,fox,mode:before.mode};
  console.log(mode,'scenery',home.hit.id,'hero',fox.hit.id);
}
(async()=>{
  mkdirSync(out);
  const body=await fixture(),browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,headless:true,args});
  try{
    for(const mode of ['webgl2','webgpu']){
      const page=await open(browser,mode,body);await check(page,mode);await page.close();
    }
    for(const row of ['blocked','clear','floor','light','dark']){
      const a=results.webgl2[row],b=results.webgpu[row];
      assert.equal(a.hit.id,b.hit.id);assert.ok(Math.abs(a.hit.depth-b.hit.depth)<1e-5);
    }
    const {dark:a}=results.webgl2,{dark:b}=results.webgpu;
    assert.ok(Math.abs(a.shadow.receiverDepth-b.shadow.receiverDepth)<1e-5);
    assert.ok(Math.abs(a.shadow.caster.depth-b.shadow.caster.depth)<1e-5);
    for(const mode of ['webgl2','webgpu']){
      const page=await open(browser,mode,body,'low');
      assert.equal((await seek(page,59)).digest,results[mode].digest);
      const dark=await pick(page,562,293,0,true);
      assert.equal(dark.shadow.size,1024);assert.equal(dark.shadow.caster.id,front);
      assert.ok(dark.shadow.visibility<.01);
      assert.equal(dark.shadow.texelMetres,2*results[mode].dark.shadow.texelMetres);
      await page.screenshot({path:join(out,mode+'-low.png')});
      results[mode+'-low']={dark};
      await page.close();
    }
    const {game}=await import('./demo.mjs'),{page:bundle}=await import('./bundle.mjs');
    const {project}=game('pack',readFileSync(join(__dirname,'../play.wasm')));
    const bodyPack=bundle({...project,replay:{seed:1,steps:[{ticks:360}]}});
    for(const mode of ['webgl2','webgpu']){
      const page=await open(browser,mode,bodyPack);await spawned(page,mode);await page.close();
    }
    if(folder)for(const mode of ['webgl2','webgpu','indirect']){
      const page=await open(browser,mode,null);await valley(page,mode);await page.close();
    }
    writeFileSync(join(out,'report.json'),JSON.stringify(results,null,2)+'\n');
  }finally{await browser.close();}
})().catch(e=>{console.error(e.stack?.slice(0,1600));process.exitCode=1;});
