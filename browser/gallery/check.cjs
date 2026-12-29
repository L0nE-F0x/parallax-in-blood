// Offline integration test for an exported grid page. No runtime injection.
const assert=require('node:assert/strict');
const {mkdirSync}=require('node:fs');
const {join}=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const [,,input,output]=process.argv;
if(!input||!output)throw new Error('Usage: node gallery/check.cjs INPUT.html OUT_DIRECTORY');
mkdirSync(output,{recursive:true});
let browser;
(async()=>{
  const gpu=process.env.HW==='0'?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:
    ['--enable-gpu','--use-angle=gl','--ignore-gpu-blocklist'];
  browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',
    headless:true,args:['--disable-background-networking','--disable-extensions',...gpu]});
  const page=await browser.newPage({viewport:{width:1366,height:768},hasTouch:true});
  await page.context().setOffline(true);
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message.slice(0,200)));
  page.on('console',message=>{
    if(message.type()==='error'||/INVALID_OPERATION|GL_INVALID|shader compilation failed/i.test(message.text()))
      errors.push(message.text().slice(0,200));
  });
  page.on('request',request=>{if(/^https?:/.test(request.url()))errors.push('Unexpected network dependency');});
  await page.goto(pathToFileURL(input).href);
  await page.waitForFunction(()=>document.body.dataset.mode!=='loading');
  assert.equal(await page.getAttribute('body','data-mode'),'gallery',await page.textContent('#message'));
  const shot=async name=>{
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))));
    const state=await page.evaluate(()=>({
      error:document.querySelector('canvas').getContext('webgl2').getError(),
      width:document.body.scrollWidth,target:innerWidth,scale:document.querySelector('#scale').textContent
    }));
    assert.equal(state.error,0);
    assert.equal(state.width,state.target);
    await page.screenshot({path:join(output,'grid-'+name+'.jpg'),quality:93});
    return state.scale;
  };
  const initial=await shot('scene');
  const count=await page.evaluate(()=>window.parallax.instances.length);
  assert.equal(await page.locator('#focus option').count(),count+1);
  if(count){
    await page.selectOption('#focus',{index:1});
    assert.match(await page.textContent('#count'),/X .* Z .* H /);
    await shot('object');
  }
  await page.click('#fit');
  await page.keyboard.press('+');
  assert.notEqual(await shot('zoom'),initial);
  await page.keyboard.press('g');
  assert.equal(await page.getAttribute('#grid','aria-pressed'),'false');
  await page.keyboard.press('g');
  await page.keyboard.press('t');
  await shot('plan');
  await page.mouse.move(400,340);await page.mouse.down();
  await page.mouse.move(570,220,{steps:5});await page.mouse.up();
  await page.keyboard.press('f');
  assert.equal(await shot('fit'),initial);
  await page.setViewportSize({width:390,height:844});await shot('portrait');
  await page.setViewportSize({width:642,height:348});await shot('narrow');
  await page.setViewportSize({width:1366,height:768});
  const loss=await page.evaluate(()=>{
    const gl=document.querySelector('canvas').getContext('webgl2');
    const ext=gl.getExtension('WEBGL_lose_context');
    if(!ext)return false;
    ext.loseContext();setTimeout(()=>ext.restoreContext(),450);return true;
  });
  if(loss){
    await page.waitForSelector('body[data-mode=loading]');
    await page.waitForSelector('body[data-mode=gallery]');
    await shot('restored');
  }
  assert.deepEqual(errors,[]);
  console.log('Offline gallery verified.',await page.textContent('#count'),'Context restoration:',loss?'passed':'unavailable');
})().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>browser?.close());
