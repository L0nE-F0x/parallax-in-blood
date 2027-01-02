'use strict';
// Open only the exported files. The course in test_code_tools.py wins
// each level on Action at tick 96. Without it, that same tick loses.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT);
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const root=process.argv[2],origin='https://parallax.invalid/';
const files=JSON.parse(readFileSync(join(root,'parallax-web.json'),'utf8')).files;
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,chromiumSandbox:true,
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking']});
  try{
    const p=await browser.newPage({offline:true,viewport:{width:854,height:480}}),errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',route=>{
      const url=route.request().url(),file=url.slice(origin.length).split('?')[0];
      if(!url.startsWith(origin)||!Object.hasOwn(files,file)||file.includes('..'))return route.abort();
      return route.fulfill({path:join(root,file)});
    });
    await p.addInitScript(()=>{
      window.__pxObserve=({level,tick,status,score,digest})=>{
        window.now={level,tick,status,score,digest};
        if(document.body.dataset.mode==='play')window.first??=window.now;
      };
    });
    const snap=async name=>{
      if(process.env.PX_PLAY_SHOTS)await p.screenshot({path:join(process.env.PX_PLAY_SHOTS,'course-'+name+'.png')});
    };
    const wait=async mode=>{
      await p.waitForFunction(m=>[m,'error','broken'].includes(document.body.dataset.mode),mode,{timeout:20000});
      const result=await p.evaluate(()=>({mode:document.body.dataset.mode,reason:document.querySelector('#load').textContent,frame:window.now}));
      assert.equal(result.mode,mode,JSON.stringify(result));return result.frame;
    };
    const saved=()=>p.evaluate(()=>localStorage.getItem(Object.keys(localStorage).find(k=>k.endsWith('.save'))));
    await p.goto(origin+'index.html');await wait('menu');
    for(let level=1;level<=3;level++){
      await p.keyboard.press('Enter');await wait('play');await p.keyboard.down('KeyE');
      const f=await wait(level===3?'won':'next');await p.keyboard.up('KeyE');
      assert.deepEqual([f.level,f.tick,f.status],[level,96,'won']);
      if(level===3)assert.equal(f.score,6384);
    }
    assert.equal(await saved(),null);await snap('won');
    // Play Again changes the active world. The first square is still
    // pending when the player starts. Lose before reaching any flag.
    await p.keyboard.press('Enter');await wait('play');
    const lost=await wait('lost');await snap('lost');
    assert.deepEqual([lost.level,lost.tick,lost.status],[1,96,'lost']);
    assert.equal((await p.textContent('#resume')).trim(),'Restart level');
    const entry=await saved();assert.ok(entry,'the first level has no entry save');
    // Reload and confirm the exact start of the level, then lose again.
    await p.reload();await wait('menu');assert.ok(await p.isVisible('#continue'));
    await p.keyboard.press('Enter');await wait('play');await wait('lost');
    const first=await p.evaluate(()=>window.first);
    assert.deepEqual([first.level,first.tick,first.status,first.score],[1,0,'playing',1000]);
    assert.equal(await saved(),entry);
    console.log('Restored',JSON.stringify(first));
    await p.keyboard.press('Enter');await wait('play');await p.keyboard.down('KeyE');
    const retry=await wait('next');await p.keyboard.up('KeyE');
    await snap('retry');
    assert.deepEqual([retry.level,retry.tick,retry.status],[1,96,'won']);
    assert.deepEqual(errors,[]);
    console.log('Offline Chrome won three levels, lost the first after Play Again and won after Restart level.');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
