// Functional checks only. A fresh CASE/replay from the game exporter and
// CASE/expect.json contain the same Valley route as checks/motion.cjs.
// node browser/regions/visibility.cjs CASE NEW_DIRECTORY [OAK NO_SHADOW]
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const assert=require('node:assert/strict');
const {readFileSync,mkdirSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const {createHash}=require('node:crypto');
const [,,base,out,oak,unlit]=process.argv;
const json=file=>JSON.parse(readFileSync(file));
const origin='https://parallax.invalid/';
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const report={args,passed:false};

// Exercise the real compute pipeline independently of the coarse Blood cull.
// Include the near and far planes, a tilted thin shape, partial final blocks,
// duplicate positions, masks crossing lanes 31 and 63, and a camera cut.
async function direct(browser){
  const page=await browser.newPage({offline:true});
  await page.route('**/*',route=>{
    const url=route.request().url();
    if(url===origin)return route.fulfill({body:'<!doctype html>',contentType:'text/html'});
    if(url===origin+'visibility.js')return route.fulfill({path:join(__dirname,'visibility.js')});
    return route.abort();
  });
  await page.goto(origin);
  const result=await page.evaluate(async()=>{
    const {Visibility,meshBox}=await import('./visibility.js');
    const adapter=await navigator.gpu.requestAdapter();
    const device=await adapter.requestDevice();
    const B=GPUBufferUsage;
    device.pushErrorScope('validation');
    const width=256,source=device.createBuffer({size:width*40,usage:B.STORAGE|B.COPY_DST});
    const pipeline=new Visibility(device,{most:width,batches:6},source);
    const problem=await device.popErrorScope();
    if(problem)throw Error(problem.message);
    const n=197;
    const box=meshBox(new Float32Array([-.04,-.4,-.03,0,0,0,0,0,.04,.4,.03,0,0,0,0,0]));
    const layer={stats:{visible:n},instances:[{capacity:width}],ground:1,
      kinds:[{parts:[{box,count:6}]},{parts:[{box,count:18}]}],
      runs:[0,131,131,0,131,0,131,n-131,0,0,0,0]};
    const words=new Float32Array(10*width);
    // 90-degree lens, near=1, far=10. Camera looks down negative Z.
    const frame=new Float32Array([1,0,0,0, 0,1,0,0, 0,0,-11/9,-1, 0,0,-20/9,0]);
    const cases=[[0,0,-.93],[0,0,-.98],[0,0,-10.04],[0,0,-10.03],
      [5.08,0,-5],[5.08,0,-5,1],[-5.08,0,-5],[-5.08,0,-5,1],
      [0,5.44,-5],[0,5.43,-5],[0,-5.44,-5],[0,-5.43,-5],[0,0,2],[0,0,-3]];
    for(let i=0;i<n;i++){
      const [x,y,z,turn=0]=cases[i]??[i%3===0?3:0,0,-2];
      const s=turn?Math.SQRT1_2:0;
      words.set([x,y-1,z,1,0,0,s,turn?s:1],i*8);
      words.set([i/256,1-i/256],8*width+2*i);
    }
    device.queue.writeBuffer(source,0,words);
    async function draw(){
      const encoder=device.createCommandEncoder();
      pipeline.encode(encoder,null,layer,frame);
      device.queue.submit([encoder.finish()]);
      return [...await pipeline.retained()];
    }
    const first=await draw();
    frame[12]=30;
    const after=await draw();
    frame[12]=0;
    const back=await draw();
    // Switching to no visible rows must not replay old commands.
    layer.stats.visible=0;
    const blank=await draw();
    pipeline.dispose();source.destroy();device.destroy();
    return {first,after,back,blank};
  });
  assert.deepEqual(result.first.slice(0,14),[0,1,0,1,0,1,0,1,0,1,0,1,0,1]);
  for(let i=14;i<result.first.length;i++)assert.equal(result.first[i],+(i%3!==0));
  assert.equal(result.after.reduce((n,f)=>n+f,0),0);
  assert.deepEqual(result.back,result.first);assert.deepEqual(result.blank,[]);
  report.shader={rows:result.first.length,submitted:result.first.reduce((n,f)=>n+f,0),afterCut:0,restored:true};
  console.log('Visibility shader:',report.shader);
  await page.close();
}

async function main(){
  if(out)mkdirSync(out);
  const browser=await chromium.launch({headless:true,chromiumSandbox:true,
    executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--disable-background-networking',...args]});
  report.browser=browser.version();
  try{
    await direct(browser);
    if(base)await replay(browser);
    if(oak||unlit)await shadowProof(browser);
    report.passed=true;
  }finally{
    if(out)writeFileSync(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
    await browser.close();
  }
}

async function openCase(browser,folder,mode){
  const root=join(folder,'replay');
  const manifest=json(join(root,'parallax-web.json'));
  const refined=mode==='camera'||mode==='gpu';
  const page=await browser.newPage({offline:true,viewport:{width:800,height:450}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message.slice(0,300)));
  await page.route('**/*',route=>{
    const url=route.request().url(),path=url.slice(origin.length).split('?')[0];
    if(!url.startsWith(origin)||!Object.hasOwn(manifest.files,path)||!/^[-\w./]+$/.test(path)||path.includes('..')){
      errors.push('Unexpected resource');return route.abort();
    }
    return route.fulfill({path:join(root,path)});
  });
  await page.addInitScript(missing=>{
    if(missing)Object.defineProperty(navigator,'gpu',{value:{requestAdapter:async()=>null}});
    else if(window.GPUAdapter){
      const request=GPUAdapter.prototype.requestDevice;
      GPUAdapter.prototype.requestDevice=async function(...args){
        const device=await request.call(this,...args);
        window.dropGPU=()=>device.destroy();
        return device;
      };
    }
    window.__pxObserve=({tick,digest,backend})=>{window.latest={tick,digest,backend};};
  },mode==='missing');
  await page.goto(origin+'index.html?backend=webgpu&cull='+(mode==='blood'?'off':refined?mode:'gpu'));
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:60000});
  const display=()=>page.evaluate(()=>({...document.getElementById('view').dataset}));
  const info=await display();
  assert.equal(info.backend,mode==='missing'?'webgl2':'webgpu',JSON.stringify(info));
  if(mode==='missing')assert.ok(info.fallback);
  else if(process.env.PARALLAX_GPU_PRESENT)assert.equal(info.presentation,process.env.PARALLAX_GPU_PRESENT);
  const inspect=id=>page.evaluate(id=>window.parallaxPlay.visibility(id),id);
  return {page,errors,info,refined,inspect};
}

// Compare the same export with Blood alone, camera-only refinement, and
// camera plus light refinement. Force WebGL fallback on a fourth page.
async function replay(browser){
  assert.ok(out,'Provide a new output directory.');
  const expected=json(join(base,'expect.json')).frames;
  const views=report.views=[];
  for(const mode of ['blood','camera','gpu','missing']){
    const {page,errors,info,refined,inspect}=await openCase(browser,base,mode);
    await assert.rejects(inspect(-1),/placement ID/);
    const rows=mode==='missing'?expected.slice(0,1):[...expected,expected[0]];
    let cuts=0;
    for(let i=0;i<rows.length;i++){
      if(i===expected.length)await page.setViewportSize({width:450,height:800});
      const {tick,digest}=rows[i];
      const state=await page.evaluate(t=>window.parallaxPlay.seek(t),tick);
      assert.equal(state.tick,tick);assert.equal(state.digest,digest);
      const v=await inspect(0);
      assert.equal(v.mode,refined?'gpu':'blood');
      assert.equal(v.tick,tick);assert.ok(v.submitted>0);
      assert.equal(v.culled+v.submitted,v.candidates);
      const sum=a=>a.reduce((x,y)=>x+y,0);
      assert.equal(sum(v.byLod),v.submitted);
      assert.equal(sum(v.candidatesByLod),v.candidates);
      assert.ok(v.ids.length&&v.ids.length<=24&&v.culledIds.length<=24);
      assert.equal(new Set([...v.ids,...v.culledIds]).size,v.ids.length+v.culledIds.length);
      if(!refined)assert.equal(v.culled,0);
      for(const [id,status] of [[v.ids[0],'submitted'],[v.culledIds[0],'culled'],[2147483646,'outside-candidates']]){
        if(!id)continue;
        const q=await inspect(id);
        assert.equal(q.target.id,id);assert.equal(q.target.status,status);
        assert.equal(q.target.instances.some(r=>r.submitted),status==='submitted');
        assert.ok(q.target.instances.length<=2);
      }
      const file=mode+'-'+i+'-'+tick+'.png';
      const image=await page.screenshot({path:join(out,file),animations:'disabled'});
      const sha256=createHash('sha256').update(image).digest('hex');
      const ref=views[i];
      if(mode!=='missing'){
        const s=v.shadows;
        assert.equal(s.mode,mode==='gpu'?'gpu':'blood');
        assert.ok(Number.isInteger(s.tick)&&s.tick<=tick);
        assert.ok(s.candidates>0);
        for(const tile of [s.near,s.far]){
          assert.equal(tile.submitted+tile.culled,s.candidates);
          if(mode==='gpu'){
            assert.ok(tile.submitted>0&&tile.culled>0);
            assert.equal(s.candidates,ref.shadows.candidates);
            assert.equal(tile.triangles+tile.trianglesCulled,ref.shadows.near.triangles);
          }else assert.equal(tile.culled,0);
        }
        if(mode==='gpu'){
          assert.ok(s.near.submitted<s.far.submitted);
          const camera=views[rows.length+i];
          assert.equal(camera.mode,'gpu');assert.equal(camera.shadows.mode,'blood');
          assert.equal(v.submitted,camera.submitted);assert.deepEqual(v.byLod,camera.byLod);
        }
      }else assert.equal(v.shadows,undefined);
      if(refined){
        assert.equal(sha256,ref.sha256,'Camera or shadow image changed at '+tick);
        assert.deepEqual(v.candidatesByLod,ref.candidatesByLod);
        assert.equal(v.triangles+v.trianglesCulled,ref.triangles);
        cuts+=v.culled;
      }
      views.push({...info,file,sha256,digest,...v});
      console.log(file,digest,v.submitted+'/'+v.candidates,'instances,',v.trianglesCulled,'triangles rejected',
        v.shadows?'shadows '+[v.shadows.near.submitted,v.shadows.far.submitted,v.shadows.candidates].join('/'):'');
    }
    if(mode==='gpu'){
      assert.ok(cuts>0,'Expected the Valley camera to omit offscreen rows.');
      const last=await page.evaluate(()=>{window.dropGPU();return window.latest;});
      await page.waitForFunction(()=>window.latest?.backend==='webgl2');
      const next=await page.evaluate(()=>window.latest);
      assert.equal(next.digest,last.digest);assert.equal(next.tick,last.tick);
      const v=await inspect(0);
      assert.equal(v.mode,'blood');assert.equal(v.culled,0);assert.ok(v.ids.length);
      report.recovered={...next,candidates:v.candidates,reason:v.reason};
    }
    assert.deepEqual(errors,[]);
    await page.close();
  }
}

// The same oak stands offscreen in both exports. In one copy only, disable
// its shadow. The camera must omit the tree without losing its shadow.
async function shadowProof(browser){
  assert.ok(oak&&unlit,'Provide both copies of the Valley oak case.');
  const tick=65,id=1000008,frames=[];
  const proof=report.oak={tick,id,views:[]};
  for(const [folder,mode,label] of [[oak,'blood','reference'],[oak,'gpu','refined'],[unlit,'gpu','no-shadow']]){
    const {page,errors,inspect}=await openCase(browser,folder,mode);
    const {digest}=await page.evaluate(t=>window.parallaxPlay.seek(t),tick);
    assert.equal(digest,json(join(base,'expect.json')).frames.find(r=>r.tick===tick).digest);
    const v=await inspect(id);
    assert.equal(v.target.status,mode==='gpu'?'culled':'submitted');
    assert.equal(v.shadows.mode,mode);
    assert.equal(v.target.instances.length,1);
    const {x,y,z,height,slot}=v.target.instances[0];
    assert.deepEqual([x,y,z,height,slot],[-10,0,4,15,11]);
    const file='oak-'+label+'.png';
    const image=await page.screenshot({path:join(out,file),animations:'disabled'});
    const sha256=createHash('sha256').update(image).digest('hex');
    proof.views.push({file,digest,sha256,...v});
    frames.push(image);
    if(label==='refined')assert.equal(sha256,proof.views[0].sha256,'Offscreen shadow changed');
    if(label==='no-shadow'){
      const lit=proof.views[1].shadows;
      assert.equal(lit.candidates,v.shadows.candidates+1);
      assert.equal(lit.near.submitted,v.shadows.near.submitted+1);
      assert.equal(lit.far.submitted,v.shadows.far.submitted+1);
      proof.brightened=await page.evaluate(async inputs=>{
        const canvas=document.createElement('canvas');
        canvas.width=800;canvas.height=450;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        const pictures=[];
        for(const input of inputs){
          const img=new Image();
          img.src='data:image/png;base64,'+input;
          await img.decode();ctx.drawImage(img,0,0);
          pictures.push(ctx.getImageData(0,0,800,450).data);
        }
        const [on,off]=pictures;
        let changed=0;
        for(let i=0;i<on.length;i+=4){
          if(Math.max(off[i]-on[i],off[i+1]-on[i+1],off[i+2]-on[i+2])>3)changed++;
        }
        return changed;
      },frames.slice(1).map(img=>img.toString('base64')));
      assert.ok(proof.brightened>1000,'Expected a visible shadow on the path.');
      console.log('Offscreen oak shadow:',proof.brightened,'pixels brightened without it.');
    }
    assert.deepEqual(errors,[]);
    await page.close();
  }
}

main().catch(error=>{console.error(error);process.exitCode=1;});
