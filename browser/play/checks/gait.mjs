// How convincingly characters move, in numbers and as film strips, without a graphics card.
//   node browser/play/checks/gait.mjs [--engine DIR] [--model NAME=FILE:HEIGHT[:SPEED]]... [--only WORD] [--worst MM] [--trace FROM:TO [--joints WORD]] [--json OUT]
//   node browser/play/checks/gait.mjs --film OUT.png --model ... --scene walk|turn|stop|land|start|stand [--every 6] [--frames 12]
//   node browser/play/checks/gait.mjs --paired --crew man,tinker [--json OUT] [--film OUT.png --walker 16 --from 282 --every 5 --frames 6]
// --paired replays crowd paths through an isolated individual solver. See SYSTEMS.md for units and contact criteria.
// --worst also lists each step that slides further than that, and --trace every sole at every tick,
// with --joints also the joints whose name has that word, in mm. DIR is another built engine with its own
// character maker, so the same command gives the numbers before and after a change. Needs bin/play and play-web. Distances are metres of the
// world at the height given.
//
// drift   how far a sole creeps over what it stands on, from touch down to lift off, in mm: median, 95 %, worst
// planted the part of that while the sole is pressed to the ground, for each stand. Only this is a slide
// edges   the rest: the longest way in mm before it is pressed, after it, and of a sole that only skims the ground
// slides  the same as mm for each metre walked
// floats  the lowest sole of a walker over the ground, 95 %, and `sinks` the deepest under it, in mm
// kick    the largest change of a joint's movement from one tick to the next, in mm: a jump in the pose
// knee    the largest turn of a bent knee about its leg in one tick, in degrees, and how often it is over 45
// bob     how far the hips go up and down, 5 to 95 %, in mm
import {execFileSync} from 'node:child_process';
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {deflateSync} from 'node:zlib';

const here=join(dirname(fileURLToPath(import.meta.url)),'../../..'),args=process.argv.slice(2);
const option=(name,usual)=>{const i=args.indexOf('--'+name);return i<0?usual:args[i+1];};
const engine=resolve(option('engine',here)),from=file=>import(pathToFileURL(join(engine,file)));
const {readCharacter}=await from('browser/skin/character.js'),{Cast}=await from('browser/skin/cast.js'),{Game,initPlay}=await from('browser/play/host.js');
const open=initPlay(readFileSync(join(engine,'browser/play/play.wasm')));
const dir=mkdtempSync(join(tmpdir(),'gait-')),JUMP=4,ACTION=2,DASH=1;

