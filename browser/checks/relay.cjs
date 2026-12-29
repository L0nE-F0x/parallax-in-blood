// An independent run on the SDK Relay module predicts the three intercepts.
// The exported game receives normal keyboard events. QA advances its clock
// in a disposable copy and reads public guest state without changing it.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const [source,out,backend=process.env.BACKEND||'webgl2']=process.argv.slice(2);
if(!source||!out||!['webgl2','webgpu'].includes(backend))
  throw Error('Usage: node browser/checks/relay.cjs Relay.html OUTPUT [webgl2|webgpu]');

async function intercepts(rows){
  const {Guest,initGuest}=await import('../guest/host.js');
  const module=initGuest(fs.readFileSync(path.join(__dirname,'../guest/relay.wasm')));
  const game=new Guest(module,rows,1),result=[];
  try{
    while(game.tick<3600&&game.status==='playing'){
      const p=game.objects.find(o=>o.kindId===1),q=game.objects.find(o=>o.kindId===3);
      game.step(1/30,{x:Math.max(-1,Math.min(1,(q.x-p.x)*3)),dash:true});
      for(const event of game.events.splice(0)){
        if(event.type===8)result.push({tick:game.tick,x:event.x,score:game.score});
      }
    }
    assert.equal(game.status,'won','Reference guest could not complete this layout');
    assert.deepEqual(result.map(o=>o.score),[100,250,450]);
    return result;
  }finally{game.dispose();}
}

