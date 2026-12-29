// Run actual in-browser game unmodified. Only use visible state, keyboard,
// and CDP touch events. No readbacks or screenshots in the timed sample.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url'), fs=require('node:fs'), path=require('node:path');
const [, , input, output] = process.argv;
if(!input || !output) throw new Error('Usage: node live.cjs GAME.html OUT_DIRECTORY');
const url=pathToFileURL(input).href;
fs.mkdirSync(output,{recursive:true});
let browser;
(async()=>{
 const headless=true;
 const args=['--mute-audio','--disable-background-networking','--disable-extensions','--no-first-run',...(process.env.HW==='0'
   ? ['--use-angle=swiftshader','--enable-unsafe-swiftshader']
   : ['--enable-gpu','--use-angle=gl','--ignore-gpu-blocklist'])];
 browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',headless,args});
 const p=await browser.newPage({viewport:{width:1366,height:768},hasTouch:true});
 const issues=[];
 await p.context().setOffline(true);
 // A game embedded in a frame with gamepad access denied must keep running.
 await p.addInitScript(()=>Object.defineProperty(navigator,'getGamepads',{
   value(){throw new DOMException('Disabled by host','SecurityError');}
 }));
 p.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('Unexpected HTTP request');});
 p.on('pageerror',e=>issues.push(e.message.slice(0,300)));
 p.on('console',e=>{if(e.type()==='error'||/WebGL: INVALID|GL_INVALID|shader compilation failed/i.test(e.text()))issues.push(e.text().slice(0,300));});
 p.setDefaultTimeout(30000);
 const cdp=await p.context().newCDPSession(p);
 async function swipe(x,y){
  for(const [type,dx,dy] of [['touchStart',0,0],['touchMove',x,y],['touchEnd',0,0]]){
    await cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x:610+dx,y:450+dy}]});
  }
 }
 const until=d=>p.waitForFunction(n=>parseInt(document.querySelector('#metres').textContent.replaceAll(',',''),10)>=n,d);
 const mode=name=>p.waitForFunction(v=>document.body.dataset.mode===v,name);
 await p.goto(url);await mode('menu');
 const gpu=await p.evaluate(()=>{const gl=document.querySelector('#view').getContext('webgl2');return gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info')?.UNMASKED_RENDERER_WEBGL??gl.RENDERER);});
 console.log(browser.version(),gpu);
 await swipe(-100,0);
 assert.equal(await p.locator('#runner').innerText(),'NOVA');
 await p.keyboard.press('ArrowRight');
 assert.equal(await p.locator('#runner').innerText(),'KITE');
 await p.locator('#start').click();
 await until(10);
 await p.evaluate(()=>{
  window.samples=[];
  let last=performance.now();
  requestAnimationFrame(function check(now){
    if(document.body.dataset.mode!=='run')return;
    if(now>last)window.samples.push(now-last);
    last=now;requestAnimationFrame(check);
  });
 });
 await until(46);await swipe(-100,0);
 await until(105);await p.keyboard.press('ArrowUp');
 await until(125);await p.keyboard.press('ArrowRight');
 await until(185);await swipe(0,100);
 await until(205);await p.keyboard.press('ArrowRight');
 await until(239);
 const result=await p.evaluate(()=>{
    const a=window.samples.sort((a,b)=>a-b);
    const q=f=>Math.round(a[Math.floor((a.length-1)*f)]*100)/100;
    const value=id=>document.getElementById(id).textContent;
    return {resolution:[innerWidth,innerHeight],frames:a.length,median:q(.5),p95:q(.95),p99:q(.99),worst:q(1),over33ms:a.filter(x=>x>33).length,score:value('score'),distance:value('metres'),coins:value('bank'),shield:getComputedStyle(document.getElementById('shield')).display};
 });
 console.log('10–239m, rAF intervals ms, headless, no presentation or GPU timer',JSON.stringify(result));
 assert.equal(result.shield,'table');
 assert.ok(result.frames>0 && Number(result.coins)>30 && Number(result.score.replaceAll(',',''))>600);
 assert.equal(await p.evaluate(()=>document.querySelector('#view').getContext('webgl2').getError()),0);
 await p.evaluate(()=>window.dispatchEvent(new Event('blur')));await mode('paused');
 const atPause=await p.locator('#metres').innerText();
 await p.waitForTimeout(350);
 assert.equal(await p.locator('#metres').innerText(),atPause);
 await p.locator('#retry').click();await mode('run');
 await until(244);
 assert.notEqual(await p.locator('#metres').innerText(),atPause);
 await p.keyboard.press('Escape');
 await p.locator('#home').click();await mode('menu');
 assert.deepEqual(issues,[]);
 fs.writeFileSync(path.join(output,'live.json'), JSON.stringify({chrome:browser.version(),gpu,
   interval:'Headless requestAnimationFrame intervals (ms), visible distance 10–239 m, no readbacks during sample',
   ...result},null,2)+'\n');
 console.log('PASS touch selection, swipe dodge, keyboard jump, swipe slide, shield retained, focus loss, resume, return home');
})().catch(e=>{console.error(String(e).slice(0,500));process.exitCode=1;}).finally(()=>browser?.close());