// ---- Scenes ---------------------------------------------------------------
function settings(speed){
  const s=Array(48).fill(0);
  s[1]=Math.round(speed*10);s[2]=60;s[3]=180;s[4]=22;s[5]=150;s[6]=14;s[7]=250;s[8]=3;s[10]=160;s[11]=120;s[12]=30;s[13]=1;s[14]=9;s[15]=150;s[16]=1;
  s[27]=180;s[28]=120;s[30]=46;s[31]=10;s[32]=2832970;s[34]=3530960;s[35]=1714773;s[36]=9417944;s[37]=20;s[39]=100;
  return s;
}
// Items: x z height yaw slot. Parts: role motion speed range angle health scale lift.
function scene(speed,items,parts,more=''){
  const lines=['PARALLAX 6',`0 2 2 ${items.length+1} ${Array(48).fill(-1).join(' ')}`,`${items.length} ${parts.filter(Boolean).length} 0 0`,settings(speed).join(' ')];
  items.forEach((p,i)=>lines.push(`${p.join(' ')} ${i+1} - -`));
  parts.forEach((p,i)=>{if(!p)return;const [role,motion,rate,range,angle,health,scale,lift]=p;lines.push([i+1,role,motion,0,0,rate,range,angle,0,0,health,0,scale,lift,-1].join(' '));});
  return lines.join('\n')+'\n'+more;
}
// A slab 4 m wide and long and 1 m high.
function slab(){
  const p=[],n=[],t=[];
  for(const [axis,side] of [[0,1],[0,-1],[1,1],[1,-1],[2,1],[2,-1]]){
    const at=p.length/3,u=(axis+1)%3,v=(axis+2)%3;
    for(const [a,b] of [[-1,-1],[1,-1],[1,1],[-1,1]]){
      const c=[0,0,0],m=[0,0,0];c[axis]=side;c[u]=a;c[v]=b;m[axis]=side;
      p.push(c[0]*2,(c[1]+1)/2,c[2]*2);n.push(...m);
    }
    t.push(...(side>0?[0,1,2,0,2,3]:[0,2,1,0,3,2]).map(k=>at+k));
  }
  const bin=Buffer.concat([Buffer.from(new Float32Array(p).buffer),Buffer.from(new Float32Array(n).buffer),Buffer.from(new Uint16Array(t).buffer)]);
  const doc=Buffer.from(JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1},indices:2}]}],buffers:[{byteLength:bin.length}],
    bufferViews:[{buffer:0,byteLength:288},{buffer:0,byteOffset:288,byteLength:288},{buffer:0,byteOffset:576,byteLength:72}],
    accessors:[{bufferView:0,componentType:5126,count:24,type:'VEC3',min:[-2,0,-2],max:[2,1,2]},{bufferView:1,componentType:5126,count:24,type:'VEC3'},{bufferView:2,componentType:5123,count:36,type:'SCALAR'}]}));
  const pad=(b,c)=>Buffer.concat([b,Buffer.alloc(-b.length&3,c)]),a=pad(doc,32),b=pad(bin,0),h=Buffer.alloc(20),g=Buffer.alloc(8);
  h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(28+a.length+b.length,8);h.writeUInt32LE(a.length,12);h.write('JSON',16);
  g.writeUInt32LE(b.length);g.write('BIN\0',4);writeFileSync(join(dir,'slab.glb'),Buffer.concat([h,a,g,b]));
}
const heading=(ticks,degrees,label)=>[ticks,Math.round(100*Math.cos(degrees*Math.PI/180)),Math.round(100*Math.sin(degrees*Math.PI/180)),0,label];
const circle=(ticks,rate,label)=>Array.from({length:ticks/5},(_,i)=>heading(5,(i+1)*5*rate/120,label));
const goal=[0,-90,1,0,1],player=[1,0,0,0,0,0,100,0],stairs=[0,1,2,3,4].map(k=>[4+k,0,1,0,1]);
const tread=k=>[17,0,0,0,0,0,30,3*Math.min(k,4-k)];
const rounds=speed=>[speed,h=>[[0,0,h,90,0],goal],[player],[[60,0,0,0,'stand'],[300,100,0,0,'straight'],...circle(480,90,'turn'),heading(90,180,'turn'),[90,0,-100,0,'turn'],[150,0,0,0,'stop']]];
const SCENES=speed=>({
  slow:rounds(Math.max(.6,speed*.35)),normal:rounds(speed),fast:rounds(speed*1.9),
  dash:[speed*1.6,h=>[[0,0,h,90,0],goal],[player],[[60],...[0,1,2].flatMap(()=>[[2,100,0,DASH,'dash'],[34,100,0,0,'dash'],[150,100,0,0,'straight']]),[90]]],
  stairs:[Math.min(1.8,speed),h=>[[0,0,h,90,0],goal,...stairs],[player,null,...stairs.map((_,k)=>tread(k))],[[30],[900*1.8/Math.min(1.8,speed)|0,100,0,0,'stairs'],[60]]],
  deck:[Math.min(1.8,speed),h=>[[0,0,h,90,0],goal,[0,0,1,0,1]],[player,null,[17,1,15,60,90,0,30,0]],[[300,0,0,0,'deck'],[50,60,0,0,'deck'],[240,0,0,0,'deck'],[50,-60,0,0,'deck'],[240,0,0,0,'deck']]],
  rest:[speed,h=>[[0,0,h,60,0],goal],[player],[[1500,0,0,0,'rest']]],
  // Every change of clip that a player sees: start, stop, back, jump, land, dash, a blow and a hit.
  acts:[speed,h=>[[0,0,h,90,0],goal,[6,3,h,0,0]],[player,null,[5,3,20,90,0,99,100,0]],
    [[50],[90,100,0,0,'start'],[60,0,0,0,'halt'],[80,100,0,0,'start'],[80,-100,0,0,'back'],[2,-100,0,JUMP,'jump'],[110,-100,0,0,'jump'],[90,0,0,0,'halt'],[2,0,0,JUMP,'jump'],[110,0,0,0,'land'],
     [2,0,0,ACTION,'blow'],[70,0,0,0,'blow'],[70,100,0,0,'start'],[2,100,0,ACTION,'blow'],[60,100,0,0,'blow'],[2,100,0,DASH,'rush'],[80,100,0,0,'rush'],[240,0,0,0,'hit'],[240,60,60,0,'hit']]],
});
const FILMS={walk:['normal',110],turn:['normal',400],stop:['normal',1010],start:['normal',55],stand:['rest',300],land:['acts',0],stairs:['stairs',120],dash:['dash',55],run:['fast',120],bend:['fast',400]};

