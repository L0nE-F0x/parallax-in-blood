// The only callers are the SDK's staged preview tools. No user session,
// listening sockets, arbitrary URLs, browser commands or project scripts.
import {readFileSync,existsSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const [module,chrome,build]=process.argv.slice(2);
const params=JSON.parse(readFileSync(0,'utf8'));
const origin='https://parallax.invalid/';
const types={js:'text/javascript',css:'text/css',wasm:'application/wasm',glb:'model/gltf-binary',
  mp3:'audio/mpeg',bin:'application/octet-stream',json:'application/json',woff2:'font/woff2',svg:'image/svg+xml',html:'text/html; charset=utf-8'};

function address(backend,copy){
  const search=new URLSearchParams();
  if(backend)search.set('backend',backend);
  if(params.motion)search.set('profile','1');
  if(params.sun)search.set('tier',params.sun);
  if(copy)search.set('present','readback');
  return origin+'index.html'+(search.size?'?'+search:'');
}
function assets(entry){
  const entries=new Map([[entry,'index.html']]);
  const path=join(build,'parallax-web.json');
  if(existsSync(path)){
    const {files}=JSON.parse(readFileSync(path,'utf8'));
    for(const name of Object.keys(files)){
      if(name==='index.html')continue;
      if(!/^(assets\/[a-f0-9]{64}\.\w+|runtime\/[a-f0-9]{20}\/[\w-]+\/[\w-]+\.js)$/.test(name))
        throw new Error('Invalid preview package member.');
      entries.set(origin+name,name);
    }
  }
  return entries;
}

// Keep presentation and input in the real browser. Only the game's animation
// callbacks use a controlled clock. Native frames still drive the compositor.
function instrumentation(){
  const realtime=performance.now.bind(performance),native=requestAnimationFrame.bind(window);
  const present=()=>new Promise(done=>native(done)),queue=new Map();
  let sequence=0,frames=0,latest,firstDrawMs;
  performance.now=()=>1000+frames*1000/60;
  window.requestAnimationFrame=fn=>{queue.set(++sequence,fn);return sequence;};
  window.cancelAnimationFrame=id=>queue.delete(id);
  window.__pxObserve=snapshot=>{
    firstDrawMs??=Math.round(realtime());
    latest=structuredClone(snapshot);
  };
  function advance(){
    frames++;
    const callbacks=[...queue.keys()];
    for(const id of callbacks){
      const fn=queue.get(id);queue.delete(id);
      fn?.(performance.now());
    }
  }
  function state(){
    const {mode}=document.body.dataset;
    const {backend,fallback}=document.getElementById('view').dataset;
    if(!latest||!backend||!mode||['boot','error','loading'].includes(mode)){
      const note=document.querySelector('#load,#message')?.textContent;
      throw new Error(note?.slice(0,180)||'No rendered frame. Check graphics support.');
    }
    return {mode,backend,fallback,...latest};
  }
  window.__pxReady=async()=>{
    while(!latest&&realtime()<12000){
      if(queue.size)advance();
      if(document.body.dataset.mode==='error'||/could not start/i.test(document.getElementById('load')?.textContent))break;
      await present();
    }
    await document.fonts.ready;
    return {firstDrawMs,...state()};
  };
  window.__pxStep=async count=>{
    for(let i=0;i<count;i++){
      advance();
      if(i%6===5)await present();
    }
    return state();
  };
  window.__pxPresent=async()=>{await present();await present();return state();};
}

// A newly presented Chrome surface can miss its first compositor read.
// Retry just the pixels, under the same deadline, without replaying inputs or seeking.
async function screenshot(page,path){
  const options={path,animations:'disabled'};
  try{
    await page.screenshot(options);
  }catch(error){
    if(error.message?.split('\n')[0]!=='page.screenshot: Protocol error (Page.captureScreenshot): Unable to capture screenshot')throw error;
    // The preview owns requestAnimationFrame. Yield on the worker's clock instead.
    await new Promise(resolve=>setTimeout(resolve,50));
    await page.screenshot(options);
  }
}

async function inspect(browser,entry,retry){
  const {width,height,backend,steps}=params,entries=assets(entry);
  const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,
    hasTouch:width<500,reducedMotion:params.calm?'reduce':'no-preference',offline:true,serviceWorkers:'block',acceptDownloads:false});
  let failure;
  await context.route('**/*',route=>{
    const req=route.request(),name=entries.get(req.url());
    if(!name||req.method()!=='GET'){
      failure='The preview requested a resource outside the private export.';
      return route.abort();
    }
    return route.fulfill({path:join(build,name),contentType:types[name.split('.').at(-1)]});
  });
  const page=await context.newPage();
  page.setDefaultTimeout(14000);
  page.on('pageerror',err=>{failure=err.message.slice(0,200);});
  if(params.moments)return moments(page,()=>failure,entry,retry);
  await page.addInitScript(instrumentation);
  await page.goto(entry,{waitUntil:'domcontentloaded'});
  const initial=await page.evaluate(()=>window.__pxReady());
  if(params.focus!=null){
    if(initial.mode!=='gallery')throw new Error('focus_id requires a scene gallery.');
    const id=String(params.focus);
    if(!await page.locator('#focus option').evaluateAll((options,id)=>options.some(o=>o.value===id),id))
      throw new Error('No gallery object with that focus_id.');
    await page.selectOption('#focus',id);
    await page.locator('#focus').blur();
    await page.evaluate(()=>window.__pxStep(1));
  }
  const trace=[];
  for(const {frames,keys=[]} of steps){
    for(const key of keys)await page.keyboard.down(key);
    const {stats,actors,...state}=await page.evaluate(count=>window.__pxStep(count),frames);
    for(const key of keys.toReversed())await page.keyboard.up(key);
    trace.push({frames,keys,...state});
  }
  const final=await page.evaluate(()=>window.__pxPresent());
  await screenshot(page,'frame.png');
  if(failure)throw new Error(failure);
  return {browser:browser.version(),width,height,requested:backend??'saved',clockHz:60,
    firstDrawMs:initial.firstDrawMs,initialMode:initial.mode,trace,...final};
}

