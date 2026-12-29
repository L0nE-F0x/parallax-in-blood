// Build the self-contained viewer for traversal fixtures. The player reads
// the actual GLBs. No image sequence or pre-recorded matrices are embedded.
// node tools/rigs/traverse.cjs RIG_TEST_DIR/traverse NEW.html
const fs=require('node:fs'),path=require('node:path');
const [directory,output]=process.argv.slice(2);
if(!directory||!output)throw new Error('Use traverse.cjs RIG_TEST_DIR/traverse NEW.html');
function read(name,limit){
  const file=path.join(directory,name),info=fs.lstatSync(file);
  if(!info.isFile()||info.size>limit)throw new Error('Expected a small regular fixture file for '+name);
  return fs.readFileSync(file);
}
const models=['Copper-up','Tern-up','Tern'].map(name=>read(name+'.glb',2<<20).toString('base64'));
const reports=['Copper','Tern'].map(name=>JSON.parse(read(name+'.json',65536)));
const heights=reports.map(r=>r.players.height_m);
const intervals=reports[0].bake.contacts.filter(c=>c.swing).map(c=>[c.end,c.swing.landing_tick,c.chain[2]]);
const errors=reports[1].bake.contacts.map(c=>[c.before_max_m,c.after_max_m,c.before_worst_tick,c.chain[2]]);
const data={models,heights,intervals,errors};
if(![...heights,...intervals.flat(),...errors.flat()].every(Number.isFinite))
  throw new Error('Invalid traverse report');

// Link only the engine modules the live scene uses, for opening from file://.
const root=path.join(__dirname,'../../browser');
const imports={},queue=['play/stage.js','play/look.js','skin/model.js','skin/cast.js'];
while(queue.length){
  const key=queue.pop();
  if(imports['px/'+key])continue;
  const code=fs.readFileSync(path.join(root,key),'utf8').replace(/\bfrom\s*['"](\.\.?\/[A-Za-z0-9_./-]+\.m?js)['"]/g,(_,to)=>{
    const next=path.posix.normalize(path.posix.join(path.posix.dirname(key),to));
    queue.push(next);return 'from "px/'+next+'"';
  });
  imports['px/'+key]='data:text/javascript;base64,'+Buffer.from(code).toString('base64');
}