// ---- Characters -----------------------------------------------------------
function character(file){
  const c=readCharacter(new Uint8Array(readFileSync(file))),names=c.skeleton.names,feet=new Map(),tall=c.vertices;
  // Toes belong to the foot above them.
  const isFoot=j=>/foot|paw|hoof|(leg|front|back)[ _]?3|toe/i.test(names[j]);
  const footOf=j=>{let out=-1;for(let k=j;k>=0;k=c.skeleton.parents[k])if(isFoot(k))out=k;return out;};
  for(let v=0;v<c.bones.length/4;v++){
    let k=0;for(let i=1;i<4;i++)if(c.weights[v*4+i]>c.weights[v*4+k])k=i;
    // What also hangs on the shin bends with it, whatever the foot does.
    const all=[0,1,2,3].reduce((s,i)=>s+(c.weights[v*4+i]&&footOf(c.bones[v*4+i])>=0?c.weights[v*4+i]:0),0),j=footOf(c.bones[v*4+k]);
    if(j<0)continue;
    if(!feet.has(j))feet.set(j,[]);feet.get(j).push([v,all]);
  }
  const soles=[...feet.values()].map(vs=>{const low=Math.min(...vs.map(([v])=>tall[v*8+1])),near=vs.filter(([v])=>tall[v*8+1]<low+.012),most=Math.max(...near.map(q=>q[1]));return near.filter(q=>q[1]>=Math.min(60000,most*.9)).map(q=>q[0]);}).filter(vs=>vs.length);
  // The place of each joint in the space of the mesh, from its inverse bind matrix.
  const joints=names.map((_,j)=>{const m=c.skeleton.inverse.subarray(j*16,j*16+16),[a,b,q,,d,e,f,,g,h,i,,x,y,z]=m,D=a*(e*i-f*h)-d*(b*i-q*h)+g*(b*f-q*e);
    const s=(u,v,w)=>[(-u*(e*i-f*h)+d*(v*i-w*h)-g*(v*f-w*e)),(-a*(v*i-w*h)+u*(b*i-q*h)-g*(b*w-q*v)),(-a*(e*w-f*v)+d*(b*w-q*v)-u*(b*f-q*e))].map(n=>n/D);
    return s(x,y,z);});
  const shins=names.flatMap((n,j)=>/calf$|shin|lower_?leg|leftleg|rightleg|(leg|front|back)[ _]?2/i.test(n)&&c.skeleton.parents[j]>=0?[j]:[]).map(j=>{
    const foot=c.skeleton.parents.findIndex((p,k)=>p===j&&isFoot(k));return foot<0?null:[c.skeleton.parents[j],j,foot];}).filter(Boolean);
  return {...c,takes:c.motions,soles,places:joints,shins};
}
const spot=(m,o,p)=>[m[o]*p[0]+m[o+1]*p[1]+m[o+2]*p[2]+m[o+3],m[o+4]*p[0]+m[o+5]*p[1]+m[o+6]*p[2]+m[o+7],m[o+8]*p[0]+m[o+9]*p[1]+m[o+10]*p[2]+m[o+11]];
function skinned(c,rows,v){
  const p=[0,0,0],b=[c.bind[v*8],c.bind[v*8+1],c.bind[v*8+2]];
  for(let k=0;k<4;k++){const w=c.weights[v*4+k]/65535;if(!w)continue;const q=spot(rows,c.bones[v*4+k]*12,b);for(let r=0;r<3;r++)p[r]+=w*q[r];}
  return p;
}
const world=(p,at,tall)=>{const s=Math.sin(at.yaw),k=Math.cos(at.yaw);return [at.x+(p[0]*k+p[2]*s)*tall,at.y+p[1]*tall,at.z+(p[2]*k-p[0]*s)*tall];};

