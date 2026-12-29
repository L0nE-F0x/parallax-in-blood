// Controlled end-to-end test for a standalone Lantern Vale player. The QA
// copy uses fixed 30 Hz browser frames and the real 120 Hz Blood guest.
// Only the frame scheduler and input sources are replaced. No state edits.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const [source,out,backend=process.env.BACKEND||'webgl2']=process.argv.slice(2);
if(!source||!out||!['webgl2','webgpu'].includes(backend))
  throw Error('Usage: node browser/checks/vale.cjs LanternVale.html OUTPUT [webgl2|webgpu]');

// Evaluated in the transient copy's main module after the game has loaded.
function install(){
  let pad,denied=0,driver,stats,events=[],colors=0,sample=false;
  const hero=()=>game.objects.find(o=>o.kind==='player');
  Object.defineProperty(navigator,'getGamepads',{configurable:true,value(){
    if(pad==='deny'){
      denied++;
      throw new DOMException('Gamepads denied by test policy','SecurityError');
    }
    return pad?[{mapping:'standard',axes:pad.axes??[0,0],
      buttons:Array.from({length:16},(_,i)=>({pressed:pad.button===i}))}]:[];
  }});
  const poll=controls.poll;
  controls.poll=()=>{
    const held=poll();
    if(mode==='play'&&driver==='win')return steer(game);
    if(mode==='play'&&driver==='loss'){
      // Chase the wisp next to the entrance, without dashing.
      const p=hero(),w=game.objects.find(o=>o.kind==='wisp'&&!o.flags);
      const x=w.x-p.x,z=w.z-p.z,n=Math.max(.1,Math.hypot(x,z));
      return {x:x/n,z:z/n};
    }
    return held;
  };
  const step=game.step.bind(game);
  game.step=(...args)=>{
    const result=step(...args);
    for(const e of game.events)events.push(e.type);
    return result;
  };
  const render=renderer.render.bind(renderer);
  renderer.render=(...args)=>{
    const next=render(...args);
    if(!next)return;
    stats={...next};
    if(sample){
      // Probe the actual drawing buffer before the compositor can recycle
      // it. Cross-context drawImage occasionally captured a clear-only pass.
      if(renderer.backend==='webgl2'){
        const gl=renderer.canvas.getContext('webgl2');
        const {width:w,height:h}=renderer.canvas,rgba=new Uint8Array(w*4);
        gl.readPixels(0,h>>1,w,1,gl.RGBA,gl.UNSIGNED_BYTE,rgba);
        colors=new Set(new Uint32Array(rgba.buffer)).size;
        if(mode==='menu'&&w>h){
          let lit=0;
          for(let x=Math.floor(w*.6);x<Math.floor(w*.89);x++)if(rgba[x*4]>120)lit++;
          if(lit<w*.015)throw Error('Unlit fox in landscape menu');
        }
      }else{
        const strip=document.createElement('canvas');
        strip.width=256;strip.height=4;
        const ctx=strip.getContext('2d');
        ctx.drawImage(renderer.canvas,0,0,256,4);
        colors=new Set(new Uint32Array(ctx.getImageData(0,0,256,4).data.buffer)).size;
      }
      sample=false;
    }
    if(renderer.backend==='webgl2'){
      const gl=renderer.canvas.getContext('webgl2');
      const error=gl.getError();
      if(error)throw Error('WebGL error '+error);
    }
    return next;
  };
  function state(){
    const fox=view.scene.children.find(n=>n.name==='Fox');
    return {mode,tick:game.tick,...hero(),status:game.status,phase:game.phase,
      collected:game.collected,health:game.health,score:game.score,dash:game.dash,
      banished:game.objects.filter(o=>o.kind==='wisp'&&o.flags).length,
      version:fox?.geometry.version,worldX:fox?.position.x,worldZ:fox?.position.z,
      events,profile,stats,colors,backend:renderer.backend,fallback:renderer.canvas.dataset.fallback,denied};
  }
  return {
    state,
    pad(value){pad=value;},
    reset(){events=[];},
    // Until a requested event or phase, at most a handful of draws per
    // invocation. Yield regularly to let the compositor and audio run.
    advance({frames=1,auto,goal,probe=false}){
      driver=auto;
      sample=probe;
      for(let i=0;i<frames;i++){
        frame((previous||performance.now())+1000/30);
        if(closed)throw Error(document.getElementById('load').textContent);
        if(goal&&(mode!=='play'||events.includes(goal)||goal===game.phase))break;
      }
      driver=undefined;
      return state();
    },
    async expected(){
      return pilot(initGuest(await (await fetch(data.wasm)).arrayBuffer()),data.instances,1);
    },
    async peak(){
      await sound.loading;
      const analyser=sound.context.createAnalyser();
      sound.master.connect(analyser);
      try{
        await new Promise(r=>setTimeout(r,390));
        const samples=new Float32Array(analyser.fftSize);
        analyser.getFloatTimeDomainData(samples);
        return {duration:sound.buffer?.duration||0,peak:Math.max(...samples.map(Math.abs)),music:!!data.music};
      }finally{sound.master.disconnect(analyser);}
    },
    async restore(){
      const canvas=renderer.canvas;
      const ext=canvas.getContext('webgl2').getExtension('WEBGL_lose_context');
      if(!ext)return false;
      const once=type=>new Promise(resolve=>canvas.addEventListener(type,resolve,{once:true}));
      const lost=once('webglcontextlost');
      ext.loseContext();await lost;
      const ready=once('webglcontextrestored');
      await new Promise(r=>setTimeout(r,100));
      ext.restoreContext();await ready;
      return true;
    }
  };
}