function observe(){
  const render=renderer.render.bind(renderer),step=game.step.bind(game),events=[];
  let stats;
  renderer.render=(...args)=>{
    stats=render(...args);
    return stats;
  };
  game.step=(...args)=>{
    const result=step(...args);
    events.push(...game.events.map(e=>e.type));
    return result;
  };
  return count=>{
    for(let i=0;i<count;i++)frame((previous||performance.now())+1000/30);
    if(closed)throw Error(document.getElementById('load').textContent);
    const gl=renderer.backend==='webgl2'?renderer.canvas.getContext('webgl2'):null;
    let active=0;
    view.scene.traverse(n=>{if(n.data&&n.visible)active+=n.count;});
    const paddle=game.objects.find(o=>o.kindId===1),orb=game.objects.find(o=>o.kindId===3);
    return {mode,tick:game.tick,score:game.score,collected:game.collected,status:game.status,health:game.health,
      paddle,orb,events:events.splice(0),active,profile,stats,backend:renderer.backend,
      glError:gl?.getError()??0,fallback:renderer.canvas.dataset.fallback};
  };
}
function controlled(html){
  const tag=/<script\s+type=["']importmap["']\s*>([\s\S]+?)<\/script>/.exec(html);
  assert.ok(tag,'Expected an embedded import map');
  const map=JSON.parse(tag[1]),key='px/vale/main.js',url=map.imports[key];
  assert.ok(url?.startsWith('data:')&&url.includes(';base64,'),'Missing embedded game module');
  const prefix=url.slice(0,url.indexOf(',')+1),original=Buffer.from(url.slice(prefix.length),'base64').toString();
  const manual=original.replaceAll('requestAnimationFrame(frame);','');
  assert.notEqual(manual,original,'Frame scheduler changed');
  map.imports[key]=prefix+Buffer.from(manual+'\nwindow.observeRelay='+observe.toString()+';').toString('base64');
  return html.replace(tag[1],()=>JSON.stringify(map));
}

async function verify(browser,file){
  const page=await browser.newPage({viewport:{width:1280,height:720}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message.slice(0,350)));
  page.on('console',m=>{
    if(m.type()==='error'||/WebGL: INVALID|GL_INVALID|shader compilation failed/i.test(m.text()))
      errors.push(m.text().slice(0,350));
  });
  page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('Unexpected network request');});
  await page.context().setOffline(true);
  page.setDefaultTimeout(16000);
  const url=pathToFileURL(file);url.searchParams.set('backend',backend);
  const key=page.keyboard;
  async function ready(){
    await page.waitForFunction(()=>document.body.dataset.mode==='menu'||document.getElementById('load').textContent.startsWith('Could not'));
    assert.equal(await page.getAttribute('body','data-mode'),'menu',await page.locator('#load').textContent());
    await page.evaluate(()=>{window.advanceRelay=window.observeRelay();});
  }
  async function advance(frames=1){
    const data=await page.evaluate(n=>window.advanceRelay(n),frames);
    assert.deepEqual(errors,[]);
    assert.equal(data.backend,backend,data.fallback);
    assert.equal(data.glError,0);
    if(frames){
      assert.ok(data.stats?.calls>2&&data.stats.shadowCalls>=2&&data.stats.triangles>20,'Missing stage geometry');
      assert.ok(data.active>=2,'Missing paddle or orb');
    }
    return data;
  }
  async function shot(name,s){
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
    await page.screenshot({path:path.join(out,name+'.jpg'),quality:94});
    console.log(name,s.mode,'tick',s.tick,'score',s.score,'triangles',s.stats.triangles);
  }
  try{
    await page.goto(url.href);await ready();
    const {rows,title}=await page.evaluate(()=>({rows:window.parallax.instances,
      title:window.parallax.presentation?.title??window.parallax.name}));
    assert.equal(await page.getAttribute('body','data-game'),'custom');
    assert.equal(await page.locator('#title').textContent(),title);
    const targets=await intercepts(rows);
    const menu=await advance(2);await shot('menu',menu);
    await page.locator('#help').click();const help=await advance(2);
    assert.equal(help.mode,'help');await shot('help',help);
    await page.locator('#resume').click();await page.mouse.move(4,4);
    const opening=await advance(5);
    assert.ok(opening.orb.z>menu.orb.z&&opening.orb.y!==menu.orb.y&&opening.orb.yaw!==menu.orb.yaw);
    assert.equal(opening.health,1);
    await key.press('Escape');const pause=await advance(3);
    assert.equal(pause.mode,'paused');assert.equal(pause.tick,opening.tick);
    await key.press('Enter');
    const lost=await advance(Math.ceil(targets[0].tick/4));
    assert.equal(lost.mode,'lost');assert.equal(lost.health,0);assert.ok(lost.events.includes('lose'));
    await shot('lost',lost);
    await key.press('Enter');
    let current=await advance(0);
    assert.deepEqual([current.tick,current.score,current.health,current.collected],[0,0,1,0]);
    assert.equal(current.orb.x,menu.orb.x);assert.equal(current.orb.z,menu.orb.z);
    let bounces=0;
    for(const [i,goal] of targets.entries()){
      const dx=goal.x-current.paddle.x,arrow=dx<0?'ArrowLeft':'ArrowRight';
      const boost=i===1,speed=boost?13:8,frames=Math.round(Math.abs(dx)*30/speed);
      const through=Math.ceil((goal.tick-current.tick)/4);
      assert.ok(frames>0&&frames<through,'No time to intercept the orb');
      if(boost)await key.down('Space');
      await key.down(arrow);const moved=await advance(frames);await key.up(arrow);
      if(boost)await key.up('Space');
      assert.ok(Math.abs(moved.paddle.x-goal.x)<=speed/60+1e-4,'Incorrect paddle speed');
      assert.equal(moved.paddle.z,menu.paddle.z);
      if(i===0)await shot('approach',moved);
      current=await advance(through-frames);
      assert.equal(current.tick,goal.tick);assert.equal(current.collected,i+1);
      assert.equal(current.score,goal.score);assert.ok(current.events.includes(8));
      bounces+=[...moved.events,...current.events].filter(t=>t===9).length;
      if(i<2){
        assert.equal(current.mode,'play');
        assert.match(await page.locator('#toast').innerText(),/return/i);
        await shot('return-'+(i+1),current);
      }
    }
    assert.ok(bounces>=2&&current.events.includes('win'));
    assert.equal(current.mode,'won');assert.equal(current.status,'won');await shot('won',current);
    await page.reload();await ready();
    const saved=await advance(2);assert.equal(saved.profile.best,450);assert.equal(saved.profile.wins,1);
    assert.match(await page.locator('#best').innerText(),/450/);assert.deepEqual(errors,[]);
    const result={title,backend,ticks:current.tick,score:current.score,bounces,targets,lossTicks:lost.tick};
    fs.writeFileSync(path.join(out,'relay.json'),JSON.stringify(result,null,2)+'\n');
    console.log('PASS',JSON.stringify(result));
  }finally{if(errors.length)console.error(errors);}
}

async function main(){
  fs.mkdirSync(out,{recursive:true});
  const tmp=fs.mkdtempSync(path.join(path.resolve(out),'qa-')),file=path.join(tmp,'relay.html');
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
    await verify(browser,file);
  }finally{
    await browser?.close();
    if(fs.existsSync(file))fs.unlinkSync(file);
    fs.rmdirSync(tmp);
  }
}
main().catch(error=>{console.error(String(error.stack).slice(0,1100));process.exitCode=1;});
