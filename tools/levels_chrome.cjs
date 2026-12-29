// The Chrome part of tools/test_levels.py. Opens a page with a plan and asks
// for moments, then continues a save of bin/play in a page that is played live.
// usage: node levels_chrome.cjs PLAN_PAGE LIVE_PAGE SAVE MOMENT,… OUT
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,planned,live,save,moments,out]=process.argv;

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  const faults=[];
  try{
    const context=await browser.newContext({viewport:{width:1280,height:720},offline:true});
    const open=async file=>{
      const p=await context.newPage();
      p.on('pageerror',e=>faults.push(e.message));
      await p.goto(pathToFileURL(file).href);
      return p;
    };
    const a=await open(planned),rows=[];
    await a.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:30000});
    for(const at of moments.split(',')){
      rows.push(await a.evaluate(at=>window.parallaxPlay.seek(at),at));
      await a.screenshot({path:`${out}/${at}.png`});
    }
    const key='parallax.play.Three.save',b=await open(live),menu=()=>b.waitForFunction(()=>document.body.dataset.mode==='menu',null,{timeout:30000});
    await menu();
    await b.evaluate(([k,v])=>localStorage.setItem(k,v),[key,fs.readFileSync(save).toString('base64')]);
    await b.reload();await menu();
    const offer=await b.textContent('#saved');
    await b.click('#continue');
    await b.waitForFunction(()=>document.body.dataset.mode==='play');
    // It runs on live, with nothing pressed. A pause keeps the place.
    await new Promise(done=>setTimeout(done,400));
    await b.keyboard.press('Escape');
    await b.waitForFunction(()=>document.body.dataset.mode==='paused');
    await b.screenshot({path:`${out}/paused.png`});
    fs.writeFileSync(`${out}/chrome.sav`,Buffer.from(await b.evaluate(k=>localStorage.getItem(k),key),'base64'));
    console.log(JSON.stringify({rows,offer,faults,browser:browser.version()}));
  }finally{await browser.close();}
})().catch(e=>{console.error(e.message.split('\n')[0]);process.exitCode=1;});
