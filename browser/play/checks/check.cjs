// The browser player in real Chrome: every scene, menus, keys, touch, gamepad,
// saves, exact previews and recovery. Phone views are Chrome emulation.
// usage: node browser/play/checks/check.cjs OUT_DIRECTORY [GROUP...]
// Set PARALLAX_CHROME and PARALLAX_PLAYWRIGHT when they are not in the usual place.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');

const here=__dirname,[,,out,...only]=process.argv;
if(!out)throw new Error('Usage: node check.cjs OUT_DIRECTORY [GROUP...]');
fs.mkdirSync(out,{recursive:true});
const png=(page,name)=>page.screenshot({path:path.join(out,name+'.png')});
const wait=ms=>new Promise(done=>setTimeout(done,ms));

(async()=>{
  const load=name=>import(pathToFileURL(path.join(here,name)).href);
  const [{page:bundle},{game,levels,names},{sample,samples},{replay},{initPlay,readPayload}]=await Promise.all(
    ['bundle.mjs','demo.mjs','samples.mjs','../replay.mjs','../host.js'].map(load));
  const wasm=fs.readFileSync(path.join(here,'../play.wasm')),scenes=[...names,...samples];
  const scene=name=>name==='trail'?levels(wasm):samples.includes(name)?sample(name,wasm):game(name,wasm);
  const files=new Map();
  function file(name,extra={},tag=''){
    const key=name+tag;
    if(!files.has(key)){
      const {payload,project}=scene(name),at=path.join(out,key+'.html');
      fs.writeFileSync(at,bundle({...project,...extra}));files.set(key,{at,payload});
    }
    return files.get(key);
  }
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  const DESK={viewport:{width:1280,height:720}},PHONE={viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true};
  // The page reads a gamepad once per frame. After a change of the screen it
  // first has to see a button up, and a press has to last until the next frame.
  // So let it read before the press and after it, however slow the frames are.
  const pad=async(p,n,pressed)=>{
    const read=async times=>{const reads=await p.evaluate(()=>window.reads);await p.waitForFunction(reads=>window.reads>=reads,reads+times,{timeout:5000});};
    await read(1);await p.evaluate(([n,pressed])=>{window.pad.buttons[n].pressed=pressed;},[n,pressed]);await read(2);
  };
  const WIDE={...PHONE,viewport:{width:844,height:390}},SMALL={...PHONE,viewport:{width:320,height:568},deviceScaleFactor:2};
  let faults=[];
  async function context(shape){
    const c=await browser.newContext({...shape,offline:true});
    await c.addInitScript(()=>{
      window.seen={sounds:0,frame:null};
      const Real=window.AudioContext;
      window.AudioContext=class extends Real{constructor(o){super(o);window.seen.sounds++;window.seen.audio=this;}};
      window.__pxObserve=o=>{window.seen.frame={tick:o.tick,flyIn:o.flyIn,status:o.status,score:o.score,health:o.health,level:o.level,yaw:o.yaw,digest:o.digest,me:o.actors.find(a=>a.id===1)??o.actors[0]};};
    });
    return c;
  }
  async function visit(c,at,mode='menu'){
    const p=await c.newPage();
    p.on('pageerror',e=>faults.push(e.message));
    p.on('console',m=>{if(m.type()==='error'||m.type()==='warning')faults.push(m.text().slice(0,300));});
    p.on('request',r=>{if(!/^(file|data|blob):/.test(r.url()))faults.push('request '+r.url());});
    await p.goto(pathToFileURL(at).href);
    await p.waitForFunction(()=>['menu','error'].includes(document.body.dataset.mode),null,{timeout:30000});
    assert.equal(await is(p),mode,await p.textContent('#load'));
    return p;
  }
  const is=p=>p.evaluate(()=>document.body.dataset.mode);
  // How many pixels of two PNG pictures differ, and by how much at most.
  let judge=null;
  async function difference(a,b){
    if(a===b)return {pixels:0,step:0};
    judge??=await (await browser.newContext()).newPage();
    return judge.evaluate(async files=>{
      const [a,b]=await Promise.all(files.map(async file=>{
        const image=await createImageBitmap(new Blob([Uint8Array.from(atob(file),c=>c.charCodeAt(0))],{type:'image/png'}));
        const x=new OffscreenCanvas(image.width,image.height).getContext('2d');
        x.drawImage(image,0,0);return x.getImageData(0,0,image.width,image.height);
      }));
      if(a.width!==b.width||a.height!==b.height)return {pixels:Infinity,step:255};
      let pixels=0,step=0;
      for(let i=0;i<a.data.length;i+=4){
        let most=0;
        for(let k=0;k<4;k++)most=Math.max(most,Math.abs(a.data[i+k]-b.data[i+k]));
        if(most){pixels++;step=Math.max(step,most);}
      }
      return {pixels,step};
    },[a,b]);
  }
  const frame=p=>p.evaluate(()=>window.seen.frame);
  // The mode may change while the title picture is still on screen. Judge
  // Continue by its first gameplay frame, before a fresh run could catch up.
  async function firstPlay(p){
    await p.evaluate(()=>{
      const observe=window.__pxObserve;
      window.first=null;
      window.__pxObserve=o=>{
        observe(o);
        if(document.body.dataset.mode==='play'){
          window.first=[o.level??1,o.tick,o.status,o.digest];
          window.__pxObserve=observe;
        }
      };
    });
    await p.keyboard.press('Enter');await p.waitForFunction(()=>window.first!==null);
    return p.evaluate(()=>window.first);
  }
  const until=(p,mode,timeout=20000)=>p.waitForFunction(m=>document.body.dataset.mode===m,mode,{timeout});
  // Steer with real keys until the player is close to a point.
  async function walk(p,x,z,near=.8,limit=12000){
    const held=new Set(),end=Date.now()+limit;
    const set=async(key,on)=>{if(on&&!held.has(key)){held.add(key);await p.keyboard.down(key);}else if(!on&&held.delete(key))await p.keyboard.up(key);};
    try{
      while(Date.now()<end){
        const {me,status}=await frame(p);if(status!=='playing')return false;
        const dx=x-me.x,dz=z-me.z;
        if(Math.hypot(dx,dz)<near)return true;
        await set('KeyD',dx>.25);await set('KeyA',dx<-.25);await set('KeyS',dz>.25);await set('KeyW',dz<-.25);
        await wait(25);
      }
      return false;
    }finally{for(const key of [...held])await set(key,false);}
  }
  // Everything a finger must hit is large enough, on screen and clear of the rest.
  const layout=p=>p.evaluate(()=>{
    const bad=[],box=e=>e.getBoundingClientRect(),shown=e=>{const r=box(e),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
    const name=e=>e.id||e.className||e.tagName,all=[...document.querySelectorAll('button,#vitals,#objective,#figures,h1,h2,#tagline,#card')].filter(shown);
    for(const e of all){
      const r=box(e);
      if(e.tagName==='BUTTON'&&(r.width<44||r.height<44))bad.push(name(e)+' is '+r.width.toFixed()+'x'+r.height.toFixed());
      if(r.left<-1||r.right>innerWidth+1||(r.top<-1||r.bottom>innerHeight+1)&&!e.closest('#card'))bad.push(name(e)+' leaves the screen');
      if(e.scrollWidth>e.clientWidth+2&&getComputedStyle(e).overflowX==='hidden')bad.push(name(e)+' is cut off');
    }
    const parts=['vitals','objective','lesson','figures','corner','stick','pads'].map(i=>document.getElementById(i)).filter(shown);
    for(let i=0;i<parts.length;i++)for(let k=i+1;k<parts.length;k++){
      const a=box(parts[i]),b=box(parts[k]);
      if(a.left<b.right-1&&b.left<a.right-1&&a.top<b.bottom-1&&b.top<a.bottom-1)bad.push(name(parts[i])+' covers '+name(parts[k]));
    }
    return bad;
  });

  const groups={
    async scenes(){
      const c=await context(DESK);
      for(const name of scenes){
        const p=await visit(c,file(name).at);
        assert.equal(await p.evaluate(()=>window.seen.sounds),0,'sound before a gesture');
        assert.equal(await p.evaluate(()=>typeof window.parallaxPlay),'undefined','the tool hook is for replays only');
        await wait(500);await png(p,name+'-title');
        await p.keyboard.press('Enter');await until(p,'play');
        for(const key of ['KeyW','KeyD','Space','ShiftLeft','KeyE','KeyA']){await p.keyboard.down(key);await wait(260);if(key!=='KeyW')await p.keyboard.up(key);}
        await png(p,name+'-play');
        const colours=await p.evaluate(async()=>{
          const s=document.createElement('canvas'),v=document.getElementById('view');s.width=160;s.height=90;
          await new Promise(done=>requestAnimationFrame(()=>{s.getContext('2d').drawImage(v,0,0,160,90);done();}));
          return new Set(new Uint32Array(s.getContext('2d').getImageData(0,0,160,90).data.buffer)).size;
        });
        assert.ok(colours>200,name+' shows only '+colours+' colours');
        assert.ok((await frame(p)).tick>60);assert.equal(await p.evaluate(()=>window.seen.sounds),1);
        assert.deepEqual(await layout(p),[],name);
        await p.close();
      }
      await c.close();
    },
    async menus(){
      const c=await context(DESK),p=await visit(c,file('meadow').at),focus=()=>p.evaluate(()=>document.activeElement.id);
      assert.equal(await focus(),'start');
      await p.keyboard.press('ArrowDown');assert.equal(await focus(),'how');await p.keyboard.press('Enter');
      assert.equal(await is(p),'help');await png(p,'help');assert.match(await p.textContent('#keys'),/WASD or arrows/);
      await p.keyboard.press('Escape');assert.equal(await is(p),'menu');
      await p.keyboard.press('Space');assert.equal(await is(p),'play','Space presses the focused button');
      await wait(400);await p.keyboard.press('KeyP');assert.equal(await is(p),'paused');await png(p,'paused');
      const still=(await frame(p)).tick;await wait(400);assert.equal((await frame(p)).tick,still,'paused games stand still');
      assert.equal(await focus(),'resume');await p.keyboard.press('Escape');assert.equal(await is(p),'play');
      await wait(200);assert.ok((await frame(p)).tick>still);
      await p.keyboard.press('KeyR');await wait(120);assert.ok((await frame(p)).tick<still,'R restarts');
      await p.keyboard.press('KeyM');assert.equal(await p.getAttribute('#sound','aria-pressed'),'false');
      await p.evaluate(()=>window.dispatchEvent(new Event('blur')));assert.equal(await is(p),'paused','losing focus pauses');
      await p.click('#home');assert.equal(await is(p),'menu');
      await p.reload();await until(p,'menu');assert.equal(await p.getAttribute('#sound','aria-pressed'),'false','mute is remembered');
      await c.close();
    },
    // A small desktop window still uses the keyboard. A button can be on
    // screen and yet be clipped by the scrolling pause card.
    async compact(){
      const c=await context({viewport:{width:480,height:270},reducedMotion:'reduce'});
      try{
        const p=await visit(c,file('meadow').at),focus=()=>p.evaluate(()=>document.activeElement.id);
        const visible=async(shot,...ids)=>{
          const clipped=await p.evaluate(async ids=>{
            await new Promise(done=>requestAnimationFrame(done));
            const bad=[];
            for(const id of ids){
              const e=document.getElementById(id),r=e.getBoundingClientRect();
              let left=0,top=0,right=innerWidth,bottom=innerHeight;
              for(let a=e.parentElement;a;a=a.parentElement){
                const s=getComputedStyle(a),b=a.getBoundingClientRect(),x=b.left+a.clientLeft,y=b.top+a.clientTop;
                if(s.overflowX!=='visible'){left=Math.max(left,x);right=Math.min(right,x+a.clientWidth);}
                if(s.overflowY!=='visible'){top=Math.max(top,y);bottom=Math.min(bottom,y+a.clientHeight);}
              }
              // Scroll offsets and client sizes round to whole CSS pixels.
              if(!r.width||!r.height||(e.matches('button')&&r.height<44)||getComputedStyle(e).visibility!=='visible'||!e.textContent.trim()||
                  r.left<left-1||r.top<top-1||r.right>right+1||r.bottom>bottom+1)
                bad.push({id,bounds:[r.left,r.top,r.right,r.bottom],clip:[left,top,right,bottom]});
            }
            return bad;
          },ids);
          if(shot)await png(p,'compact-'+shot);
          assert.deepEqual(clipped,[]);
        };
        const menu=['title','start','how','titleControls'];
        await p.waitForFunction(()=>window.seen.frame);
        assert.equal(await focus(),'start');await visible('title',...menu);
        await p.keyboard.press('Enter');await until(p,'play');
        await p.waitForFunction(()=>window.seen.frame?.tick>0);
        await p.keyboard.press('Escape');await until(p,'paused');
        assert.equal(await focus(),'resume');await visible('pause','resume','again');
        // Include a language choice when the project offers one. Use the
        // button identities so the labels can change without changing the test.
        const buttons=await p.$$eval('#card nav button:not([hidden])',list=>list.map(b=>b.id));
        assert(buttons.includes('home')&&buttons.includes('pauseControls'));
        const tab=async(id,key='Tab')=>{await p.keyboard.press(key);assert.equal(await focus(),id);await visible(null,id);};
        for(const id of buttons.slice(1))await tab(id);
        await png(p,'compact-focus');
        await p.keyboard.press('Enter');await until(p,'controls');
        await p.keyboard.press('Escape');await until(p,'paused');
        assert.equal(await focus(),'pauseControls');await visible(null,'pauseControls');
        // The narrow portrait layout must still leave usable volume tracks.
        await p.setViewportSize({width:270,height:480});
        await visible('portrait','pauseControls');
        const tracks=await p.$$eval('#mix input',list=>list.map(el=>el.getBoundingClientRect().width));
        assert.ok(tracks.length===2&&tracks.every(w=>w>=64),'volume tracks: '+tracks);
        await p.setViewportSize({width:480,height:270});
        await visible(null,'pauseControls');
        for(let i=buttons.length-2;i>=buttons.indexOf('home');i--)await tab(buttons[i],'Shift+Tab');
        await p.keyboard.press('Enter');await until(p,'menu');
        assert.equal(await focus(),'continue');await visible('continue','continue',...menu);
      }finally{await c.close();}
    },
    // A hybrid can show keyboard help while the player taps Resume.
    // Check where the finger landed before Chrome synthesizes the click.
    async hybrid(){
      for(const viewport of [DESK.viewport,{width:480,height:270}]){
        const c=await context({viewport,hasTouch:true,reducedMotion:'reduce'});
        try{
          const p=await visit(c,file('waves').at);
          await p.tap('#start');await until(p,'play');
          await p.keyboard.press('KeyD');await p.keyboard.press('Escape');await until(p,'paused');
          assert.match(await p.textContent('#keys'),/WASD or arrows/);
          await p.evaluate(()=>{
            window.targets=[];
            for(const type of ['pointerdown','pointerup','click'])addEventListener(type,e=>{
              window.targets.push([type,e.target.closest('button')?.id]);
            },true);
          });
          await p.tap('#resume');
          await p.waitForFunction(()=>window.targets.some(([event])=>event==='click'),null,{timeout:3000});
          assert.deepEqual(await p.evaluate(()=>window.targets),['pointerdown','pointerup','click'].map(t=>[t,'resume']));
          assert.equal(await is(p),'play');
          await p.tap('#pause');await until(p,'paused');
          assert.match(await p.textContent('#keys'),/Left thumb/);
          await p.keyboard.press('ArrowDown');
          assert.match(await p.textContent('#keys'),/WASD or arrows/);
          await p.tap('#pauseControls');await until(p,'controls',3000);
          await p.keyboard.press('Escape');await until(p,'paused');
          assert.equal(await p.evaluate(()=>document.activeElement.id),'pauseControls');
        }finally{await c.close();}
      }
    },
    async guidance(){
      const c=await context({...PHONE,deviceScaleFactor:1});
      try{
        const texts=[...scene('meadow').project.texts];
        texts[5]='Move with the arrow keys or the stick. Press Space to dash.';
        const p=await visit(c,file('meadow',{texts,starterControls:true},'-help').at);
        await p.tap('#how');await until(p,'help');
        assert.match(await p.textContent('#copy'),/^Drag the stick to move[.]/);
        assert.doesNotMatch(await p.textContent('#copy'),/Space/);
        await png(p,'touch-controls');
        await p.keyboard.press('ArrowDown');
        assert.equal(await p.textContent('#copy'),texts[5]);
        assert.match(await p.textContent('#keys'),/WASD or arrows/);
        await p.tap('#heading');
        assert.match(await p.textContent('#keys'),/Left thumb/);
        assert.doesNotMatch(await p.textContent('#copy'),/Space/);
        await p.close();
        texts[5]='Collect three keys. Follow the river.';
        const q=await visit(c,file('meadow',{texts},'-custom-help').at);
        await q.tap('#how');await until(q,'help');
        assert.equal(await q.textContent('#copy'),texts[5]);
      }finally{await c.close();}
    },
    async opening(){
      const c=await context({...WIDE,viewport:{width:640,height:360},deviceScaleFactor:1});
      try{
        const texts=[...scene('meadow').project.texts];
        texts[2]='Use the arrows.';texts[34]='Drag to move.';
        const p=await visit(c,file('meadow',{texts},'-opening').at);
        await p.tap('#start');await until(p,'play');
        await p.waitForFunction(()=>window.seen.frame?.flyIn);
        const hint=()=>p.textContent('#toast');
        assert.equal(await hint(),texts[34]);
        await p.keyboard.press('Control+a');assert.equal(await hint(),texts[34]);
        await p.keyboard.down('KeyW');
        await p.waitForFunction(()=>!window.seen.frame.flyIn);
        await p.keyboard.up('KeyW');
        assert.ok((await frame(p)).tick<132,'the first move should cut to play');
        assert.equal(await hint(),texts[2]);
        await p.tap('#dash');
        await p.waitForFunction(t=>document.getElementById('toast').textContent===t,texts[34]);
        await png(p,'touch-hint');
        await p.close();
        for(const [name,key] of [['meadow','KeyR'],['meadow','ShiftLeft'],['snow',null]]){
          const q=await visit(c,file(name).at);
          await q.tap('#start');await until(q,'play');
          if(key)await q.keyboard.press(key);
          await q.waitForFunction(()=>window.seen.frame?.tick>0&&!window.seen.frame.flyIn);
          assert.ok((await frame(q)).tick<132,'no camera wait on '+(key??name));
          await q.close();
        }
      }finally{await c.close();}
    },
    async arrivals(){
      // The old player considered every restored ID a new spawn. Watch the
      // first frame, before waiting for the animation to finish can hide it.
      const c=await context(DESK);
      try{
        const watch=p=>p.evaluate(()=>{
          const observe=window.__pxObserve;
          window.__pxObserve=o=>{
            observe(o);
            if(document.body.dataset.mode!=='play')return;
            window.opening??={tick:o.tick,actors:o.actors};
            window.arrival??=o.actors.find(a=>a.spawnProgress!==null&&a.spawnProgress<1)?.id;
          };
        });
        const p=await visit(c,file('pack').at);
        await watch(p);
        await p.keyboard.press('Enter');await until(p,'play');
        await p.waitForFunction(()=>window.arrival>0,null,{timeout:8000});
        const arrived=await p.evaluate(()=>window.arrival);
        await p.keyboard.press('Escape');await until(p,'paused');
        const saved=await frame(p);
        assert.ok(saved.tick>=3);
        await p.reload();await until(p,'menu');
        assert.ok(await p.isVisible('#continue'));
        await watch(p);
        await p.keyboard.press('Enter');await until(p,'play');
        await p.waitForFunction(()=>window.opening);
        const {tick,actors}=await p.evaluate(()=>window.opening);
        assert.equal(tick,saved.tick);
        for(const id of [1,arrived]){
          assert.equal(actors.find(a=>a.id===id)?.spawnProgress,1,'restored actor '+id);
        }
        await p.waitForFunction(()=>window.arrival>0,null,{timeout:8000});
        assert.notEqual(await p.evaluate(()=>window.arrival),arrived,'a later spawn still animates');
      }finally{await c.close();}
    },
    async saves(){
      const c=await context(DESK),{at}=file('meadow'),p=await visit(c,at),key='parallax.play.Checkmeadow.save';
      assert.equal(await p.isVisible('#continue'),false);
      await p.keyboard.press('Enter');await wait(900);await p.keyboard.press('Escape');
      const before=await frame(p);assert.equal(await is(p),'paused');
      await p.reload();await until(p,'menu');assert.equal(await p.isVisible('#continue'),true);await png(p,'continue');
      assert.equal(await p.evaluate(()=>document.activeElement.id),'continue');
      await p.evaluate(()=>{const real=window.__pxObserve;window.first=null;window.__pxObserve=o=>{real(o);if(document.body.dataset.mode==='play')window.first??=o.tick;};});
      await p.keyboard.press('Enter');await until(p,'play');await wait(150);
      assert.equal((await frame(p)).flyIn,false,'continue opens on gameplay');
      const first=await p.evaluate(()=>window.first);assert.ok(first>=before.tick&&first<before.tick+30,'continued at '+first+' after '+before.tick);
      // A checkpoint saves by itself, without a pause.
      await p.keyboard.press('KeyR');const earlier=await p.evaluate(k=>localStorage.getItem(k),key);
      for(const [x,z] of [[0,4],[1,0],[2,-3]])if(!await walk(p,x,z))break;
      await wait(100);const good=await p.evaluate(k=>localStorage.getItem(k),key);
      assert.ok(good&&good!==earlier,'no new save at the checkpoint, '+JSON.stringify(await frame(p)));
      await p.close();
      assert.equal(Buffer.from(good,'base64').subarray(0,8).toString(),'PXSAVE02');
      for(const [what,text] of [['garbage','not base64 %%%'],['cut short',good.slice(0,4000)],['empty',''],['changed',good.slice(0,200)+'zzzzzzzz'+good.slice(208)]]){
        const q=await visit(c,at);await q.evaluate(([k,v])=>localStorage.setItem(k,v),[key,text]);
        await q.reload();await until(q,'menu');assert.equal(await q.isVisible('#continue'),false,what);
        assert.equal(await q.isVisible('#lost'),!!text,what);assert.deepEqual(await layout(q),[],what);if(what==='changed')await png(q,'save-kept');
        await q.keyboard.press('Enter');await wait(150);assert.equal(await is(q),'play',what);assert.ok((await frame(q)).tick<60,what);
        // The next autosave must leave the kept bytes alone.
        await wait(300);await q.keyboard.press('Escape');assert.equal(await is(q),'paused');
        const held=await q.evaluate(k=>({now:localStorage.getItem(k),kept:Object.keys(localStorage).filter(n=>n.startsWith(k+'.kept.')).map(n=>localStorage.getItem(n))}),key);
        assert.ok(held.now&&held.now!==text,what+' saves again');assert.equal(held.kept.includes(text),!!text,what+' is kept');
        await q.reload();await until(q,'menu');assert.equal(await q.isVisible('#lost'),false,what+' is reported once');assert.equal(await q.isVisible('#continue'),true,what);
        await q.evaluate(k=>localStorage.removeItem(k),key);await q.close();
      }
      await c.close();
      // A refused save and a quota error on its backup. The old bytes stay
      // protected until the title can move them. A pause can retry a new save.
      const d=await context(DESK);
      await d.addInitScript(key=>{
        const put=Storage.prototype.setItem;
        Storage.prototype.setItem=function(k,v){
          if(window.blocked&&k.startsWith(key))throw new DOMException('Full','QuotaExceededError');
          return put.call(this,k,v);
        };
        if(!localStorage.getItem(key))localStorage.setItem(key,'broken');
        window.blocked=true;
      },key);
      const q=await visit(d,at),read=k=>q.evaluate(k=>localStorage.getItem(k),k);
      assert.match(await q.textContent('#lost'),/storage/);assert.ok(await q.isVisible('#lost'));
      await png(q,'save-held');assert.deepEqual(await layout(q),[]);
      await q.click('#start');await until(q,'play');await q.waitForFunction(()=>window.seen.frame?.tick>0);
      await q.keyboard.press('Escape');await until(q,'paused');
      assert.match(await q.textContent('#copy'),/storage/);assert.equal(await read(key),'broken');
      await q.evaluate(()=>{window.blocked=false;});await q.click('#home');await until(q,'menu');
      assert.equal(await read(key),null);assert.equal(await read(key+'.kept.1'),'broken');
      await q.click('#start');await until(q,'play');await wait(300);await q.keyboard.press('Escape');await until(q,'paused');
      const prior=await read(key);assert.ok(prior);
      await q.evaluate(()=>{window.blocked=true;});await q.click('#resume');await wait(300);
      await q.keyboard.press('Escape');await until(q,'paused');
      assert.equal(await read(key),prior);assert.match(await q.textContent('#copy'),/storage/);
      await png(q,'save-full');assert.deepEqual(await layout(q),[]);
      await q.evaluate(()=>{window.blocked=false;});await q.click('#resume');await wait(300);
      await q.keyboard.press('Escape');await until(q,'paused');
      assert.notEqual(await read(key),prior);assert.doesNotMatch(await q.textContent('#copy'),/storage/);
      await d.close();
    },
    // One save, and no way to lose it by accident.
    async keep(){
      const c=await context(DESK),{at}=file('meadow'),p=await visit(c,at),key='parallax.play.Checkmeadow.save',facts='parallax.play.Checkmeadow.profile';
      const text=()=>p.evaluate(k=>localStorage.getItem(k),key),tick=async()=>(await frame(p)).tick,button=()=>p.textContent('#resume');
      const continued=async bytes=>{
        const {report}=replay(initPlay(wasm),file('meadow').payload,{steps:[{ticks:1}]},{resume:Buffer.from(bytes,'base64')});
        assert.equal(report.status,'playing');
        assert.deepEqual(await firstPlay(p),[1,report.ticks,report.status,report.digest]);
        return report.ticks;
      };
      await p.keyboard.press('Enter');await p.waitForFunction(()=>window.seen.frame?.tick>140);
      await p.keyboard.press('Escape');const far=await tick(),old=await text();assert.ok(old&&far>120);
      await p.click('#home');
      // How to play leads back into the saved run.
      await p.click('#how');assert.equal((await button()).trim(),'Continue');
      assert.ok(await continued(old)>=far,'help starts a new game over the save');
      // R starts again, and the way back stays while the new run is shorter.
      await wait(200);await p.keyboard.press('KeyR');await wait(300);assert.ok(await tick()<far);assert.match(await p.textContent('#toast'),/last one is kept until this one has lasted longer/);
      const kept=await text();
      await p.keyboard.press('Escape');assert.equal(await text(),kept,'pausing a new run overwrites the save');
      assert.match(await p.textContent('#copy'),/last one is kept until this one has lasted longer/);await png(p,'paused-new-run');assert.deepEqual(await layout(p),[]);
      await p.reload();await until(p,'menu');assert.equal(await text(),kept,'leaving a new run overwrites the save');
      const length=await continued(kept);
      // No checkpoint in either run, and the new one lasts longer.
      await p.keyboard.press('KeyR');await p.waitForFunction(n=>window.seen.frame.tick>n+60&&window.seen.frame.tick<n+3000,length,{timeout:40000});
      await p.keyboard.press('Escape');assert.notEqual(await text(),kept,'a longer run is never saved');assert.doesNotMatch(await p.textContent('#copy'),/last one/);
      // The old run reached a checkpoint. Now only another checkpoint replaces it.
      await p.keyboard.press('Escape');
      for(const [x,z] of [[0,4],[1,0],[2,-3]])if(!await walk(p,x,z))break;
      await wait(100);await p.keyboard.press('Escape');await p.click('#home');const last=await text();await p.click('#start');await until(p,'play');
      await wait(300);assert.match(await p.textContent('#toast'),/last one is kept until the next checkpoint/);
      await p.keyboard.press('Escape');assert.equal(await text(),last);await p.keyboard.press('Escape');
      for(const [x,z] of [[0,4],[1,0],[2,-3]])if(!await walk(p,x,z))break;
      await wait(100);assert.notEqual(await text(),last,'the checkpoint saves the new run');
      await p.keyboard.press('Escape');assert.doesNotMatch(await p.textContent('#copy'),/last one/);
      // A second tab sets a record. This one only switches its sound.
      const q=await visit(c,at);await q.evaluate(k=>localStorage.setItem(k,JSON.stringify({best:900,wins:3,bestTime:0,muted:false})),facts);await q.close();
      await p.keyboard.press('KeyM');const now=await p.evaluate(k=>JSON.parse(localStorage.getItem(k)),facts);
      assert.equal(now.best,900,'the older tab wipes the record');assert.equal(now.wins,3);assert.equal(now.muted,true);
      await p.click('#home');assert.match(await p.textContent('#record'),/^Best 900 \/ 3 wins/);
      await c.close();
      // Two windows on one save. The second plays on, and the title of the first leads to
      // that newer run. A run of its own that stays at the start, where nothing hurts it.
      const two=await context(DESK),a=await visit(two,at),read=p=>p.evaluate(k=>localStorage.getItem(k),key);
      // The last picture may still be one of the title, so wait for the first one in play.
      const play=async p=>{await p.evaluate(()=>{window.seen.frame=null;});await p.keyboard.press('Enter');await until(p,'play');await p.waitForFunction(()=>window.seen.frame?.tick>0);};
      await play(a);await wait(500);await a.keyboard.press('Escape');await a.click('#home');const older=await read(a);
      const b=await visit(two,at);await play(b);await wait(400);await b.keyboard.press('Escape');assert.equal(await is(b),'paused');
      const newer=await frame(b),wrote=await read(b);assert.equal(newer.status,'playing');assert.notEqual(wrote,older,'the second window saves nothing');
      // A browser hands a save to its other tabs a little later, and says nothing about how much.
      for(let i=0;i<200&&await read(a)!==wrote;i++)await wait(25);
      assert.equal(await read(a),wrote,'the save does not reach the other window');
      await play(a);const mine=await frame(a);
      assert.ok(mine.tick>=newer.tick&&mine.tick<newer.tick+60,'the title continues tick '+mine.tick+' instead of '+newer.tick);
      // A paused tab must not autosave over the newer run when it wakes.
      await wait(300);await a.keyboard.press('Escape');await until(a,'paused');
      const latest=await read(a);assert.notEqual(latest,wrote);
      await b.waitForFunction(([k,v])=>localStorage.getItem(k)===v,[key,latest]);
      await b.click('#resume');await wait(150);await b.keyboard.press('Escape');await until(b,'paused');
      assert.equal(await read(b),latest);assert.match(await b.textContent('#copy'),/changed/);
      await png(b,'save-changed');assert.deepEqual(await layout(b),[]);
      await b.click('#home');await until(b,'menu');assert.equal(await read(b),latest);
      await play(b);assert.ok((await frame(b)).tick>newer.tick);
      await two.close();
    },
    async mute(){
      const c=await context(DESK),{at}=file('minimal'),a=await visit(c,at),b=await visit(c,at);
      const on=p=>p.getAttribute('#sound','aria-pressed');
      await a.evaluate(()=>{
        const put=Storage.prototype.setItem;
        window.full=true;
        Storage.prototype.setItem=function(k,v){
          if(window.full&&k.endsWith('.profile'))throw new DOMException('Full','QuotaExceededError');
          return put.call(this,k,v);
        };
      });
      await a.bringToFront();await a.keyboard.press('KeyM');assert.equal(await on(a),'false');
      await b.bringToFront();await b.keyboard.press('KeyM');assert.equal(await on(b),'false');
      await a.bringToFront();await a.evaluate(()=>{window.full=false;});
      await a.keyboard.press('KeyM');assert.equal(await on(a),'true');
      await a.reload();await until(a,'menu');
      assert.equal(await on(a),'true','the second sound choice did not survive a reload');
      await c.close();
    },
    async records(){
      // The run can finish while only the much smaller records write is blocked.
      const c=await context(DESK),{at,payload}=file('minimal'),q=await visit(c,at);
      await q.evaluate(()=>{
        const store=Storage.prototype.setItem;
        window.full=true;
        Storage.prototype.setItem=function(k,v){
          if(k.endsWith('.profile')){
            window.recordKey=k;
            if(window.full)throw new DOMException('Full','QuotaExceededError');
          }
          return store.call(this,k,v);
        };
      });
      await q.keyboard.press('Enter');
      const {placements,components}=readPayload(payload),of=r=>placements.filter(o=>components.get(o.id)?.roleName===r);
      for(const o of [...of('pickup'),...of('goal')])if(!await walk(q,o.x,o.z,.5))break;
      await until(q,'won',5000);
      assert.match(await q.textContent('#copy'),/records.*storage/i);
      assert.ok(await q.evaluate(()=>!!window.recordKey&&!localStorage.getItem(window.recordKey)));
      await png(q,'records-held');assert.deepEqual(await layout(q),[]);
      await q.evaluate(()=>{window.full=false;});
      await q.click('#home');await until(q,'menu');
      assert.equal(await q.evaluate(()=>JSON.parse(localStorage.getItem(window.recordKey)).wins),1);
      assert.equal(await q.isVisible('#lost'),false);
      await q.reload();await until(q,'menu');assert.match(await q.textContent('#record'),/1 win /);
      await c.close();
    },
    async endings(){
      const c=await context(DESK),p=await visit(c,file('waves').at);
      await p.keyboard.press('Enter');await until(p,'lost',40000);await wait(900);await png(p,'lost');
      assert.equal((await p.textContent('#resume')).trim(),'Try again');assert.deepEqual(await layout(p),[]);
      await p.keyboard.press('Enter');assert.equal(await is(p),'play');await p.close();
      const {at,payload}=file('minimal'),q=await visit(c,at);await q.keyboard.press('Enter');
      const {placements,components}=readPayload(payload),of=r=>placements.filter(o=>components.get(o.id)?.roleName===r);
      for(const o of [...of('pickup'),...of('goal')])if(!await walk(q,o.x,o.z,.5))break;
      await until(q,'won',5000);await wait(900);await png(q,'won');
      const ticks=(await frame(q)).tick;assert.ok((await q.textContent('#facts')).includes((await import(pathToFileURL(path.join(__dirname,'../ui.js')).href)).result(ticks)),'the result shows the exact time');
      assert.equal(await q.isVisible('#card'),true);assert.deepEqual(await layout(q),[]);
      await q.click('#home');assert.equal(await is(q),'menu');assert.match(await q.textContent('#record'),/^Best [1-9].* \/ 1 win \/ Best time 0:\d\d\.\d$/);
      assert.equal(await q.isVisible('#continue'),false,'a finished game leaves no save');
      await c.close();
    },
    async touch(){
      for(const [tag,shape] of [['phone',PHONE],['phone-wide',WIDE],['phone-small',SMALL]]){
        const c=await context(shape);
        for(const name of ['meadow','night','cliff','rich']){
          const p=await visit(c,file(name).at),touch=await c.newCDPSession(p);
          await wait(400);await png(p,name+'-'+tag+'-title');assert.deepEqual(await layout(p),[],name+' '+tag+' title');
          await p.tap('#start');await until(p,'play');await wait(1300);
          assert.deepEqual(await layout(p),[],name+' '+tag);
          const used=await p.evaluate(()=>['jump','dash','act'].filter(i=>!document.getElementById(i).hidden));
          assert.deepEqual(used,{meadow:['dash'],night:['act'],cliff:['jump'],rich:['dash','act']}[name]);
          const a=await frame(p),{height}=shape.viewport,send=(type,points)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:points});
          await send('touchStart',[{x:90,y:height-90,id:1}]);await send('touchMove',[{x:140,y:height-90,id:1}]);await wait(300);
          const pad=await p.locator('#'+used[0]).boundingBox(),thumb={x:pad.x+pad.width/2,y:pad.y+pad.height/2,id:2};
          await send('touchStart',[{x:140,y:height-90,id:1},thumb]);await wait(120);await png(p,name+'-'+tag+'-play');
          await send('touchEnd',[]);
          const b=await frame(p);assert.ok(b.me.x>a.me.x+.5,name+' '+tag+' stick: '+a.me.x+' to '+b.me.x);
          await wait(400);const d=await frame(p);await wait(300);assert.ok(Math.abs((await frame(p)).me.x-d.me.x)<.6,'the stick lets go');
          await p.tap('#pause');assert.equal(await is(p),'paused');assert.deepEqual(await layout(p),[],name+' '+tag+' pause');await png(p,name+'-'+tag+'-pause');
          await p.close();
        }
        await c.close();
      }
    },
    async gamepad(){
      const c=await context(DESK);
      await c.addInitScript(()=>{
        const button=()=>({pressed:false,value:0});
        window.pad={connected:true,axes:[0,0,0,0],buttons:Array.from({length:17},button)};
        window.reads=0;navigator.getGamepads=()=>{window.reads++;return [window.pad];};
      });
      const p=await visit(c,file('meadow').at),press=async i=>{await pad(p,i,true);await pad(p,i,false);await wait(90);};
      await p.evaluate(()=>window.dispatchEvent(new Event('gamepadconnected')));
      await press(13);assert.equal(await p.evaluate(()=>document.activeElement.id),'how');await press(12);
      await press(0);assert.equal(await is(p),'play');
      const a=await frame(p);await p.evaluate(()=>{window.pad.axes[0]=-1;});await wait(400);await p.evaluate(()=>{window.pad.axes[0]=0;});
      assert.ok((await frame(p)).me.x<a.me.x-.8);
      await press(9);assert.equal(await is(p),'paused');await press(9);assert.equal(await is(p),'play');
      await p.evaluate(()=>{navigator.getGamepads=()=>{throw new Error('blocked');};});await wait(200);assert.equal(await is(p),'play');
      await c.close();
    },
    // Nobody listens here, so measure: every cue and mood is audible and none clips.
    // Whatever closes a menu, or was down while it closed, plays no part in the
    // game until it is released and pressed again. Reads what the rules receive.
    // Rules teach a jump, more hearts and a sword, and take the jump away again.
    async learning(){
      for(const shape of ['desk','phone','wide']){
        const touch=shape!=='desk',c=await context({desk:DESK,phone:PHONE,wide:WIDE}[shape]),p=await visit(c,file('boots').at);
        const lesson=()=>p.$$eval('#lesson span',n=>n.map(e=>[e.querySelector('b').textContent,e.lastChild.textContent])),shown=id=>p.isVisible('#'+id);
        const keys=()=>p.$$eval('#keys li span',n=>n.map(e=>e.textContent)),hearts=()=>p.$$eval('#hearts svg',n=>n.length);
        // The most recent input chooses the guidance, even in phone emulation.
        // Walk this straight route with the thumbstick on touch layouts.
        const finger=touch?await c.newCDPSession(p):null;
        const approach=async(z,near=.5)=>{
          if(!touch)return walk(p,0,z,near);
          const y=p.viewportSize().height-96;
          const send=(type,dy)=>finger.send('Input.dispatchTouchEvent',{type,
            touchPoints:dy===undefined?[]:[{x:85,y:y+dy,id:1}]});
          await send('touchStart',0);
          try{
            await send('touchMove',-54);
            await p.waitForFunction(to=>window.seen.frame?.me.z<=to,z+near,{timeout:6000});
          }finally{await send('touchEnd');}
          return true;
        };
        if(touch)await p.tap('#start');else await p.click('#start');
        await until(p,'play');
        assert.deepEqual([await lesson(),await hearts()],[[],3]);if(touch)assert.deepEqual([await shown('jump'),await shown('act')],[false,false]);
        assert.ok(await approach(3.6));await p.waitForFunction(()=>document.querySelector('#lesson span'));
        assert.deepEqual(await lesson(),[[touch?'':'Space','Jump']]);if(touch)assert.ok(await shown('jump'));
        await wait(600);await png(p,'learn-jump-'+shape);assert.deepEqual(await layout(p),[],shape);
        if(!touch){await p.keyboard.press('Space');await wait(200);assert.ok((await frame(p)).me.y>.5,'the new jump does nothing');await wait(700);}
        await approach(1);await wait(100);assert.equal(await hearts(),5);
        assert.equal(await p.textContent('#row0'),'Old things2 / 3');assert.ok(await p.isVisible('#row0 span'));assert.match(await p.textContent('#goal'),/^Collect the old/);
        await approach(-2.2);await wait(600);assert.equal(await p.textContent('#goal'),'Gate open · Go home through the portal');
        assert.ok((await lesson()).some(([k,w])=>w==='Strike'&&(touch||k==='E or click')));if(touch)assert.ok(await shown('act'));
        await png(p,'learn-more-'+shape);assert.deepEqual(await layout(p),[],shape);
        await p.keyboard.press('Escape');await until(p,'paused');assert.deepEqual((await keys()).filter(k=>['Jump','Strike','Dash'].includes(k)),['Jump','Strike']);
        // The saved run still knows what it learned, and does not announce it.
        await p.reload();await until(p,'menu');await p.click('#continue');await until(p,'play');await wait(150);
        assert.deepEqual([await hearts(),await lesson()],[5,[]]);if(touch)assert.ok(await shown('jump'));
        await approach(-5,.6);await wait(150);if(touch)assert.equal(await shown('jump'),false);
        await p.keyboard.press('Escape');await until(p,'paused');assert.ok(!(await keys()).includes('Jump'));await c.close();
      }
    },
    // A card can earn a new save while storage is full. There is no
    // checkpoint in level 1 and we stay at the start of level 2.
    async card(){
      const {at}=file('trail'),key='parallax.play.Checktrail.save',c=await context(DESK),p=await visit(c,at);
      const saved=()=>p.evaluate(k=>localStorage.getItem(k),key);
      const block=on=>p.evaluate(on=>{window.full=on;},on);
      const enter=async()=>{
        await p.keyboard.press('Enter');await until(p,'play');
        await p.waitForFunction(()=>window.seen.frame?.level===2&&window.seen.frame.tick>0);
      };
      const pause=async()=>{await p.keyboard.press('Escape');await until(p,'paused');};
      const restart=async()=>{await p.keyboard.press('KeyR');await until(p,'play');};
      const home=async()=>{await p.click('#home');await until(p,'menu');};
      const back=async()=>{await p.keyboard.press('Escape');await until(p,'menu');};
      const notice=async(hasSave,shot)=>{
        if(shot)await png(p,'card-title-'+shot);
        assert.ok(await p.isVisible('#lost'),'returning to the title hid the failed save');
        const words=await p.textContent('#lost');
        assert.match(words,/progress.*not saved/i);
        assert.equal(await p.isVisible('#continue'),hasSave);
        assert.equal(/Continue opens the last saved run/i.test(words),hasSave);
        assert.ok(await p.evaluate(()=>{
          const r=document.getElementById('lost').getBoundingClientRect(),menu=document.getElementById('menu').getBoundingClientRect();
          return r.top>=Math.max(0,menu.top)&&r.bottom<=Math.min(innerHeight,menu.bottom);
        }),'the save notice is clipped');
        assert.deepEqual(await layout(p),[]);
      };
      const pass=async()=>{
        await p.click('#start');
        if(await is(p)==='ask')await p.click('#again');
        await until(p,'play');await p.waitForFunction(()=>window.seen.frame?.level===1&&window.seen.frame.tick>0);
        await walk(p,0,-1,.4);await until(p,'next');
      };
      await p.evaluate(key=>{
        const put=Storage.prototype.setItem;
        Storage.prototype.setItem=function(k,v){
          if(window.full&&k===key)throw new DOMException('Full','QuotaExceededError');
          return put.call(this,k,v);
        };
      },key);
      await pass();const older=await saved();assert.ok(older);
      await back();
      // Both runs reached level 2. Tell the player which one Continue opens.
      await block(true);await pass();await back();
      assert.equal(await saved(),older);await notice(true,'kept');
      await p.setViewportSize({width:480,height:270});await notice(true,'compact');
      await p.setViewportSize(DESK.viewport);
      await p.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
      await notice(true);
      await enter();await pause();await home();await notice(true);assert.equal(await saved(),older);
      await block(true);await pass();
      assert.equal(await saved(),older);assert.match(await p.textContent('#copy'),/storage/);
      await png(p,'card-full');assert.deepEqual(await layout(p),[]);
      await enter();await pause();
      assert.equal(await saved(),older);assert.match(await p.textContent('#copy'),/storage/);
      await block(false);await enter();await pause();
      const newer=await saved();
      assert.ok(newer&&newer!==older,'a pause after freeing space must save level 2 before its first checkpoint');
      assert.doesNotMatch(await p.textContent('#copy'),/storage|last save/);
      // Restart protects a successful save of this level, even before the flag.
      await restart();await pause();
      assert.equal(await saved(),newer);assert.match(await p.textContent('#copy'),/last save is kept/);
      await home();assert.match(await p.textContent('#saved'),/Level 2 of 3/);assert.equal(await p.isVisible('#lost'),false);
      // A prior run saved on the same level is not this run's checkpoint.
      await block(true);await pass();await enter();await pause();await restart();
      assert.equal(await saved(),newer);await block(false);await pause();
      const restarted=await saved();assert.ok(restarted&&restarted!==newer,'restart prevented a retry');
      await home();
      // If space returns at the card, retry on exit even without entering level 2.
      await block(true);await pass();await block(false);await back();
      const title=await saved();assert.ok(title&&title!==restarted,'leaving for the title did not retry');
      await block(true);await pass();await block(false);
      await p.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
      const leaving=await saved();assert.ok(leaving&&leaving!==title,'leaving the page did not retry');
      await back();
      // Another tab replaces the save while this card cannot write.
      await block(true);await pass();
      assert.equal(await saved(),leaving);assert.match(await p.textContent('#copy'),/storage/);
      const q=await visit(c,at);
      await q.evaluate(([k,v])=>localStorage.setItem(k,v),[key,older]);
      await p.waitForFunction(([k,v])=>localStorage.getItem(k)===v,[key,older]);
      await p.bringToFront();await block(false);await enter();await pause();
      assert.equal(await saved(),older);assert.match(await p.textContent('#copy'),/changed/);
      // If there is no run, the notice must not promise a Continue button.
      await home();await q.evaluate(k=>localStorage.removeItem(k),key);
      await p.waitForFunction(()=>document.getElementById('continue').hidden);
      await block(true);await pass();await back();await notice(false,'empty');
      await c.close();
    },
    // The second flag ends the attempt on contact. Continue must return
    // to the live first flag, just as host_tick does in the desktop player.
    async checkpoint(){
      const {project,payload}=levels(wasm,stages=>{
        const cave=stages[1],flag=cave.rows.find(row=>row.role==='checkpoint'),id=cave.rows.length+1;
        cave.rows.push({...flag,id,z:-2});
        cave.rules=[[6,id,0,10,0,0,0]]; // enter this checkpoint -> lose
      });
      const at=name=>path.join(out,'checkpoint.'+name),idle={steps:[{ticks:1}]},plan={levels:[idle,idle,idle]};
      fs.writeFileSync(at('html'),bundle(project));
      const c=await context(DESK),p=await visit(c,at('html'));
      const saved=async()=>Buffer.from(await p.evaluate(()=>localStorage.getItem('parallax.play.Checktrail.save')),'base64');
      await p.keyboard.press('Enter');await until(p,'play');
      await p.waitForFunction(()=>window.seen.frame?.tick>0);
      await walk(p,0,-1,.4);await until(p,'next');
      const entry=await saved();
      await p.keyboard.press('Enter');await until(p,'play');
      await p.waitForFunction(()=>window.seen.frame?.level===2&&window.seen.frame.tick>0);
      assert.ok(await walk(p,0,1.6,.5));
      const live=await saved();assert.ok(!live.equals(entry),'first flag did not save');
      await walk(p,0,-2,.3);await until(p,'lost',5000);
      const after=await saved();
      // These same bytes can be checked with bin/play replay --resume.
      for(const [name,data] of Object.entries({payload,json:JSON.stringify(plan),live,after}))fs.writeFileSync(at(name),data);
      const {report}=replay(initPlay(wasm),payload,plan,{resume:new Uint8Array(live)});
      assert.equal(report.status,'playing');assert.equal(report.level,2);
      await p.reload();await until(p,'menu');assert.ok(await p.isVisible('#continue'));
      const first=await firstPlay(p);
      assert.deepEqual(first,[report.level,report.levels[0].ticks,report.status,report.digest]);
      assert.ok(after.equals(live),'a terminal checkpoint replaced the last playable state');
      await p.waitForFunction(t=>window.seen.frame?.level===2&&window.seen.frame.status==='playing'&&window.seen.frame.tick>t+15,first[1]);
      await png(p,'checkpoint-restored');
      console.log('      Continue at level '+first[0]+' tick '+first[1]+' '+first[2]+' '+first[3]);
      await c.close();
    },
    // The flag is live on tick 1. The loss on tick 12 can share its frame,
    // but must leave exactly the same save as twelve separate frames.
    async checkpointCadence(){
      const {project,payload}=levels(wasm,([edge,cave])=>{
        const flag=cave.rows.find(r=>r.role==='checkpoint'),player=edge.rows.find(r=>r.role==='player');
        edge.rows.push({...flag,id:edge.rows.length+1,x:player.x,z:player.z});
        edge.rules=[[9,0,1,10,0,0,0]]; // lose after one tenth of a second
      });
      const at=path.join(out,'checkpoint-cadence.html'),plan={levels:[{steps:[{ticks:1}]}]};
      fs.writeFileSync(at,bundle(project));
      const {report,saved}=replay(initPlay(wasm),payload,plan,{saveAt:'1-1'});
      assert.deepEqual([report.status,report.levels[0].events.checkpoint],['playing',1]);
      for(const ticks of [1,12]){
        const c=await context(DESK);
        await c.addInitScript(ticks=>{
          const real=window.requestAnimationFrame.bind(window);
          let last=-1,clock=0;
          window.requestAnimationFrame=f=>real(now=>{
            if(last!==now){last=now;clock+=ticks*1000/120;}
            f(clock);
          });
        },ticks);
        const p=await visit(c,at);
        await p.keyboard.press('Enter');await until(p,'lost');
        assert.equal((await frame(p)).tick,12);
        const after=await p.evaluate(()=>localStorage.getItem('parallax.play.Checktrail.save'));
        const first=await firstPlay(p);
        await c.close();
        console.log('      '+ticks+' ticks per frame, resumed '+first.join(' '));
        assert.deepEqual(first,[report.level,report.ticks,report.status,report.digest]);
        assert.ok(Buffer.from(after,'base64').equals(Buffer.from(saved)),'checkpoint bytes differ at '+ticks+' ticks per frame');
      }
    },
    // Three levels with real keys: the cards, the save, a loss and the way back.
    async levels(){
      const {at}=file('trail'),key='parallax.play.Checktrail.save',c=await context(DESK),p=await visit(c,at);
      const text=id=>p.textContent('#'+id),saved=()=>p.evaluate(k=>localStorage.getItem(k),key),facts=()=>p.$$eval('#facts *',n=>n.filter(e=>!e.children.length).map(e=>e.textContent).join(' '));
      const start=async()=>{await p.click('#start');await until(p,'play');};
      await start();const first=await saved();assert.ok(first,'a level start is saved');
      await walk(p,0,-1,.4);await until(p,'next');
      assert.deepEqual([await text('eyebrow'),await text('heading'),await text('copy'),await text('next'),(await text('resume')).trim()],
        ['Level 1 of 3','Forest edge','Out of the woods','Next: Crystal cave','Next level']);
      assert.match(await facts(),/Score 10 Time .* Total 10/);assert.equal(await p.isVisible('#home'),false);assert.equal(await p.isVisible('#again'),false);
      await wait(900);await png(p,'level-card');assert.deepEqual(await layout(p),[]);
      const ahead=await saved();assert.notEqual(ahead,first,'the next level is saved at the card');
      await p.keyboard.press('KeyR');assert.equal(await is(p),'next','R does nothing at the card');
      // Leaving at the card loses nothing.
      await p.keyboard.press('Escape');await until(p,'menu');assert.match(await text('saved'),/Level 2 of 3/);await png(p,'level-title');
      await p.reload();await until(p,'menu');await p.keyboard.press('Enter');await until(p,'play');
      // When a new level loads the last observed frame can still be the title.
      await p.waitForFunction(()=>window.seen.frame?.tick>0,null,{timeout:5000});
      let f=await frame(p);assert.deepEqual([f.level,f.score,f.health],[2,10,3]);assert.equal(await p.$$eval('#hearts svg',n=>n.length),4,'the heart from level 1 came along');
      await p.keyboard.press('Escape');await until(p,'paused');assert.equal(await text('eyebrow'),'Level 2 of 3: Crystal cave');await png(p,'level-paused');
      await p.keyboard.press('Escape');await until(p,'play');
      // Reach the checkpoint, then lose. Continue leads back to it with the time that was left.
      assert.ok(await walk(p,0,1.6,.5));await wait(150);const safe=await saved();
      await p.keyboard.press('Escape');await until(p,'paused');assert.notEqual(await saved(),safe,'a pause saves too');await p.keyboard.press('Escape');
      await until(p,'play');await walk(p,4,2,.3,6000);await until(p,'lost',30000);
      assert.match((await text('resume')).trim(),/^Continue, 0:[012]\d left$/);assert.equal((await text('again')).trim(),'Restart level');assert.equal((await text('home')).trim(),'Main menu');
      await wait(900);await png(p,'level-lost');assert.deepEqual(await layout(p),[]);
      const place=t=>[t.level,t.tick>0,t.me.z<4];
      await p.click('#resume');await until(p,'play');await wait(80);f=await frame(p);assert.deepEqual(place(f),[2,true,true]);assert.equal(f.status,'playing');
      // The level again from its start. The save waits for the next checkpoint.
      await p.keyboard.press('KeyR');await wait(150);const held=await saved();f=await frame(p);assert.ok(f.level===2&&f.tick<60);
      await p.keyboard.press('Escape');await until(p,'paused');assert.match(await text('copy'),/last save is kept/);assert.equal(await saved(),held);
      await p.keyboard.press('Escape');await until(p,'play');
      // A new game asks first. The safe answer goes on.
      await p.keyboard.press('Escape');await p.click('#home');await p.click('#start');await until(p,'ask');await png(p,'level-ask');assert.deepEqual(await layout(p),[]);
      await p.keyboard.press('Enter');await until(p,'play');assert.equal((await wait(80),await frame(p)).level,2);
      await p.keyboard.press('Escape');await p.click('#home');const older=await saved();await p.click('#start');await p.click('#again');await until(p,'play');
      assert.equal((await wait(80),await frame(p)).level,1);assert.equal(await saved(),older,'the older run is kept until level 2');
      // To the end. The points of all levels count, and a finished run leaves no save.
      for(const level of [1,2]){
        // A key that is still down from play does not press the button.
        await walk(p,0,level===1?-1:-4,.3);await p.keyboard.down('Space');await until(p,'next');
        for(let i=0;i<5;i++){await p.keyboard.down('Space');await wait(40);}
        await p.keyboard.up('Space');await wait(150);assert.equal(await is(p),'next','a held key ended the card');
        // The next frame, or the walk sees the level that was just won.
        await p.keyboard.press('Enter');await until(p,'play');await wait(150);
      }
      assert.notEqual(await saved(),older);await wait(100);assert.equal(await text('score'),'35');await png(p,'level-three');
      await walk(p,0,-3,.3);await until(p,'won');assert.equal(await text('heading'),'You reached the top');assert.match(await facts(),/Score 65/);
      assert.match(await text('best'),/^New best 65 \/ 1 win \/ New best time 0:\d\d\.\d$/);await wait(900);await png(p,'level-won');assert.deepEqual(await layout(p),[]);
      assert.equal(await saved(),null);await p.close();await c.close();
      // The card and the lose screen on phones.
      const go={steps:[{ticks:900,z:-100}]},rest=[go,go,go],fall=[go,{steps:[{ticks:110,z:-100},{ticks:300,x:100}]},go];
      const won=file('trail',{replay:{seed:5,levels:rest}},'-won').at,dead=file('trail',{replay:{seed:5,levels:fall}},'-dead').at;
      for(const [shape,size] of [['phone',PHONE],['wide',WIDE],['small',SMALL]]){
        const c=await context(size),p=await visit(c,won),q=await visit(c,dead);
        await p.evaluate(()=>window.parallaxPlay.seek('1-card'));await png(p,'level-card-'+shape);assert.deepEqual(await layout(p),[],shape);
        await q.evaluate(()=>window.parallaxPlay.seek('end'));assert.equal(await is(q),'lost');await png(q,'level-lost-'+shape);assert.deepEqual(await layout(q),[],shape);
        assert.equal(await q.$eval('#resume span',e=>e.getClientRects().length),1,shape+': the button breaks into two lines');
        await c.close();
      }
      // seek with levels gives the numbers of the replay, and says why when it cannot.
      const d=await context({viewport:{width:960,height:540}}),s=await visit(d,won),seek=at=>s.evaluate(at=>window.parallaxPlay.seek(at),at);
      const {report}=replay(initPlay(wasm),file('trail').payload,{seed:5,levels:rest},{trace:60}),shot=async at=>{const r=await seek(at);return [r,(await s.screenshot()).toString('base64')];};
      function state({drawn,...result}){
        assert.deepEqual(Object.keys(drawn).sort(),['calls','full_triangles','triangles']);
        for(const count of Object.values(drawn))assert.ok(Number.isSafeInteger(count)&&count>0);
        assert.ok(drawn.triangles<=drawn.full_triangles);
        return result;
      }
      const end=await seek('end');assert.deepEqual(state(end),{at:'end',level:3,tick:report.levels[2].ticks,status:'won',score:report.score,digest:report.digest});
      const [a,one]=await shot('2-60');assert.deepEqual(state(a),{at:'2-60',level:2,tick:60,status:'playing',score:10,digest:report.levels[1].trace.find(t=>t.tick===60).digest});
      await seek('3-30');await seek('1-card');const [again,two]=await shot('2-60'),far=await difference(one,two);assert.deepEqual(again,a);console.log('      2-60 again: '+far.pixels+' pixels, step '+far.step);
      assert.ok(far.pixels<=20&&far.step<=1);
      for(const [at,why] of [['4-1',/no level 4/],['3-card',/last one/],[60,/LEVEL-TICK/]])await assert.rejects(seek(at),why);
      const t=await visit(d,dead);await assert.rejects(t.evaluate(()=>window.parallaxPlay.seek('3-1')),/is lost in level 2 at tick \d+ and never reaches level 3/);
      await d.close();
    },
    async held(){
      const c=await context({...DESK,hasTouch:true});
      await c.addInitScript(()=>{
        const Real=WebAssembly.Instance;
        window.got={ticks:0,buttons:0,moved:0};
        WebAssembly.Instance=function(module){
          const e=new Real(module).exports;
          return {exports:{...e,px_tick:(s,x,z,b)=>{const g=window.got;g.ticks++;g.buttons|=b;g.moved|=x|z;return e.px_tick(s,x,z,b);}}};
        };
        window.pad={connected:true,axes:[0,0,0,0],buttons:Array.from({length:17},()=>({pressed:false,value:0}))};
        window.reads=0;navigator.getGamepads=()=>{window.reads++;return [window.pad];};
      });
      const at=file('waves').at,fresh=p=>p.evaluate(()=>{const g=window.got;window.got={ticks:0,buttons:0,moved:0};return g;});
      const over=p=>p.waitForFunction(()=>['won','lost'].includes(document.body.dataset.mode),null,{timeout:60000});
      const key=code=>({down:p=>p.keyboard.down(code),up:p=>p.keyboard.up(code),again:p=>p.keyboard.down(code)});
      const point=async(p,id)=>{await (await p.$(id)).waitForElementState('stable');const b=await p.locator(id).boundingBox();return [b.x+b.width/2,b.y+b.height/2];};
      const finger=(p,type,points)=>p.touch.send('Input.dispatchTouchEvent',{type,touchPoints:points});
      const button=n=>({down:p=>pad(p,n,true),up:p=>pad(p,n,false)});
      const ways={
        Space:key('Space'),Enter:key('Enter'),A:button(0),
        click:{down:async(p,id)=>{await p.mouse.move(...await point(p,id));await p.mouse.down();},up:p=>p.mouse.up()},
        touch:{down:async(p,id)=>{const [x,y]=await point(p,id);await finger(p,'touchStart',[{x,y,id:1}]);},up:p=>finger(p,'touchEnd',[])}
      };
      for(const [name,way] of Object.entries(ways)){
        const p=await visit(c,at);p.touch=await c.newCDPSession(p);
        await p.evaluate(()=>window.dispatchEvent(new Event('gamepadconnected')));
        // Close the screen, keep holding where that is possible, and look.
        const close=async(id,screen)=>{
          const what=name+' on '+screen,also=['KeyD','ShiftLeft','KeyE'];
          for(const k of also)await p.keyboard.down(k);
          await fresh(p);await way.down(p,id);await wait(60);
          const held=await is(p)==='play';if(!held)await way.up(p);
          await until(p,'play',2000).catch(()=>assert.fail(what+' does not start the game'));
          for(let i=0;i<6;i++){for(const k of also)await p.keyboard.down(k);if(way.again&&name==='Enter')await way.again(p);await wait(50);}
          // Shader compilation or compositor contention can delay the first
          // frame. Keep the keys down for at least 21 actual simulation ticks.
          await p.waitForFunction(()=>window.got.ticks>20,null,{timeout:5000});
          const g=await fresh(p);assert.ok(g.ticks>20,what+' runs');assert.equal(g.buttons,0,what+' reaches the game as buttons '+g.buttons);assert.equal(g.moved,0,what+': a key held in the menu moves the hero');
          if(held)await way.up(p);for(const k of also)await p.keyboard.up(k);await wait(60);
          assert.equal((await fresh(p)).buttons,0,what+': the release counts as a press');
          // The next press counts.
          const next=name==='A'?button(0):name==='click'?{down:p=>p.mouse.move(900,200).then(()=>p.mouse.down()),up:p=>p.mouse.up()}:key('Space');
          await next.down(p);await wait(80);await next.up(p);await p.keyboard.down('KeyD');await wait(60);await p.keyboard.up('KeyD');
          const h=await fresh(p);assert.ok(h.buttons>0,what+': the next press is lost');assert.ok(h.moved,what+': the next step is lost');
        };
        await close('#start','the title');
        await p.keyboard.press('Escape');assert.equal(await is(p),'paused');await close('#resume','pause');
        // And the other way round: what was held in the game presses no button.
        if(way.again||name==='A')await way.down(p);
        await over(p);
        for(let i=0;i<6;i++){if(way.again)await way.again(p);await wait(50);}
        if(way.again||name==='A')await way.up(p);
        await wait(80);assert.ok(['won','lost'].includes(await is(p)),name+' held at the end skips the result');
        await close('#resume','Play again');
        if(name==='A'){
          // B resumes a paused game and is also the dash.
          await button(9).down(p);await wait(60);await button(9).up(p);assert.equal(await is(p),'paused');await fresh(p);
          await button(1).down(p);await until(p,'play',2000);await wait(200);assert.equal((await fresh(p)).buttons,0,'B on pause');
          await button(1).up(p);await wait(60);await button(1).down(p);await wait(80);assert.ok((await fresh(p)).buttons>0,'B again');await button(1).up(p);
        }
        await p.close();
      }
      // After one touch the stick's zone covers the left half. A mouse attacks there too.
      const p=await visit(c,at);await p.tap('#start');await until(p,'play');assert.equal(await p.isVisible('#zone'),true);
      await wait(200);await fresh(p);await p.mouse.move(200,420);await p.mouse.down();await wait(120);await p.mouse.up();
      assert.ok((await fresh(p)).buttons&2,'the mouse is lost under the touch zone');
      await c.close();
    },
    // A real purchase across a level boundary, including a loaded level start.
    async inventory(){
      const {project}=levels(wasm,([first,second,third])=>{
        first.rules.push([1,0,0,35,0,2,0],[1,0,0,37,0,9999,0],[1,0,0,38,0,1,0]);
        first.texts[37]='Pearls';first.texts[39]='Sun stones';first.texts[40]='Waves';
        // A supplies the price, B is the ticket. C and D just come along.
        second.rules=[[18,0,2,36,0,1,0]];
        second.texts[37]='Pearls';second.texts[38]='<b>ticket';second.texts[39]='Sun stones';
        // Rule-only win with no objective text or item rules. A has run
        // out, so only the three carried items should remain on the HUD.
        third.texts[1]='';third.settings.win=0;third.settings.target_score=0;
        third.rules=[[2,0,3,9,0,0,0]];
      });
      const counts=p=>p.$$eval('#inventory > span',nodes=>nodes.map(e=>[e.dataset.slot,e.firstElementChild.textContent,e.lastElementChild.textContent,e.classList.contains('empty')]));
      const before=[['A','Pearls','2',false],['C','Sun stones','9999',false],['D','Waves','1',false]];
      const after=[['A','Pearls','0',true],['B','<b>ticket','1',false],['C','Sun stones','9999',false],['D','D','1',false]];
      const carried=[['B','B','1',false],['C','C','9999',false],['D','D','1',false]];
      const at=path.join(out,'inventory.html');
      fs.writeFileSync(at,bundle(project));
      const c=await context(DESK),p=await visit(c,at);
      try{
        await p.click('#start');await until(p,'play');
        await p.waitForFunction(()=>document.querySelector('#inventory b')?.textContent==='2');
        assert.deepEqual(await counts(p),before);
        await walk(p,0,-1,.4);await until(p,'next');
        await p.keyboard.press('Enter');await until(p,'play');
        for(const reload of [false,true]){
          if(reload){
            await p.reload();await until(p,'menu');await p.click('#continue');await until(p,'play');
          }
          await p.waitForFunction(()=>document.querySelector('[data-slot=B] b')?.textContent==='1',null,{timeout:5000});
          assert.deepEqual(await counts(p),after);
          assert.deepEqual(await layout(p),[]);
        }
        await png(p,'inventory-resumed');
      }finally{await c.close();}
      const go={steps:[{ticks:900,z:-100}]};
      const replay=path.join(out,'inventory-replay.html');
      fs.writeFileSync(replay,bundle({...project,replay:{seed:5,levels:[go,go,go]}}));
      for(const [name,shape] of [['small',SMALL],['wide',WIDE]]){
        const c=await context(shape),p=await visit(c,replay);
        try{
          for(const [tick,want] of [['2-60',after],['3-1',carried],['1-60',before]]){
            await p.evaluate(t=>window.parallaxPlay.seek(t),tick);
            await png(p,'inventory-'+name+'-'+tick);
            assert.deepEqual(await counts(p),want);
            assert.ok(await p.isVisible('#inventory'));
            if(tick==='3-1')assert.equal(await p.textContent('#goal'),'');
            assert.deepEqual(await layout(p),[],name+' '+tick);
            assert.ok(await p.$$eval('#inventory,#inventory *',nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1)),name+' clips the inventory');
          }
        }finally{await c.close();}
      }
    },
    // A waiting trade owns the hint only until funded. A backward seek
    // restores the unmet price.
    async shortage(){
      const {project}=levels(wasm,([first,second])=>{
        const zone=first.rows.length+1;
        first.rows.push({id:zone,role:'zone',model:'tree',x:0,z:6,height:1,yaw:0});
        first.texts[2]='Visit the hut';first.texts[37]='Pearls';
        first.rules.push([1,0,0,35,0,1,0],[18,zone,2,36,0,1,0],[9,0,10,35,0,1,0]);
        const waiting=second.rows.length+1;
        second.rows.push({id:waiting,role:'zone',model:'tree',x:0,z:6,height:1,yaw:0});
        second.texts[6]='The bell rings';
        second.rules=[[18,waiting,2,36,0,1,0],[1,0,0,5,0,0,6]];
      });
      const go={steps:[{ticks:900,z:-100}]},begin={steps:[{ticks:150},...go.steps]};
      const replay={seed:1,levels:[begin,go,go]},at=path.join(out,'trade-replay.html');
      fs.writeFileSync(at,bundle({...project,replay}));
      const c=await context(DESK),p=await visit(c,at);
      try{
        for(const [tick,tip,n] of [[119,'Pearls · need 1 more','1'],[120,'Visit the hut','2'],[121,'Visit the hut','0'],[119,'Pearls · need 1 more','1']]){
          await p.evaluate(t=>window.parallaxPlay.seek('1-'+t),tick);
          assert.equal(await p.textContent('#toast'),tip);
          assert.equal(await p.textContent('[data-slot=A] b'),n);
          assert.ok(await p.$eval('#toast',e=>e.classList.contains('show')));
          await png(p,'trade-'+tick);
        }
        // The second shop is also out of reach. Let the author's message finish first.
        await p.evaluate(()=>window.parallaxPlay.seek('2-1'));
        assert.equal(await p.textContent('#toast'),'The bell rings');
      }finally{await c.close();}
    },
    // A score target can remain active while an exit is still to be reached.
    async tally(){
      for(const [tag,shape] of [['small',SMALL],['landscape',WIDE],['desktop',DESK]]){
        const c=await context(shape),p=await visit(c,file('storm').at);
        try{
          await p.keyboard.press('Enter');await until(p,'play');
          // Exercise the actual score row at its smallest useful width.
          await p.evaluate(async()=>{
            const {UI}=await import('px/play/ui.js'),real=UI.prototype.update;
            document.getElementById('objective').style.width='150px';
            document.getElementById('progress').classList.add('many');
            window.testScore=[5,4];
            UI.prototype.update=function(view){
              const [score,target]=window.testScore;
              this.game.score=score;
              this.bars[0][2]=()=>target;
              return real.call(this,view);
            };
          });
          for(const [have,need,want] of [[5,4,'5 / 4'],[2147483646,1000000,'2,147,483,646 / 1,000,000']]){
            await p.evaluate(pair=>{window.testScore=pair;},[have,need]);
            await p.waitForFunction(n=>document.getElementById('tally0').textContent===n,want,{timeout:3000});
            assert.ok(await p.evaluate(()=>{
              const row=document.getElementById('row0'),bar=document.getElementById('bar0');
              return row.classList.contains('done')&&bar.style.transform==='scaleX(1)'&&
                row.scrollWidth<=row.clientWidth&&row.scrollHeight<=row.clientHeight;
            }),tag+' '+want);
          }
        }finally{await c.close();}
      }
    },
    // Every goal, the keys and the streak are on the screen.
    async hud(){
      // A game without points shows no score, during play and on the last card.
      {
        const c=await context(DESK),p=await visit(c,file('stroll').at);
        await p.keyboard.press('Enter');await until(p,'play');await wait(300);assert.equal(await p.isVisible('#figures'),false);await png(p,'no-points');
        await walk(p,0,-2,.3);await until(p,'won');assert.equal((await p.$$eval('#facts dt',n=>n.map(e=>e.textContent))).join(),'Elapsed');
        assert.match(await p.textContent('#best'),/^1 win \/ New best time 0:\d\d\.\d$/);await wait(700);await png(p,'no-points-won');await c.close();
      }
      for(const [tag,shape] of [['desktop',DESK],['phone',PHONE],['phone-wide',WIDE],['phone-small',SMALL]]){
        const c=await context(shape),p=await visit(c,file('rich').at);
        await p.keyboard.press('Enter');await until(p,'play');await wait(400);
        const rows=await p.evaluate(()=>[...document.querySelectorAll('#progress div')].filter(e=>e.offsetHeight).map(e=>e.innerText.replace(/\s+/g,' ')));
        assert.equal(rows.length,2,rows.join());assert.match(rows[0],/^Collected 0 \/ \d+$/);assert.match(rows[1],/^Defeated 0 \/ \d+$/);
        assert.equal(await p.isVisible('#key'),false);
        // The rules own these numbers, so show what they would send.
        await p.evaluate(async()=>{
          const {UI}=await import('px/play/ui.js'),real=UI.prototype.update;
          UI.prototype.update=function(view){
            const g=this.game;for(const [k,v] of [['keys',2],['streak',3],['shield',700],['haste',500],['collected',g.total],['defeated',1]])Object.defineProperty(g,k,{value:v,writable:true,configurable:true});
            return real.call(this,view);
          };
        });
        await wait(200);assert.equal((await p.textContent('#carried')).trim(),'2');assert.equal(await p.isVisible('#key'),true);
        assert.equal(await p.textContent('#combo'),'×3');assert.equal(await p.isVisible('#combo'),true);
        assert.match(await p.textContent('#row1'),/1 \/ \d+/);assert.equal(await p.evaluate(()=>document.getElementById('row0').className),'done');
        assert.deepEqual(await layout(p),[],tag);await png(p,'hud-'+tag);await c.close();
      }
    },
    async sound(){
      // Sound that was off on an earlier visit comes on in the middle of a game,
      // with its music. A hidden page is silent.
      const d=await context(DESK),m=await visit(d,file('meadow').at);
      await m.evaluate(()=>localStorage.setItem('parallax.play.Checkmeadow.profile','{"best":0,"wins":0,"bestTime":0,"muted":true}'));await m.reload();await until(m,'menu');
      await m.evaluate(()=>{
        const real=AudioNode.prototype.connect;window.meter=null;
        AudioNode.prototype.connect=function(to,...more){
          // The limiter takes the place of its stand-in once it is loaded.
          if(to===this.context.destination){if(!window.meter){window.meter=this.context.createAnalyser();window.meter.fftSize=32768;}real.call(this,window.meter);}
          return real.call(this,to,...more);
        };
        window.loud=()=>{const d=new Float32Array(32768);window.meter?.getFloatTimeDomainData(d);return Math.sqrt(d.reduce((s,v)=>s+v*v,0)/d.length);};
      });
      await m.keyboard.press('Enter');await wait(400);assert.equal(await m.evaluate(()=>window.seen.sounds),0,'muted means silent');
      await m.keyboard.press('KeyM');let loud=0;
      for(let i=0;i<20;i++){await wait(400);loud=Math.max(loud,await m.evaluate(()=>window.loud()));}
      assert.ok(loud>.008,'no music after the sound comes on: '+loud);
      const state=()=>m.evaluate(()=>window.seen.audio.state),hide=on=>m.evaluate(on=>{Object.defineProperty(document,'hidden',{value:on,configurable:true});document.dispatchEvent(new Event('visibilitychange'));},on);
      await hide(true);await wait(150);assert.equal(await state(),'suspended','a hidden page plays on');assert.equal(await is(m),'paused');
      await hide(false);await wait(150);assert.equal(await state(),'running');await d.close();
      const c=await context(DESK),p=await visit(c,file('meadow').at);
      await p.keyboard.press('Enter');await wait(300);
      const levels=await p.evaluate(async()=>{
        const {Sound}=await import('px/play/sound.js'),real=AudioNode.prototype.connect,sleep=ms=>new Promise(done=>setTimeout(done,ms));
        let meter;
        AudioNode.prototype.connect=function(to,...more){
          if(to===this.context.destination){if(!meter||meter.context!==this.context){meter=this.context.createAnalyser();meter.fftSize=32768;}real.call(this,meter);}
          return real.call(this,to,...more);
        };
        const read=()=>{const d=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(d);let peak=0,sum=0;for(const v of d){peak=Math.max(peak,Math.abs(v));sum+=v*v;}return {peak:+peak.toFixed(3),rms:+Math.sqrt(sum/d.length).toFixed(4)};};
        const result={cues:{},moods:{}};
        const cues=new Sound({music:0,tempo:100});cues.unlock();await sleep(250);
        for(let code=1;code<=21;code++){await sleep(750);cues.cue(code);await sleep(420);result.cues[code]=read();}
        cues.cue(3);cues.cue(4);cues.cue(6);cues.cue(11);await sleep(300);result.busy=read();cues.dispose();
        for(let music=1;music<=5;music++){
          meter=null;const s=new Sound({music,tempo:100});s.screen(1,false);s.unlock();await sleep(150);
          let peak=0,rms=0;
          for(let i=0;i<360;i++){s.pump();await sleep(25);if(i%24===23&&i>150){const r=read();peak=Math.max(peak,r.peak);rms=Math.max(rms,r.rms);}}
          result.moods[music]={peak,rms};s.dispose();
        }
        AudioNode.prototype.connect=real;return result;
      });
      fs.writeFileSync(path.join(out,'sound.json'),JSON.stringify(levels,null,1));
      for(const [code,{peak}] of Object.entries(levels.cues))assert.ok(peak>.015&&peak<.98,'cue '+code+' peaks at '+peak);
      for(const [mood,{peak,rms}] of Object.entries(levels.moods))assert.ok(rms>.008&&peak<.9,'mood '+mood+' '+rms+' '+peak);
      assert.ok(levels.busy.peak<1,'busy moments clip at '+levels.busy.peak);
      await c.close();
    },
    // Mouse, finger and right stick for a camera that the player turns.
    async gaze(){
      // Load the actual input module without a running game. Removing its HUD
      // while the UI is still observing layout sends callbacks to detached nodes.
      const at=path.join(out,'gaze.html');
      const boot='<script type="module">import "px/play/main.js"</script>';
      const source=bundle({});
      assert.ok(source.includes(boot));
      fs.writeFileSync(at,source.replace(boot,''));
      for(const shape of ['desk','phone']){
        const c=await context(shape==='desk'?DESK:PHONE),p=await c.newPage();
        p.on('pageerror',e=>faults.push(e.message));
        await p.goto(pathToFileURL(at).href);
        await p.evaluate(async()=>{
          const {Input}=await import('px/play/input.js');
          // An own input on an empty page, so that only it answers.
          document.body.innerHTML='<canvas id="v" style="position:fixed;inset:0;width:100%;height:100%"></canvas><div id="z" style="position:fixed;left:0;top:18%;width:52%;bottom:0"></div><div id="s"><i></i></div>'+
            ['jump','dash','act'].map((n,i)=>'<button id="'+n+'" style="position:fixed;right:'+(10+i*90)+'px;bottom:10px;width:70px;height:70px"></button>').join('');
          const $=id=>document.getElementById(id);window.mode='play';window.away=0;
          if(innerWidth>600)$('z').remove();
          const settings={control:0,camera:3,jump:20,dash_speed:180,attack:2,camera_yaw:0};
          window.i=new Input(settings,{mode:()=>window.mode,pause(){},restart(){},mute(){},accept(){},back(){},move(){},away(){if(window.mode==='play'){window.mode='paused';window.away++;window.i.clear();window.i.turns=false;}},
            surface:$('v'),zone:$('z')??document.createElement('div'),stick:$('s'),buttons:{jump:$('jump'),dash:$('dash'),action:$('act')}});
          window.look=()=>{const {x,z,held,tapped}=window.i.poll(),g={...window.i.look(),move:[x,z],held,tapped,locked:window.i.locked};window.i.tapped=0;return g;};
        });
        // Chrome hands out moves once per frame, so let one pass before reading.
        const look=()=>p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(window.look()))))),turns=on=>p.evaluate(on=>{window.i.turns=on;},on),quiet=g=>assert.deepEqual([g.dx,g.dy,g.x,g.y],[0,0,0,0]);
        if(shape==='phone'){
          const touch=await c.newCDPSession(p),send=(type,...at)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:at.map(([x,y,id])=>({x,y,id}))});
          // Another camera: the right half does nothing.
          await send('touchStart',[300,300,1]);await send('touchMove',[340,310,1]);quiet(await look());await send('touchEnd');
          await turns(true);
          // The stick on the left and the camera on the right, together.
          await send('touchStart',[90,700,1]);await send('touchMove',[140,700,1]);
          await send('touchStart',[140,700,1],[300,300,2]);await send('touchMove',[140,700,1],[330,280,2]);await send('touchMove',[140,700,1],[345,270,2]);
          let g=await look();assert.deepEqual([g.dx,g.dy],[135,-90],"a thumb counts three times");assert.ok(g.move[0]>90,'the stick lets go: '+g.move);
          assert.equal(g.tapped|g.held,0,'a drag acts');quiet(await look());
          await send('touchMove',[150,700,1]);g=await look();quiet(g);assert.ok(g.move[0]>90);
          await send('touchEnd');
          // A finger on a button stays with the button.
          const {height,width}=PHONE.viewport,at=[width-45,height-45,3];
          await send('touchStart',at);await send('touchMove',[at[0]-30,at[1]-30,3]);g=await look();quiet(g);assert.equal(g.held&4,4);await send('touchEnd');
          // A tap on the picture is no attack on a phone.
          await send('touchStart',[300,300,4]);await send('touchEnd');assert.equal((await look()).tapped,0);
          assert.equal(await p.evaluate(()=>document.pointerLockElement),null);
        }else{
          const [x,y]=[640,360];
          // Another camera: a click acts at once, moving does nothing.
          await p.mouse.move(x,y);await p.mouse.down();let g=await look();assert.deepEqual([g.tapped,g.held],[2,2]);await p.mouse.up();await p.mouse.move(x+50,y);quiet(await look());
          // A page that may not capture the mouse: a drag looks, a short click acts.
          await p.evaluate(()=>{const v=document.getElementById('v');window.real=v.requestPointerLock;v.requestPointerLock=()=>{setTimeout(()=>document.dispatchEvent(new Event('pointerlockerror')),200);return Promise.reject(new DOMException('no','NotAllowedError'));};});
          await turns(true);await wait(250);await p.mouse.move(x,y);await look();
          await p.mouse.down();await p.mouse.move(x+20,y+4);await p.mouse.move(x+60,y-10);g=await look();assert.deepEqual([g.dx,g.dy,g.tapped,g.held],[60,-10,0,0]);
          await p.mouse.up();await wait(60);assert.equal((await look()).tapped,0,'the end of a drag acts');
          await p.mouse.down();await p.mouse.up();assert.equal((await look()).tapped,0);await wait(250);assert.equal((await look()).tapped,2,'a short click is lost');
          // With capture: the click that takes the mouse does nothing else, the next acts at once.
          await turns(false);await p.evaluate(()=>{document.getElementById('v').requestPointerLock=window.real;});await turns(true);await wait(100);
          await p.evaluate(()=>document.exitPointerLock());await wait(100);
          await p.evaluate(()=>{window.mode='play';window.away=0;});await wait(1500);await turns(true);await wait(200);
          if(!(await look()).locked){await p.mouse.down();await p.mouse.up();await wait(200);}
          g=await look();assert.equal(g.locked,true,'the mouse is not captured');assert.equal(g.tapped,0,'the click that captures acts');
          await p.mouse.move(x+30,y+5);await p.mouse.move(x+70,y+25);g=await look();assert.ok(Math.abs(g.dx)+Math.abs(g.dy)>0,'a captured mouse turns nothing');quiet(await look());
          await p.mouse.down();g=await look();assert.deepEqual([g.tapped,g.held],[2,2]);await p.mouse.up();
          // Losing it pauses once, and the Escape behind it does not resume.
          await p.evaluate(()=>{window.pauses=0;window.i.hooks.pause=()=>window.pauses++;document.exitPointerLock();});await wait(60);await p.keyboard.press('Escape');
          assert.deepEqual(await p.evaluate(()=>[window.mode,window.away,window.pauses]),['paused',1,0]);
          await wait(250);await p.keyboard.press('Escape');assert.equal(await p.evaluate(()=>window.pauses),1);
          // A menu lets the mouse go and that is no pause.
          await p.evaluate(()=>{window.mode='play';window.away=0;});await wait(1500);await turns(true);await p.mouse.down();await p.mouse.up();await wait(200);assert.equal((await look()).locked,true);
          await turns(false);await wait(100);g=await look();assert.equal(g.locked,false);assert.equal(await p.evaluate(()=>window.away),0);
          // The right stick, with its dead zone.
          await p.evaluate(()=>{window.pad={connected:true,axes:[0,0,.1,-.7],buttons:Array.from({length:17},()=>({pressed:false}))};navigator.getGamepads=()=>[window.pad];window.dispatchEvent(new Event('gamepadconnected'));});
          quiet(await look());await turns(true);g=await look();assert.deepEqual([g.x,g.y],[0,-.7]);assert.deepEqual(g.move,[0,0]);
        }
        await c.close();
      }
    },
    // A whole game behind the player: the page, the rules and the picture together.
    async behind(){
      const eye=async p=>{return (await frame(p)).yaw;},gap=(a,b)=>Math.atan2(Math.sin(a-b),Math.cos(a-b));
      const locked=p=>p.evaluate(()=>!!document.pointerLockElement);
      {
        const c=await context(DESK),p=await visit(c,file('behind').at);
        await p.click('#how');await png(p,'how');assert.match(await p.textContent('#keys'),/Mouse/);await p.keyboard.press('Escape');
        await p.mouse.move(640,360);await p.click('#start');await until(p,'play');await wait(500);
        assert.equal(await locked(p),true,'Play does not take the mouse');await png(p,'start');
        const from=await eye(p),at=(await frame(p)).me;
        await p.mouse.move(640,400);for(let i=1;i<=12;i++){await p.mouse.move(640+i*25,400);await wait(20);}
        await wait(200);const now=await eye(p);assert.ok(gap(now,from)<-.3,'the mouse to the right turns '+gap(now,from));await png(p,'turned');
        // Forward is where the camera looks.
        await p.keyboard.down('KeyW');await wait(700);await p.keyboard.up('KeyW');await wait(60);
        const me=(await frame(p)).me,way=Math.atan2(at.x-me.x,at.z-me.z);
        assert.ok(Math.hypot(me.x-at.x,me.z-at.z)>1.5,'W does not walk');assert.ok(Math.abs(gap(way,now))<.12,'W walks '+gap(way,now)+' off');
        // Without the mouse the game waits, and its menu has a pointer.
        await p.evaluate(()=>document.exitPointerLock());await until(p,'paused');assert.equal(await locked(p),false);await wait(1500);
        const held=await eye(p);await p.mouse.move(300,300);await p.mouse.move(500,300);await wait(100);assert.ok(Math.abs(gap(await eye(p),held))<1e-6,'the pause turns the camera');
        await p.click('#resume');await until(p,'play');await wait(300);assert.equal(await locked(p),true,'going on does not take the mouse');
        assert.ok(Math.abs(gap(await eye(p),held))<.02,'going on looks elsewhere');
        await p.keyboard.press('KeyP');await until(p,'paused');await wait(100);assert.equal(await locked(p),false,'the menu keeps the mouse');
        await c.close();
      }
      {
        const c=await context(PHONE),p=await visit(c,file('behind').at),touch=await c.newCDPSession(p);
        const send=(type,...at)=>touch.send('Input.dispatchTouchEvent',{type,touchPoints:at.map(([x,y,id])=>({x,y,id}))});
        await p.tap('#how');await png(p,'phone-how');assert.match(await p.textContent('#keys'),/Right side/);assert.deepEqual(await layout(p),[]);await p.tap('#resume');
        await until(p,'play');await wait(400);assert.equal(await locked(p),false);
        const from=await eye(p),at=(await frame(p)).me;
        await send('touchStart',[90,700,1]);await send('touchMove',[90,640,1]);await send('touchStart',[90,640,1],[250,350,2]);
        for(let i=1;i<=10;i++){await send('touchMove',[90,640,1],[250+i*12,350,2]);await wait(30);}
        await wait(100);await png(p,'phone');const now=await eye(p),me=(await frame(p)).me;await send('touchEnd');
        assert.ok(gap(now,from)<-.2,'the finger to the right turns '+gap(now,from));assert.ok(Math.hypot(me.x-at.x,me.z-at.z)>.8,'the stick stops while the camera turns');
        await c.close();
      }
    },
    // First person: the held button shoots along the look, and nothing aims by itself.
    async eyes(){
      const c=await context(DESK),p=await visit(c,file('eyes').at),b=await p.locator('#start').boundingBox(),at=[b.x+b.width/2,b.y+b.height/2];
      await p.mouse.click(...at);await until(p,'play');await wait(1300);
      assert.equal(await p.isVisible('#aim'),true);
      // Up into the sky first: no hit. Then down again to the ghost straight ahead.
      await p.mouse.move(at[0],at[1]-220);await p.mouse.down();await wait(900);assert.equal((await frame(p)).score,0,'a shot into the sky hits');
      await p.mouse.move(at[0],at[1]);await wait(1800);await p.mouse.up();await png(p,'eyes');
      assert.ok((await frame(p)).score>0,'a shot at the ghost ahead misses');
      await c.close();
    },
    // Sound files, rendered without a device. A file with one constant value
    // shows the volume of every moment as a number.
    async volumes(){
      const c=await context(DESK),p=await visit(c,file('meadow').at),kept=()=>p.evaluate(()=>localStorage.getItem('parallax.play.volumes'));
      const rows=()=>p.$$eval('#mix label',list=>list.map(l=>l.innerText.replace(/\s+/g,' ').trim())),values=()=>p.$$eval('#mix output',list=>list.map(o=>o.textContent));
      await p.keyboard.press('Enter');await until(p,'play');await wait(300);await p.keyboard.press('Escape');await until(p,'paused');
      assert.deepEqual(await rows(),['Music 100','Effects 100']);assert.equal(await kept(),null);assert.deepEqual(await layout(p),[]);
      // Up from Resume is the last volume. Left and right turn it, up and down leave it.
      await p.keyboard.press('ArrowUp');for(let i=0;i<3;i++)await p.keyboard.press('ArrowLeft');
      assert.deepEqual(await values(),['100','70']);await p.keyboard.press('ArrowRight');
      await p.keyboard.press('ArrowUp');for(let i=0;i<12;i++)await p.keyboard.press('ArrowLeft');
      assert.deepEqual(await values(),['0','80']);assert.equal(await kept(),'0 8 10 10');await png(p,'volumes');
      await p.keyboard.press('ArrowDown');await p.keyboard.press('ArrowDown');await p.keyboard.press('Enter');assert.equal(await is(p),'play');
      const at=await visit(c,file('meadow').at);await at.keyboard.press('Enter');await until(at,'play');await wait(300);await at.keyboard.press('Escape');await until(at,'paused');
      assert.deepEqual(await at.$$eval('#mix output',list=>list.map(o=>o.textContent)),['0','80']);
      await at.locator('#mix input').first().fill('5');assert.equal(await at.evaluate(()=>localStorage.getItem('parallax.play.volumes')),'5 8 10 10');await c.close();
    },

    async files(){
      const c=await context(DESK),p=await visit(c,file('meadow').at);
      const got=await p.evaluate(async()=>{
        const {Mixer}=await import('px/play/mixer.js'),RATE=48000;
        const wav=(rate,channels,seconds,f)=>{
          const n=Math.round(rate*seconds),b=new ArrayBuffer(44+2*channels*n),v=new DataView(b),text=(i,t)=>[...t].forEach((x,k)=>v.setUint8(i+k,x.charCodeAt(0)));
          text(0,'RIFF');v.setUint32(4,36+2*channels*n,true);text(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,channels,true);
          v.setUint32(24,rate,true);v.setUint32(28,2*channels*rate,true);v.setUint16(32,2*channels,true);v.setUint16(34,16,true);text(36,'data');v.setUint32(40,2*channels*n,true);
          for(let i=0;i<n;i++)for(let k=0;k<channels;k++)v.setInt16(44+2*(channels*i+k),Math.round(32767*f(i/rate,k)),true);
          return b;
        };
        // `plan` is a list of [second, what happens then]. The mixer runs 60 times a second.
        const render=async(seconds,files,plan)=>{
          const c=new OfflineAudioContext(2,RATE*seconds,RATE),m=new Mixer(c,c.destination,c.destination,files.map(f=>({type:'audio/wav',volume:100,...f})),
            async uri=>new Response(files.find(f=>f.uri===uri).data));
          const settle=async()=>{while(m.waiting.size)await Promise.all([...m.waiting]);};
          await settle();plan=[...plan];
          for(let i=0;i<seconds*60;i++)c.suspend(i/60).then(async()=>{
            while(plan.length&&plan[0][0]<=i/60+1e-6)plan.shift()[1](m,c.currentTime);
            m.pump(c.currentTime);await settle();c.resume();
          });
          const b=await c.startRendering(),[l,r]=[b.getChannelData(0),b.getChannelData(1)];
          return {l,r,m,at:(...times)=>times.map(t=>[l,r].map(d=>+d[Math.round(t*RATE)].toFixed(4)))};
        };
        const row=(id,kind,seconds,data,more={})=>({id,kind,seconds,data,uri:'f'+id,...more}),flat=(v,s,rate=24000)=>wav(rate,1,s,()=>v);
        const none=m=>m.screen(1,false,0),out={};
        out.place=(await render(2,[row(1,'effect',1,flat(.8,1),{volume:50}),row(2,'effect',1,wav(44100,2,1,(t,k)=>k?-.4:.8))],
          [[0,none],[.1,(m,t)=>{m.play(1,{pan:.5,metres:22},t);}],[1.2,(m,t)=>{m.play(2,{pan:-.25},t);}]])).at(.05,.15,1.05,1.15,1.5);
        // A file that rises from 0 to 1 tells where it is.
        out.held=(await render(4,[row(1,'effect',2,wav(24000,1,2,t=>t/2)),row(2,'effect',.5,flat(.5,.5))],
          [[0,none],[0,(m,t)=>{m.play(1,{},t);}],[.5,(m,t)=>m.screen(.32,true,t)],[1.5,(m,t)=>m.screen(1,false,t)]])).at(.45,.6,1.4,2,2.9,3.2).map(v=>v[0]);
        out.loop=(await render(3,[row(1,'effect',.5,wav(24000,1,.5,t=>.2+t))],
          [[0,none],...Array.from({length:120},(_,i)=>[i/60,(m,t)=>m.repeat([0,1,1],()=>({pan:0,metres:i<60?0:22,dull:0}),t)]),[2,(m,t)=>m.repeat([0,0,0],null,t)]])).at(.25,.75,.99,1.25,1.75,2.1).map(v=>v[0]);
        // The same loop, looked at where its end meets its start: a steady tone stays steady.
        const seam=await render(3,[row(1,'effect',.5,wav(44100,1,.5,t=>.8*Math.sin(2*Math.PI*440*t)))],[[0,none],[0,(m,t)=>m.repeat([0,1,0],null,t)],[.1,(m,t)=>m.repeat([0,1,0],null,t)]]);
        let first=seam.l.findIndex(v=>v!==0),wrong=0;
        for(let i=first+4800;i<seam.l.length;i++)wrong=Math.max(wrong,Math.abs(seam.l[i]-2*Math.cos(2*Math.PI*440/RATE)*seam.l[i-1]+seam.l[i-2]));
        out.seam=+(20*Math.log10(Math.max(wrong,1e-9))).toFixed(1);
        out.music=(await render(9,[row(1,'music',2,flat(.4,2)),row(2,'music',2,flat(.8,2))],
          [[0,none],[0,m=>m.music(1,null)],[3,m=>m.music(2,null)],[6,m=>m.screen(.32,true,m.context.currentTime)]])).at(2,3.767,5,8).map(v=>v[0]);
        // A wall takes 8 dB of a low tone and nearly all of a high one.
        out.wall=[];
        for(const hz of [200,6000]){
          const got=await render(1.2,[row(1,'effect',1,wav(48000,1,1,t=>.5*Math.sin(2*Math.PI*hz*t)))],[[0,none],[0,(m,t)=>m.play(1,{metres:0,dull:0,at:[0,0,0]},t)],[.4,(m,t)=>m.follow(()=>({pan:0,metres:0,dull:1}),t)]]);
          const level=t=>Math.sqrt(got.l.slice(t*RATE,(t+.1)*RATE).reduce((s,v)=>s+v*v,0));
          out.wall.push(+(level(.85)/level(.2)).toFixed(4));
        }
        const tune={key:'tune',open:to=>{const s=to.context.createConstantSource();s.offset.value=.5;s.connect(to);return {begin:t=>s.start(t),pump(){},end(){s.stop();}};}};
        out.voice=(await render(6,[row(1,'voice',2,flat(0,2)),row(2,'effect',1,flat(.4,1))],
          [[0,none],[0,m=>m.music(0,tune)],...Array.from({length:300},(_,i)=>[i/60,(m,t)=>{if(i===120)m.play(1,{},t);m.repeat([0,2,0],null,t);}])])).at(1.9,2.15,2.9,4.4,4.95).map(v=>v[0]);
        // Long music against one long file. The tones fit 21 s, so going round is not to be heard.
        out.long={};
        for(const [rate,channels] of [[22050,2],[44100,2],[11025,1],[48000,1]]){
          const tones=[[110,.3],[441,.2],[1760,.1]],song=(t,k)=>tones.reduce((s,[f,a],i)=>s+a*Math.sin(2*Math.PI*f*t+i+k),0),data=wav(rate,channels,21,song);
          const got=await render(27,[row(1,'music',21,data)],[[0,none],[0,m=>m.music(1,null)]]);
          const c=new OfflineAudioContext(2,RATE*27,RATE),s=c.createBufferSource();s.buffer=await c.decodeAudioData(wav(rate,channels,28,song));s.connect(c.destination);s.start();
          const want=await c.startRendering(),from=Math.round(got.m.tracks[0].player.zero*RATE);
          const worst=[got.l,got.r].map((d,k)=>{const w=want.getChannelData(k);let m=0;for(let i=2.5*RATE;i<d.length;i++)m=Math.max(m,Math.abs(d[i]/.35-w[i-from]));return +(20*Math.log10(Math.max(m,1e-9))).toFixed(1);});
          out.long[rate+' Hz, '+channels]=worst;
        }
        // Eight loud tones at once, from a page that was opened as a file.
        {
          const {limiter}=await import('px/play/limit.js'),c=new OfflineAudioContext(2,RATE*2,RATE),all=limiter(c,c.destination);
          out.worklet=!!await all.ready;
          for(let i=0;i<8;i++){const o=c.createOscillator(),g=c.createGain();o.frequency.value=220*(i+1);g.gain.value=.4;o.connect(g).connect(all);o.start(.5);o.stop(1);}
          const quiet=c.createConstantSource();quiet.offset.value=.25;quiet.connect(all);quiet.start();
          const d=(await c.startRendering()).getChannelData(0);
          out.limit=[d.reduce((m,v)=>Math.max(m,Math.abs(v)),0),d[RATE/4],d[RATE*2-9]];
        }
        return out;
      });
      fs.writeFileSync(path.join(out,'files.json'),JSON.stringify(got,null,1));
      assert.ok(got.worklet,'the limiter found no worklet');
      assert.ok(got.limit[0]>.9&&got.limit[0]<=.9501&&got.limit[1]===.25&&Math.abs(got.limit[2]-.25)<.001,'the limiter: '+got.limit);
      const close=(a,b,what)=>a.flat().forEach((v,i)=>assert.ok(Math.abs(v-b.flat()[i])<.002,what+': '+JSON.stringify(a)+' and not '+JSON.stringify(b)));
      const k=.35;
      close(got.place,[[0,0],[.8*.125*.5*k,.8*.125*1.5*k],[.8*.125*.5*k,.8*.125*1.5*k],[0,0],[.8*1.25*k,-.4*.75*k]],'place and volume');
      assert.ok(got.wall[0]>.33&&got.wall[0]<.45&&got.wall[1]<.02,'behind a wall: '+got.wall);
      close(got.held,[.225*k,0,0,.505*k,.955*k,0],'held where it was');
      // It starts one frame late, since its file is read then.
      const v=.45-896/48000;close(got.loop,[v*k,v*k,(v+.24)*k,v*k*.25,v*k*.25,0],'a loop goes round and moves');
      assert.ok(got.seam<-70,'the seam of a loop: '+got.seam+' dB');
      close(got.music,[.4*k,.9*k,.8*k,.8*.32*k],'music crosses over');
      // The way back begins when the page hears that the voice is over.
      const all=.5+.4*k,[back]=got.voice.splice(3,1);
      close(got.voice,[all,.675*all,.35*all,all],'music and loops under a voice');assert.ok(back>.6*all&&back<.69*all,'the way back: '+back/all);
      for(const [what,worst] of Object.entries(got.long))assert.ok(Math.max(...worst)<-80,'the pieces of '+what+' differ by '+worst+' dB');
      await c.close();
    },
    // orders.mjs proves that both orders send equal buffers. From equal buffers
    // the driver still rounds a see-through pixel up or down now and then: 3 of
    // 518400 pixels by one step of 255, and not the same ones at each redraw.
    async previews(){
      const steps=[{ticks:120,z:-100},{ticks:60,x:80,z:-60,dash:true},{ticks:400,x:-100,z:-20},{ticks:600,x:60,z:-100}];
      for(const [name,seed] of [['meadow',1],['rich',7],['cliff',3],['pack',2]]){
        const plan={seed,steps:name==='cliff'?steps.map(s=>({...s,jump:true,x:100})):steps},{at,payload}=file(name,{replay:plan},'-replay');
        const run=async(ticks,pause)=>{
          const c=await context({...DESK,viewport:{width:960,height:540}}),p=await visit(c,at),seen={};
          for(const t of ticks){
            await wait(pause);
            const r=await p.evaluate(t=>window.parallaxPlay.seek(t),t);
            seen[t]={...r,mode:await is(p),picture:(await p.screenshot()).toString('base64')};
          }
          if(pause)for(const t of ticks)fs.writeFileSync(path.join(out,name+'-seek-'+t+'.png'),Buffer.from(seen[t].picture,'base64'));
          for(const bad of [-1,1.5,'later'])assert.match(await p.evaluate(b=>window.parallaxPlay.seek(b).then(()=>'accepted',e=>e.message),bad),/seek takes/);
          await c.close();return seen;
        };
        const a=await run(['title',0,1,150,400,99999,'end'],70),b=await run([400,'end',150,'title',1,99999,0],0);
        for(const t of Object.keys(a)){
          assert.equal(a[t].digest,b[t].digest,name+' '+t);
          const {pixels,step}=await difference(a[t].picture,b[t].picture);
          console.log('      '+name+' at '+t+': '+pixels+' pixels differ, largest step '+step);
          if(pixels>20||step>1){
            for(const [k,v] of [['first',a],['second',b]])fs.writeFileSync(path.join(out,name+'-differs-'+t+'-'+k+'.png'),Buffer.from(v[t].picture,'base64'));
            assert.fail(name+' looks different at '+t+', see '+name+'-differs-'+t+'-*.png');
          }
          assert.match(a[t].digest,/^[0-9a-f]{16}$/);
        }
        const node=initPlay(wasm),last=replay(node,payload,plan).report,middle=replay(node,payload,plan,{trace:150}).report.trace.find(r=>r.tick===150);
        assert.equal(a[150].digest,middle.digest);assert.equal(a[150].tick,150);assert.equal(a[150].mode,'play');
        assert.equal(a.end.digest,last.digest);assert.equal(a.end.tick,last.ticks);assert.equal(a[99999].tick,last.ticks);assert.equal(a.end.status,last.status);
        assert.equal(a.end.mode,last.status==='playing'?'play':last.status);assert.equal(a.title.mode,'menu');assert.notEqual(a[150].picture,a[400].picture);
      }
    },
    // A paused game draws the same picture every time. With the canvas's own
    // smoothing, Chrome on NVIDIA drew whole models black in 4 of 10 frames.
    async still(){
      const c=await context(DESK);
      // A steady clock, or a busy machine lowers the resolution in between.
      await c.addInitScript(()=>{const real=window.requestAnimationFrame.bind(window);let t=0,last=0;window.requestAnimationFrame=f=>real(now=>{if(now!==last){last=now;t+=1000/60;}f(t);});});
      for(const name of ['pack','meadow']){
        const p=await visit(c,file(name).at);await p.keyboard.press('Enter');await until(p,'play');await wait(500);await p.keyboard.press('Escape');await until(p,'paused');await wait(500);
        const pictures=await p.evaluate(async()=>{
          const v=document.getElementById('view'),s=document.createElement('canvas');s.width=v.width;s.height=v.height;
          const x=s.getContext('2d',{willReadFrequently:true}),seen={};
          for(let i=0;i<60;i++){
            await new Promise(done=>requestAnimationFrame(done));x.drawImage(v,0,0);
            const a=new Uint32Array(x.getImageData(0,0,s.width,s.height).data.buffer);let h=2166136261;
            for(let k=0;k<a.length;k++)h=Math.imul(h^a[k],16777619);
            seen[h>>>0]=(seen[h>>>0]??0)+1;
          }
          return seen;
        });
        assert.equal(Object.keys(pictures).length,1,name+' flickers: '+Object.values(pictures));await p.close();
      }
      await c.close();
    },
    // The red of a hostile shot stays on the shot, also when its model is a
    // character that got no pose and is left out.
    async paint(){
      const {project,payload}=scene('waves'),{settings,placements,components}=readPayload(payload),c=await context(DESK);
      const foe=placements.find(o=>components.get(o.id)?.roleName==='shot'&&o.id!==settings.shot),fox=scene('pack').project.assets.reduce((a,b)=>a.uri.length>b.uri.length?a:b);
      assert.ok(foe);
      const p=await visit(c,file('waves',{assets:project.assets.map(a=>a.slot===foe.slot?{...a,uri:fox.uri}:a)},'-fox').at);
      await p.evaluate(async()=>{
        const {Stage}=await import('px/play/stage.js'),{Cast}=await import('px/skin/cast.js'),draw=Stage.prototype.render;
        window.red={shots:0,others:0,lost:0};window.posed=true;
        const row=Cast.prototype.row;Cast.prototype.row=function(id){if(window.posed)return row.call(this,id);window.red.lost++;return -1;};
        Stage.prototype.render=function(){
          for(const {data,count,parts} of this.batches)for(let i=0;i<count;i++)
            if(Math.abs(data[i*21+12]-2.1)<.01&&Math.abs(data[i*21+13]-.32)<.01)window.red[parts.some(q=>q.geometry.skin)?'shots':'others']++;
          return draw.call(this);
        };
      });
      await p.keyboard.press('Enter');await p.waitForFunction(()=>window.red.shots>20,null,{timeout:20000});
      assert.equal(await p.evaluate(()=>window.red.others),0);
      await p.evaluate(()=>{window.posed=false;window.red.lost=0;});await p.waitForFunction(()=>window.red.lost>20,null,{timeout:20000});
      assert.equal(await p.evaluate(()=>window.red.others),0,'the red of a shot falls on something else');await c.close();
    },
    async recovery(){
      const c=await context(DESK),p=await visit(c,file('meadow').at);
      await p.keyboard.press('Enter');await wait(500);
      await p.evaluate(()=>{window.lose=document.getElementById('view').getContext('webgl2').getExtension('WEBGL_lose_context');window.lose.loseContext();});
      await wait(200);assert.equal(await is(p),'stopped','a lost device stops the game');await png(p,'stopped');assert.deepEqual(await layout(p),[]);
      // Nothing may start a game on a white page.
      const at=(await frame(p)).tick;for(const k of ['Escape','KeyP','KeyR','ArrowDown'])await p.keyboard.press(k);
      await wait(200);assert.equal(await is(p),'stopped');assert.equal((await frame(p)).tick,at);
      await p.evaluate(()=>window.lose.restoreContext());await wait(400);assert.equal(await is(p),'paused','the graphics are back');
      await p.keyboard.press('Enter');await wait(300);assert.equal(await is(p),'play');await png(p,'restored');
      // They never return: the button loads the page again, and nothing is lost.
      const {tick}=await frame(p);
      await p.evaluate(()=>document.getElementById('view').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());
      await until(p,'stopped',2000);
      const saved=Buffer.from(await p.evaluate(()=>localStorage.getItem('parallax.play.Checkmeadow.save')),'base64');
      assert.equal(saved.subarray(0,8).toString(),'PXSAVE02');
      const savedTick=saved.readUInt32LE(40);
      assert.ok(savedTick>=tick);
      await Promise.all([p.waitForEvent('load'),p.keyboard.press('Enter')]);await until(p,'menu');
      assert.equal(await p.isVisible('#continue'),true);
      assert.equal(await p.evaluate(()=>document.activeElement.id),'continue');
      // Visibility of the menu does not guarantee a presented gameplay frame.
      await p.evaluate(()=>{
        const observe=window.__pxObserve;
        window.first=null;
        window.__pxObserve=o=>{observe(o);if(document.body.dataset.mode==='play')window.first??=o.tick;};
      });
      await p.keyboard.press('Enter');await until(p,'play');
      await p.waitForFunction(()=>window.first!==null);
      assert.equal(await p.evaluate(()=>window.first),savedTick);
      faults=faults.filter(f=>!/CONTEXT_LOST/.test(f));
      await c.close();
      // A payload that does not match the page is refused with a reason.
      const {project}=scene('meadow'),bad=path.join(out,'bad.html');
      for(const [change,reason] of [[{settings:project.settings.map((v,i)=>i===1?v+1:v)},/settings do not match/],[{placements:project.placements.slice(1)},/placements do not match/],[{wasm:'data:,x'},/could not start/]]){
        fs.writeFileSync(bad,bundle({...project,...change}));
        const d=await context(DESK),q=await visit(d,bad,'error');assert.match(await q.textContent('#load'),reason);await d.close();
      }
      faults=faults.filter(f=>!/do not match|WebAssembly/.test(f));
      // A fault in the middle of a game says so.
      const e=await context(DESK);
      await e.addInitScript(()=>{const Real=WebAssembly.Instance;WebAssembly.Instance=function(module){const x=new Real(module).exports;return {exports:{...x,px_tick:(s,a,b,d)=>{if(window.trap===1)throw new Error('trap');return x.px_tick(s,a,b,d);},px_sounds:(s,o,n)=>{if(window.trap===2)throw new Error('trap');return x.px_sounds(s,o,n);}}};};});
      const r=await visit(e,file('meadow').at);await r.keyboard.press('Enter');await wait(300);await r.evaluate(()=>{window.trap=1;});await until(r,'broken',3000);
      // In the rules: a new run opens a fresh module, so the page goes on.
      assert.match(await r.textContent('#card'),/The game stopped.*mistake in the rules of this game\..*Start again/s);await png(r,'broken');assert.deepEqual(await layout(r),[]);
      await r.evaluate(()=>{window.trap=0;window.seen.frame=null;});await r.keyboard.press('Enter');await until(r,'play');await r.waitForFunction(()=>window.seen.frame?.tick>30);
      // Anywhere else only a new page helps.
      await r.evaluate(()=>{window.trap=2;});await until(r,'error',3000);
      assert.match(await r.textContent('#load'),/^The game stopped\. Load the page again\./);
      await r.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));for(const k of ['Enter','KeyR','Escape'])await r.keyboard.press(k);
      await wait(100);assert.equal(await is(r),'error','nothing covers the error');await png(r,'error');await e.close();faults=faults.filter(f=>!/trap/.test(f));
      const calm=await context({...DESK,reducedMotion:'reduce'}),q=await visit(calm,file('night').at);
      await q.keyboard.press('Enter');await wait(400);assert.equal(await is(q),'play');await calm.close();
    }
  };
  let failed=0;
  for(const [name,run] of Object.entries(groups)){
    if(only.length&&!only.includes(name))continue;
    faults=[];const t=Date.now();
    try{await run();assert.deepEqual(faults,[]);console.log('ok    '+name+'  '+((Date.now()-t)/1000).toFixed(1)+' s');}
    catch(error){failed++;console.error('FAIL  '+name+'\n'+error.stack+(faults.length?'\npage: '+faults.slice(0,5).join('\n'):''));}
  }
  await browser.close();
  if(failed)process.exitCode=1;else console.log('PASS browser player');
})().catch(error=>{console.error(error);process.exitCode=1;});
