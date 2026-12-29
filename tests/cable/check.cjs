// External consumer of the same bounded trace as check.py.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [folder,out,settings,saves]=process.argv.slice(2);
const passes=JSON.parse(settings),resumes=JSON.parse(saves);
const moduleBytes=fs.readFileSync(path.join(folder,'mooring.wasm'));
const wasm=new WebAssembly.Module(moduleBytes);
assert.deepEqual(WebAssembly.Module.imports(wasm),[]);
const api=new WebAssembly.Instance(wasm).exports;
api.__wasm_call_ctors?.();
const rows=api.px_cable_meta(0),stride=api.px_cable_meta(1),len=rows*stride;
assert.equal(rows,720);
assert.equal(stride,149);

function difference(reference,data,tag){
  assert.equal(data.length,reference.length);
  if(data.equals(reference))return;
  const word=Math.floor(data.findIndex((v,i)=>v!==reference[i])/4);
  const tick=Math.floor(word/stride)+1,k=word%stride;
  let field=['tick','span','excess','stretch','penetration','contacts','released','limited',
    'link checks','sphere checks','worst segment','radius','length','hit node','collider','correction',
    'normal x','normal y','normal z','ball 1 x','ball 1 y','ball 1 z','ball 1 radius',
    'ball 2 x','ball 2 y','ball 2 z','ball 2 radius','passes','load node'][k];
  if(k===148)field='link contact';
  else if(k>=29)field='node '+Math.floor((k-29)/7)+' '+['x','y','z','vx','vy','vz','pinned'][(k-29)%7];
  const bits=b=>b.readUInt32LE(word*4).toString(16).padStart(8,'0');
  throw Error(tag+' first differs on tick '+tick+' in '+field+' ('+bits(reference)+' vs '+bits(data)+')');
}
function nodeTrace(setting,resume){
  const ptr=api.blood_alloc(4*len,16);
  try{
    assert.equal(api.px_cable_frames(setting,resume,ptr,len),rows);
    return Buffer.from(new Uint8Array(api.memory.buffer,ptr,len*4));
  }finally{api.blood_free(ptr,4*len);}
}
async function compare(page){
  for(const setting of passes){
    const ref=fs.readFileSync(path.join(folder,'native-'+setting+'.f32'));
    for(const resume of setting===16?[0,...resumes]:[0]){
      const tag=' passes '+setting+', resume '+resume;
      difference(ref,nodeTrace(setting,resume),'Node'+tag);
      const encoded=await page.evaluate(([setting,resume])=>{
        const bytes=new Uint8Array(window.mooring.trace(setting,resume).buffer);
        let text='';
        for(let i=0;i<bytes.length;i+=8192)text+=String.fromCharCode(...bytes.subarray(i,i+8192));
        return btoa(text);
      },[setting,resume]);
      difference(ref,Buffer.from(encoded,'base64'),'Chrome'+tag);
    }
  }
}
async function checkControls(page){
  const canvas=page.locator('canvas'),normal=page.locator('#normal');
  for(const label of ['−1 tick','+1 tick']){
    const button=page.getByRole('button',{name:label,exact:true});
    assert.equal(await button.textContent(),label.split(' ')[0]);
  }
  const snapshot=()=>canvas.evaluate(c=>c.toDataURL());
  await canvas.focus();
  assert.ok(await canvas.evaluate(c=>document.activeElement===c));
  const home=await snapshot();
  for(const key of ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown']){
    await page.keyboard.press(key);
    assert.ok((await snapshot())!==home,'Camera unchanged after '+key);
    await page.keyboard.press('Home');
    assert.ok((await snapshot())===home,'Camera did not reset after '+key);
  }
  await normal.check();
  for(const width of [320,375,630,840,1200]){
    await page.setViewportSize({width,height:840});
    const layout=await page.evaluate(()=>{
      const box=selector=>document.querySelector(selector).getBoundingClientRect();
      const targets=[...document.querySelectorAll('button,select,#timeline,#moments label')];
      return {
        fits:document.documentElement.scrollWidth<=innerWidth,
        below:box('#contact').top>=box('canvas').bottom,
        small:targets.filter(t=>t.offsetWidth<44||t.offsetHeight<44).map(t=>t.id||t.textContent)
      };
    });
    assert.deepEqual(layout.small,[],'Undersized control at width '+width);
    assert.ok(layout.fits,'Horizontal scrolling at width '+width);
    if(width<=860)assert.ok(layout.below,'Contact obscures canvas at width '+width);
    if(width===320)await page.screenshot({path:path.join(out,'Mooring-320-normal.png'),fullPage:true});
  }
  await normal.uncheck();
}
async function inspect(page){
  const ui=id=>page.locator('#'+id);
  const stamp=async()=>Number(await ui('timeline').inputValue());
  assert.equal(await stamp(),240);
  await checkControls(page);
  await ui('passes').selectOption('1');
  const rough=await ui('extension').textContent();
  await ui('passes').selectOption('16');
  assert.notEqual(rough,await ui('extension').textContent());
  for(const t of [90,240,350,361,480,608]){
    await page.locator('[data-t="'+t+'"]').click();
    assert.equal(await stamp(),t);
    assert.equal(await ui('lock').textContent(),t>360&&t<510?'Free':'Pinned');
    if(t===350)assert.ok(parseFloat(await ui('excess').textContent())>500);
    if(t===240||t===480)assert.ok(Number(await ui('contacts').textContent())>0);
    await page.screenshot({path:path.join(out,'Mooring-'+t+'.png')});
    if(t===240){
      await ui('normal').check();
      assert.match(await ui('contact').textContent(),/Sphere [12]/);
      await page.screenshot({path:path.join(out,'Mooring-normal.png')});
      await ui('normal').uncheck();
    }
  }
  await ui('back').click();
  assert.equal(await stamp(),607);
  await ui('next').click();
  assert.equal(await stamp(),608);
  await page.locator('[data-t="1"]').click();
  await ui('play').click();
  await page.waitForFunction(()=>Number(document.querySelector('#timeline').value)>8);
  await ui('play').click();
  const before=await stamp();
  await page.waitForTimeout(80);
  assert.equal(await stamp(),before);
  // A diagnostic viewer should survive a deliberate GPU reset when
  // the host exposes the loss extension.
  const recovery=await page.evaluate(async()=>{
    const canvas=document.querySelector('canvas'),gl=canvas.getContext('webgl2');
    const probe=gl.getExtension('WEBGL_lose_context');
    if(!probe)return false;
    return new Promise((resolve,reject)=>{
      const timeout=setTimeout(()=>reject(Error('WebGL recovery timed out')),5000);
      canvas.addEventListener('webglcontextlost',()=>setTimeout(()=>probe.restoreContext(),80),{once:true});
      canvas.addEventListener('webglcontextrestored',()=>{clearTimeout(timeout);resolve(true);},{once:true});
      probe.loseContext();
    });
  });
  assert.equal(await stamp(),before);
  assert.equal(await ui('warning').textContent(),'');
  assert.equal(await ui('play').isEnabled(),true);
  assert.equal(await page.locator('canvas').isVisible(),true);
  const renderer=await page.evaluate(()=>{
    const gl=document.querySelector('canvas').getContext('webgl2');
    const info=gl.getExtension('WEBGL_debug_renderer_info');
    if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL failed');
    return gl.getParameter(info?info.UNMASKED_RENDERER_WEBGL:gl.RENDERER);
  });
  return {renderer,recovery};
}
const launch=(...extra)=>chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
  args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run',...extra]});
