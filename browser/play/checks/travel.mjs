// node browser/play/checks/travel.mjs FOLDER MOST_MS live FRAMES
// node browser/play/checks/travel.mjs FOLDER MOST_MS seek TICK,TICK OUT
// The page of an exported large-world game, where every square comes late by up to MOST_MS. `live` presses Enter,
// touches nothing else and prints the tick and digest of every drawn frame. `seek` takes pictures at exact ticks
// of a game that was exported with a plan, all in one page. tools/test_travel.py compares both with the desktop.
// Needs playwright and Chrome; PARALLAX_PLAYWRIGHT, CHROME and PARALLAX_GPU_ARGS as for the other checks.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
const {chromium}=createRequire(import.meta.url)(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [folder,most,how,what,out]=process.argv.slice(2),origin='https://parallax.invalid/';
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||['--enable-gpu','--ignore-gpu-blocklist','--use-angle=gl-egl'];
const types={js:'text/javascript',css:'text/css',wasm:'application/wasm',json:'application/json',html:'text/html; charset=utf-8',svg:'image/svg+xml',woff2:'font/woff2'};
// Every square comes late, and the rules keep only one that they do not need, so every way home reads again.
const changes=[['/regions/source.js','async region(row){',`async region(row){globalThis.__reads=(globalThis.__reads??0)+1;await new Promise(done=>setTimeout(done,Math.random()*${Number(most)}));`],
  ['/play/host.js','px_land_trim(l.handle,96)','px_land_trim(l.handle,1)']];
// The page's frames follow this clock, one sixtieth of a second each, so that no slow frame changes the way.
function clock(){
  const native=requestAnimationFrame.bind(window),queue=new Map();
  let n=0,count=0;
  performance.now=()=>1000+count*1000/60;
  window.requestAnimationFrame=fn=>{queue.set(++n,fn);return n;};
  window.cancelAnimationFrame=id=>queue.delete(id);
  window.__rows=[];
  window.__pxObserve=r=>{const s=r.stats;window.__last=r;window.__rows.push([r.tick,r.digest,document.body.dataset.mode,s.regions,s.placements,s.scenery,s.calls,s.triangles,s.regionBytes]);};
  window.__go=async k=>{
    for(let i=0;i<k;i++){
      count++;
      for(const id of [...queue.keys()]){const fn=queue.get(id);queue.delete(id);fn?.(performance.now());}
      await new Promise(done=>i%6===5?native(done):setTimeout(done));
    }
    const {tick,status,backend}=window.__last??{};
    return {mode:document.body.dataset.mode,tick,status,backend,note:document.getElementById('load')?.textContent?.slice(0,200)};
  };
}
const browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless:true,args});
try{
  const page=await browser.newPage({viewport:{width:640,height:360}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message.slice(0,300)));
  await page.route('**/*',route=>{
    const name=route.request().url().slice(origin.length).split('?')[0]||'index.html';
    if(!/^[-\w./]+$/.test(name)||name.includes('..')){errors.push('asked for '+name);return route.abort();}
    const type=types[name.split('.').at(-1)]??'application/octet-stream';
    const change=changes.find(([file])=>name.endsWith(file));
    if(!change)return route.fulfill({path:join(folder,name),contentType:type});
    const [file,from,to]=change,text=readFileSync(join(folder,name),'utf8');
    if(text.split(from).length!==2){errors.push(file+' was written in another way');return route.abort();}
    return route.fulfill({contentType:type,body:text.replace(from,()=>to)});
  });
  const reads=()=>page.evaluate(()=>window.__reads);
  if(how==='seek'){
    await page.goto(origin+'index.html',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error');
    const rows=[];
    for(const at of what.split(',').map(Number)){
      const {tick,digest}=await page.evaluate(at=>window.parallaxPlay.seek(at),at);
      await page.screenshot({path:join(out,at+'.png'),animations:'disabled'});
      rows.push([tick,digest]);
    }
    console.log(JSON.stringify({errors,reads:await reads(),rows}));
  }else{
    await page.addInitScript(clock);
    await page.goto(origin+'index.html',{waitUntil:'domcontentloaded'});
    let now;
    for(let i=0;i<200&&!['menu','play'].includes(now?.mode);i++)now=await page.evaluate(()=>window.__go(5));
    await page.keyboard.press('Enter');
    for(let done=0;done<Number(what);done+=200)now=await page.evaluate(()=>window.__go(200));
    console.log(JSON.stringify({now,errors,reads:await reads(),rows:await page.evaluate(()=>window.__rows)}));
  }
}finally{await browser.close();}
