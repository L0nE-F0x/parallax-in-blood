// Listens to an exported game in Chrome and prints how loud each tone is, as
// JSON. tools/test_web_sounds.py makes a game whose files are single tones.
// usage: node browser/play/checks/heard.cjs GAME.html HZ...
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,at,...tones]=process.argv,wait=ms=>new Promise(done=>setTimeout(done,ms));
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--no-first-run']});
  try{
    const context=await browser.newContext({viewport:{width:960,height:540},offline:true}),faults=[],rows={};
    await context.addInitScript(()=>{
      // Everything that reaches the device goes through one more node.
      const real=AudioNode.prototype.connect;
      AudioNode.prototype.connect=function(to,...more){
        if(to===this.context.destination){
          const m=window.meter??=Object.assign(this.context.createAnalyser(),{fftSize:8192});
          real.call(this,m);
        }
        return real.call(this,to,...more);
      };
      window.__pxObserve=o=>{window.now={tick:o.tick,status:o.status,sound:o.sound};};
      // The height of a tone in the last 0.17 s, 1 for a full sine.
      window.tone=hz=>{
        const m=window.meter;if(!m)return 0;
        const d=new Float32Array(m.fftSize);m.getFloatTimeDomainData(d);
        let a=0,b=0,all=0;
        d.forEach((v,i)=>{const w=.5-.5*Math.cos(2*Math.PI*i/d.length),p=2*Math.PI*hz*i/m.context.sampleRate;a+=v*w*Math.cos(p);b+=v*w*Math.sin(p);all+=w;});
        return 2*Math.hypot(a,b)/all;
      };
    });
    const page=await context.newPage();
    page.on('pageerror',e=>faults.push(e.message));page.on('console',m=>{if(m.type()==='error')faults.push(m.text());});
    const mode=()=>page.evaluate(()=>document.body.dataset.mode);
    // The loudest of a few looks, since a short tone comes and goes.
    const listen=async(name,ms=400)=>{
      const best=tones.map(()=>0);
      for(let t=0;t<ms;t+=60){(await page.evaluate(hz=>hz.map(h=>window.tone(+h)),tones)).forEach((v,i)=>{best[i]=Math.max(best[i],v);});await wait(60);}
      rows[name]={mode:await mode(),tones:best.map(v=>+v.toFixed(4)),...(await page.evaluate(()=>window.now))};
    };
    await page.goto(pathToFileURL(at).href);await page.waitForFunction(()=>document.body.dataset.mode==='menu',null,{timeout:30000});
    await wait(300);rows.before={context:await page.evaluate(()=>!!window.meter)};
    await page.keyboard.press('ArrowDown');await page.keyboard.press('ArrowUp');await wait(1500);await listen('title');
    await page.click('#start');await wait(500);await listen('voice');
    await page.waitForFunction(()=>!window.now.sound.shots.length,null,{timeout:15000});await wait(1200);await listen('music');
    await page.keyboard.press('ShiftLeft');await listen('effect',500);
    await page.keyboard.press('KeyM');await wait(500);await listen('muted');
    await page.keyboard.press('KeyM');await wait(500);await listen('again');
    await page.keyboard.press('Escape');await wait(900);await listen('paused');
    // Muted on an earlier visit: not one note, also not after the first press.
    await page.keyboard.press('KeyM');await page.reload();await page.waitForFunction(()=>document.body.dataset.mode==='menu',null,{timeout:30000});
    await page.click('#start');await wait(800);rows.kept={context:await page.evaluate(()=>!!window.meter)};
    console.log(JSON.stringify({rows,faults}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