// ---- Measuring ------------------------------------------------------------
const rank=(a,p)=>a.length?[...a].sort((x,y)=>x-y)[Math.min(a.length-1,Math.floor(a.length*p))]:0;
class Measure{
  constructor(c){this.c=c;this.by=new Map();this.last=[];this.creep=[];this.old=this.older=null;this.bends=[];}
  row(label){if(!this.by.has(label))this.by.set(label,{drift:[],slip:0,walked:0,floats:[],sinks:0,kick:0,knee:0,whirls:0,hips:[],touch:0,ticks:0,stands:[],edges:[0,0,0]});return this.by.get(label);}
  // A contact in its parts. Up to a twentieth of a second off the ground does not end a stand.
  part(R,i,d,pressed){
    const w=(this.parts??=[])[i]??={land:0,hold:0,off:0,ticks:0,held:false};
    if(pressed){
      if(w.held&&w.ticks>6){R.stands.push(w.hold);R.edges[2]=Math.max(R.edges[2],w.off);w.hold=0;}else if(w.held)w.hold+=w.off+d;else w.land+=d;
      w.held=true;w.off=w.ticks=0;
    }else if(w.held){w.off+=d;w.ticks++;}else w.land+=d;
  }
  lift(R,i){
    const w=this.parts?.[i];if(!w)return;this.parts[i]=undefined;
    if(!w.held)R.edges[2]=Math.max(R.edges[2],w.land);else{R.stands.push(w.hold);R.edges[0]=Math.max(R.edges[0],w.land);R.edges[1]=Math.max(R.edges[1],w.off);}
  }
  add(label,rows,at,tall,walked,boxes=[],aloft=false){
    const {c}=this,R=this.row(label),reach=.004*tall+.001,press=.001*tall+.0005;let lowest=9;R.ticks++;R.walked+=walked;
    c.soles.forEach((vs,i)=>{
      let best=null;
      for(const v of vs){
        const p=world(skinned(c,rows,v),at,tall);let y=0,on=-1;
        boxes.forEach((b,k)=>{if(Math.abs(p[0]-b.x)<b.h&&Math.abs(p[2]-b.z)<b.h&&b.y<at.y+.4&&b.y>y){y=b.y;on=k;}});
        const b=boxes[on],side=b?Math.min(b.h-Math.abs(p[0]-b.x),b.h-Math.abs(p[2]-b.z)):1;
        R.sinks=Math.max(R.sinks,Math.min(y-p[1],side));
        if(!best||p[1]-y<best.gap)best={v,p,gap:p[1]-y,on,box:b};
      }
      lowest=Math.min(lowest,best.gap);
      const old=this.last[i],down=best.gap<reach&&!aloft;
      if(old&&old.down&&down){
        const p=world(skinned(c,rows,old.v),at,tall),b=old.on>=0?boxes[old.on]:null;
        const d=Math.hypot(p[0]-old.p[0]-(b?b.x-old.box.x:0),p[2]-old.p[2]-(b?b.z-old.box.z:0));
        R.slip+=d;R.touch++;this.creep[i]=(this.creep[i]??0)+d;this.part(R,i,d,best.gap<press);
      }else if(this.creep[i]!==undefined&&!down){if(option('worst')&&this.creep[i]*1000>+option('worst'))console.log('worst',label,'sole',i,'from',this.began?.[i],'to',this.tick,(this.creep[i]*1000).toFixed(0),'mm');R.drift.push(this.creep[i]);this.creep[i]=undefined;this.lift(R,i);}
      if(down&&this.creep[i]===undefined){this.creep[i]=0;(this.began??=[])[i]=this.tick;this.part(R,i,0,best.gap<press);}
      this.trace?.('T',this.tick,label,'sole'+i,down?'down':'up',best.gap<press?'pressed':'','gap',(best.gap*1000).toFixed(1),'creep',((this.creep[i]??0)*1000).toFixed(1),aloft?'aloft':'');
      this.last[i]={...best,down};
    });
    if(!aloft&&walked>1e-5)R.floats.push(Math.max(0,lowest));
    const s=Math.sin(at.yaw),k=Math.cos(at.yaw),now=c.places.map((p,j)=>{const q=spot(rows,j*12,p);return [(q[0]*k+q[2]*s)*tall,q[1]*tall+at.y,(q[2]*k-q[0]*s)*tall];});
    if(this.trace&&option('joints'))now.forEach((p,j)=>{if(c.skeleton.names[j].includes(option('joints')))this.trace('J',this.tick,label,c.skeleton.names[j].replace('\t','/'),p.map(v=>(v*1000).toFixed(0)).join(' '));});
    if(this.older)for(let j=0;j<now.length;j++){
      const d=Math.hypot(...[0,1,2].map(r=>now[j][r]-2*this.old[j][r]+this.older[j][r]));
      if(d>R.kick){R.kick=d;R.where=c.skeleton.names[j].split('\t')[0];R.when=this.tick;}
    }
    if(!aloft&&c.shins.length)R.hips.push(c.shins.reduce((n,[a])=>n+now[a][1]-at.y,0)/c.shins.length);
    if(label==='rest'){R.box??=now.map(p=>[...p,...p]);now.forEach((p,j)=>{for(let r=0;r<3;r++){R.box[j][r]=Math.min(R.box[j][r],p[r]);R.box[j][r+3]=Math.max(R.box[j][r+3],p[r]);}});}
    this.older=this.old;this.old=now;
    c.shins.forEach(([a,b,f],i)=>{
      const line=[0,1,2].map(r=>now[f][r]-now[a][r]),off=[0,1,2].map(r=>now[b][r]-now[a][r]),u=line.reduce((n,v,r)=>n+v*off[r],0)/line.reduce((n,v)=>n+v*v,0);
      const out=off.map((v,r)=>v-u*line[r]),far=Math.hypot(...out),leg=Math.hypot(...line),mine=far>.09*leg?out.map(v=>v/far):null,was=this.bends[i];
      if(mine&&was){const d=Math.acos(Math.max(-1,Math.min(1,mine.reduce((n,v,r)=>n+v*was[r],0))))*180/Math.PI;R.knee=Math.max(R.knee,d);if(d>45)R.whirls++;}
      this.bends[i]=mine;
    });
  }
  // A step that is not over yet counts too.
  result(){
    const out={};
    this.creep.forEach((d,i)=>{if(d!==undefined){const R=[...this.by.values()].at(-1);R.drift.push(d);this.lift(R,i);}});
    for(const [label,R] of this.by)out[label]={steps:R.drift.length,drift:[.5,.95,1].map(p=>+(rank(R.drift,p)*1000).toFixed(1)),planted:[.5,.95,1].map(p=>+(rank(R.stands,p)*1000).toFixed(1)),edges:R.edges.map(v=>+(v*1000).toFixed(1)),slides:R.walked>.5?+(R.slip/R.walked*1000).toFixed(1):null,
      floats:+(rank(R.floats,.95)*1000).toFixed(1),sinks:+(R.sinks*1000).toFixed(1),kick:+(R.kick*1000).toFixed(1),kick_at:`${R.where}@${R.when}`,knee:+R.knee.toFixed(1),whirls:R.whirls,bob:+((rank(R.hips,.95)-rank(R.hips,.05))*1000).toFixed(1),touch:+(R.touch/Math.max(1,R.ticks)/this.c.soles.length).toFixed(2),
      ...(R.box?{alive:(a=>[rank(a,.5),rank(a,1)].map(v=>+(v*1000).toFixed(1)))(R.box.map(b=>Math.hypot(b[3]-b[0],b[4]-b[1],b[5]-b[2])))}:{})};
    return out;
  }
}

