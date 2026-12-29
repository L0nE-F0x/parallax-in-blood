// Frame pacing, script time and garbage of the browser player in Chrome.
// Phone rows are Chrome emulation with a slowed processor. The graphics card
// is this computer's own, so they say nothing about a phone's graphics speed.
// usage: node browser/play/checks/perf.cjs OUT_DIRECTORY [SCENE...]
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,out,...chosen]=process.argv;
if(!out)throw new Error('Usage: node perf.cjs OUT_DIRECTORY [SCENE...]');
fs.mkdirSync(out,{recursive:true});

(async()=>{
  const load=name=>import(pathToFileURL(path.join(__dirname,name)).href);
  const [{page:bundle},{game},{sample,samples}]=await Promise.all(['bundle.mjs','demo.mjs','samples.mjs'].map(load));
  const wasm=fs.readFileSync(path.join(__dirname,'../play.wasm'));
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run','--enable-precise-memory-info']});
  const phone={viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true},views=[
    ['desktop 1920x1080',{viewport:{width:1920,height:1080}},1],
    ['phone emulation, processor 4x slower',phone,4],['phone emulation, processor 6x slower',phone,6]];
  const rows=[];
  for(const name of chosen.length?chosen:['meadow','night','storm','rich','cliff'])for(const [view,shape,slow] of views){
    const {project}=samples.includes(name)?sample(name,wasm):game(name,wasm),at=path.join(out,name+'-perf.html');
    fs.writeFileSync(at,bundle(project));
    const c=await browser.newContext({...shape,offline:true}),p=await c.newPage(),cdp=await c.newCDPSession(p);
    await p.addInitScript(()=>{
      const real=window.requestAnimationFrame.bind(window),log=window.log={gaps:[],work:[],heap:0,on:false,last:0,used:0};
      window.requestAnimationFrame=fn=>real(now=>{
        const a=performance.now(),m=performance.memory.usedJSHeapSize;fn(now);const b=performance.now(),grown=performance.memory.usedJSHeapSize-m;
        if(log.on){if(log.last)log.gaps.push(now-log.last);log.work.push(b-a);if(grown>0)log.heap+=grown;}
        log.last=now;
      });
    });
    await p.goto(pathToFileURL(at).href);
    await p.waitForFunction(()=>document.body.dataset.mode==='menu',null,{timeout:60000});
    await cdp.send('Emulation.setCPUThrottlingRate',{rate:slow});
    await p.waitForTimeout(500);await p.keyboard.press('Enter');await p.waitForTimeout(2500);
    await p.evaluate(()=>{window.log.on=true;});
    for(const key of ['KeyW','KeyD','KeyS','KeyA']){await p.keyboard.down(key);await p.keyboard.down('KeyE');await p.waitForTimeout(1300);await p.keyboard.up(key);await p.keyboard.press('Space');}
    const r=await p.evaluate(()=>{
      const {gaps,work,heap}=window.log,pick=(a,q)=>{const s=[...a].sort((x,y)=>x-y);return +(s[Math.min(s.length-1,Math.floor(s.length*q))]??0).toFixed(2);},v=document.getElementById('view');
      return {mode:document.body.dataset.mode,frames:gaps.length,gap:pick(gaps,.5),gap95:pick(gaps,.95),worst:pick(gaps,1),script:pick(work,.5),script95:pick(work,.95),perFrame:Math.round(heap/work.length),pixels:v.width+'x'+v.height};
    });
    rows.push({scene:name,view,...r});
    console.log(name.padEnd(8),view.padEnd(38),JSON.stringify(r));
    await c.close();
  }
  fs.writeFileSync(path.join(out,'perf.json'),JSON.stringify(rows,null,1));
  await browser.close();
})().catch(error=>{console.error(error);process.exitCode=1;});
