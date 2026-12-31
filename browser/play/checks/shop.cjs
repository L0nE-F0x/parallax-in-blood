// A shop and a bag in real Chrome, with keys, a gamepad and touch, on a desk, a
// phone both ways round and a small window. The game is in tools/test_web_shop.py,
// which runs this. node shop.cjs GAME.html OUT [POINTS that its own code gives for a potion]
const {pathToFileURL}=require('node:url'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,at,out,bonus='0',mode='']=process.argv,POINTS=5+Number(bonus),OWN=mode?mode+'-':bonus==='0'?'':'own-';
const touch={isMobile:true,hasTouch:true,deviceScaleFactor:2};
const SHAPES=[['desk',{viewport:{width:1280,height:720}}],['small',{viewport:{width:640,height:480}}],
  ['pad',{viewport:{width:1280,height:720}}],['phone',{viewport:{width:360,height:740},...touch}],['side',{viewport:{width:740,height:360},...touch}]];

// A gamepad of the standard layout that the test holds.
function pads(){
  const pad={connected:true,mapping:'standard',index:0,id:'test',axes:[0,0,0,0],buttons:Array.from({length:17},()=>({pressed:false,value:0}))};
  navigator.getGamepads=()=>[pad];
  window.button=(i,on)=>{pad.buttons[i].pressed=on;};
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  const run=async([name,shape])=>{
    const c=await browser.newContext(shape),p=await c.newPage(),faults=[];
    p.setDefaultTimeout(20000);
    p.on('pageerror',e=>faults.push(e.message));p.on('console',m=>{if(m.type()==='error')faults.push(m.text());});
    if(name==='pad')await p.addInitScript(pads);
    await p.addInitScript(()=>{
      let at='';
      window.__pxObserve=o=>{
        const now=document.body.dataset.mode;
        if(at==='shop'&&now==='play')window.exitTick=o.tick;
        at=now;
        window.frame={tick:o.tick,score:o.score,digest:o.digest,inventory:o.inventory};window.hero=o.actors?.find(a=>a.id===1);
      };
    });
    const until=mode=>p.waitForFunction(m=>document.body.dataset.mode===m,mode),frame=()=>p.evaluate(()=>window.frame);
    // Two pictures: one polls the pad, the next one shows what it did.
    const drawn=n=>p.evaluate(n=>new Promise(done=>{const f=()=>n--?requestAnimationFrame(f):done();f();}),n??3);
    const press=async i=>{await p.evaluate(i=>window.button(i,true),i);await drawn();await p.evaluate(i=>window.button(i,false),i);await drawn();};
    const shot=what=>p.screenshot({path:path.join(out,OWN+name+'-'+what+'.png')});
    const stock=want=>p.waitForFunction(w=>window.frame?.inventory?.join()===w,want);
    const later=ms=>new Promise(done=>setTimeout(done,ms));
    // Everything that can be pressed is on the screen and large enough for a thumb.
    const fits=async selector=>{
      const {width,height}=shape.viewport,b=await p.locator(selector).boundingBox();
      assert.ok(b&&b.x>=0&&b.y>=0&&b.x+b.width<=width+.5&&b.y+b.height<=height+.5,name+' '+selector+' leaves the screen '+JSON.stringify(b));
      assert.ok(b.height>=43.5&&b.width>=43.5,name+' '+selector+' is too small '+JSON.stringify(b));
    };
    await p.goto(pathToFileURL(at).href);await until('menu');
    if(mode==='words'){
      const pad=name==='pad';
      if(pad){await p.evaluate(()=>window.dispatchEvent(new Event('gamepadconnected')));await drawn();}
      const click=async id=>{
        if(shape.hasTouch)await p.tap('#'+id);
        else{
          const focus=()=>p.evaluate(()=>document.activeElement.id);
          for(let i=0;i<12&&await focus()!==id;i++){
            if(pad)await press(13);else await p.keyboard.press('ArrowDown');
          }
          assert.equal(await focus(),id);
          if(pad)await press(0);else await p.keyboard.press('Enter');
        }
        await drawn();
      };
      // The page of the controls, from Pause and back to the button that led there.
      const controls=async before=>{
        await click('pauseControls');await until('controls');await drawn();
        const row=i=>p.$eval('.bind >> nth='+i,n=>[...n.children].map(c=>c.textContent).join('|')).catch(()=>'none');
        assert.equal(await p.textContent('#bindTitle'),'Kendali');assert.equal(await row(0),shape.hasTouch?'none':'Maju|W|');assert.equal(await p.textContent('#bindDone'),'Selesai');
        // A phone alone has no keys to choose.
        for(const q of ['#controls','#bindCaptions','#bindDone',...shape.hasTouch?[]:['.bind >> nth=0','#bindStandard']])await fits(q);
        assert.equal(await p.isVisible('#bindStandard'),!shape.hasTouch);
        const cut=await p.$$eval('#controls,#controls *',list=>list.filter(n=>n.scrollWidth>n.clientWidth+1&&getComputedStyle(n).display!=='inline').map(n=>n.textContent.slice(0,30)));
        assert.deepEqual(cut,[],name+' text of the controls is cut off');
        // The first row has the focus and the page keeps it, also with Tab.
        assert.equal(await p.evaluate(()=>document.activeElement===(document.querySelector('.bind')??document.querySelector('#bindCaptions'))),true);
        if(name==='desk'){
          await p.keyboard.press('Shift+Tab');assert.equal(await p.evaluate(()=>document.activeElement.id),'bindDone');
          await p.keyboard.press('Tab');assert.equal(await p.evaluate(()=>document.activeElement===document.querySelector('.bind')),true);
        }
        if(!shape.hasTouch&&!pad){
          await p.keyboard.press('Enter');assert.equal(await row(0),'Maju|Tekan tombol|');await shot('asks');
          await p.keyboard.press('KeyP');assert.equal(await row(0),'Maju|Tekan tombol|','P has its own work');
          await p.keyboard.press('Escape');assert.equal(await row(0),'Maju|W|');
          // Space takes part like any key, and its release presses nothing.
          await p.keyboard.press('Space');await p.keyboard.press('Space');assert.equal(await row(0),'Maju|Space|');assert.match(await row(4),/\|W\|A$/,'who had the key gets the old one');
          await p.keyboard.press('Enter');await p.keyboard.press('KeyT');assert.equal(await row(0),'Maju|T|');
        }
        if(pad){
          for(let i=0;i<4;i++)await press(13);
          await press(0);assert.match(await row(4),/\|Tekan tombol\|$/);await press(4);assert.match(await row(4),/\|LB$/);
        }
        assert.equal(await p.textContent('#bindCaptions'),'Teks suara: Mati');await click('bindCaptions');
        assert.equal(await p.textContent('#bindCaptions'),'Teks suara: Aktif');await shot('controls');
        await click('bindDone');await until('paused');await drawn();
        assert.equal(await p.evaluate(()=>document.activeElement.id),'pauseControls');assert.equal(await p.textContent('#heading'),'Jeda');
        assert.deepEqual(await frame(),before,name+' the controls advanced the game');
      };
      await fits('#start');await fits('#titleLanguage');
      assert.equal(await p.textContent('#titleLanguage'),'Indonesia');
      await click('titleLanguage');
      assert.equal(await p.title(),'Kebun');assert.equal(await p.textContent('#tagline'),'Cari buah');
      assert.equal(await p.textContent('#titleLanguage'),'English');assert.equal(await p.textContent('#start'),'Mulai');assert.equal(await p.textContent('#titleControls'),'Kendali');await fits('#titleControls');await shot('title');
      await click('start');await until('play');await p.waitForFunction(()=>window.frame?.tick>16);
      assert.equal(await p.isVisible('#bag'),false);
      if(pad)await press(9);else if(shape.hasTouch)await p.tap('#pause');else await p.keyboard.press('KeyP');
      await until('paused');await drawn();const before=await frame();
      assert.equal(await p.textContent('#pauseLanguage'),'English');
      assert.equal(await p.textContent('#copy'),'Cari buah');assert.equal(await p.textContent('#heading'),'Jeda');assert.equal(await p.textContent('#resume'),'Lanjut');
      // The whole card is there without scrolling, on a phone held sideways too.
      assert.deepEqual(await p.$eval('#card',n=>[n.scrollTop,n.scrollHeight<=n.clientHeight+1]),[0,true],name+' the pause card has to be scrolled');
      await controls(before);
      await click('pauseLanguage');await fits('#pauseLanguage');await shot('pause');
      assert.equal(await p.title(),'Garden');assert.equal(await p.textContent('#copy'),'Find the fruit');
      assert.equal(await p.textContent('#pauseLanguage'),'Indonesia');
      assert.deepEqual(await frame(),before,name+' changing language on Pause advanced the game');
      if(pad)await press(9);else if(shape.hasTouch)await p.tap('#resume');else await p.keyboard.press('KeyP');
      await until('play');await p.waitForFunction(t=>window.frame.tick>t,before.tick);
      if(name==='desk'){
        // T is the way forward, now and after the page was loaded again.
        const walk=async key=>{
          const from=await p.evaluate(()=>window.hero.z),t=(await frame()).tick;
          await p.keyboard.down(key);await p.waitForFunction(t=>window.frame.tick>t+60,t);await p.keyboard.up(key);await drawn();
          return Math.abs(await p.evaluate(()=>window.hero.z)-from);
        };
        assert.ok(await walk('KeyQ')<.01);assert.ok(await walk('KeyT')>.3);
        await p.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await p.reload();await until('menu');
        await p.click('#titleControls');await until('controls');
        assert.equal(await p.$eval('.bind strong',n=>n.textContent),'T');assert.equal(await p.textContent('#bindCaptions'),'Captions: On');
        await p.click('#bindStandard');assert.equal(await p.$eval('.bind strong',n=>n.textContent),'W');
        await p.keyboard.press('Escape');await until('menu');assert.equal(await p.evaluate(()=>document.activeElement.id),'titleControls');
      }
      // What is heard comes with its side and goes again.
      if(name==='desk'){await p.click(await p.isVisible('#continue')?'#continue':'#start');await until('play');}
      const captions=()=>p.$$eval('#captions span',list=>list.map(n=>n.textContent));
      await p.waitForFunction(()=>document.querySelector('#captions span'));
      assert.deepEqual(await captions(),['You are hit'],name);await shot('captions');
      const seen=await p.locator('#captions').boundingBox();
      assert.ok(seen.x>=0&&seen.y>=0&&seen.x+seen.width<=shape.viewport.width&&seen.y+seen.height<=shape.viewport.height,name+' a caption leaves the screen');
      const over=await p.evaluate(()=>{const a=document.getElementById('captions').getBoundingClientRect();
        return ['pads','stick','objective','vitals','figures','corner','toast'].filter(id=>{const b=document.getElementById(id).getBoundingClientRect();return b.width&&b.height&&(id!=='toast'||document.getElementById(id).classList.contains('show'))&&a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;});});
      assert.deepEqual(over,[],name+' the captions cover '+over);
      const heard=(await frame()).tick;
      await p.waitForFunction(()=>!document.querySelector('#captions span'),null,{timeout:30000});
      assert.ok((await frame()).tick-heard>200);
      assert.deepEqual(faults,[],name);await c.close();return;
    }
    if(name==='pad'){await p.evaluate(()=>window.dispatchEvent(new Event('gamepadconnected')));await drawn();await press(0);}
    else if(shape.hasTouch)await p.tap('#start');else await p.keyboard.press('Enter');
    await until('play');await p.waitForFunction(()=>window.frame?.tick>40);
    const route=mode==='route';
    assert.equal(await p.isVisible('#enter'),true);assert.match(await p.textContent('#enter'),route?/Choose/:/Fox stall/);
    await fits('#enter');if(route)assert.equal(await p.isVisible('#bag'),false);else await fits('#bag');await shot('prompt');
    // The prompt covers no other control.
    const apart=await p.evaluate(()=>{
      const box=id=>document.getElementById(id).getBoundingClientRect(),a=box('enter');
      return ['pads','stick','objective','figures','vitals','toast'].filter(id=>{const b=box(id);return b.width&&b.height&&(id!=='toast'||document.getElementById(id).classList.contains('show'))&&a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;});
    });
    assert.deepEqual(apart,[],name+' prompt covers '+apart);

    if(name==='pad')await press(2);else if(shape.hasTouch)await p.tap('#enter');else{await p.keyboard.down('KeyE');}
    await until('shop');await later(60);
    // The press that opened the shop bought nothing, and the game stands still.
    const opened=await frame();assert.equal(opened.inventory.join(),'8,0,0,0');await later(250);
    if(!shape.hasTouch&&name!=='pad')await p.keyboard.up('KeyE');
    if(route){
      assert.equal(await p.textContent('#trader'),'Choose');
      assert.equal(await p.textContent('#purse'),'');
      assert.equal(await p.locator('.ware').count(),2);
      assert.deepEqual(await p.locator('.ware strong,.ware em').allTextContents(),['','','','']);
      assert.deepEqual(await frame(),opened);await shot('open');
      const trail=name==='pad'||name==='phone';
      if(name==='pad'){await press(12);await press(0);}
      else if(shape.hasTouch)await p.tap('#choiceLanguage');
      else{await p.keyboard.press('Shift+Tab');await p.keyboard.press('Enter');}
      assert.equal(await p.textContent('#trader'),'Pilih jalan');
      assert.equal(await p.textContent('.ware >> nth=0 >> b'),'Naik perahu');
      assert.equal(await p.textContent('.ware >> nth=1 >> small'),'Lewat darat');
      if(name==='pad')await press(13);
      await shot('decision');
      if(name==='pad')await press(0);
      else if(shape.hasTouch)await p.tap('.ware >> nth='+Number(trail));
      else await p.keyboard.press('Enter');
      await until('play');await drawn();
      assert.equal((await frame()).score,trail?20:10);
      // Leaving a hidden zone takes just the choice and its release, even
      // if a long frame was spent waiting for the choice.
      assert.equal(await p.evaluate(()=>window.exitTick),opened.tick+2,name+' advanced past the choice');
      assert.equal((await frame()).inventory.join(),'8,0,0,0');
      assert.equal(await p.isVisible('#enter'),false);
      assert.deepEqual(faults,[],name);await c.close();return;
    }
    assert.equal((await frame()).tick,opened.tick);assert.equal(await p.textContent('#trader'),'Fox stall');
    assert.match(await p.textContent('#purse'),/^Coins 8/);
    const rows=await p.$$eval('.ware',list=>list.map(n=>[...n.children].map(c=>c.textContent).join('|')+'|'+n.getAttribute('aria-disabled')));
    assert.equal(rows.length,10);assert.equal(rows[0],'Potion|heals one heart|3 Coins||false');assert.equal(rows[2],'Lantern of the northern lighthouse|shines through fog, storm and night|900 Coins|Need 892 more|true');
    assert.equal(await p.evaluate(()=>document.activeElement===document.querySelector('.ware')),true);
    // The sound button is in reach over the shop and covers none of it.
    const under=await p.evaluate(()=>{
      const s=document.getElementById('sound').getBoundingClientRect(),ink=document.createRange();
      return ['#trader','#purse','.ware'].filter(q=>{ink.selectNodeContents(document.querySelector(q));return [...ink.getClientRects()].some(b=>s.left<b.right&&s.right>b.left&&s.top<b.bottom&&s.bottom>b.top);});
    });
    assert.deepEqual(under,[],name+' the sound button covers '+under);
    await fits('#shop');await fits('#leave');await fits('.ware >> nth=0');await shot('open');
    const wide=await p.$$eval('#shop,.ware,.ware *',list=>list.filter(n=>n.scrollWidth>n.clientWidth+1&&getComputedStyle(n).display!=='inline').map(n=>n.textContent));
    assert.deepEqual(wide,[],name+' text is cut off');

    // A finger lands on a row, also on one that is sold. Playwright's own tap
    // waits until a row can be bought, which a finger does not.
    const touchRow=async i=>{
      const b=await p.locator('.ware >> nth='+i).boundingBox(),x=b.x+b.width/2,y=b.y+b.height/2;
      assert.equal(await p.evaluate(([x,y])=>[...document.querySelectorAll('.ware')].indexOf(document.elementFromPoint(x,y)?.closest('.ware')),[x,y]),i,name+' row '+i+' is covered');
      await p.touchscreen.tap(x,y);
    };
    const take=async i=>{
      if(name==='pad')await press(0);else if(shape.hasTouch)await touchRow(i);else await p.keyboard.press(i?'Enter':'KeyE');
      await drawn();
    };
    const down=()=>name==='pad'?press(13):p.keyboard.press('ArrowDown');
    if(mode==='language'){
      const active=()=>p.evaluate(()=>[...document.querySelectorAll('.ware')].indexOf(document.activeElement));
      const control=async id=>{
        if(name==='pad'){
          for(let i=0;i<14&&await p.evaluate(()=>document.activeElement.id)!==id;i++)await press(13);
          assert.equal(await p.evaluate(()=>document.activeElement.id),id);await press(0);
        }else if(shape.hasTouch)await p.tap('#'+id);
        else{await p.focus('#'+id);await p.keyboard.press('Enter');}
        await drawn();
      };
      await fits('#choiceSize');await fits('#choiceLanguage');
      assert.equal(await p.textContent('#choiceLanguage'),'Indonesia');
      // Keep an unavailable row in focus while changing the view.
      if(!shape.hasTouch&&name!=='pad')for(let i=0;i<7;i++)await down();
      await control('choiceLanguage');
      assert.equal(await p.textContent('#trader'),'Kios rubah');
      assert.match(await p.textContent('#purse'),/^Koin 8/);
      assert.equal(await p.textContent('#choiceLanguage'),'English');
      assert.equal(await p.textContent('#leave'),'Tutup');
      assert.equal(await p.textContent('.ware >> nth=0 >> b'),'Ramuan');
      assert.equal(await p.textContent('.ware >> nth=1 >> b'),'Old map');
      assert.equal(await p.textContent('.ware >> nth=2 >> em'),'Kurang 892 lagi');
      const chosen=shape.hasTouch?0:name==='pad'?9:7;
      assert.equal(await active(),chosen,name+' focus after language');
      await control('choiceSize');
      assert.equal(await p.getAttribute('#choiceSize','aria-pressed'),'true');
      assert.equal(await active(),chosen,name+' focus after resize');
      for(const q of ['#shop','#choiceSize','#choiceLanguage','#leave'])await fits(q);
      const errors=await p.evaluate(()=>{
        const row=document.activeElement.getBoundingClientRect(),pane=document.getElementById('wares').getBoundingClientRect();
        const errs=[...document.querySelectorAll('#shop,#shop header,#choiceControls,#choiceControls button,.ware,.ware *')].filter(n=>n.scrollWidth>n.clientWidth+1&&getComputedStyle(n).display!=='inline').map(n=>n.textContent.slice(0,30));
        if(row.top<pane.top-1||row.bottom>pane.bottom+1)errs.push('hidden or cut row');
        return errs;
      });
      await shot('translated');assert.deepEqual(errors,[],name+' text or active row is cut off');
      assert.deepEqual(await frame(),opened,name+' menu advanced play');
      if(name==='pad')await press(9);
      else if(shape.hasTouch)await p.evaluate(()=>window.dispatchEvent(new Event('blur')));
      else await p.keyboard.press('KeyP');
      await until('paused');await drawn();
      if(name==='pad')await press(0);
      else if(shape.hasTouch)await p.tap('#resume');
      else await p.keyboard.press('KeyP');
      await until('shop');await drawn();
      assert.equal(await active(),chosen,name+' focus after pause');
      assert.deepEqual(await frame(),opened,name+' pause advanced play');
      await shot('resumed');await later(220);
      if(!shape.hasTouch)for(let i=0;i<chosen;i++){
        if(name==='pad')await press(12);else await p.keyboard.press('ArrowUp');
      }
      await take(0);await stock('5,1,0,0');
      assert.equal((await frame()).tick,opened.tick+2);
      assert.match(await p.textContent('#purse'),/^Koin 5/);
      await shot('bought');
      if(shape.hasTouch)await p.tap('#leave');else await p.keyboard.press('Escape');
      await until('play');await drawn();assert.match(await p.textContent('#enter'),/Kios rubah/);
      assert.deepEqual(faults,[],name);await c.close();return;
    }
    await take(0);await stock('5,1,0,0');
    // One tick with the choice, one without.
    assert.equal((await frame()).tick,opened.tick+2);assert.match(await p.textContent('#purse'),/^Coins 5   B 1/);
    if(!shape.hasTouch)await down();
    await take(1);await stock('0,1,1,0');await shot('sold');
    assert.equal(await p.textContent('.ware >> nth=1 >> strong'),'Sold');assert.equal(await p.textContent('.ware >> nth=0 >> em'),'Need 3 more');
    await take(1);await later(80);assert.equal((await frame()).tick,opened.tick+4);
    // The last offer and Close can be reached, and the list shows what is chosen.
    if(!shape.hasTouch){
      for(let i=0;i<8;i++)await down();
      const seen=await p.evaluate(()=>{const n=document.activeElement.getBoundingClientRect(),l=document.querySelector('#wares').getBoundingClientRect();return [document.activeElement===document.querySelector('.ware:last-child'),n.top>=l.top-1&&n.bottom<=l.bottom+1];});
      assert.deepEqual(seen,[true,true]);await down();
      assert.equal(await p.evaluate(()=>document.activeElement.id),'leave');
    }
    if(name==='pad')await press(1);else if(shape.hasTouch)await p.tap('#leave');else await p.keyboard.press('Escape');
    await until('play');await p.waitForFunction(t=>window.frame.tick>t+20,opened.tick);
    // The bag, the save in the middle of it, and the way back.
    if(name==='pad')await press(3);else if(shape.hasTouch)await p.tap('#bag');else await p.keyboard.press('KeyB');
    await until('shop');assert.equal(await p.textContent('#trader'),'Bag');assert.equal(await p.locator('.ware').count(),1);await later(200);
    await shot('bag');await take(0);await p.waitForFunction(n=>window.frame.score===n,POINTS);
    assert.equal(await p.textContent('.ware >> nth=0 >> strong'),'Chosen');
    const kept=await frame();
    if(name==='pad')await press(3);else if(shape.hasTouch)await p.tap('#leave');else await p.keyboard.press('KeyB');
    await until('play');
    if(name==='desk'){
      await p.keyboard.press('KeyB');await until('shop');const bag=await frame();
      await p.evaluate(()=>window.dispatchEvent(new Event('pagehide')));await p.reload();await until('menu');
      assert.equal(await p.isVisible('#continue'),true);await p.keyboard.press('Enter');await until('play');
      await p.waitForFunction(t=>window.frame.tick>=t,bag.tick);const back=await frame();
      assert.ok(back.score===POINTS&&back.inventory.join()==='0,1,1,0'&&kept.score===POINTS,JSON.stringify(back));
    }
    assert.deepEqual(faults,[],name);await c.close();
  };
  try{for(const s of await Promise.allSettled(SHAPES.map(run)))if(s.status==='rejected')throw s.reason;console.log('PASS shop and bag in the page');}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
