// The only callers are the SDK's staged preview tools. No user session,
// listening sockets, arbitrary URLs, browser commands or project scripts.
import {readFileSync,existsSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const [module,chrome,build]=process.argv.slice(2);
const params=JSON.parse(readFileSync(0,'utf8'));
const origin='https://parallax.invalid/';
const search=new URLSearchParams();
if(params.backend)search.set('backend',params.backend);
if(params.motion)search.set('profile','1');
if(params.sun)search.set('tier',params.sun);
const entry=origin+'index.html'+(search.size?'?'+search:'');
const types={js:'text/javascript',css:'text/css',wasm:'application/wasm',glb:'model/gltf-binary',
  mp3:'audio/mpeg',bin:'application/octet-stream',json:'application/json',woff2:'font/woff2',svg:'image/svg+xml',html:'text/html; charset=utf-8'};

function assets(){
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

async function inspect(browser){
  const {width,height,backend,steps}=params,entries=assets();
  const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,
    hasTouch:width<500,offline:true,serviceWorkers:'block',acceptDownloads:false});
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
  if(params.moments)return moments(page,()=>failure);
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
  await page.screenshot({path:'frame.png',animations:'disabled'});
  if(failure)throw new Error(failure);
  return {browser:browser.version(),width,height,requested:backend??'saved',clockHz:60,
    firstDrawMs:initial.firstDrawMs,initialMode:initial.mode,trace,...final};
}

// A game with a plan draws exact ticks by itself, so its clock stays untouched.
async function moments(page,failed){
  await page.goto(entry,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error');
  const rows=[];
  for(const [i,at] of params.moments.entries()){
    const row=await page.evaluate(async([at,count,id,pick,sun])=>{
      if(!window.parallaxPlay)throw new Error(document.getElementById('load')?.textContent||'The game did not start.');
      const api=window.parallaxPlay;
      const frame=await (count?api.motion(at,count):api.seek(at));
      const {backend,presentation,fallback}=document.getElementById('view').dataset;
      const report={...frame,renderer:{backend,presentation,...(fallback?{fallback}: {})}};
      if(id!==undefined)report.visibility=await api.visibility(id);
      if(pick){
        if(typeof api.pick!=='function')throw new Error('Pixel picking requires a current browser player.');
        report.pick=await api.pick(pick[0],pick[1],pick[2]??0,!!sun);
      }
      return report;
    },[at,params.motion,params.visibility,params.pick,params.sun]);
    const capture=performance.now();
    await page.screenshot({path:i+'.png',animations:'disabled'});
    if(row.motion)row.motion.captureMs=+(performance.now()-capture).toFixed(2);
    if(failed())throw new Error(failed());
    rows.push({...row,at:String(row.at)});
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
  // A Vulkan WebGPU probe can be enabled for the entire MCP session.
  // Keep explicit WebGL captures on the EGL path even in that session.
  const vulkan=process.platform==='linux'&&process.env.PARALLAX_PREVIEW_VULKAN==='1'&&params.backend!=='webgl2'
    ?['--use-angle=gl','--use-vulkan=native','--enable-features=Vulkan',
      ...(params.moments&&(params.backend==='webgpu'||params.motion)?['--disable-gpu-compositing']:[])]
    // Most coding agents start this server without the variables of the desktop. Chrome then finds no
    // WebGL 2 by itself, but EGL reaches the same graphics card without a display.
    :process.platform==='linux'&&!process.env.DISPLAY&&!process.env.WAYLAND_DISPLAY?['--use-angle=gl-egl']:[];
  const browser=await chromium.launch({executablePath:chrome,chromiumSandbox:true,timeout:10000,
    ignoreDefaultArgs:['--enable-unsafe-swiftshader'],args:['--mute-audio','--host-resolver-rules=MAP * ~NOTFOUND','--disable-background-networking','--enable-gpu',...vulkan]});
  let timer;
  try{
    const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('Session exceeded 30 seconds. Try fewer steps.')),30000);});
    const result=await Promise.race([inspect(browser),timeout]);
    process.stdout.write(JSON.stringify(result));
  }finally{
    clearTimeout(timer);
    await browser.close();
  }
}
main().catch(error=>{
  const detail=error.message.split('\n')[0].slice(0,260);
  console.error(detail.includes('launch:')?'Cannot launch sandboxed Chrome. Check the executable and OS sandbox support.':detail);
  process.exitCode=1;
});