async function play({models,heights,intervals,errors}){
  const [{Stage,Batch},{look,NONE},{loadModel},{Cast}]=await Promise.all(
    ['play/stage.js','play/look.js','skin/model.js','skin/cast.js'].map(name=>import('px/'+name)));
  const $=id=>document.getElementById(id);
  const canvas=$('world'),rail=$('rail'),toggle=$('toggle'),speed=$('speed'),view=$('view'),solve=$('solve');
  const actors=await Promise.all(models.map(s=>loadModel(Uint8Array.from(atob(s),c=>c.charCodeAt(0)))));
  const cast=new Cast(3);
  actors.forEach((m,i)=>cast.add(i,m.rig));
  const stage=new Stage(canvas,{cast}),batches=actors.map(m=>stage.add(new Batch(m.children,1)));
  // Cool fill with a warm key. Use the same tone curve as the cast sheets.
  const rows=new Float32Array(96),sun=[.64,1.18,.8];
  rows.set([...sun.map(v=>v/Math.hypot(...sun)),.85, 2.6,2.33,2.17,1,
    .27,.36,.47,0, .13,.1,.09,.29, .022,.029,.048,5.5, .013,.018,.03,0,
    0,0,0,NONE, .026,.036,.062,18],4);
  rows[44]=1000; // No player at the origin of this two-rig stage.
  rows.set([.34,1.74,-.78,2.18, .65,1.16,1.48,2.2],48);
  rows.set([.63,1.2,2.2,0, .86,.60,.36,0],72);
  const light=look(rows,{ground_style:NONE});
  stage.frame.set(light.rows.subarray(4),36);stage.frame[111]=.75;

  const duration=actors[0].rig.takes[5].ticks;
  if(duration!==720||actors.some(m=>m.rig.takes[5].ticks!==duration))throw new Error('Use the three six-second traversal fixtures.');
  let lost=false,corrected=true,close=false,angle=-Math.PI*.35,grab=null;
  let playing=!matchMedia('(prefers-reduced-motion: reduce)').matches,rate=1,clock=0,last=0,current=-1;
  function label(){
    toggle.textContent=playing?'Pause':'Play';
    solve.setAttribute('aria-pressed',corrected);
    $('correction').textContent=corrected?'Foot IK on':'Foot IK off';
    const mm=1000*Math.max(...errors.map(pair=>pair[corrected?1:0]));
    $('error').textContent=(mm<.01?'<0.01':mm.toFixed(1))+' mm';
    view.setAttribute('aria-pressed',close);
    document.body.classList.toggle('detail',close);
    speed.textContent=rate+'×';
  }
  function draw(){
    if(lost)return;
    const t=current=Math.floor(clock),aspect=canvas.clientWidth/canvas.clientHeight;
    const h=Math.max(close ? 1.68 : 3.02,4.48/aspect);
    const target=[0,close ? .49 : 1.08,0],distance=7.5,pitch=close ? .12 : .195;
    const ratio=Math.min(Math.max(devicePixelRatio,1.4),2,2432/Math.max(canvas.clientWidth,canvas.clientHeight));
    stage.resize(canvas.clientWidth,canvas.clientHeight,ratio);
    stage.aim([0,target[1]+distance*Math.sin(pitch),distance*Math.cos(pitch)],target,
      360*Math.atan(h/(2*distance))/Math.PI,.05,80,light.dir,4.6);
    // On a seek each take is self-contained, with authored rest at both
    // ends. Neither scrubbing nor changing the rig needs a transition.
    cast.clear();
    for(const b of batches)b.count=0;
    [0,corrected?1:2].forEach((slot,i)=>{
      const b=batches[slot],{min,max,center}=actors[slot].bounds;
      const k=heights[i]/(max[1]-min[1]),s=-Math.sin(angle)*k,c=Math.cos(angle)*k;
      const x=(i-.5)*h*aspect*.46;
      cast.pose(slot,i,5,t,0,heights[i]);
      b.data.set([c,0,s,x-c*center[0]-s*center[2], 0,k,0,-k*min[1],
        -s,0,c,s*center[0]-c*center[2], 1,1,1,1, 0,0,0,0, cast.row(i)]);
      b.count=1;
    });
    cast.end();
    if(!stage.render()?.triangles)throw new Error('No visible triangles.');
    rail.value=t;
    $('tick').textContent=String(t).padStart(3,'0')+' / 720';
    const swing=intervals.find(([a,b])=>t>a&&t<b);
    $('support').textContent=swing?(swing[2]===10?'Left swing':'Right swing'):'Both planted';
  }
  function animate(now){
    if(playing&&!lost&&last)clock=(clock+Math.min(100,now-last)*.12*rate)%duration;
    if(Math.floor(clock)!==current)draw();
    last=now;requestAnimationFrame(animate);
  }
  toggle.onclick=()=>{playing=!playing;label();};
  speed.onclick=()=>{rate=rate===1 ? .5 : rate===.5 ? .25 : 1;label();};
  solve.onclick=()=>{corrected=!corrected;label();draw();};
  $('find').onclick=()=>{
    const peak=errors.reduce((a,b)=>a[0]>=b[0]?a:b);
    corrected=false;close=true;playing=false;clock=peak[2];
    angle=(peak[3]===10 ? 1 : -1)*Math.PI*.47;
    label();draw();
  };
  view.onclick=()=>{close=!close;label();draw();};
  rail.oninput=()=>{playing=false;clock=Number(rail.value);label();draw();};
  window.addEventListener('keydown',e=>{
    if(e.code==='Space'&&e.target.tagName!=='BUTTON'){e.preventDefault();toggle.click();}
  });
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);grab=[angle,e.clientX];};
  canvas.onpointermove=e=>{if(grab){angle=grab[0]+(e.clientX-grab[1])*.009;draw();}};
  canvas.onlostpointercapture=()=>{grab=null;};
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();lost=true;$('notice').textContent='Waiting for graphics recovery…';
  });
  canvas.addEventListener('webglcontextrestored',()=>{
    stage.restore();lost=false;draw();$('notice').textContent='';
  });
  window.addEventListener('resize',draw);
  label();draw();$('notice').textContent='';requestAnimationFrame(animate);
}