function pack(name,text,file){
  const path=join(dir,name);writeFileSync(path+'.pxs',text);
  execFileSync(join(here,'bin/play'),['pack',path+'.pxs',file,join(dir,'slab.glb'),'--out',path+'.bin']);
  return new Uint8Array(readFileSync(path+'.bin'));
}
const objects=g=>Array.from({length:g.now.count},(_,i)=>({x:g.now.x[i],y:g.now.y[i],z:g.now.z[i],yaw:g.now.yaw[i],scale:g.now.scale[i],id:g.now.id[i],flags:g.now.flags[i]}));
// Runs a scene and gives each tick to `look`: label, matrices, place, height, metres walked, solids.
function play({c,file,height,speed},name,look){
  const [pace,items,parts,plan]=SCENES(speed)[name],list=items(height),g=new Game(open,pack(name,scene(pace,list,parts),file));
  g.cast(new Map([[0,c]]));
  const old=new Cast().add(0,{joints:c.joints,frames:c.frames,takes:c.motions}),room=new Float32Array(256*12);
  let before=null,clip=-1,since=0,tick=0,fallen=0;
  const see=label=>{
    const all=objects(g),me=all[0],tall=height*me.scale,now=me.flags>>8&15;since=now===clip?since+1:0;clip=now;
    const boxes=all.slice(1).filter(o=>parts[o.id-1]?.[0]===17).map(o=>({x:o.x,z:o.z,y:o.y+o.scale*list[o.id-1][2],h:2*o.scale*list[o.id-1][2]}));
    // What carries the player takes it along. That is no walk.
    const under=boxes.find(b=>Math.abs(b.x-me.x)<b.h&&Math.abs(b.z-me.z)<b.h&&Math.abs(b.y-me.y)<.01),kept=under&&before?.boxes?.[boxes.indexOf(under)];
    const gone=before?Math.hypot(me.x-before.x-(kept?under.x-kept.x:0),me.z-before.z-(kept?under.z-kept.z:0)):0;
    let rows=g.figure(me.id,me.x,me.y,me.z,me.yaw,tall,1);
    if(!rows){old.pose(0,me.id,now,since,Math.round(gone*120000),tall);old.end();old.fill(room);rows=room;}
    const ground=boxes.reduce((y,b)=>Math.abs(b.x-me.x)<b.h+.4&&Math.abs(b.z-me.z)<b.h+.4&&b.y<me.y+.01?Math.max(y,b.y):y,0);
    fallen=me.y-ground>.02?fallen+1:0;
    look({label,rows,me,tall,gone,boxes,aloft:fallen>0,tick:tick++,g});before={...me,boxes};
  };
  see('stand');
  for(const [ticks,x=0,z=0,keys=0,label='stand'] of plan)for(let i=0;i<ticks;i++){if(!g.advance(x,z,i<2?keys:0))return g;see(label);}
  return g;
}

// People of a crowd take their poses from a sheet, as the shaders do.
function readCrowd({c,file,height},pace,visit,count=24){
  const text=scene(2,[[0,40,height,0,0],[0,-90,1,0,1],[30,30,height,0,0],[-8,0,1,0,1],[8,0,1,0,1],[0,9,1,0,1]],[player,null,null,[15,0,0,0,0,0,100,0],[15,0,0,0,0,0,100,0],[15,0,0,0,0,0,100,0]],
    `@crowd 1\n3 ${count} 1 4 5 6 0 30 ${Math.round(pace*10)} 40 10 0 0 50 0 0\n`);
  const g=new Game(open,pack('crowd',text,file));g.cast(new Map([[0,c]]));
  const cast=new Cast(128).add(0,{joints:c.joints,frames:c.frames,takes:c.motions}),n=c.joints*12,sheets=new Map(),known=new Set();
  const sheet=g.figureSheet?.(0);if(sheet)cast.sheet(0,sheet);
  const pose=code=>{
    const data=sheets.get(code&3840),a=(code&255)*n,b=(code>>>12&255)*n,left=(code>>>20)/16;
    if(!data)return null;
    const rows=new Float32Array(n);
    for(let k=0;k<n;k++)rows[k]=left?data[a+k]*(1-left)+data[b+k]*left:data[a+k];
    return rows;
  };
  for(let t=0;t<900;t++){
    if(!g.advance(0,0,0))throw Error('crowd stopped at tick '+g.tick);
    g.settle(true);
    for(let i=0;i<g.rows.count;i++){
      const o=g.rows.pose(i,0),size=o.size*height;if(!(size>.5*height))continue;
      const code=g.stroll(i,cast,0,height);
      cast.fillSheets(known,n,(first,data)=>sheets.set(first,data.slice()));
      visit(i,{tick:g.tick,x:o.x,y:o.y,z:o.z,yaw:Math.atan2(2*o.qy*o.qw,1-2*o.qy*o.qy),size,code,
        gait:g.rows.gait[i],age:g.rows.since[i],walk:g.rows.now.data[i*12+11]*o.size},pose);
    }
  }
  return pose;
}
function crowd(model,pace){
  const {c}=model,people=[],one=new Measure(c);
  readCrowd(model,pace,(i,me,pose)=>{
    const {size,code}=me,t=me.tick-1,left=(code>>>20)/16,row=code&4095,older=(code&3840)+(code>>>12&255);
    const rows=pose(code);if(!rows)return;
    const p=people[i]??={m:new Measure(c)};
    const gone=p.was?Math.hypot(me.x-p.was.x,me.z-p.was.z):0;p.m.tick=t;
    const steady=left===0||older===row+1||older===row-row%256+48||older===row-row%256+160,turn=p.was?Math.abs(Math.atan2(Math.sin(me.yaw-p.was.yaw),Math.cos(me.yaw-p.was.yaw)))*120:0;
    if(t>30)p.m.add(!steady?'crowd change':turn>.3?'crowd turn':(row&255)<48?'crowd stand':'crowd straight',rows,me,size,gone);p.was=me;
  });
  for(const label of ['crowd straight','crowd turn','crowd change','crowd stand']){
    const R=one.row(label);
    for(const p of people){
      const r=p?.m.row(label);if(!r)continue;
      R.drift.push(...r.drift);R.stands.push(...r.stands);R.edges=R.edges.map((v,k)=>Math.max(v,r.edges[k]));R.floats.push(...r.floats);R.hips.push(...r.hips);for(const k of ['slip','walked','touch','ticks','whirls'])R[k]+=r[k];for(const k of ['sinks','knee'])R[k]=Math.max(R[k],r[k]);if(r.kick>R.kick)Object.assign(R,{kick:r.kick,where:r.where,when:r.when});
    }
  }
  return one.result();
}

