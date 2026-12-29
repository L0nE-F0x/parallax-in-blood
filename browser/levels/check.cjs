// Test a fresh campaign built from the stock Relay, Keeper, Vale templates.
// Real browser clock, unmodified game scripts, synthetic keyboard + touch.
// Usage: node browser/levels/check.cjs http://127.0.0.1:PORT/ OUTPUT [webgl2|webgpu] [SOLO_DIRECTORY]
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const [url,out,backend='webgl2',solo]=process.argv.slice(2);
assert(url&&out&&['webgl2','webgpu'].includes(backend),'Expected URL OUTPUT [webgl2|webgpu]');
const base=new URL(url);
assert.equal(base.hostname,'127.0.0.1','Run against a local export');
base.searchParams.set('backend',backend);
const flags=['--mute-audio','--ignore-gpu-blocklist','--enable-gpu','--use-angle=gl'];
if(backend==='webgpu')flags.push('--use-vulkan=native','--enable-features=Vulkan');
const csp="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'";

async function run(browser,mobile){
  const errors=[],seen=new Set();
  const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1280,height:720},
    isMobile:mobile,hasTouch:mobile,deviceScaleFactor:1});
  const press=key=>page.keyboard.press(key);
  const shot=label=>page.screenshot({path:path.join(out,(mobile?'touch-':'desktop-')+label+'.jpg'),quality:92});
  const wait=index=>page.waitForFunction(n=>document.body.dataset.level===String(n)&&
    document.body.dataset.mode==='menu'&&window.last?.level===n,index);
  const state=mode=>page.waitForFunction(name=>document.body.dataset.mode===name,mode);
  page.setDefaultTimeout(15000);
  page.on('pageerror',e=>errors.push(e.message.slice(0,300)));
  page.on('console',m=>{
    if(m.type()==='error'||/GL_INVALID|WebGL: INVALID|Too many active WebGL/i.test(m.text()))
      errors.push(m.text().slice(0,300));
  });
  page.on('request',r=>{
    if(r.url().startsWith(base.origin))seen.add(new URL(r.url()).pathname.slice(1));
    else if(!r.url().startsWith('data:'))errors.push('Unexpected request');
  });
  await page.route(base.href,async route=>{
    const response=await route.fetch();
    await route.fulfill({response,headers:{...response.headers(),'content-security-policy':csp}});
  });
  await page.addInitScript(()=>{
    window.bitmaps=window.released=window.largest=0;
    function measure(n){
      if(!document.querySelector('#levelNote')?.textContent)return;
      window.largest=Math.max(window.largest,n);
      // Trigger inside a sliced texture upload, before the pending swap.
      if(window.retarget&&n>1024*1024){
        window.retarget=false;
        document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,code:'ArrowRight'}));
      }
    }
    const gl=WebGL2RenderingContext.prototype,sub=gl.texSubImage2D;
    gl.texSubImage2D=function(...a){
      const result=sub.apply(this,a);
      if(a.length===9)measure(a[4]*a[5]*4);
      return result;
    };
    if(window.GPUQueue){
      const copy=GPUQueue.prototype.copyExternalImageToTexture;
      GPUQueue.prototype.copyExternalImageToTexture=function(src,dest,size){
        const result=copy.call(this,src,dest,size);
        measure(size[0]*size[1]*4);return result;
      };
    }
    const bitmap=window.createImageBitmap,close=ImageBitmap.prototype.close;
    window.createImageBitmap=async(...args)=>{
      const result=await bitmap(...args);window.bitmaps++;return result;
    };
    ImageBitmap.prototype.close=function(){window.bitmaps--;return close.call(this);};
    if(window.GPUDevice){
      const destroy=GPUDevice.prototype.destroy;
      GPUDevice.prototype.destroy=function(){window.released++;return destroy.call(this);};
    }
    const get=HTMLCanvasElement.prototype.getContext;
    const registered=new WeakSet();
    HTMLCanvasElement.prototype.getContext=function(kind,...args){
      const g=get.call(this,kind,...args);
      if(kind==='webgl2'&&g&&!registered.has(g)){
        registered.add(g);this.addEventListener('webglcontextlost',()=>window.released++);
      }
      return g;
    };
    // Hold keyboard inputs to intercept the orb. No state mutation.
    let held;
    window.__pxObserve=frame=>{
      window.last=frame;
      if(!window.pilot||frame.level!==1||document.body.dataset.mode!=='play')return;
      const paddle=frame.actors.find(o=>o.kind===1),orb=frame.actors.find(o=>o.kind===3);
      const dx=orb.x-paddle.x;
      const key=Math.abs(dx)<.18?'':dx>0?'ArrowRight':'ArrowLeft';
      if(held===key)return;
      if(held)document.body.dispatchEvent(new KeyboardEvent('keyup',{bubbles:true,code:held}));
      if(key)document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,code:key}));
      held=key;
    };
  });
  try{
    await page.goto(base.href);await wait(1);
    const levels=await page.evaluate(()=>window.parallax.levels);
    assert.equal(levels.length,3);
    for(const level of levels.slice(1))for(const asset in level.sizes)
      if(!Object.hasOwn(levels[0].sizes,asset))assert(!seen.has(asset),'Fetched an inactive level');
    assert.equal(await page.getAttribute('#view','data-backend'),backend);
    const first=await page.evaluate(()=>window.bitmaps);
    await shot('relay');
    if(mobile){
      const nav=page.locator('#levels'),mark=page.locator('#mark');
      for(const [width,height] of [[390,844],[320,568],[812,375]]){
        await page.setViewportSize({width,height});
        await nav.locator('button').last().tap();await wait(2);await shot('keeper-'+width);
        const a=await mark.boundingBox(),b=await nav.boundingBox(),c=await page.locator('#sound').boundingBox();
        assert(a.x+a.width<b.x&&b.x+b.width<c.x,'Overlapping header controls');
        await nav.locator('button').last().tap();await wait(3);await shot('vale-'+width);
        await page.locator('#start').tap();await state('play');
        await page.locator('#dash').tap();await shot('run-'+width);
        await page.locator('#pause').tap();await state('paused');
        await page.locator('#quit').tap();await wait(3);
        await nav.locator('button').last().tap();await wait(1);
      }
      assert.deepEqual(errors,[]);console.log('PASS touch viewport, navigation, start, dash, pause, return');
      return;
    }
    const second=base.origin+'/'+levels[1].scene;
    const before=await page.evaluateHandle(()=>document.getElementById('view'));
    // Cancel in-flight I/O, then return corrupt bytes of exactly the expected size.
    let release;
    const gate=new Promise(resolve=>release=resolve);
    await page.route(second,async route=>{await gate;await route.continue().catch(()=>{});},{times:1});
    const requested=page.waitForRequest(second);
    await press('ArrowRight');await requested;await press('Escape');release();
    await wait(1);
    await page.route(second,async route=>{
      const response=await route.fetch(),body=await response.body();
      body[0]^=1;await route.fulfill({response,body});
    },{times:1});
    await press('ArrowRight');
    await page.waitForFunction(()=>document.getElementById('levelNote').innerText.includes('digest mismatch'));
    await shot('corrupt');
    assert(await before.evaluate(n=>n===document.getElementById('view')),'Old canvas replaced before readiness');
    await page.evaluate(()=>window.pilot=true);await press('Enter');await page.keyboard.down('Space');
    await state('won');await page.evaluate(()=>window.pilot=false);await page.keyboard.up('Space');
    assert.match(await page.locator('#resume').innerText(),/Next level/);
    assert.equal(await page.evaluate(()=>window.last.score),450);
    await shot('won');await press('Enter');await wait(2);await shot('keeper');
    assert.equal(await page.getAttribute('#view','data-backend'),backend);
    assert(!await before.evaluate(n=>n.isConnected),'Detached canvas still visible');
    await before.dispose();
    await press('F3');
    await page.waitForFunction(()=>document.getElementById('debug').innerText.includes('Level 2'));
    const detail=await page.locator('#debug').innerText();
    assert.match(detail,/\d+ KiB largest/);
    assert(Number(/(\d+) KiB largest/.exec(detail)[1])<=2048);
    assert.match(detail,/1 cancelled.*1 failed/);
    await shot('uploads');console.log(detail);await press('F3');
    await press('Enter');await state('play');await press('Escape');await state('paused');
    await page.locator('#quit').click();await wait(2);
    await press('ArrowRight');await wait(3);await shot('vale');
    await press('ArrowRight');await wait(1);
    // Multiple completed cycles exercise explicit GPU lifetime management.
    // Retarget midway through a fresh Keeper load.
    await page.evaluate(()=>window.retarget=true);
    await press('ArrowRight');await wait(3);
    assert.equal(await page.evaluate(()=>window.retarget),false);
    await press('ArrowRight');await wait(1);
    for(let i=0;i<5;i++){
      for(const index of [2,3,1]){await press('ArrowRight');await wait(index);}
    }
    await page.waitForFunction(()=>window.released>=21);
    const results=await page.evaluate(()=>({released:window.released,bitmaps:window.bitmaps,largest:window.largest,
      navigations:performance.getEntriesByType('navigation').length}));
    assert.equal(results.bitmaps,first,'Retired bitmap retained');
    assert.equal(results.navigations,1);
    assert(results.largest>1024*1024&&results.largest<=2*1024*1024);
    assert.deepEqual(errors,[]);
    console.log('PASS',backend,JSON.stringify(results),'lazy fetch, cancellation, corruption recovery, win, retarget and release');
  }catch(error){
    console.error('Diagnostics',errors,await page.evaluate(()=>[document.body.dataset.mode,
      document.body.dataset.level,document.querySelector('#levelNote')?.textContent,
      document.querySelector('#load')?.textContent,window.released,window.bitmaps]));
    await shot('failure');throw error;
  }finally{await page.close();}
}
async function startup(browser){
  const page=await browser.newPage();
  try{
    await page.addInitScript(()=>{
      const get=HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext=function(kind,...args){
        if(kind==='webgl2'&&!window.allowed)return null;
        return get.call(this,kind,...args);
      };
    });
    const deep=new URL(base);
    deep.searchParams.set('level','2');deep.searchParams.set('backend','webgl2');
    await page.goto(deep.href);
    await page.waitForFunction(()=>document.getElementById('load').textContent.includes('WebGL 2'));
    await page.evaluate(()=>window.allowed=true);
    await page.keyboard.press('Enter');
    await page.waitForFunction(()=>document.body.dataset.level==='2');
    assert.equal(await page.getAttribute('body','data-mode'),'menu');
    console.log('PASS direct level link, renderer startup failure and retry');
  }finally{await page.close();}
}
// Compare the first actual scene frame within one backend. Standalone
// players take the direct upload path. Campaigns stage the same bytes.
async function compare(browser){
  for(const [index,name] of ['relay','keeper','vale'].entries()){
    const hashes=[];
    for(const target of [pathToFileURL(path.join(solo,name+'.html')),new URL(base)]){
      const page=await browser.newPage({viewport:{width:1280,height:720}});
      try{
        await page.addInitScript(()=>{
          window.__pxObserve=()=>{
            if(!window.pixels)window.pixels=document.querySelector('#view').toDataURL();
          };
        });
        target.searchParams.set('backend',backend);target.searchParams.set('level',index+1);
        await page.goto(target.href);
        await page.waitForFunction(()=>window.pixels);
        assert.equal(await page.getAttribute('#view','data-backend'),backend);
        const png=Buffer.from((await page.evaluate(()=>window.pixels)).split(',')[1],'base64');
        assert(png.length>40000,'Possibly empty frame');
        fs.writeFileSync(path.join(out,name+(hashes.length?'-campaign':'-solo')+'.png'),png);
        hashes.push(createHash('sha256').update(png).digest('hex'));
      }finally{await page.close();}
    }
    assert.equal(hashes[0],hashes[1],'Staged and direct frames differ in '+name);
    console.log('PASS matched canvas',name,backend,hashes[0]);
  }
}

async function main(){
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',
    headless:true,args:flags});
  try{await run(browser,false);await run(browser,true);await startup(browser);if(solo)await compare(browser);}finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
