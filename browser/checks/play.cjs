// Playwright regression for an exported Railrift HTML file. The transient
// copy controls only the seed and frame clock. The exported bytes stay intact.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
const [, , input, output] = process.argv;
if (!input || !output) throw new Error('Usage: node play.cjs GAME.html OUT_DIRECTORY');

// This function runs inside the copy's main module in Chromium.
function inject() {
  let target;
  window.captureTest = {
    draw(dt=.4) {
      clock += dt;
      const stats = view.draw(mode,profile.pilot,run,clock,dt,clock-selection);
      monitor.frame(clock*1000,stats,run?.tick??0);
      const gl = view.renderer.gl;
      const strip = new Uint8Array(gl.drawingBufferWidth*4);
      gl.readPixels(0,gl.drawingBufferHeight>>1,gl.drawingBufferWidth,1,gl.RGBA,gl.UNSIGNED_BYTE,strip);
      const colors = new Set(new Uint32Array(strip.buffer)).size;
      return {...stats,colors,error:gl.getError(),props:view.props.count,
        anchored:window.parallax.instances.some(o=>o.anchor)};
    },
    state() {
      return {mode,profile,distance:run?.distance,score:run?.score,pilot:profile.pilot,
        reason:run?.reason,coins:run?.coins,jump:run?.jump,slide:run?.slide,lane:run?.lane,
        drone:view.drone.children.length,companion:!!window.parallax.companion,
        track:!!window.parallax.music,district:document.querySelector('#district').textContent};
    },
    advance(d,auto=true) {
      for(let i=0;mode==='run' && run.distance<d && i<50000;i++){
        if(auto){
          const row=run.rows.find(r=>r.distance>run.distance-9);
          if(row.lane!==run.lane)run.input(row.lane<run.lane?'left':'right');
          if(row.action && target!==row && (row.distance-run.distance)/run.speed<=.4){
            run.input(row.action);
            target=row;
          }
        }
        step(1/60);
      }
      return this.state();
    },
    async peak(){
      await audio.loading;
      const analyser = audio.context.createAnalyser();
      audio.master.connect(analyser);
      await new Promise(resolve=>setTimeout(resolve,430));
      const data = new Float32Array(analyser.fftSize);
      analyser.getFloatTimeDomainData(data);
      audio.master.disconnect(analyser);
      return {duration:audio.buffer?.duration,peak:Math.max(...data.map(Math.abs))};
    },
    async restore(){
      const canvas = document.getElementById('view');
      const ext = view.renderer.gl.getExtension('WEBGL_lose_context');
      if(!ext)return false;
      const once = name=>new Promise(resolve=>canvas.addEventListener(name,resolve,{once:true}));
      const lost=once('webglcontextlost');
      ext.loseContext();
      await lost;
      const restored=once('webglcontextrestored');
      await new Promise(resolve=>setTimeout(resolve,100));
      ext.restoreContext();
      await restored;
      return true;
    }
  };
}