function controlled(html){
  const tag=/<script\s+type=["']importmap["']\s*>([\s\S]+?)<\/script>/.exec(html);
  assert.ok(tag,'Expected single-file export with import map');
  const map=JSON.parse(tag[1]),key='px/vale/main.js',url=map.imports[key];
  assert.ok(url?.startsWith('data:')&&url.includes(';base64,'),'Missing embedded game module');
  const prefix=url.slice(0,url.indexOf(',')+1),original=Buffer.from(url.slice(prefix.length),'base64').toString();
  const manual=original.replaceAll('requestAnimationFrame(frame);','');
  assert.notEqual(manual,original,'Frame scheduler changed');
  const qa=fs.readFileSync(path.join(__dirname,'../guest/pilot.js'),'utf8')
    .replace("from './host.js'","from 'px/guest/host.js'");
  map.imports['px/guest/pilot.js']=prefix+Buffer.from(qa).toString('base64');
  const hook="import {pilot,steer} from 'px/guest/pilot.js';\n"+manual+'\nwindow.installCheck='+install.toString()+';';
  map.imports[key]=prefix+Buffer.from(hook).toString('base64');
  return html.replace(tag[1],()=>JSON.stringify(map));
}

async function checkPlayer(browser,file){
  const page=await browser.newPage({viewport:{width:1280,height:720},hasTouch:true});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message.slice(0,360)));
  page.on('console',msg=>{
    if(msg.type()==='error'||/WebGL: INVALID|GL_INVALID|shader compilation failed/i.test(msg.text()))
      errors.push(msg.text().slice(0,360));
  });
  page.on('request',req=>{if(/^https?:/.test(req.url()))errors.push('Unexpected network request');});
  await page.context().setOffline(true);
  page.setDefaultTimeout(18000);
  const url=pathToFileURL(file);url.searchParams.set('backend',backend);
  const state=()=>page.evaluate(()=>window.qa.state());
  const step=(frames=1,probe=false)=>page.evaluate(opts=>window.qa.advance(opts),{frames,probe});
  const pad=value=>page.evaluate(v=>window.qa.pad(v),value);
  const key=k=>page.keyboard.press(k);
  const mode=async name=>assert.equal((await state()).mode,name);
  async function ready(){
    await page.waitForFunction(()=>document.body.dataset.mode==='menu'||document.getElementById('load').textContent.startsWith('Could not'));
    const reason=await page.locator('#load').textContent();
    assert.equal(await page.getAttribute('body','data-mode'),'menu',reason);
    await page.evaluate(()=>{window.qa=window.installCheck();});
    const s=await step(2,true);
    assert.equal(s.backend,backend,s.fallback??'Unexpected renderer backend');
    assert.ok(s.version>1&&s.stats.triangles>9000&&s.colors>20,'Missing fox or blank scene');
  }
  async function resize(width,height){
    await page.setViewportSize({width,height});
    // Resizing clears the drawing buffer. Wait for the app's resize handler
    // before advancing the manual clock, or a later callback wipes the shot.
    await page.waitForFunction(()=>document.getElementById('view').width===innerWidth&&
      document.getElementById('view').height===innerHeight);
    assert.ok((await step(3,true)).colors>20,'Blank scene after resize');
  }
  async function capture(name,s){
    s??=await state();
    assert.deepEqual(errors,[]);
    assert.equal(s.backend,backend,s.fallback);
    assert.ok(s.stats.calls>0&&s.stats.shadowCalls>0&&s.stats.triangles>9000);
    assert.ok(Math.hypot(s.x-s.worldX,s.z-s.worldZ)<1e-5,'Hero and Blood guest transforms diverged');
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
    await page.screenshot({path:path.join(out,name+'.jpg'),quality:94});
    console.log(name,s.mode,'tick',s.tick,'score',s.score,'draws',s.stats.calls,'triangles',s.stats.triangles);
  }
  async function drive(auto,goal){
    for(let i=0;i<180;i++){
      const s=await page.evaluate(opts=>window.qa.advance(opts),{frames:10,auto,goal});
      if(s.events.includes(goal)||s.phase===goal)return s;
      assert.equal(s.mode,'play',JSON.stringify(s));
    }
    throw Error('Timed out waiting for '+goal);
  }
  try{
    await page.goto(url.href);await ready();
    const expected=await page.evaluate(()=>window.qa.expected());
    assert.ok(expected.banished>0&&expected.collected>0,'Fixture requires reachable wisps and fireflies');
    await capture('menu');
    await resize(390,844);
    await capture('mobile');
    await page.locator('#help').tap();await mode('help');await step(2);await capture('guide');
    await key('Escape');await mode('menu');
    await page.locator('#start').tap();await mode('play');
    const cdp=await page.context().newCDPSession(page);
    const stick=await page.locator('#joystick').boundingBox();
    assert.ok(stick,'Missing touch stick');
    const drag=(type,dx)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:
      [{x:stick.x+stick.width/2+dx,y:stick.y+stick.height/2}]});
    const spawn=await state();
    await drag('touchStart',0);await drag('touchMove',36);
    const mobile=await step(7);assert.ok(mobile.x>spawn.x+.8);
    await drag('touchEnd');assert.equal((await step(4)).x,mobile.x);
    await page.locator('#dash').tap();
    const boost=await step(2);assert.ok(boost.events.includes('dash')&&boost.dash>0&&boost.x>mobile.x+.7);
    async function checkLayout(){
      const boxes=await Promise.all(['status','objective','map','joystick'].map(id=>page.locator('#'+id).boundingBox()));
      for(const [i,a] of boxes.entries())for(const b of boxes.slice(i+1)){
        assert.ok(a&&b&&(a.x+a.width<=b.x||b.x+b.width<=a.x||a.y+a.height<=b.y||b.y+b.height<=a.y),
          'Touch HUD overlap '+JSON.stringify([a,b]));
      }
    }
    await checkLayout();
    await capture('mobile-dash');
    await page.evaluate(()=>window.dispatchEvent(new Event('blur')));
    await mode('paused');assert.equal((await step(4)).tick,boost.tick);
    await page.locator('#quit').tap();
    await resize(1280,720);
    await key('Enter');await mode('play');
    const audio=await page.evaluate(()=>window.qa.peak());
    if(audio.music)assert.ok(audio.duration>0&&audio.peak>0,JSON.stringify(audio));
    await key('m');assert.ok((await state()).profile.muted);
    assert.ok((await page.evaluate(()=>window.qa.peak())).peak<1e-5);
    await page.locator('#sound').click();assert.equal((await state()).profile.muted,false);
    await page.evaluate(()=>document.body.dispatchEvent(new KeyboardEvent('keydown',{code:'KeyD',ctrlKey:true,bubbles:true})));
    await pad({axes:[.15,-.15]});
    assert.equal((await step(3)).x,spawn.x,'Shortcut or stick drift moved hero');
    await pad({axes:[.8,0]});assert.ok((await step(3)).x>spawn.x+.3);
    await pad({button:9});const paused=await step(2);assert.equal(paused.mode,'paused');
    assert.equal((await step(2)).tick,paused.tick,'Held start resumed a paused game');
    await capture('paused');
    await pad(null);await step();await pad({button:9});await step();await mode('play');await pad(null);
    await page.keyboard.down('ArrowUp');const walking=await step(6);await page.keyboard.up('ArrowUp');
    assert.ok(walking.z<spawn.z-.8);
    await key('Space');const dash=await step(2,true);
    assert.ok(dash.dash>0&&dash.z<walking.z-.8&&dash.version>walking.version&&dash.colors>20);
    await capture('dash',dash);
    await key('F3');await step(2);
    assert.match(await page.locator('#debug').innerText(),backend==='webgpu'?/WebGPU/:/WebGL 2/);
    await checkLayout();
    await capture('diagnostics');await key('F3');
    await pad('deny');await step(3);assert.equal((await state()).denied,1);
    await key('Escape');await mode('paused');await page.locator('#quit').click();await mode('menu');
    await key('Enter');await page.evaluate(()=>window.qa.reset());
    const hit=await drive('loss','hit');
    assert.equal(hit.health,2);await capture('hit',hit);
    const lost=await drive('loss','lose');
    assert.equal(lost.mode,'lost');assert.equal(lost.health,0);assert.equal(lost.events.filter(e=>e==='hit').length,3);
    await step(10);await capture('lost');
    await page.locator('#resume').click();await page.mouse.move(4,4);await mode('play');
    const fresh=await state();
    assert.deepEqual([fresh.tick,fresh.score,fresh.health,fresh.banished,fresh.collected],[0,0,3,0,0]);
    await page.evaluate(()=>window.qa.reset());
    const banish=await drive('win','banish');assert.ok(banish.banished>0);
    await capture('banish',banish);
    const gathered=await drive('win',1);assert.equal(gathered.collected,expected.collected);
    assert.match(await page.locator('#goal').innerText(),/shrine/i);
    await capture('gathered',gathered);
    const lit=await drive('win','light');assert.equal(lit.phase,2);
    assert.match(await page.locator('#goal').innerText(),/circle/i);
    await capture('lit',lit);
    const won=await drive('win','win');
    assert.equal(won.mode,'won');assert.equal(won.profile.wins,1);assert.equal(won.profile.best,won.score);
    assert.deepEqual({ticks:won.tick,score:won.score,health:won.health,collected:won.collected,banished:won.banished},expected);
    assert.equal(won.events.filter(e=>e==='collect').length,expected.collected);
    assert.ok(Math.hypot(won.x-spawn.x,won.z-spawn.z)<1.2,'Expected home exit');
    await step(9);await capture('won');
    await key('m');await page.reload();await ready();
    const saved=await state();
    assert.deepEqual(saved.profile,{best:won.score,wins:1,muted:true});
    assert.match(await page.locator('#best').innerText(),/1 win/);
    let restored=null;
    if(backend==='webgl2'){
      await key('Enter');await step(4);
      restored=await page.evaluate(()=>Promise.race([window.qa.restore(),new Promise((_,reject)=>
        setTimeout(()=>reject(Error('Context restoration timed out')),8000))]));
      if(restored){
        await mode('paused');await key('Enter');await step(3,true);
        assert.ok((await state()).colors>20);await capture('restored');
      }
    }
    assert.deepEqual(errors,[]);
    const result={backend,hardwareRequested:process.env.HW!=='0',audio,restored,expected,
      lossTicks:lost.tick,saved:saved.profile,events:won.events};
    fs.writeFileSync(path.join(out,'vale.json'),JSON.stringify(result,null,2)+'\n');
    console.log('PASS',JSON.stringify(result));
  }finally{
    if(errors.length)console.error(errors);
  }
}

