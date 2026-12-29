// Run with Node, a local Chrome executable and Playwright on NODE_PATH.
// Modules are fulfilled from this SDK. The browser stays fully offline.
const assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),out=process.argv[2];
async function check(hw){
  const backend=hw?['--enable-gpu','--ignore-gpu-blocklist','--use-angle=gl','--use-vulkan=native','--enable-features=Vulkan']
    :['--enable-gpu','--ignore-gpu-blocklist','--use-angle=vulkan','--use-vulkan=swiftshader','--enable-features=Vulkan','--enable-unsafe-webgpu'];
  const browser=await chromium.launch({
    executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless:true,
    args:['--mute-audio','--disable-background-networking','--disable-extensions','--no-first-run',...backend]
  });
  try{
    const page=await browser.newPage({viewport:{width:hw?480:960,height:320}});
    const errors=[],origin='http://127.0.0.1:31773/';
    page.on('console',m=>{console.log(m.text().slice(0,500));if(m.type()==='error')errors.push(m.text().slice(0,500));});
    page.on('pageerror',e=>errors.push(e.message.slice(0,500)));
    await page.context().setOffline(true);
    await page.route('**/*',r=>{
      const name=r.request().url().slice(origin.length);
      if(!r.request().url().startsWith(origin))return r.abort();
      if(name==="fixture.glb"&&process.env.GLB)return r.fulfill({path:process.env.GLB});
      if(!name)return r.fulfill({contentType:'text/html',body:'<body style="margin:0;display:flex"><canvas id="a"></canvas><canvas id="b"></canvas></body>'});
      if(/^(gpu|engine|crew|host)\/[a-z-]+\.js$/.test(name))return r.fulfill({path:path.join(root,name)});
      return r.abort();
    });
    await page.goto(origin);
    await page.evaluate(adapterCases);
    const fallback=process.env.FALLBACK;
    if(fallback){
      assert(['force','actual'].includes(fallback),'Use FALLBACK=force or FALLBACK=actual');
      console.log(await page.evaluate(checkFallback,fallback));
      if(out){
        fs.mkdirSync(out,{recursive:true});
        await page.screenshot({path:path.join(out,(hw?'hardware-':'software-')+fallback+'.png')});
      }
      assert.deepEqual(errors,[]);
      return;
    }
    const info=await page.evaluate(setup,{hw,model:!!process.env.GLB});
    console.log(info);
    assert.equal(info.fallback,!hw);
    if(out){
      fs.mkdirSync(out,{recursive:true});
      await page.screenshot({path:path.join(out,hw?'hardware.png':'software.png')});
    }
    await page.evaluate(()=>window.stopTest());
    assert.deepEqual(errors,[]);
  }finally{await browser.close();}
}

// Simulate adapter discovery only. Do not intercept the real WebGPU test.
async function adapterCases(){
  const {createGPU}=await import('/gpu/renderer.js');
  const denied=new DOMException('denied','NotAllowedError'),broken=new Error('device unavailable');
  const deviceFails={requestDevice:async()=>{throw broken;}};
  async function expect(probe,count,reason){
    let calls=0,error;
    const gpu=probe?{requestAdapter:async options=>{
      if(options.powerPreference!=='high-performance')throw new Error('changed adapter preference');
      return probe(++calls);
    }}:undefined;
    Object.defineProperty(navigator,'gpu',{value:gpu,configurable:true});
    try{await createGPU(document.createElement('canvas'),{powerPreference:'high-performance'});}
    catch(e){error=e;}
    finally{delete navigator.gpu;}
    const matches=reason instanceof RegExp?reason.test(error?.message):error===reason;
    if(calls!==count||!matches)
      throw new Error('Unexpected startup attempts '+calls+' or error '+error);
  }
  await expect(null,0,/WebGPU is unavailable/);
  await expect(()=>{throw denied;},1,denied);
  await expect(()=>null,2,/No WebGPU adapter/);
  await expect(()=>deviceFails,1,broken);
  await expect(n=>n===1?null:deviceFails,2,broken);
}

