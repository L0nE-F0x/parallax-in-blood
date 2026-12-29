// Run the bundled Star Keeper guest offline via real keyboard events. The
// disposable harness controls frame timing and observes state without editing it.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const [source,out,backend=process.env.BACKEND||'webgl2']=process.argv.slice(2);
if(!source||!out||!['webgl2','webgpu'].includes(backend))
  throw Error('Usage: node browser/checks/keeper.cjs StarKeeper.html OUTPUT [webgl2|webgpu]');

function observe(){
  const render=renderer.render.bind(renderer),step=game.step.bind(game),events=[];
  let stats;
  renderer.render=(...args)=>{
    stats=render(...args);
    return stats;
  };
  game.step=(...args)=>{
    const result=step(...args);
    events.push(...game.events);
    return result;
  };
  return count=>{
    for(let i=0;i<count;i++)frame((previous||performance.now())+1000/30);
    if(closed)throw Error(document.getElementById('load').textContent);
    const gl=renderer.backend==='webgl2'?renderer.canvas.getContext('webgl2'):null;
    const pose={sample:[],versions:[],texturedParts:0},maps=new Set();
    view.scene.traverse(n=>{
      const g=n.geometry;
      if(!g?.dynamic||!n.visible)return;
      // Sample the deformed vertices, independent of world-space placement.
      for(let i=0;i<g.p.length;i+=257)pose.sample.push(g.p[i]);
      pose.versions.push(g.version);
      if(n.material.map){maps.add(n.material.map);pose.texturedParts++;}
    });
    pose.images=maps.size;
    const fox=game.objects.find(o=>o.id===1),stars=game.objects.filter(o=>o.kindId===3&&!(o.flags&1));
    return {mode,tick:game.tick,score:game.score,collected:game.collected,status:game.status,health:game.health,
      fox,stars,pose,events:events.splice(0),phase:game.phase,cooldown:game.cooldown,dash:game.dash,
      profile,stats,backend:renderer.backend,
      glError:gl?.getError()??0,fallback:renderer.canvas.dataset.fallback};
  };
}
function controlled(html){
  const tag=/<script\s+type=["']importmap["']\s*>([\s\S]+?)<\/script>/.exec(html);
  assert.ok(tag,'Expected an embedded import map');
  const map=JSON.parse(tag[1]),key='px/vale/main.js',url=map.imports[key];
  assert.ok(url?.startsWith('data:')&&url.includes(';base64,'),'Missing embedded game module');
  const prefix=url.slice(0,url.indexOf(',')+1),original=Buffer.from(url.slice(prefix.length),'base64').toString();
  const manual=original.replaceAll('requestAnimationFrame(frame);',';');
  assert.notEqual(manual,original,'Frame scheduler changed');
  map.imports[key]=prefix+Buffer.from(manual+'\nwindow.observeKeeper='+observe.toString()+';').toString('base64');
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
    await page.evaluate(()=>{window.advanceKeeper=window.observeKeeper();});
  }
  async function advance(frames=1){
    const data=await page.evaluate(n=>window.advanceKeeper(n),frames);
    assert.deepEqual(errors,[]);
    assert.equal(data.backend,backend,data.fallback);
    assert.equal(data.glError,0);
    if(frames){
      assert.ok(data.stats?.calls>2&&data.stats.shadowCalls>=1&&data.stats.triangles>20,'Missing stage geometry');
      const {sample,versions,images,texturedParts}=data.pose;
      assert.ok(versions.length&&versions[0]>0&&versions.every(v=>v===versions[0])&&
        sample.every(Number.isFinite),'Missing or invalid skinned hero');
      // Existing Keeper projects retain their pinned single-mesh character.
      if(versions.length>1||process.env.KEEPER_SILK==='1'){
        assert.deepEqual([versions.length,images,texturedParts],[5,2,3]);
        assert.ok(data.stats.textures>=images);
      }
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
    const title=await page.evaluate(()=>window.parallax.presentation?.title??window.parallax.name);
    assert.equal(await page.getAttribute('body','data-game'),'custom');
    assert.equal(await page.locator('#title').textContent(),title);
    const menu=await advance(2);await shot('menu',menu);
    assert.equal(menu.stars.length,3);
    const idle=await advance(5);
    assert.notDeepEqual(menu.pose.sample,idle.pose.sample);
    await page.locator('#help').click();const help=await advance(2);
    assert.equal(help.mode,'help');await shot('help',help);
    await page.locator('#resume').click();await page.mouse.move(4,4);
    const opening=await advance(10);
    assert.equal(opening.health,3);
    assert.ok(opening.stars.every((s,i)=>s.y!==menu.stars[i].y&&s.yaw!==menu.stars[i].yaw));
    await shot('play',opening);
    await key.press('Escape');const pause=await advance(3);
    assert.equal(pause.mode,'paused');assert.equal(pause.tick,opening.tick);
    assert.deepEqual(pause.pose,opening.pose,'Animation moved while paused');
    await key.press('Enter');
    const hit=await advance((360-opening.tick)/4);
    assert.equal(hit.tick,360);assert.equal(hit.health,2);
    assert.deepEqual(hit.events.map(e=>e.type),['hit']);
    assert.match(await page.locator('#toast').innerText(),/missed/i);
    const hurt=await advance(4);assert.notDeepEqual(hurt.pose.sample,hit.pose.sample);
    await shot('missed',hurt);
    const lost=await advance((840-hurt.tick)/4);
    assert.equal(lost.mode,'lost');assert.equal(lost.health,0);assert.equal(lost.tick,840);
    assert.deepEqual(lost.events.map(e=>e.type),['hit','hit','lose']);
    await shot('lost',lost);
    await key.press('Enter');
    let current=await advance(0);
    assert.deepEqual([current.tick,current.score,current.health,current.collected],[0,0,3,0]);
    assert.deepEqual(current.stars,menu.stars);
    // Steer to the lowest active star. No route or privileged guest controls.
    const held=new Set(),visits=[];
    let dashes=0;
    for(let i=0;i<600&&current.mode==='play';i++){
      const target=current.stars.sort((a,b)=>a.y-b.y||a.id-b.id)[0];
      const wanted=new Set();
      if(target){
        const dx=target.x-current.fox.x,dz=target.z-current.fox.z;
        // Round the displacement to one of eight keyboard directions.
        if(Math.abs(dx)>.414*Math.abs(dz))wanted.add(dx<0?'ArrowLeft':'ArrowRight');
        if(Math.abs(dz)>.414*Math.abs(dx))wanted.add(dz<0?'ArrowUp':'ArrowDown');
        if(!current.cooldown&&Math.hypot(dx,dz)>3.25)wanted.add('Space');
      }
      for(const k of held)if(!wanted.has(k)){await key.up(k);held.delete(k);}
      for(const k of wanted)if(!held.has(k)){await key.down(k);held.add(k);}
      const old=current;
      current=await advance();
      assert.equal(current.health,3,'A star fell before the pilot reached it');
      if(!i){
        assert.ok(current.dash>0&&current.cooldown>1&&current.fox.x!==old.fox.x);
      }
      if(i===2){
        assert.notDeepEqual(current.pose.sample,old.pose.sample);
        await shot('dash',current);
      }
      for(const event of current.events){
        if(event.type==='dash')dashes++;
        if(event.type==='collect'){
          assert.ok(event.y>0&&!current.stars.some(s=>s.id===event.id));
          assert.ok(current.score>old.score);
          visits.push(event.id);
          if(visits.length===1)await shot('caught',current);
        }
      }
      assert.equal(current.collected,visits.length);
    }
    for(const k of held)await key.up(k);
    assert.ok(dashes>=1);
    assert.deepEqual(visits,[2,3,4,2,3,4]);
    assert.equal(current.phase,1);
    assert.equal(current.mode,'won');assert.equal(current.status,'won');
    assert.equal(current.events.at(-1).type,'win');assert.ok(current.score>900);
    const cheer=await advance(8);
    assert.equal(cheer.tick,current.tick);
    assert.notDeepEqual(cheer.pose.sample,current.pose.sample,'No victory animation');
    await shot('won',cheer);
    await page.reload();await ready();
    const saved=await advance(2);
    assert.equal(saved.profile.best,current.score);assert.equal(saved.profile.wins,1);
    assert.ok((await page.locator('#best').innerText()).includes(current.score.toLocaleString('en-US')));
    assert.deepEqual(errors,[]);
    const result={title,backend,ticks:current.tick,score:current.score,dashes,visits,lossTicks:lost.tick,
      animatedParts:menu.pose.versions.length,images:menu.pose.images};
    fs.writeFileSync(path.join(out,'keeper.json'),JSON.stringify(result,null,2)+'\n');
    console.log('PASS',JSON.stringify(result));
  }finally{if(errors.length)console.error(errors);}
}

async function main(){
  fs.mkdirSync(out,{recursive:true});
  const tmp=fs.mkdtempSync(path.join(path.resolve(out),'qa-')),file=path.join(tmp,'keeper.html');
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
