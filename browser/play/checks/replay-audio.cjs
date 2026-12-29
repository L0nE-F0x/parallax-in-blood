// Drive a normal single-file HTML export from the gamepad. Use the player's
// actual Web Audio graph. Render between frames on Chromium's offline clock,
// which we can stop to take readings without waiting for a physical device.
// node browser/play/checks/replay-audio.cjs GAME.html TICKS [X Z]
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const [,,file,total,x=0,z=0]=process.argv;

async function run(){
  if(!Number.isInteger(+total)||total<2||total>360||![x,z].every(v=>Number.isInteger(+v)&&Math.abs(+v)<=100))
    throw Error('Use 2..360 ticks and integer gamepad axes from -100 to 100');
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,
    args:['--mute-audio','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking','--no-first-run']});
  try{
    const context=await browser.newContext({offline:true,viewport:{width:480,height:270}});
    const page=await context.newPage(),errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
    await page.goto(pathToFileURL(file).href);
    await page.waitForFunction(()=>document.body.dataset.mode==='menu',null,{timeout:20000});
    const result=await page.evaluate(async({ticks,x,z})=>{
      // Advance the same regular frame loop at 60 Hz. The separate seek()
      // export for screenshots deliberately has no sounds.
      const frames=[],nativeFrame=window.requestAnimationFrame;
      window.requestAnimationFrame=fn=>frames.push(fn);
      await new Promise(done=>nativeFrame(()=>done()));
      let report;
      const changes=[];
      window.__pxObserve=({tick,status,digest,sound})=>{
        report={tick,status,digest};
        if(!changes.length||JSON.stringify(changes.at(-1).sound)!==JSON.stringify(sound))changes.push({tick,sound});
      };
      navigator.getGamepads=()=>[{connected:true,axes:[x/100,z/100],buttons:[]}];
      window.dispatchEvent(new Event('gamepadconnected'));
      const {Sound}=await import('px/play/sound.js');
      let sound,playing=false;
      const unlock=Sound.prototype.unlock;
      Sound.prototype.unlock=function(){sound=this;return unlock.call(this);};
      const rate=48000,length=ticks*rate/120;
      window.AudioContext=class extends OfflineAudioContext{
        // Two spare render quanta for the final game frame, outside the clip.
        constructor(){super(2,length+256,rate);}
        // The gesture opens audio. Ignore the menu click, then present an
        // active clock to the player while each offline frame is scheduled.
        get state(){return playing?'running':'suspended';}
      };
      document.querySelector('#start').click();
      if(!sound?.mixer||document.body.dataset.mode!=='play')throw Error('Could not start the game');
      const c=sound.context;
      const ready=async()=>{while(sound.mixer.waiting.size)await Promise.all(sound.mixer.waiting);};
      await ready();
      playing=true;
      const work=[];
      for(let tick=0;;tick=Math.min(ticks,tick+2)){
        work.push(c.suspend(tick/120).then(async()=>{
          for(const fn of frames.splice(0))fn(1000+tick*1000/120);
          await ready();
          await c.resume();
        }));
        if(tick===ticks)break;
      }
      const [out]=await Promise.all([c.startRendering(),...work]);
      const stereo=new DataView(new ArrayBuffer(length*4));
      for(let k=0;k<2;k++){
        const samples=out.getChannelData(k);
        for(let i=0;i<length;i++)stereo.setInt16(i*4+k*2,Math.round(Math.max(-1,Math.min(1,samples[i]))*32767),true);
      }
      let raw='';
      const bytes=new Uint8Array(stereo.buffer);
      for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      return {rate,...report,changes,pcm:btoa(raw)};
    },{ticks:+total,x:+x,z:+z});
    if(errors.length)throw Error(errors.slice(0,3).join('\n'));
    console.log(JSON.stringify({chrome:browser.version(),...result}));
  }finally{await browser.close();}
}
run().catch(error=>{console.error(error);process.exit(1);});
