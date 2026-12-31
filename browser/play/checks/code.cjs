// A game with code of its own in real Chrome: its rules count, its memory is in
// the save, and a mistake in it ends in a card and not in a dead page. The code
// is in tools/test_web_code.py, which runs this. node code.cjs GAME.html OUT
const {pathToFileURL}=require('node:url'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,at,out]=process.argv,wait=ms=>new Promise(done=>setTimeout(done,ms));

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  try{
    for(const [name,shape] of [['desk',{viewport:{width:1280,height:720}}],['phone',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}]]){
      const c=await browser.newContext(shape),p=await c.newPage(),said=[],faults=[];
      p.on('pageerror',e=>faults.push(e.message));p.on('console',m=>{if(m.type()==='error')said.push(m.text());});
      p.on('request',r=>{if(!/^(file|data|blob):/.test(r.url()))faults.push('request '+r.url());});
      await p.addInitScript(()=>{window.__pxObserve=o=>{window.frame={tick:o.tick,score:o.score,digest:o.digest};};});
      const until=mode=>p.waitForFunction(m=>document.body.dataset.mode===m,mode,{timeout:30000}),frame=()=>p.evaluate(()=>window.frame);
      const later=tick=>p.waitForFunction(t=>document.body.dataset.mode==='play'&&window.frame.tick>=t,tick,{timeout:30000});
      const open=async()=>{await p.goto(pathToFileURL(at).href);await until('menu');};
      const save=()=>p.evaluate(()=>Object.entries(localStorage).find(([k])=>k.endsWith('.save'))?.[1]);
      await open();await p.keyboard.press('Enter');await until('play');
      // The code gives 5 points in each of the first three seconds.
      await later(260);assert.equal((await frame()).score,10,'its rules do not count');
      await p.keyboard.press('Escape');await until('paused');const kept=await save();assert.ok(kept?.length>130000,'its memory is not in the save');
      await open();assert.equal(await p.isVisible('#continue'),true);await p.keyboard.press('Enter');await until('play');
      // Had it forgotten the seconds, it would give points once more.
      await later(620);assert.equal((await frame()).score,15,'it forgets what it counted');
      await p.keyboard.press('Escape');await until('paused');const last=await save();await p.keyboard.press('Escape');await until('play');
      // A loop on desktop, a bad index at phone width. Neither can trap
      // the page or overwrite the last playable save.
      const direction=name==='desk'?'KeyD':'KeyA',started=Date.now();
      if(name==='desk')await p.keyboard.down('KeyE');
      await p.keyboard.down(direction);await p.keyboard.down('KeyS');await until('broken');await p.keyboard.up(direction);await p.keyboard.up('KeyS');
      if(name==='desk')await p.keyboard.up('KeyE');
      assert.ok(Date.now()-started<5000,'the page took too long to recover from a bad tick');
      await wait(300);await p.screenshot({path:path.join(out,'broken-'+name+'.png')});
      const card=await p.textContent('#card');
      assert.match(card,/The game stopped.*last save is kept.*Start again/s);
      assert.match(card,name==='desk'?/game code took too long/:/mistake in the code of this game/);
      if(name==='desk')assert.match(said.join(),/browser step limit at tick [0-9]+/);
      assert.equal(await save(),last,'the broken run is saved');assert.equal(said.length,1,said.join());
      const box=await p.locator('#card').boundingBox(),{width,height}=shape.viewport;
      assert.ok(box.x>=0&&box.y>=0&&box.x+box.width<=width&&box.y+box.height<=height,'the card leaves the screen');
      // A new run in the same page, and the way back to the save.
      await p.evaluate(()=>{window.frame={tick:0};});await p.click('#resume');await later(130);const fresh=await frame();assert.ok(fresh.tick<600&&fresh.score===5,JSON.stringify(fresh));
      await p.keyboard.press('Escape');await until('paused');await p.click('#home');await until('menu');await p.click('#continue');await later(600);
      assert.equal((await frame()).score,15);assert.deepEqual(faults,[]);
      await c.close();
    }
    console.log('PASS own code in the page');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
