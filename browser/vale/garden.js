// Static garden. Geometry is grouped by shadow and material once per level.
import {Node,Mesh,Instances,rgb} from '../engine/scene.js';
import {Kit,randomStream} from '../railway/world-shapes.js';
import {circle,glow} from '../engine/lights.js';

const tau=Math.PI*2,cos=Math.cos,sin=Math.sin;
const teal=0x145267,gold=0xecad53,wood=0x44243d,red=0xcf4537,dark=0x17233c;
function lamp(k,x,y,z,r){
  k.tube(x,y,z,r*.75,2.25*r,wood);
  k.glow().lump(x,y,z,r*1.12,r*1.32,r*1.12,0xff872f,1);
  k.glow().tube(x,y,z,r*1.02,1.52*r,0xffbc50);
  k.glow().tube(x,y,z,r*1.035,.74*r,0xffe497);
  for(const d of [-1,1])k.tube(x,y+d*r,z,.89*r,.21*r,dark);
  k.tube(x,y-1.33*r,z,.09*r,.52*r,gold);
  k.box(x,y-1.88*r,z,.22*r,.74*r,.18*r,red);
}
function roof(k,x,y,z,width,depth){
  for(const side of [-1,1]){
    const a=side*width;
    for(let j=0;j<4;j++){
      const b=(3-j)*.12;
      k.box(x,y+j*.155,z,width*2+b*4,.2,depth*2+b*4,[0x0d263d,0xe68638,0x145267,0x237086][j]);
    }
    k.beam(x+a,y+.21,z+depth+.3,x+a+side*.98,y+.72,z+depth+.3,.24,.35,teal);
    k.lump(x+a+side*.98,y+.8,z+depth+.3,.18,.2,.18,gold);
    k.box(x+a*.85,y-.45,z,.22,.84,.22,red);
  }
}
function gateway(k,x,z){
  for(const s of [-1,1]){
    const u=x+s*1.97;
    k.cone(u,2.04,z,.18,.25,4.08,red);
    k.cone(u,.39,z,.36,.48,.72,dark);
    for(const y of [.8,2.91,3.81])k.tube(u,y,z,.29,.13,gold);
    k.box(u,3.85,z,.87,.27,1,red);
    k.box(u,4,z,1.21,.15,1.23,wood);
    k.tube(x+s*2.88,3.65,z,.023,1.1,gold);
    lamp(k,x+s*2.88,3.19,z,.315);
  }
  k.box(x,3.18,z,5.44,.23,.26,red);
  k.box(x,3.99,z,6.15,.21,.48,red);
  roof(k,x,4.22,z,2.89,.22);
  k.box(x,3.58,z+.23,.91,1.05,.13,gold);
  k.box(x,3.58,z+.31,.82,.96,.09,wood);
  k.glow().box(x,3.58,z+.39,.4,.4,.05,0xffc369,Math.PI/4);
  k.box(x,3.58,z+.43,.26,.26,.04,wood,Math.PI/4);
  for(let j=0;j<12;j++){
    const a=j/12,b=(j+1)/12,arc=t=>2.99-.54*sin(t*Math.PI);
    k.beam(x-1.97+3.94*a,arc(a),z,x-1.97+3.94*b,arc(b),z,.044,.044,gold);
    if(j%2)k.box(x-1.97+3.94*a,arc(a)-.19,z,.11,.34,.026,0xffedbf,.2);
  }
}
function maple(k,x,z,h,seed,type){
  const bark=0x30213a;
  const colors=[[0xaa3665,0xe45065,0xff8463,0xffad78],[0x14615e,0x25847a,0x45ab8e,0x4ed2a0],
    [0x473069,0x854577,0xd565a5,0xf6a0c5]][type];
  const bend=seed()-.5;
  k.cone(x,h*.22,z,h*.056,h*.092,h*.55,bark);
  k.beam(x,h*.35,z,x+bend,h*.88,z,.39,.4,bark);
  for(let j=0;j<8;j++){
    const a=j*2.4,r=j===7?0:h*(.13+seed()*.21);
    const u=x+bend+cos(a)*r,v=z+sin(a)*r,y=h*(.74+j*.05+seed()*.07);
    k.beam(x+bend*.5,y*.62,z,u,y,v,h*.042,h*.04,bark);
    k.lump(u,y,v,h*.29,h*.156,h*.265,colors[j%2],1,a);
    for(let l=0;l<5;l++){
      const q=l*2.51,top=y+h*(.065+seed()*.083);
      k.lump(u+h*.16*sin(q),top,v+h*.14*cos(q),h*.144,h*.084,h*.127,colors[1+Math.floor(seed()*3)],0,q);
    }
  }
}
function tower(k,x,z){
  k.box(x,3,z,4,7,3.8,wood);
  for(let j=0;j<4;j++){
    const y=1+j*2.1;
    k.box(x,y+.25,z,3.5,.96,3.94,red);
    for(let col=-2;col<=2;col++)k.glow().box(x+col*.64,y+.25,z+2,.39,.86,.09,0xffb84e);
    roof(k,x,y+1,z,3.15-j*.34,2.37-j*.26);
  }
  k.cone(x,9.82,z,0,.39,2.16,gold);
}

