// Compare the same exported game and camera, including a direct sky and sea
// probe, in isolated headless browsers. The original file is never modified.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'),path=require('node:path');
const [input,out]=process.argv.slice(2);
if(!input||!out)throw new Error('Usage: node browser/gpu/check_rail.cjs Railrift.html OUTPUT_DIRECTORY');
const hw=process.env.HW!=='0';

function inject(){
  let queued,ticks=0;
  const canvas=document.createElement('canvas');
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  function capture(stats){
    const {canvas:surface,gl}=view.renderer,{width,height}=surface;
    let rgba;
    if(gl){
      // Read the resolved framebuffer in the drawing task. A 2D canvas
      // copy can see only the clear on a non-preserved ANGLE backbuffer,
      // even after finish(). Normalize GL's bottom-left origin for comparison.
      const stride=width*4,raw=new Uint8Array(height*stride);
      gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,raw);
      if(gl.getError())throw Error('WebGL frame error');
      rgba=new Uint8Array(raw.length);
      for(let y=0;y<height;y++)rgba.set(raw.subarray(y*stride,(y+1)*stride),(height-1-y)*stride);
    }else{
      // Keep WebGPU's real presentation configuration. Copy synchronously
      // before this turn returns the texture to the compositor.
      canvas.width=width;canvas.height=height;
      ctx.drawImage(surface,0,0);
      rgba=ctx.getImageData(0,0,width,height).data;
    }
    let result='';
    for(let j=0;j<rgba.length;j+=8192)result+=String.fromCharCode(...rgba.subarray(j,j+8192));
    return {pixels:btoa(result),stats:{...stats},backend:view.renderer.backend,mode,ticks,score:run?.score};
  }
  window.railTest={
    runTo(distance){
      while(distance&&mode==='run'&&run.distance<distance&&ticks<24000){
        const row=run.rows.find(r=>r.distance>run.distance-9);
        if(row.lane!==run.lane)run.input(row.lane<run.lane?'left':'right');
        if(row.action&&queued!==row&&(row.distance-run.distance)/run.speed<=.4){
          run.input(row.action);queued=row;
        }
        step(1/60);ticks+=2;
      }
      clock=1+ticks/120;
      const stats=view.draw(mode,profile.pilot,run,clock,.4,clock-selection);
      monitor.frame(clock*1000,stats,run?.tick??0,view.renderer.label);
      return capture(stats);
    },
    async sky(stage,blend){
      const {Node}=await import('px/engine/scene.js');
      const {addSky}=await import('px/railway/world-sky.js');
      const scene=new Node();
      addSky(scene)(740,23,stage,blend);
      const stats=view.renderer.render(scene,{eye:[0,4,0],target:[0,1,-12],fov:76});
      const shot=capture(stats);
      if(view.renderer.gl)scene.disposeBackground(view.renderer.gl);
      return shot;
    },
    device(){
      const {gl,device}=view.renderer;
      if(gl)return {name:gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info')?.UNMASKED_RENDERER_WEBGL??gl.RENDERER)};
      const info=device.adapterInfo;
      return {name:info.vendor+' '+info.architecture,software:info.isFallbackAdapter};
    },
    lose(){view.renderer.device.destroy();},
  };
}

function patch(html){
  const map=/<script type="importmap">([\s\S]*?)<\/script>/.exec(html);
  assert.ok(map,'Expected standalone HTML');
  const json=JSON.parse(map[1]),id='px/arcade/main.js';
  const [type,body]=json.imports[id].split(',');
  const src=Buffer.from(body,'base64').toString();
  assert.ok(src.includes('requestAnimationFrame(frame);')&&src.includes('crypto.getRandomValues('));
  const code=src.replaceAll('requestAnimationFrame(frame);','').replace('crypto.getRandomValues(new Uint32Array(1))[0]','0');
  json.imports[id]=type+','+Buffer.from(code+'\n('+inject.toString()+')();').toString('base64');
  return html.replace(map[1],()=>JSON.stringify(json));
}