async function checkFallback(mode){
  const {display}=await import('/host/display.js');
  const {Node}=await import('/engine/scene.js');
  const a=document.querySelector('#a');
  let calls=0;
  if(mode==='force')Object.defineProperty(navigator,'gpu',{configurable:true,value:{
    requestAdapter:async()=>{calls++;return null;}
  }});
  const view=await display(a,'webgpu');
  if(mode==='force'&&calls!==2)throw new Error('Unexpected adapter count '+calls);
  if(view.backend!=='webgl2'||view.canvas!==a||!a.dataset.fallback)throw new Error('Expected WebGL 2 fallback');
  view.resize(480,320);
  view.render(new Node(),{eye:[2,3,6],target:[0,.8,0],fov:46});
  const gl=view.gl,pixel=new Uint8Array(4);
  gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
  if(gl.getError()||pixel[2]<180)throw new Error('Fallback did not display a clear frame');
  view.dispose();
  if(mode==='force'){
    const explicit=await display(a,'webgl2');
    explicit.dispose();
    delete navigator.gpu;
    if(calls!==2)throw new Error('Explicit WebGL 2 requested an adapter');
  }
  return {mode,backend:view.backend,reason:a.dataset.fallback,pixel:Array.from(pixel)};
}

async function setup({hw,model}){
  const {createGPU}=await import('/gpu/renderer.js');
  const {Renderer}=await import('/engine/renderer.js');
  const {Node,Mesh,Instances,rgb}=await import('/engine/scene.js');
  const {sphere}=await import('/engine/forms.js');
  const verify=(v,why)=>{if(!v)throw new Error(why);};
  const refuse=f=>{try{f();}catch(e){if(e instanceof RangeError)return;throw e;}throw new Error('Invalid input accepted');};
  const a=document.querySelector('#a'),b=document.querySelector('#b');
  // Some hybrid laptops cannot allocate an ANGLE context and a WebGPU
  // swapchain on the same adapter. Compare both paths on SwiftShader.
  if(hw)a.remove();
  let lost=0,resolveLoss;
  const loss=new Promise(resolve=>resolveLoss=resolve);
  const gpu=await createGPU(b,{onLost:error=>{lost++;resolveLoss(error);}});
  const gl=hw?null:new Renderer(a);
  const camera={eye:[2,3,6],target:[0,.8,0],fov:46};
  const read=document.createElement('canvas');
  read.width=480;read.height=320;
  const pixel=read.getContext('2d',{willReadFrequently:true});
  function render(renderer,scene){
    renderer.render(scene,camera);
    pixel.drawImage(renderer.canvas,0,0);
    return pixel.getImageData(0,0,480,320).data;
  }
  const delta=(a,b)=>a.reduce((sum,x,i)=>sum+Math.abs(x-b[i]),0)/a.length;
  gpu.resize(240,160,2);
  refuse(()=>gpu.resize(100,20,NaN));
  const scene=new Node();
  const empty=render(gpu,scene);
  verify(gpu.stats.calls===0&&empty[2]>180,'empty scene did not clear');
  const ball=sphere();
  const orb=new Mesh(ball,{color:rgb(0x62d9fd),roughness:.27});
  orb.position.set(0,.85,0);orb.castShadow=true;
  const map=document.createElement('canvas');map.width=30;map.height=30;
  const ctx=map.getContext('2d');ctx.fillStyle='#abc8ea';ctx.fillRect(0,0,30,30);
  ctx.fillStyle='#a5aa91';ctx.fillRect(0,0,15,15);ctx.fillRect(15,15,15,15);
  const floor=new Mesh({p:[-7,0,-7,-7,0,7,7,0,7,7,0,-7],i:[0,1,2,0,2,3],uv:[0,0,0,5,5,5,5,0]},{map});
  const dots=new Instances(ball,{},4),x=new Node();
  x.scale.setScalar(.4);
  x.position.set(-1.5,.4,0);dots.set(0,x,rgb(0xff7733));
  x.position.set(1.5,.4,0);dots.set(1,x,rgb(0x7722dd));
  dots.castShadow=true;dots.count=2;
  const halo=new Mesh(ball,{transparent:true,opacity:.5,additive:true,rim:true,unlit:true,color:rgb(0xaaffe9)});
  halo.position.copy(orb.position);halo.scale.setScalar(1.2);
  const pane=new Mesh(ball,{transparent:true,opacity:.4,doubleSided:true,color:rgb(0xfcc3ab)});
  pane.position.set(-1.8,.7,-1.4);pane.scale.set(.6,.6,.3);
  const flag={p:[-2,1,0,-1,1,0,-1.5,2,0],n:[0,0,1,0,0,1,0,0,1],dynamic:true,version:0};
  const tri=new Mesh(flag,{doubleSided:true,unlit:true,color:rgb(0xffce28)});
  tri.castShadow=true;
  floor.receiveShadow=true;scene.add(floor,orb,new Node().add(dots,tri),halo,pane);
  const renderGPU=()=>render(gpu,scene);
  const original=renderGPU();
  verify(delta(empty,original)>10&&gpu.stats.calls===6&&gpu.stats.shadowCalls===3&&
    gpu.stats.geometries===3&&gpu.stats.textures===1,'geometry or submission mismatch');
  dots.count=5;refuse(renderGPU);dots.count=0;renderGPU();
  verify(gpu.stats.calls===5,'empty batch was submitted');
  dots.count=2;
  flag.version++;flag.n[0]=NaN;refuse(renderGPU);
  flag.n[0]=0;flag.p[6]+=.65;flag.version++;
  const moved=renderGPU();
  verify(delta(original,moved)>.05&&gpu.stats.geometries===3,'posed geometry did not update');
  floor.receiveShadow=false;
  verify(delta(moved,renderGPU())>.02,'missing directional shadows');
  floor.receiveShadow=true;
  let asset;
  if(model){
    const {loadGLB}=await import('/crew/glb.js');
    asset=await loadGLB(await (await fetch('/fixture.glb')).arrayBuffer());
    const s=1.4/asset.bounds.width;
    const [cx,cy,cz]=asset.bounds.center;
    asset.scale.setScalar(s);asset.position.set(1.75-cx*s,1.65-cy*s,-cz*s);
    scene.add(asset);
  }
  const final=renderGPU(),stats={...gpu.stats};
  if(asset)verify(stats.textures>=2&&delta(final,moved)>1,'GLB texture failed');
  let difference;
  if(gl){
    gl.resize(480,320);
    difference=delta(render(gl,scene),final);
    verify(difference<4,'WebGL and WebGPU diverged by '+difference);
    verify(JSON.stringify(gl.stats)===JSON.stringify(stats),'draw counts diverged');
  }
  await gpu.device.queue.onSubmittedWorkDone();
  verify(!lost,'unexpected device loss');
  window.stopTest=async()=>{
    gl?.dispose();asset?.dispose();
    gpu.device.destroy();
    const error=await Promise.race([loss,new Promise(resolve=>setTimeout(resolve,1800))]);
    verify(error instanceof Error&&gpu.disposed&&lost===1,'loss handling');
    const fresh=await createGPU(b,{shadows:false,samples:1,onLost:()=>lost++});
    fresh.resize(321,137);
    fresh.render(new Node().add(orb),camera);
    verify(fresh.stats.calls===1&&!fresh.stats.shadowCalls,'disabled shadows or recreation failed');
    await fresh.device.queue.onSubmittedWorkDone();
    fresh.dispose();fresh.dispose();
    await Promise.resolve();
    verify(lost===1&&fresh.disposed,'dispose triggered loss');
    let rejected=false;
    try{fresh.render(scene,camera);}catch{rejected=true;}
    verify(rejected,'use after dispose');
  };
  return {vendor:gpu.adapterInfo.vendor,arch:gpu.adapterInfo.architecture,fallback:gpu.adapterInfo.isFallbackAdapter,stats,difference};
}

(async()=>{
  if(process.env.HW!=='0')await check(true);
  if(process.env.HW!=='1')await check(false);
})().catch(e=>{console.error(e);process.exitCode=1;});
