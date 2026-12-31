// The cinematic look with WebGL 2 on a replay of a game with lamps: a lost
// context, a change of quality while it runs and a browser without half-float
// pictures must all end in the picture that belongs to them.
// usage: node browser/play/checks/cinema.cjs REPLAY_FOLDER TICK NEW_PROOF_DIRECTORY
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const {readFileSync,mkdirSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const [,,root,tick,dir]=process.argv;
if(!dir)throw Error('node browser/play/checks/cinema.cjs REPLAY_FOLDER TICK NEW_PROOF_DIRECTORY');
const origin='https://parallax.invalid/';
(async()=>{
  mkdirSync(dir);
  const files=JSON.parse(readFileSync(join(root,'parallax-web.json'))).files;
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,chromiumSandbox:true,
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking']});
  const errors=[];
  async function open(query,poor=false){
    const p=await browser.newPage({offline:true,viewport:{width:1280,height:720},deviceScaleFactor:1});
    p.on('pageerror',e=>errors.push(e.message));
    p.on('console',m=>{if(/GL_|WebGL/.test(m.text()))errors.push(m.text());});
    await p.route('**/*',route=>{
      const url=route.request().url(),path=url.slice(origin.length).split('?')[0];
      if(!url.startsWith(origin)||!Object.hasOwn(files,path)||path.includes('..'))return route.abort();
      // The page keeps its view to itself. Hand it to this check.
      if(path.endsWith('/play/main.js'))return route.fulfill({contentType:'text/javascript',body:readFileSync(join(root,path),'utf8')
        .replace('window.parallaxPlay=','window.playView=()=>view;window.parallaxPlay=')});
      return route.fulfill({path:join(root,path)});
    });
    await p.addInitScript(poor=>{
      const proto=WebGL2RenderingContext.prototype,ask=proto.getExtension;
      proto.getExtension=function(name){return poor&&/color_buffer/.test(name)?null:ask.call(this,name);};
      // Count what is drawn into half-float pictures.
      window.rich=0;
      const blit=proto.blitFramebuffer;
      proto.blitFramebuffer=function(...a){if(a[8]&this.DEPTH_BUFFER_BIT)window.rich++;return blit.apply(this,a);};
    },poor);
    await p.goto(origin+'index.html?backend=webgl2'+query);
    await p.waitForFunction(()=>window.parallaxPlay);
    return p;
  }
  const show=async(p,name)=>{
    const row=await p.evaluate(at=>window.parallaxPlay.seek(at),+tick);
    const rich=await p.evaluate(()=>{const n=window.rich;window.rich=0;return n>0;});
    const png=await p.locator('#view').screenshot({path:join(dir,name+'.png')});
    const lost=await p.evaluate(()=>document.querySelector('#view').getContext('webgl2').getError());
    assert.equal(lost,0,name+': WebGL error '+lost);
    return {digest:row.digest,rich,png};
  };
  // The largest difference of a colour value. A driver may round one step differently.
  const apart=(p,...pngs)=>p.evaluate(async pngs=>{
    const [a,b]=await Promise.all(pngs.map(async s=>{
      const image=await createImageBitmap(await (await fetch('data:image/png;base64,'+s)).blob());
      const c=new OffscreenCanvas(image.width,image.height).getContext('2d');
      c.drawImage(image,0,0);return c.getImageData(0,0,image.width,image.height).data;
    }));
    if(a.length!==b.length)return 255;
    let most=0;
    for(let i=0;i<a.length;i++)most=Math.max(most,Math.abs(a[i]-b[i]));
    return most;
  },pngs.map(b=>b.toString('base64')));
  try{
    const p=await open('&tier=high'),high=await show(p,'high');
    assert.ok(high.rich,'High did not draw the cinematic picture.');
    await p.evaluate(()=>{
      const ext=document.querySelector('#view').getContext('webgl2').getExtension('WEBGL_lose_context');
      const back=new Promise(done=>document.querySelector('#view').addEventListener('webglcontextrestored',done,{once:true}));
      ext.loseContext();
      setTimeout(()=>ext.restoreContext(),200);
      return back;
    });
    const again=await show(p,'restored');
    assert.ok(again.rich&&await apart(p,again.png,high.png)<=1,'The picture changed after a lost context.');
    // As pace.js does when a frame is too slow, and back.
    const retier=tier=>p.evaluate(tier=>{
      const {stage}=window.playView();
      delete stage.retier;stage.retier(tier);stage.retier=()=>{}; // a replay sets its own at each step
    },tier);
    await retier(2);const down=await show(p,'down');
    await retier(0);const up=await show(p,'up');
    assert.ok(!down.rich&&up.rich&&await apart(p,up.png,high.png)<=1,'The picture changed after a lower quality.');
    const medium=await show(await open('&tier=medium'),'medium'),low=await show(await open('&tier=low'),'low');
    assert.ok(medium.rich&&!low.rich,'Medium is cinematic and low is plain.');
    assert.ok(await apart(p,down.png,low.png)<=1,'Low after high differs from low.');
    const poor=await show(await open('&tier=high',true),'poor');
    assert.ok(!poor.rich,'Drew into half-float pictures without the extension.');
    for(const row of [again,down,up,medium,low,poor])assert.equal(row.digest,high.digest);
    assert.deepEqual(errors,[]);
    console.log('Cinematic look with WebGL 2: lost context, three qualities and the plain path hold.');
  }finally{
    writeFileSync(join(dir,'report.json'),JSON.stringify({errors},null,2));
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
