// Run the actual offline export on the same input timeline as tools/test_live.py.
// Playwright supplies the window. Only the animation timestamps are simulated.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const {pathToFileURL}=require('node:url'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [,,pageFile,out,expected]=process.argv;

// Capture the next scheduled callbacks when the title is ready. The test
// clock advances in one place, including after resume and during a stall.
function clock(){
  const real=requestAnimationFrame.bind(window);
  let held=false,now=1000,next=[],report;
  window.requestAnimationFrame=fn=>held?next.push(fn):real(t=>held?next.push(fn):fn(t));
  window.__pxObserve=o=>{report={tick:o.tick,digest:o.digest};};
  window.takeClock=async()=>{
    held=true;
    await new Promise(resolve=>real(()=>real(resolve)));
    document.querySelector('#start').click();
    return window.step(0);
  };
  window.step=ms=>{
    now+=ms;
    const calls=next;next=[];
    if(!calls.length)throw new Error('no animation callback');
    for(const fn of calls)fn(now);
    return {...report,mode:document.body.dataset.mode};
  };
  window.key=(name,on)=>{
    const code=name==='space'?'Space':'Key'+name.toUpperCase();
    window.dispatchEvent(new KeyboardEvent(on?'keydown':'keyup',{code,bubbles:true,cancelable:true}));
  };
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  const trip=async(name,run,args)=>{
    const c=await browser.newContext({viewport:{width:640,height:480},offline:true}),p=await c.newPage(),faults=[];
    try{
      p.on('pageerror',e=>faults.push(e.message));
      p.on('console',m=>{if(m.type()==='error')faults.push(m.text());});
      await p.addInitScript(clock);
      await p.goto(pathToFileURL(pageFile).href);
      await p.waitForFunction(()=>document.body.dataset.mode==='menu');
      const start=await p.evaluate(()=>window.takeClock());
      assert.equal(start.mode,'play');assert.equal(start.tick,0);
      const result=await p.evaluate(run,args);
      if(Array.isArray(args)){
        if(process.env.PARALLAX_KEEP)await p.screenshot({path:path.join(out,name+'.png'),timeout:8000});
        result.save=await p.evaluate(()=>{
          window.key('p',true);window.key('p',false);
          if(document.body.dataset.mode!=='paused')throw new Error('no pause');
          const key=Object.keys(localStorage).find(k=>k.startsWith('parallax.play.')&&k.endsWith('.save'));
          return localStorage.getItem(key);
        });
      }
      assert.deepEqual(faults,[],name);
      return result;
    }finally{await c.close();}
  };
  try{
    const schedule=JSON.parse(fs.readFileSync(path.join(out,'intervals.json'),'utf8'));
    for(const [hz,intervals] of Object.entries(schedule)){
      const result=await trip(hz,frames=>{
        let keys=[],last,before,stall;
        for(const [ms,down] of frames){
          for(const key of keys)if(!down.includes(key))window.key(key,false);
          for(const key of down)if(!keys.includes(key))window.key(key,true);
          keys=down;
          before=last;
          last=window.step(ms);
          if(last.mode!=='play')throw new Error('unexpected screen '+last.mode);
          if(ms>250)stall=last.tick-before.tick;
        }
        return {...last,stall};
      },intervals);
      assert.equal(result.stall,30);assert.equal(result.tick,270);assert.equal(result.digest,expected);
      fs.writeFileSync(path.join(out,hz+'.pxsave'),Buffer.from(result.save,'base64'));
      console.log(hz,'Hz',result.tick,result.digest);
    }
    // At 144 Hz a key can be pressed between simulation ticks. Losing the
    // window before that tick must cancel the tap, as in the desktop player.
    const tap=async kind=>trip(kind,kind=>{
      const pad=kind.startsWith('pad'),normal=kind==='play'||kind==='pad';
      const south={pressed:false};
      if(pad){
        navigator.getGamepads=()=>[{connected:true,buttons:[south],axes:[0,0,0,0]}];
        window.dispatchEvent(new Event('gamepadconnected'));window.step(0);
        south.pressed=true;
      }else if(kind!=='idle')window.key('space',true);
      const first=window.step(1000/144);
      south.pressed=false;window.key('space',false);
      if(first.tick!==0)throw new Error('the tap did not fall between two ticks');
      if(!normal){
        window.dispatchEvent(new Event('blur'));
        if(window.step(600).mode!=='paused')throw new Error('the lost window kept playing');
        document.querySelector('#resume').click();window.step(0);
      }
      return window.step(100);
    },kind);
    const idle=await tap('idle'),held=await tap('play'),blur=await tap('blur');
    assert.equal(idle.tick,12);assert.equal(held.tick,12);
    assert.notEqual(held.digest,idle.digest,'short tap disappeared');
    assert.deepEqual(blur,idle,'an old tap fired on resume');
    assert.deepEqual(await tap('pad'),held,'short gamepad press disappeared');
    assert.deepEqual(await tap('pad-blur'),idle,'a gamepad tap fired on resume');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