// A game with a plan draws exact ticks by itself, so its clock stays untouched.
async function moments(page,failed,entry,retry){
  await page.goto(entry,{waitUntil:'domcontentloaded'});
  const started=await page.waitForFunction(()=>window.parallaxPlay?'ready':
    document.body.dataset.mode==='error'?document.getElementById('view')?.dataset.unavailable||'error':false);
  const state=await started.jsonValue();
  if(state==='surface'||state==='device'){
    const reason=await page.evaluate(()=>document.getElementById('load').textContent.slice(0,220));
    return {unavailable:state,reason};
  }
  const rows=[];
  for(const [i,at] of params.moments.entries()){
    const row=await page.evaluate(async([at,count,id,pick,sun])=>{
      if(!window.parallaxPlay)throw new Error(document.getElementById('load')?.textContent||'The game did not start.');
      const api=window.parallaxPlay;
      const frame=await (count?api.motion(at,count):api.seek(at));
      const {backend,presentation,fallback,adapter}=document.getElementById('view').dataset;
      const renderer={backend,presentation};
      if(fallback)renderer.fallback=fallback;
      if(adapter&&backend==='webgpu'){
        const {vendor,architecture,fallback}=JSON.parse(adapter);
        renderer.adapter={vendor:vendor?.slice(0,48),architecture:architecture?.slice(0,48),fallback};
      }
      const {drawn,...shown}=frame;
      Object.assign(renderer,drawn);
      const report={...shown,renderer};
      if(id!==undefined)report.visibility=await api.visibility(id);
      if(pick){
        if(typeof api.pick!=='function')throw new Error('Pixel picking requires a current browser player.');
        report.pick=await api.pick(pick[0],pick[1],pick[2]??0,!!sun);
      }
      return report;
    },[at,params.motion,params.visibility,params.pick,params.sun]);
    if(retry){
      row.renderer.retry=retry;
      if(row.renderer.backend==='webgl2'&&!row.renderer.fallback)row.renderer.fallback=retry;
    }
    const capture=performance.now();
    await screenshot(page,i+'.png');
    if(row.motion)row.motion.captureMs=+(performance.now()-capture).toFixed(2);
    // The page draws by itself too. A game that stopped there still answers, behind its error.
    const broken=await page.evaluate(()=>document.body.dataset.mode==='error'?document.getElementById('load')?.textContent||'The game stopped.':'');
    if(broken)throw new Error(broken);
    if(failed())throw new Error(failed());
    rows.push({...row,at:String(row.at)});
  }
  if(params.pair!==undefined){
    const pair=await page.evaluate(request=>{
      const api=window.parallaxPlay;
      if(!api?.verifyPair)throw new Error('Rebuild the browser player for tick comparisons.');
      const {snapshot,...result}=api.verifyPair(request);
      if(snapshot){
        if(!(snapshot instanceof Uint8Array)||snapshot.length>1048576)throw new Error('Invalid comparison save.');
        result.bytes=Array.from(snapshot);
      }
      return result;
    },params.pair);
    if(failed())throw new Error(failed());
    if(pair.bytes){
      writeFileSync('comparison.pxsave',Uint8Array.from(pair.bytes),{flag:'wx'});
      delete pair.bytes;
    }
    return {rows,pair};
  }
  if(params.resume_at!==undefined){
    const resume=await page.evaluate(at=>{
      if(!window.parallaxPlay)throw new Error(document.getElementById('load')?.textContent||'The game did not start.');
      return window.parallaxPlay.verifyResume(at);
    },params.resume_at);
    if(failed())throw new Error(failed());
    return {rows,resume};
  }
  return rows;
}