const reference={};
function record(name,shot,backend){
  assert.equal(shot.backend,backend,name);
  const data=Buffer.from(shot.pixels,'base64');
  delete shot.pixels;
  delete shot.backend;
  assert.equal(data.length,800*450*4);
  assert.ok(data.some((v,i)=>i%4!==3&&Math.abs(v-data[i%4])>24),backend+' '+name+' empty frame');
  if(backend==='webgl2'){reference[name]={data,shot};return;}
  const old=reference[name];
  assert.deepEqual(shot,old.shot);
  let sum=0,large=0;
  for(let i=0;i<data.length;i+=4){
    const delta=(Math.abs(old.data[i]-data[i])+Math.abs(old.data[i+1]-data[i+1])+Math.abs(old.data[i+2]-data[i+2]))/3;
    sum+=delta;
    if(delta>=24)large++;
  }
  const mean=sum/(data.length/4),fraction=large/(data.length/4);
  console.log(name,shot.stats.calls,'color',shot.stats.shadowCalls,'shadow',mean.toFixed(3),'mean RGB error',fraction.toFixed(4),'fraction over 24');
  assert.ok(mean<5&&fraction<.04,'inspect '+name+' screenshots');
}

async function run(file,backend){
  const gpu=backend==='webgpu';
  const args=hw?['--enable-gpu','--ignore-gpu-blocklist','--use-angle=gl']:
    ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=vulkan','--use-vulkan=swiftshader','--enable-features=Vulkan','--enable-unsafe-webgpu'];
  if(gpu&&hw)args.push('--use-vulkan=native','--enable-features=Vulkan');
  const b=await chromium.launch({headless:true,executablePath:process.env.CHROME||'/usr/bin/google-chrome-stable',
    args:[...args,'--mute-audio','--disable-background-networking','--disable-extensions','--no-first-run']});
  try{
    const p=await b.newPage({viewport:{width:800,height:450}});
    p.setDefaultTimeout(10000);
    await p.context().setOffline(true);
    const errors=[];
    p.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('offline player requested network');});
    p.on('pageerror',e=>{console.error(e.message.slice(0,420));errors.push(e.message.slice(0,420));});
    p.on('console',e=>{if(e.type()==='error'||e.type()==='warning'){
      console.log(e.text().slice(0,450));if(e.type()==='error')errors.push(e.text().slice(0,450));
    }});
    await p.goto(pathToFileURL(file).href+'?backend='+backend);
    await p.waitForFunction(()=>document.body.dataset.mode==='menu');
    const info=await p.evaluate(()=>({...document.querySelector('#view').dataset}));
    assert.equal(info.backend,backend,JSON.stringify(info));
    const device=await p.evaluate(()=>window.railTest.device());
    console.log(backend,device.name);
    if(gpu)assert.equal(device.software,!hw);
    async function snap(name,shot){
      assert.equal(shot.mode,name==='menu'?'menu':'run',name);
      await p.screenshot({path:path.join(out,backend+'-'+name+'.jpg'),quality:93});
      record(name,shot,backend);
    }
    await snap('menu',await p.evaluate(()=>window.railTest.runTo(0)));
    await p.keyboard.press('Enter');
    for(const [d,name] of [[111,'jump'],[188,'slide'],[311,'transition'],[460,'canyon'],[742,'neon']]){
      await snap(name,await p.evaluate(d=>window.railTest.runTo(d),d));
    }
    for(const [stage,name] of [[0,'sky'],[2,'stars']]){
      await snap(name,await p.evaluate(n=>window.railTest.sky(n,0),stage));
    }
    await p.keyboard.press('F3');
    await p.evaluate(()=>{window.railTest.runTo(744);});
    assert.match(await p.locator('#monitor').innerText(),gpu?/WebGPU/:/WebGL 2/);
    if(gpu&&!hw){
      await p.evaluate(()=>window.railTest.lose());
      await p.waitForFunction(()=>document.querySelector('#view').dataset.backend==='webgl2'&&document.body.dataset.mode==='paused');
      await p.keyboard.press('Enter');
      const restored=await p.evaluate(()=>window.railTest.runTo(765));
      assert.equal(restored.mode,'run');assert.equal(restored.backend,'webgl2');
      assert.ok(restored.stats.calls>0);
      await p.screenshot({path:path.join(out,'fallback.jpg'),quality:93});
      console.log('WebGPU device loss, pause, resume on WebGL 2 passed');
    }
    assert.deepEqual(errors,[]);
  }finally{await b.close();}
}

(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const dir=fs.mkdtempSync(path.join(out,'render-')),file=path.join(dir,'game.html');
  try{
    fs.writeFileSync(file,patch(fs.readFileSync(input,'utf8')),{flag:'wx'});
    await run(file,'webgl2');await run(file,'webgpu');
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
})().catch(e=>{console.error(String(e).slice(0,650));process.exitCode=1;});