async function fallback(){
  const browser=await launch('--disable-webgl');
  try{
    const tab=await browser.newPage({viewport:{width:320,height:710}}),errors=[];
    tab.on('pageerror',e=>errors.push(e.message));
    await tab.setContent(fs.readFileSync(path.join(out,'Mooring.html'),'utf8'));
    assert.deepEqual(errors,[]);
    const notice=tab.locator('#stage [role=alert]');
    assert.match(await notice.textContent(),/WebGL 2/);
    assert.equal(await notice.isVisible(),true);
    assert.equal(await tab.locator('canvas:visible,button:visible,select:visible,input:visible').count(),0);
    assert.equal(await tab.locator('button:enabled,input:enabled,select:enabled').count(),0);
    const bounds=await notice.boundingBox();
    assert.ok(bounds.y+bounds.height<=710,'Failure explanation below the fold');
    await tab.screenshot({path:path.join(out,'Mooring-fallback.png')});
  }finally{await browser.close();}
}
(async()=>{
  await fallback();
  const browser=await launch();
  try{
    const tab=await browser.newPage({viewport:{width:1200,height:840}});
    const errors=[];
    tab.on('pageerror',e=>errors.push(e.message));
    await tab.route('**/*',r=>{errors.push('unexpected request');return r.abort();});
    await tab.setContent(fs.readFileSync(path.join(out,'Mooring.html'),'utf8'));
    assert.deepEqual(errors,[]);
    await compare(tab);
    const {renderer,recovery}=await inspect(tab);
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({
      engine:browser.version(),node:process.version,renderer,recovery,keyboard:true,narrow:true,without_webgl:true,size_wasm:api.px_cable_meta(3)}));
    console.log('Chrome',browser.version(),renderer);
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