async function main(){
  // Chrome's Linux singleton socket has a 108-byte path limit. Point its
  // temporary files at this worker's private cwd even in deeply nested SDKs.
  if(process.platform==='linux')process.env.TMPDIR='/proc/'+process.pid+'/cwd';
  const {chromium}=await import(pathToFileURL(module));
  // Chrome on Linux has WebGPU only over Vulkan. Whoever asks for webgpu gets it, PARALLAX_PREVIEW_VULKAN=1
  // gives it to the whole MCP session and 0 to nobody. Keep explicit WebGL captures on the EGL path.
  const wish=process.env.PARALLAX_PREVIEW_VULKAN,linux=process.platform==='linux';
  const useVulkan=linux&&wish!=='0'&&(params.backend==='webgpu'||wish==='1'&&params.backend!=='webgl2');
  const vulkan=['--use-angle=gl','--use-vulkan=native','--enable-features=Vulkan',
    ...(params.moments&&(params.backend==='webgpu'||params.motion)?['--disable-gpu-compositing']:[])];
  // Without the desktop environment Chrome can still reach WebGL 2 over EGL.
  const normal=linux&&!process.env.DISPLAY&&!process.env.WAYLAND_DISPLAY?['--use-angle=gl-egl']:[];
  // An unavailable WebGPU canvas can leave this Chrome process without WebGL
  // too. Only retry a failed graphics startup, before any seek or file write.
  // Keep the original time budget across all attempts and close each browser.
  const deadline=performance.now()+40000;
  let backend=params.backend,copy=false,retry;
  for(;;){
    const accelerated=useVulkan&&backend!=='webgl2';
    const remaining=deadline-performance.now();
    if(remaining<1000)throw Error('Browser startup exceeded the replay budget. Try WebGL 2.');
    const browser=await chromium.launch({executablePath:chrome,chromiumSandbox:true,timeout:Math.min(10000,remaining),
      ignoreDefaultArgs:['--enable-unsafe-swiftshader'],args:['--mute-audio','--host-resolver-rules=MAP * ~NOTFOUND',
        '--disable-background-networking','--enable-gpu',...(accelerated?vulkan:normal)]});
    let timer,result;
    try{
      const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('Browser session timed out. Try fewer steps.')),
        Math.min(30000,deadline-performance.now()));});
      result=await Promise.race([inspect(browser,address(backend,copy),retry),timeout]);
    }finally{
      clearTimeout(timer);
      await browser.close();
    }
    if(!result.unavailable){process.stdout.write(JSON.stringify(result));return;}
    if(!accelerated||!params.moments||params.backend!=='webgpu')throw Error(result.reason);
    if(!copy&&result.unavailable==='surface'&&params.width*params.height<=2090000){
      copy=true;
      retry='WebGPU could not present the canvas. Retried with a diagnostic pixel copy.';
    }else{
      backend='webgl2';copy=false;
      retry='WebGPU and its WebGL fallback could not start together. Retried WebGL 2 separately.';
    }
  }
}
main().catch(error=>{
  // Only a bounded explanation crosses the bridge. A failed child can also
  // write a stack trace with the operator's private paths on standard error.
  const detail=String(error.message).split('\n')[0].slice(0,260);
  const issue=detail.includes('launch:')?'Cannot launch sandboxed Chrome. Check the executable and OS sandbox support.':
    /(?:file:\/\/|[\s'"(=]|^)(?:\/|[a-z]:[\\/])/i.test(detail)?
      'Cannot open a preview resource. Rebuild the browser package and check the local installation.':detail;
  process.stdout.write(JSON.stringify({error:issue}));
  process.exitCode=1;
});
