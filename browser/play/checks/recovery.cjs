// Force actual WebGL loss. Inspect the first frame shown after the recovery
// card, not a later screenshot taken after the streaming problem cleared up.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const {readFileSync,mkdirSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const [,,root,dir]=process.argv;
if(!root||!dir)throw Error('node browser/play/checks/recovery.cjs VALLEY_FOLDER NEW_PROOF_DIRECTORY');
const origin='https://parallax.invalid/';
const mode=(p,m)=>p.waitForFunction(x=>document.body.dataset.mode===x,m);
const last=p=>p.evaluate(()=>window.last);
(async()=>{
  mkdirSync(dir);
  const files=JSON.parse(readFileSync(join(root,'parallax-web.json'))).files;
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,chromiumSandbox:true,
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking']});
  const proof={version:browser.version(),runs:[],errors:[]};
  try{
    const p=await browser.newPage({offline:true,viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1});
    p.on('pageerror',e=>proof.errors.push(e.message));
    await p.route('**/*',route=>{
      const url=route.request().url(),path=url.slice(origin.length).split('?')[0];
      if(!url.startsWith(origin)||!Object.hasOwn(files,path)||!/^[-\w./]+$/.test(path)||path.includes('..'))return route.abort();
      return route.fulfill({path:join(root,path)});
    });
    await p.addInitScript(()=>{
      window.trace=[];
      window.__pxObserve=({tick,digest,stats})=>{
        const {scenery,regions}=stats;
        window.last={tick,digest,scenery,regions};
        if(window.measuring&&document.body.dataset.mode==='paused'&&trace.length<16)
          trace.push({...window.last,ms:Math.round(performance.now()-window.start)});
      };
    });
    await p.goto(origin+'index.html?backend=webgl2');
    await mode(p,'menu');
    await p.tap('#how');await mode(p,'help');
    await p.tap('#resume');
    await mode(p,'play');
    await p.waitForFunction(()=>window.last?.tick>=140&&window.last?.scenery>0);
    await p.tap('#pause');await mode(p,'paused');
    for(const live of [false,true]){
      if(live)await p.setViewportSize({width:844,height:390});
      const name=live?'playing':'paused';
      await p.screenshot({path:join(dir,name+'-before.png')});
      const before=await p.evaluate(()=>{
        const ext=document.querySelector('#view').getContext('webgl2').getExtension('WEBGL_lose_context');
        window.restore=()=>ext.restoreContext();
        ext.loseContext();return window.last;
      });
      await mode(p,'stopped');
      await p.evaluate(()=>{window.trace=[];window.measuring=true;window.start=performance.now();window.restore();});
      await mode(p,'paused');
      await p.waitForFunction(()=>window.trace.length>=1);
      await p.screenshot({path:join(dir,name+'-return.png')});
      await p.waitForFunction(()=>window.trace.length>=16);
      const frames=await p.evaluate(()=>{window.measuring=false;return window.trace;});
      const first=frames[0],empty=frames.filter(r=>!r.scenery).length;
      console.log(name,'before',before,'first',first,'empty',empty);
      proof.runs.push({name,before,first,empty,frames});
      assert.ok(before.scenery>0);
      assert.ok(first.tick>=before.tick&&first.tick<=before.tick+(live?30:0));
      assert.ok(live||before.digest===first.digest);
      assert.ok(frames.every(r=>r.tick===first.tick&&r.digest===first.digest));
      await p.tap('#resume');await mode(p,'play');
      await p.waitForFunction(t=>window.last.tick>=t+30,first.tick);
      assert.ok((await last(p)).scenery>0);
    }
    assert.deepEqual(proof.errors,[]);
    assert.ok(proof.runs.every(r=>!r.empty),'A recovered frame was missing its scenery.');
  }finally{
    writeFileSync(join(dir,'report.json'),JSON.stringify(proof,null,2));
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