async function main(){
  fs.mkdirSync(out,{recursive:true});
  const tmp=fs.mkdtempSync(path.join(path.resolve(out),'qa-')),file=path.join(tmp,'test.html');
  const flags=process.env.HW!=='0'
    ?['--enable-gpu','--ignore-gpu-blocklist','--use-angle=gl',...(backend==='webgpu'?['--use-vulkan=native','--enable-features=Vulkan']:[])]
    :backend==='webgpu'
      ?['--enable-gpu','--ignore-gpu-blocklist','--use-angle=vulkan','--use-vulkan=swiftshader','--enable-features=Vulkan','--enable-unsafe-webgpu']
      :['--use-angle=swiftshader','--enable-unsafe-swiftshader'];
  let browser;
  try{
    fs.writeFileSync(file,controlled(fs.readFileSync(source,'utf8')),{flag:'wx'});
    browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless:true,
      args:['--mute-audio','--disable-background-networking','--disable-extensions','--no-first-run',...flags]});
    await checkPlayer(browser,file);
  }finally{
    await browser?.close();
    if(fs.existsSync(file))fs.unlinkSync(file);
    fs.rmdirSync(tmp);
  }
}
main().catch(error=>{console.error(String(error.stack).slice(0,1100));process.exitCode=1;});