// ---- Two ways of drawing one path ------------------------------------------
// A scratch instance, using the normal scene's first actor. Only the pose
// solver reads the rewritten transforms. Never feed them back into the rules.
function individual({c,file,height,speed},Figures){
  const [pace,items,parts]=SCENES(speed).normal,payload=pack('normal',scene(pace,items(height),parts),file);
  const api=open(),input=api.blood_alloc(payload.length,16),state=api.blood_alloc(api.px_abi(1),16);
  if(!(input>0&&state>0))throw Error('no room for individual solver');
  new Uint8Array(api.memory.buffer,input,payload.length).set(payload);
  // ABI 2, as in host.js. Tick is word 0. Object 0 starts at byte 72
  // with x, y, z, yaw, scale (five doubles) then ID.
  if(api.px_abi(0)!==2||api.px_abi(2)!==56||api.px_start(state,input,payload.length,1)!==1)throw Error('expected a playable ABI 2 scene');
  const header=new Uint32Array(api.memory.buffer,state,32);
  if(header[7]<1||header[28]!==1)throw Error('expected player 1 in the first slot');
  const stage=Figures.open(api,input,payload.length,new Map([[0,c]]));
  if(!stage?.count||!c.soles.length)throw Error('paired measurement needs a legged figure with identifiable feet');
  return ({tick,x,y,z,yaw,size},reset)=>{
    new Uint32Array(api.memory.buffer,state,1)[0]=tick;
    new Float64Array(api.memory.buffer,state+72,5).set([x,y,z,yaw,size/height]);
    stage.tick(state,0n,reset);
    return stage.pose(1,x,y,z,yaw,size,1);
  };
}
function contacts(c,rows,at){
  if(!rows)throw Error('missing pose at tick '+at.tick);
  return c.soles.map(vs=>{
    let best;
    for(const v of vs){
      const p=world(skinned(c,rows,v),at,at.size);
      if(!best||p[1]<best.p[1])best={p,v,pressed:p[1]<.001*at.size+.0005};
    }
    return best;
  });
}
function paired(model,Figures,film){
  const walker=+option('walker',16),start=+option('from',282),every=+option('every',5),frames=+option('frames',6);
  const width=+option('wide',150),height=+option('high',230),view=+option('view',20);
  if(film){
    if(![walker,start,every,frames].every(Number.isSafeInteger)||walker<0||walker>=24||start<1||every<1||frames<1||start+(frames-1)*every>900)
      throw Error('choose walker 0–23 and a strip within ticks 1–900');
    if(![width,height].every(Number.isSafeInteger)||width<1||height<1||2*width*height*frames>8388608||!Number.isFinite(view))
      throw Error('use positive whole dimensions up to 8388608 pixels per paired strip and a finite view angle');
  }
  const strip=film?new Strip(frames*2,width,height,view):null;
  const {c}=model,tracks=[],groups=new Map(),solo=individual(model,Figures);
  const sheet=readCrowd(model,Math.max(.4,model.speed*.8),(i,at)=>(tracks[i]??=[]).push(at));
  for(const [i,track] of tracks.entries())if(track){
    let last,old;
    for(const at of track){
      const reset=!last||last.tick+1!==at.tick,poses=[sheet(at.code),solo(at,reset)],feet=poses.map(rows=>contacts(c,rows,at));
      if(strip&&i===walker&&at.tick>=start&&(at.tick-start)%every===0&&strip.n<frames*2)
        for(const rows of poses)strip.add(c,rows,at,at.size,[]);
      if(!reset&&at.tick>31&&at.size===last.size&&Math.hypot(at.x,at.z)<=8){
        const dx=at.x-last.x,dz=at.z-last.z,d=Math.hypot(dx,dz),w=at.yaw-last.yaw;
        const s=Math.sin(w),k=Math.cos(w),rate=Math.abs(Math.atan2(s,k))*120;
        // See TURN in rows.js. Isolate blending and stopped walkers.
        const label=at.age<18?'change':at.gait===1?'idle':rate>2?'sharp':rate>.3?'turn':'straight';
        for(const [m,source] of ['sheet','individual'].entries()){
          const key=label+' '+source;
          if(!groups.has(key))groups.set(key,{label,source,pairs:0,metres:0,phase:0,slip:[],heights:[],noSpin:0,noBoth:0});
          const r=groups.get(key);
          r.pairs++;r.metres+=d;r.phase+=Math.abs(d-(at.walk-last.walk));
          r.heights.push(1000*Math.min(...feet[m].map(f=>f.p[1])));
          for(const [j,{p,v,pressed}] of old[m].entries()){
            if(!pressed||!feet[m][j].pressed)continue;
            // Follow one material point, even when a different toe is now lowest.
            const q=world(skinned(c,poses[m],v),at,at.size),x=q[0]-p[0],z=q[2]-p[2];
            const mm=1000*Math.hypot(x,z);
            if(!Number.isFinite(mm))throw Error('invalid sole motion at tick '+at.tick);
            r.slip.push(mm);
            if(!r.worst||mm>r.worst.mm)r.worst={mm,walker:i,tick:at.tick,foot:j};
            // Remove the displacement from rotating the previous contact about
            // the actor. Then replace actual travel with a forward step of length d.
            const a=p[0]-last.x,b=p[2]-last.z,u=x-((k-1)*a+s*b),v2=z-((k-1)*b-s*a);
            r.noSpin+=1000*Math.hypot(u,v2);
            r.noBoth+=1000*Math.hypot(u-dx+d*Math.sin(at.yaw),v2-dz+d*Math.cos(at.yaw));
          }
        }
      }
      last=at;old=feet;
    }
  }
  if(!groups.size)throw Error('no nearby walkers');
  if(strip){
    if(!strip.n||strip.n!==frames*2)throw Error('choose a visible walker and tick range');
    strip.save(film);
  }
  const round=x=>+x.toFixed(3);
  return [...groups.values()].map(({label,source,pairs,metres,phase,slip,heights,noSpin,noBoth,worst})=>{
    const perMetre=x=>metres>.5&&slip.length?round(x/metres):null;
    return {model:model.name,label,source,pairs,contacts:slip.length,metres:round(metres),
      mmPerM:perMetre(slip.reduce((s,d)=>s+d,0)),p95mm:slip.length?round(rank(slip,.95)):null,lowestP95mm:round(rank(heights,.95)),
      noSpin:perMetre(noSpin),noSpinOrSide:perMetre(noBoth),distanceErrorMmPerM:metres>.5?round(1000*phase/metres):null,
      worst:worst?{...worst,mm:round(worst.mm)}:null};
  });
}