const html=`<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' data:; style-src 'unsafe-inline'; img-src data: blob:">
<title>Traverse · Parallax</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:dark;--ice:#b0c6da;--ink:#101a2a;--cyan:#84eee1;--line:#ffffff28}
body{margin:0;background:var(--ink);color:#f3f4f6;font:15px system-ui,sans-serif;height:100dvh;min-height:440px;display:flex;flex-direction:column}
header,footer,.row,.buttons,.name{display:flex;align-items:center;gap:12px}
header,footer{padding:15px 3vw;justify-content:space-between;flex-wrap:wrap}
header{border-bottom:1px solid var(--line)}
footer{border-top:1px solid var(--line)}
h1{font-size:clamp(22px,2.1vw,32px);font-weight:630;letter-spacing:-.05em;margin:3px 0 0}
small,output,.name{font:600 12px ui-monospace,monospace;color:var(--ice)}
small{text-transform:uppercase;letter-spacing:.14em;font-size:11px}
button{cursor:pointer;border:1px solid var(--line);background:#ffffff09;color:white;font:600 14px system-ui,sans-serif;border-radius:9px;padding:11px 16px}
button[aria-pressed=true]{background:#17373f;border-color:#38817e;color:var(--cyan)}
button:hover{border-color:white}
#toggle{background:var(--cyan);border-color:transparent;color:#0e2a32;min-width:85px}
#speed{min-width:70px}
#rail{width:100%;flex:1 1 100px;min-width:60px;accent-color:var(--cyan);cursor:ew-resize;margin:0}
main{position:relative;flex:1;min-height:230px}
canvas{display:block;width:100%;height:100%;position:absolute;inset:0;cursor:grab;touch-action:none}
canvas:active{cursor:grabbing}
.name{position:absolute;top:4%;transform:translateX(-50%);pointer-events:none;white-space:nowrap}
.name b{font:600 17px system-ui,sans-serif;color:white}
.detail .name{background:#101a2ae8;padding:7px 10px;border-radius:6px}
.name::before{content:'';width:9px;height:9px;border-radius:50%;background:#ff8a53}
#tern::before{background:#50d2c3}
#tern{left:73%}
#copper{left:27%}
#tick{white-space:nowrap}
#support{font:600 13px system-ui,sans-serif;width:92px;color:#d8eafa}
#notice{position:absolute;inset:42% 15% auto;text-align:center;background:#101a2ae6;padding:24px;border-radius:16px}
#notice:empty{display:none}
.meta{display:grid;gap:4px;color:var(--ice);font-size:12px;text-align:right;padding-right:7px}
#error{font:600 14px ui-monospace,monospace;color:#f5fbff}
.hint{position:absolute;bottom:15px;left:50%;transform:translateX(-50%);pointer-events:none;font-size:13px;color:#beccdf;white-space:nowrap}
@media(max-width:710px),(max-height:550px){
 header,footer{gap:8px;padding:9px 3vw}
 .buttons,.row{gap:6px}
 .name{gap:6px}
 .name b{font-size:14px}
 .name span,.meta,.hint{display:none}
 #toggle,#speed{min-width:55px}
 button{padding:8px;font-size:12px}
 #support{display:none}
}
@media(max-width:530px){header>.row{width:100%;justify-content:space-between}h1{font-size:21px}}
</style>
<script type="importmap">${JSON.stringify({imports})}</script></head>
<body>
<header>
<div><small>Parallax &nbsp; / &nbsp; Motion study</small><h1>Traverse</h1></div>
<div class="row">
<div class="meta">Tern · peak hold error <output id="error"></output></div>
<div class="buttons">
<button id="find" title="Pause at Tern’s worst uncorrected foot contact">Find slip</button>
<button id="solve" title="Compare Tern with the uncorrected transfer"><span id="correction">Foot IK on</span></button>
<button id="view">Close-up</button>
</div></div></header>
<main>
<canvas id="world" aria-label="Two articulated survey suits climbing three unequal steps, then backing down"></canvas>
<div class="name" id="copper"><b>Copper</b><span>Source</span></div>
<div class="name" id="tern"><b>Tern</b><span>Retargeted</span></div>
<div class="hint">Drag to rotate &nbsp; · &nbsp; Space to play or pause</div>
<div id="notice" role="status">Loading the two rigs…</div>
</main>
<footer>
<div class="buttons"><button id="toggle">Play</button><button id="speed" title="Change playback speed">1×</button></div>
<output id="support" title="Planned foot contact"></output>
<input id="rail" type="range" min="0" max="719" value="0" aria-label="Simulation tick at 120 Hz">
<output id="tick"></output>
</footer>
<script type="module">(${play})(${JSON.stringify(data)}).catch(e=>{
 document.getElementById('notice').textContent='This study needs WebGL 2. '+e.message;
});</script>
</body></html>`;
fs.writeFileSync(output,html,{flag:'wx'});