function patch(html) {
  const map = /<script\s+type=["']importmap["']\s*>([\s\S]+?)<\/script>/.exec(html);
  assert.ok(map,'Expected an embedded import map');
  const config = JSON.parse(map[1]);
  const entry = 'px/arcade/main.js';
  const url = config.imports[entry];
  assert.ok(url?.startsWith('data:') && url.includes(';base64,'),'Expected embedded main module');
  const prefix = url.slice(0,url.indexOf(',')+1);
  const original = Buffer.from(url.slice(prefix.length),'base64').toString();
  const code = original.replaceAll('requestAnimationFrame(frame);','')
    .replace('crypto.getRandomValues(new Uint32Array(1))[0]','0');
  assert.notEqual(original===code,true,'No frame control hook');
  config.imports[entry] = prefix+Buffer.from(code+'\n('+inject.toString()+')();').toString('base64');
  return html.replace(map[1],()=>JSON.stringify(config));
}

async function main() {
  const out = path.resolve(output);
  fs.mkdirSync(out,{recursive:true});
  const temp = fs.mkdtempSync(path.join(out,'qa-'));
  const file = path.join(temp,'test.html');
  let browser;
  try {
    fs.writeFileSync(file,patch(fs.readFileSync(input,'utf8')),{flag:'wx'});
    const backend = process.env.HW==='1'
      ? ['--enable-gpu','--use-angle=gl','--ignore-gpu-blocklist']
      : ['--use-angle=swiftshader','--enable-unsafe-swiftshader'];
    browser = await chromium.launch({
      executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless:true,
      args:['--mute-audio','--disable-background-networking','--disable-extensions','--no-first-run',...backend]
    });
    const p = await browser.newPage({viewport:{width:1366,height:768},hasTouch:true});
    const errors = [];
    p.on('pageerror',e=>{console.log(e.message.slice(0,250));errors.push(e.message.slice(0,250));});
    p.on('console',msg=>{
      if(msg.type()==='error'||/WebGL: INVALID|GL_INVALID|shader compilation failed/i.test(msg.text())){
        console.log(msg.text().slice(0,350));errors.push(msg.text().slice(0,350));
      }
    });
    p.on('request',req=>{if(/^https?:/.test(req.url()))errors.push('Network request from offline game');});
    await p.context().setOffline(true);
    p.setDefaultTimeout(20000);
    const mode = val=>p.waitForFunction(v=>document.body.dataset.mode===v,val);
    const state = ()=>p.evaluate(()=>window.captureTest.state());
    const advance = (d,auto=true)=>p.evaluate(([n,pilot])=>window.captureTest.advance(n,pilot),[d,auto]);
    const key = k=>p.keyboard.press(k);
    async function shot(name) {
      await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
      const stats = await p.evaluate(()=>window.captureTest.draw());
      assert.equal(stats.error,0,name+' WebGL error');
      if(stats.anchored&&name==='day')assert.ok(stats.props>0,'Missing launch props');
      if(name==='menu')assert.equal(stats.props,0);
      assert.ok(stats.calls>0 && stats.triangles>0 && stats.colors>8,JSON.stringify(stats));
      console.log(name,stats.calls,'color',stats.shadowCalls,'shadow',stats.triangles,'triangles');
      await p.screenshot({path:path.join(out,name+'.jpg'),quality:93});
    }
    await p.goto(pathToFileURL(file).href);
    await mode('menu');
    console.log(await p.evaluate(()=>{
      const gl=document.querySelector('#view').getContext('webgl2');
      const dbg=gl.getExtension('WEBGL_debug_renderer_info');
      return gl.getParameter(dbg?.UNMASKED_RENDERER_WEBGL??gl.RENDERER);
    }));
    const initial = await state();
    assert.equal(initial.drone,Number(initial.companion));
    await p.evaluate(()=>window.captureTest.draw(.62));
    await shot('menu');
    await key('ArrowRight');await shot('echo');
    await p.locator('#next').click();assert.equal((await state()).pilot,2);
    await p.setViewportSize({width:390,height:844});await shot('mobile');
    await p.locator('#help').tap();await shot('guide');await key('Escape');
    await p.locator('#start').tap();await mode('run');await advance(18);await shot('mobile-run');
    const audio = await p.evaluate(()=>window.captureTest.peak());
    if(initial.track)assert.ok(audio.duration>0 && audio.peak>0,JSON.stringify(audio));
    await p.setViewportSize({width:1366,height:768});
    await shot('trains');
    await key('Escape');await mode('paused');await shot('paused');
    assert.equal((await p.evaluate(()=>window.captureTest.peak())).peak,0);
    await key('Enter');await mode('run');
    if(initial.track)assert.ok((await p.evaluate(()=>window.captureTest.peak())).peak>0);
    assert.equal((await advance(90,false)).reason,'train');
    await shot('crash');
    const best=(await state()).score;
    await p.reload();await mode('menu');
    assert.equal((await state()).profile.best,best);
    assert.equal((await state()).pilot,2);
    await p.locator('#record').click();await mode('records');
    assert.equal(await p.locator('#rruns').innerText(),'1');
    await p.locator('#closeRecords').click();await mode('menu');
    await key('ArrowRight');await key('Enter');
    for(const [d,name] of [[21,'day'],[111,'jump'],[181,'approach'],[188,'slide'],[460,'canyon'],[742,'neon'],[1100,'lap2']]){
      const s=await advance(d);
      assert.equal(s.mode,'run',JSON.stringify(s));
      assert.equal(s.district,['Sunport','Ember Ridge','Neon Heights'][Math.floor(d/350)%3]);
      if(name==='jump')assert.ok(s.jump>0);
      if(name==='slide')assert.ok(s.slide>.9);
      await shot(name);
    }
    await key('F3');await shot('diagnostics');
    assert.match(await p.locator('#monitor').innerText(),/WebGL 2/);await key('F3');
    const restored = await p.evaluate(async()=>{
      return Promise.race([window.captureTest.restore(),new Promise((_,reject)=>
        setTimeout(()=>reject(new Error('Timed out restoring WebGL')),8000))]);
    });
    if(restored) {
      await mode('paused');
      await key('Enter');await mode('run');
      await shot('restored');
    }
    await key('p');await p.locator('#home').click();await mode('menu');
    await key('r');await mode('records');await shot('records');
    assert.equal(await p.locator('#rruns').innerText(),'2');
    await key('Escape');await key('Enter');await mode('run');await advance(80,false);await mode('dead');
    await p.locator('#retry').click();await mode('run');assert.equal((await state()).distance,0);
    await key('ArrowRight');await key('ArrowUp');await advance(2,false);
    assert.equal((await state()).lane,1);assert.ok((await state()).jump>0);
    await key('ArrowDown');await advance(4,false);assert.ok((await state()).slide>.9);
    await key('m');assert.ok((await state()).profile.muted);
    assert.equal((await p.evaluate(()=>window.captureTest.peak())).peak,0);
    assert.deepEqual(errors,[]);
    console.log('PASS',JSON.stringify({audio,restored,state:await state()}));
  } finally {
    await browser?.close();
    if(fs.existsSync(file))fs.unlinkSync(file);
    fs.rmdirSync(temp);
  }
}
main().catch(error=>{console.error(String(error.stack).slice(0,900));process.exitCode=1;});