// ---- Film strips ----------------------------------------------------------
function png(w,h,rgb){
  const crc=b=>{let r=~0;for(const v of b){let c=(r^v)&255;for(let k=0;k<8;k++)c=c&1?0xedb88320^c>>>1:c>>>1;r=r>>>8^c;}return~r>>>0;};
  const chunk=(t,d)=>{const b=Buffer.concat([Buffer.from(t),d]),o=Buffer.alloc(8+b.length);o.writeUInt32BE(d.length);b.copy(o,4);o.writeUInt32BE(crc(b),4+b.length);return o;};
  const raw=Buffer.alloc((w*3+1)*h),head=Buffer.alloc(13);for(let y=0;y<h;y++)Buffer.from(rgb.buffer,y*w*3,w*3).copy(raw,y*(w*3+1)+1);
  head.writeUInt32BE(w);head.writeUInt32BE(h,4);head.set([8,2,0,0,0],8);
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',head),chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
}
class Strip{
  constructor(frames,w=170,h=230,view=20){this.w=w;this.h=h;this.W=frames*w;this.rgb=new Uint8Array(this.W*h*3).fill(46);this.z=new Float32Array(this.W*h).fill(-1e9);this.n=0;const a=view*Math.PI/180;this.c=Math.cos(a);this.s=Math.sin(a);}
  #tri(p,col){
    const {w,h,W}=this,ox=this.n*w,q=p.map(([x,y,z])=>{const u=x*this.c-z*this.s,d=x*this.s+z*this.c;return [ox+w/2+(u-this.cx)*this.k,h*.86-(y-this.cy)*this.k+(d-this.cd)*.16*this.k,d];});
    const e=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]),A=e(...q);if(!A)return;
    const a=p[1].map((v,i)=>v-p[0][i]),b=p[2].map((v,i)=>v-p[0][i]),N=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],l=Math.hypot(...N)||1,li=.3+.7*Math.max(0,(N[0]*.35+N[1]*.75+N[2]*.55)/l);
    const lo=i=>Math.floor(Math.min(q[0][i],q[1][i],q[2][i])),hi=i=>Math.ceil(Math.max(q[0][i],q[1][i],q[2][i]));
    for(let y=Math.max(0,lo(1));y<=Math.min(h-1,hi(1));y++)for(let x=Math.max(ox,lo(0));x<=Math.min(ox+w-2,hi(0));x++){
      const c=[x+.5,y+.5],u=e(q[1],q[2],c)/A,v=e(q[2],q[0],c)/A,t=1-u-v;if(u<0||v<0||t<0)continue;
      const d=u*q[0][2]+v*q[1][2]+t*q[2][2],i=y*W+x;if(d<=this.z[i])continue;this.z[i]=d;for(let k=0;k<3;k++)this.rgb[i*3+k]=255*Math.sqrt(Math.min(1,col[k]*li));
    }
  }
  add(c,rows,me,tall,boxes){
    this.k=this.h*.62/tall;this.cx=me.x*this.c-me.z*this.s;this.cd=me.x*this.s+me.z*this.c;this.cy=boxes.length?Math.min(me.y,1):0;
    const V=[];for(let v=0;v<c.bones.length/4;v++)V.push(world(skinned(c,rows,v),me,tall));
    for(let t=0;t<c.indices.length;t+=3){const I=c.indices[t];this.#tri([V[I],V[c.indices[t+1]],V[c.indices[t+2]]],c.ink?[0,1,2].map(k=>c.ink[I*4+k]/65535):[.6,.5,.42]);}
    const quad=(a,b,q,d,col)=>{this.#tri([a,b,q],col);this.#tri([a,q,d],col);},step=tall/4;
    for(let i=Math.floor(me.x/step)-5;i<me.x/step+5;i++)for(let j=Math.floor(me.z/step)-4;j<me.z/step+4;j++)quad([i*step,0,j*step],[i*step,0,(j+1)*step],[(i+1)*step,0,(j+1)*step],[(i+1)*step,0,j*step],(i+j)&1?[.10,.16,.12]:[.17,.25,.19]);
    for(const b of boxes)if(Math.abs(b.x-me.x)<4)quad([b.x-b.h,b.y,b.z-b.h],[b.x-b.h,b.y,b.z+b.h],[b.x+b.h,b.y,b.z+b.h],[b.x+b.h,b.y,b.z-b.h],boxes.indexOf(b)&1?[.3,.35,.42]:[.42,.36,.28]);
    this.n++;
  }
  save(file){writeFileSync(file,png(this.W,this.h,this.rgb));}
}

// ---- Command --------------------------------------------------------------
try{
  slab();
  const made=(name,kind)=>{const file=join(dir,name+'.glb');
    execFileSync('python3',['-B','-c',`import sys;sys.path.insert(0,${JSON.stringify(join(engine,'tools'))});from character import make_character;open(sys.argv[1],'wb').write(make_character(${kind})[0])`,file]);return file;};
  let models=args.flatMap((a,i)=>{if(args[i-1]!=='--model')return [];const [name,rest]=a.split('='),[file,height=2,speed=2.2]=rest.split(':');return [{name,file:resolve(file),height:+height,speed:+speed}];});
  const crew={man:()=>({name:'man',file:made('man',"kind='humanoid',features={'outfit':'overalls'}"),height:2,speed:2.2}),dog:()=>({name:'dog',file:made('dog',"kind='quadruped'"),height:1,speed:2}),
    fox:()=>({name:'fox',file:join(here,'browser/skin/fox.glb'),height:1,speed:2}),tinker:()=>({name:'tinker',file:join(here,'tools/rigs/tinker.glb'),height:2,speed:2.2})};
  const usual=option('crew',models.length?'':'man,dog');models=[...usual.split(',').filter(Boolean).map(k=>crew[k]()),...models];
  for(const m of models)m.c=character(m.file);
  const film=option('film');
  if(args.includes('--paired')){
    const {Figures}=await from('browser/play/figures.js'),rows=[],json=option('json');
    if(!models.length)throw Error('choose a model for paired measurement');
    for(const m of models)rows.push(...paired(m,Figures,m===models[0]?film:null));
    for(const r of rows)console.log(r.model,r.label,r.source,r.pairs,'pairs',r.contacts,'contacts',r.metres,'m',r.mmPerM??'-','mm/m',r.p95mm??'-','mm p95',r.lowestP95mm,'mm height p95');
    if(json)writeFileSync(json,JSON.stringify({rows},null,1)+'\n');
  }else if(film){
    const [name,first]=FILMS[option('scene','walk')],every=+option('every',6),frames=+option('frames',12),start=+option('from',first),m=models[0],strip=new Strip(frames,+option('wide',170),+option('high',230),+option('view',20));
    let landed=-1,flew=false;const land=option('scene')==='land';
    play(m,name,f=>{
      if(land){if(f.aloft&&f.tick>400)flew=true;else if(flew&&landed<0&&f.tick>400)landed=f.tick;}
      const at=land?(landed<0?-1:f.tick-landed):f.tick-start;
      if(at>=0&&at%every===0&&strip.n<frames)strip.add(m.c,f.rows,f.me,f.tall,f.boxes);
    });
    strip.save(film);console.log(film);
  }else{
    const only=option('only'),report={engine,rows:[]},began=Date.now(),json=option('json');
    const show=(who,name,label,r)=>{report.rows.push({model:who,scene:name,part:label,...r});
      console.log(`${who} ${name} ${label}`.padEnd(26),`drift ${r.drift.join('/')}`.padEnd(24),`planted ${r.planted.join('/')}`.padEnd(24),`edges ${r.edges.join('/')}`.padEnd(22),`slides ${r.slides??'-'}`.padEnd(14),`floats ${r.floats}`.padEnd(13),`sinks ${r.sinks}`.padEnd(12),`kick ${r.kick} ${r.kick_at}`.padEnd(32),`knee ${r.knee} x${r.whirls}`.padEnd(16),`bob ${r.bob}`.padEnd(10),`down ${r.touch}`,r.alive?` alive ${r.alive.join('/')}`:'');};
    for(const m of models){
      for(const name of Object.keys(SCENES(1)))if(!only||only.split(',').includes(name)){
        const own=new Measure(m.c),span=option('trace')?.split(':').map(Number);
        if(span)own.trace=(...a)=>{if(own.tick>=span[0]&&own.tick<=span[1])console.log(...a);};
        play(m,name,f=>{own.tick=f.tick;own.add(f.label,f.rows,f.me,f.tall,f.gone,f.boxes,f.aloft);});
        for(const [label,r] of Object.entries(own.result()))show(m.name,name,label,r);
      }
      if(!only||only.includes('crowd'))for(const [label,k] of [['slow',.5],['normal',.8],['fast',1.6]])for(const [part,r] of Object.entries(crowd(m,Math.max(.4,m.speed*k))))show(m.name,part,label,r);
    }
    if(json)writeFileSync(json,JSON.stringify(report,null,1)+'\n');
    console.log(`${((Date.now()-began)/1000).toFixed(0)} s`);
  }
}finally{rmSync(dir,{recursive:true,force:true});}