function meadow(rows,rng){
  const p=[],c=[],i=[],n=[],nx=62,nz=48;
  const moss=[rgb(0x125966),rgb(0x14665d),rgb(0x287975),rgb(0x226d71)];
  const lamps=rows.filter(row=>row.kind==='firefly'||row.kind==='shrine');
  for(let v=0;v<=nz;v++)for(let u=0;u<=nx;u++){
    const x=(u-nx/2)*.4,z=(v-nz/2)*.4,idx=p.length/3;
    const pigment=moss[Math.floor(rng()*4)];
    const d=lamps.reduce((s,l)=>s+Math.exp(-((x-l.x)**2+(z-l.z)**2)*.61),0);
    const m=.91+.22*sin(z*1.05+x*1.4)+.08*cos(z*2-x*.7);
    c.push(m*pigment[0]+d*.47,m*pigment[1]+d*.17,m*pigment[2]+d*.019);
    p.push(x,-.057+rng()*.03,z);n.push(0,1,0);
    if(v&&u)i.push(idx-nx-2,idx-1,idx,idx-nx-2,idx,idx-nx-1);
  }
  const floor=new Mesh({p,n,i,c},{roughness:.83});floor.receiveShadow=true;return floor;
}
export function garden(scene,rows){
  const rng=randomStream(4217),k=new Kit(),far=new Kit(),tiny=new Kit(),spawn=rows.find(o=>o.kind==='player');
  scene.clear=[.094,.097,.246];
  scene.light={direction:[-5,8,4],sky:[1.25,1.65,2.49],ground:[.65,.52,.93],sun:[2.32,1.54,1.1],
    fog:rgb(0x414782),near:21,far:57,target:[0,0,0],size:17};
  scene.add(meadow(rows,rng));
  far.box(0,-.65,0,86,.2,70,0x174774);
  for(let i=0;i<380;i++){
    const x=rng()*54-27,z=rng()*40-22;
    if(Math.abs(x)>12||Math.abs(z)>9.5)
      far.glow().box(x,-.537,z,.3+rng()*1.65,.01,.034,[0x67abc9,0x448ec2,0x47699e][i%3]);
  }
  for(let s of [-1,1]){
    for(let j=0;j<43;j++){
      const x=(j-21)*.575,z=9*s;
      k.lump(x,-.34,z,.6+rng()*.45,.45+rng()*.22,.74,0x334969,0,j);
      if(j<35)k.lump(11.87*s,-.34,(j-17)*.53,.7,.46+rng()*.22,.76,0x324366,0,j);
    }
    for(let j=0;j<7;j++){
      const x=13.7*s,z=(j-3)*4;
      maple(far,x,z,3.8+rng()*3.7,rng,j%3);
    }
    for(let j=0;j<5;j++)maple(far,s*(3.7+j*3.15),-11.8-rng()*3,4+rng()*2,rng,(j+2)%3);
    tower(far,s*9,-18);
    for(let j=0;j<8;j++){
      const h=8+rng()*9;
      far.cone(s*(j*3+4),h*.43,-26-rng()*5,.22,6,h,0x243159);
    }
  }
  for(let j=0;j<=20;j++){
    const x=-12+j*1.2,h=3.7+.84*cos(j*Math.PI/5);
    if(j%5===0)k.tube(x,h*.5,-8.8,.09,h,wood);
    if(j>0)k.beam(x-1.2,3.7+.84*cos((j-1)*Math.PI/5),-8.8,x,h,-8.8,.045,.045,wood);
    lamp(k,x,h-.36,-8.8,.24);
    if(j%2===0)glow(scene,x,h-.36,-8.55,1.84,0xff812e,.49);
  }
  for(let j=0;j<84;j++){
    const a=j*tau/84;
    const x=11.38*cos(a),z=8.25*sin(a);
    if(Math.abs(x)<2&&z>0)continue;
    if(j%3===0)k.lump(x,-.08,z,.47,.21,.45,0x176765,0,j);
  }
  for(let i=0;i<830;i++){
    const x=rng()*23-11.5,z=rng()*17-8.5;
    if(Math.abs(x)<1.3||Math.abs(z)<.97||Math.hypot(x-spawn.x,z-spawn.z)<2)continue;
    const h=.09+rng()**2*.24;
    for(let j=-1;j<=1;j++)tiny.box(x+.085*j,h*.28,z,.05,h,.046,[0x55ab8b,0x258a78,0x469b78][i%3],j*-.47,rng());
    if(i%5===0)tiny.glow().lump(x,h*.82,z,.065,.054,.069,[0xe7a460,0xee8193,0x7cd0b9][i%3]);
  }
  for(let n=-11;n<=11;n++)for(let side of [-1,1]){
    for(const turn of [false,true]){
      if(turn&&(Math.abs(n)>8||!n))continue;
      const x=turn?side*.5:n,z=turn?n:side*.5;
      tiny.box(x,-.075,z,.88+rng()*.11,.117,.885+rng()*.08,[0x46718a,0x48657e,0x5a7686][Math.floor(rng()*3)],0,rng()*.11-.055);
    }
  }
  for(const row of rows){
    const {kind,x,z}=row;
    if(kind==='rock'){
      k.lump(x,.33,z,1,.92,.89,0x394761,1,rng()*5);
      k.lump(x-.11,.79,z-.05,.81,.49,.8,0x407373,1);
      k.lump(x-.05,1.05,z,.55,.16,.48,0x5b9a76,1);
      k.lump(x+.61,.19,z+.58,.48,.42,.44,0x59617b,0);
      lamp(k,x,.99+ .51,z,.23);
      glow(scene,x,1.53,z+.1,1.22,0xff7c27,.64);
    }
    if(kind==='shrine'){
      gateway(k,x,z-.94);
      k.tube(x,.013,z,1.74,.105,0x4a3d58);k.tube(x,.061,z,1.59,.065,0x803c3a);
      for(const r of [1.12,1.49])circle(scene,x,.106,z,r,.018,0xeab269);
    }
  }
  for(const side of [-1,1])for(let j=0;j<9;j++){
    const x=side*11.6,z=j*2-8;
    k.tube(x,.44,z,.132,.96,wood);k.tube(x,.97,z,.15,.16,gold);
    if(!(j%2))lamp(k,x,1.39,z,.28);
    if(j)for(const h of [.39,.74])k.box(x,h,z-1,.1,.136,2,red);
  }
  k.tube(spawn.x,.025,spawn.z,1.74,.13,0x386377);
  for(const r of [1.42,1.57])circle(scene,spawn.x,.11,spawn.z,r,.018,0x8ee6d6);
  for(let j=0;j<12;j++){
    const a=tau*j/12;
    k.glow().box(spawn.x+1.25*sin(a),.105,spawn.z+1.25*cos(a),.094,.015,.094,0xc4dec3,0,a+Math.PI/4);
  }
  scene.add(far.build('Distant pavilions'),k.build('Shrine garden',true,true),tiny.build('Ground cover',false,true));
  const dot=new Kit();dot.glow().lump(0,0,0,1,1,1,0xffeb9b);
  const fleck=dot.build('Pollen').children[0];
  const lights=new Instances(fleck.geometry,fleck.material,185),temp=new Node();
  scene.add(lights);
  const seeds=Array.from({length:lights.capacity},()=>[rng()*24-12,rng()*4.8,rng()*17-8.5,rng()*6.3]);
  return time=>{
    seeds.forEach(([x,y,z,a],i)=>{
      const s=.014+.019*(.5+.5*sin(a+time*2.4));
      temp.position.set(x+.44*sin(time*.81+a),y+.4*sin(time+a),z);
      temp.scale.setScalar(s);lights.set(i,temp);
    });
  };
}
