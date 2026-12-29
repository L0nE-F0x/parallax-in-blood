// The guideway moves past a fixed player. Every 25 m segment is addressed by
// its absolute course index, including scenery ahead of the next district.
import {Node, Instances, rgb} from '../engine/scene.js';
import {Kit, randomStream, mark, plane} from './world-shapes.js';
import {addSky} from './world-sky.js';
export {makeObstacle} from './world-shapes.js';

const ivory=0xfff1d2, red=0xf45223, gold=0xffb724, steel=0x476687, iron=0x2a405c, ink=0x172b48, ice=0x60fbff;
const sides=[-1,1], mod=(n,m)=>(n%m+m)%m;

function guideway() {
  const k=new Kit();
  k.box(0,-.46,0,10.55,.81,25,iron);
  for(const lane of [-3,0,3]){
    k.box(lane,-.092,0,2.97,.127,25,0x708295);
    k.box(lane,-.055,0,1.73,.08,25,0x495e79);
    for(let j=0;j<10;j++){
      const z=j*2.5-11.25;
      k.box(lane,-.024,z,1.9,.04,.28,iron);
      k.box(lane,-.021,z+.14,1.9,.036,.059,0x8ca5b8);
    }
    for(const s of sides){
      k.box(lane+s*.77,-.005,0,.19,.03,25,iron);
      k.box(lane+s*.77,.013,0,.101,.02,25,0xd2e5e8);
      k.box(lane+s*.82,.011,0,.067,.019,25,0x8ea3b1);
      for(let j=0;j<5;j++) k.box(lane+s*1.185,-.025,j*5-10,.53,.017,4.87,0x8296a8);
    }
  }
  for(const s of sides){
    k.box(s*1.5,-.024,0,.14,.04,25,0x40526b);
    for(let j=0;j<5;j++) {
      const z=j*5-10;
      k.box(s*1.5,-.006,z,.105,.024,2.1,ivory);
      k.box(s*5.08,.486,z,.18,1,.17,iron);
      k.box(s*5.08,.95,z,.22,.16,.27,red);
      k.box(s*5.08,.22,z,.38,.42,.63,ivory);
      k.box(s*5.08,.224,z,.385,.12,.635,red);
      k.box(s*5.1,-.44,z,.48,.46,.88,steel);
      k.glow().box(s*4.964,.54,z,.068,.193,.156,ice);
    }
    k.box(s*4.24,-.016,0,.105,.02,25,gold);
    k.box(s*4.61,.003,0,.57,.087,25,steel);
    k.box(s*5.02,.125,0,.48,.28,25,0xb4c8d3);
    k.box(s*5.08,.56,0,.075,.075,25,0x89b2c6);
    k.box(s*5.08,.93,0,.125,.11,25,iron);
    k.box(s*5.08,.995,0,.11,.047,25,ivory);
  }
  return k.build('Skyway',false,true);
}

function gantry(neon) {
  const k=new Kit(), red=neon?0x432280:0xf45223, gold=neon?0x00ebff:0xffb724;
  for(const s of sides){
    const x=s*5.46;
    k.box(x,2.99,0,.58,7.42,.64,red);
    k.box(x,.77,0,.98,2.24,1.02,ink);
    k.box(x,1.6,0,1.01,.36,1.07,ivory);
    k.box(x,1.92,0,.91,.19,.89,gold);
    k.box(x,3.62,.324,.27,2.63,.044,neon?0x142353:0xbe322a);
    k.glow().box(x,3.62,.353,.089,2.37,.039,neon?0xff6ee4:0xffc352);
    k.beam(x,4.21,0,3.76*s,5.99,0,.37,.37,red);
    k.beam(x,4.94,0,4.21*s,6.29,0,.134,.16,gold);
    k.box(x,5.96,0,1.19,.91,.995,iron);
    k.box(x,5.96,.5,.69,.52,.068,steel);
    for(let i=0;i<3;i++) k.glow().box(x+s*(i-1)*.18,5.96,.548,.099,.32,.04,ice,-.2);
    k.box(x,6.74,0,1.01,.49,.53,red);
    k.box(x,7.7,0,.3,.72,.32,iron);
    k.glow().box(x,8.07,0,.3,.21,.32,0xff3434);
    k.box(s*7.58,6.02,0,.47,.64,.72,ink);
    k.beam(s*5.25,7.18,0,8.68*s,7.47,0,.41,1.17,ink);
    k.beam(s*5.28,6.96,0,8.49*s,7.22,0,.21,1.08,gold);
    k.box(s*6.84,4.03,0,1.14,3.5,.073,red);
    k.box(s*6.84,2.26,0,1.33,.075,.18,iron);
    for(let i=0;i<3;i++) k.box(s*6.84,2.89+i*.32,.044,.96,.18,.024,ivory, .24);
    k.tube(s*6.84,4.72,.054,.419,.076,ivory,Math.PI/2);
    k.tube(s*6.84,4.72,.112,.23,.051,red,Math.PI/2);
    if(neon) {
      k.glow().box(x,3.73,.341,.113,3.48,.065,0xff35cc);
      k.glow().box(s*7.35,4.01,.035,.095,3.49,.04,0x30eaff);
      k.glow().box(s*4.94,6.03,.361,5.53,.11,.068,0xff38c3);
    }
  }
  k.box(0,6.02,0,15.18,.46,.59,red);
  k.box(0,6.31,0,15.02,.15,.61,neon?0x2f1856:0xad2b20);
  k.box(0,7.16,0,10.63,.43,1.17,ink);
  k.box(0,6.91,0,10.58,.21,1.05,gold);
  k.box(0,6.09,.32,5.24,1.47,.41,ivory);
  k.box(0,6.09,.55,5.10,1.34,.11,ink);
  for(const s of sides) {
    k.box(s*2.33,6.11,.62,.19,.97,.104,steel);
    k.glow().box(s*2.33,6.16,.69,.098,.66,.027,ice);
    k.box(s*1.83,6.09,.62,.18,.78,.05,red,.29);
    k.box(s*1.49,6.09,.62,.18,.78,.05,red,.29);
    k.box(s*1.15,6.09,.62,.18,.78,.05,gold,.29);
  }
  if(neon) k.glow().box(0,7.01,.612,10.6,.17,.053,0x54fbff);
  mark(k,0,6.09,.656,1.54,0xe1ff33);
  return k.build('Signal arch',true,true);
}

function blossom(k,x,y,z,r,random,rose){
  k.beam(x,y,z,x+r*.21,y+r*1.81,z,.22*r,.19*r,0x643346);
  for(const s of sides) k.beam(x+.14*r,y+.86*r,z,x+s*r*.83,y+1.71*r,z,.12*r,.16*r,0x643346);
  const leaves=rose?[0xcf3874,0xff74a4,0xffabc4,0xffc8cf]:[0x005664,0x008471,0x28b074,0x7bc549];
  for(let i=0;i<9;i++){
    const a=i*2.56, w=r*(.57+.31*random()), offset=(9-i)/9;
    k.lump(x+Math.sin(a)*r*offset,y+(2.36-.78*offset+.29*random())*r,z+Math.cos(a)*r*offset,
      w,w*(.77+.23*random()),w,leaves[Math.floor(i*.441)],i%2,a);
  }
}

function island(k,x,y,z,r,random,rose) {
  k.cone(x,y-r*.53,z,r*.98,r*.28,r*1.06,0x3a5772,7);
  k.cone(x,y-r*.07,z,r,r*.96,r*.15,0x38bc78,7);
  k.cone(x,y,z,r*.9,r,.14*r,0x99d652,7);
  for(let i=0;i<6;i++){
    const a=i*1.047, h=r*(.4+random()*.67);
    const dx=Math.sin(a)*r*.54, dz=Math.cos(a)*r*.54;
    k.lump(x+dx,y-.22*r-h*.46,z+dz,.345*r,h,.35*r,i%2?0x42556a:0x526878,0,a);
    if(i%2===1) k.lump(x+dx,y+.07*r,z+dz,.28*r,r*.19,r*.26,0x209962,0,a);
  }
  blossom(k,x,y+.02*r,z,r*.38,random,rose);
}

function tower(k,x,z,w,h,night,random) {
  // Height is roof level relative to the elevated railway.
  const d=w*(.78+random()*.38), base=night?0x1b214e:0xede7d5, glass=night?0x373067:0x307c9c;
  const color=night?(random()>.54?0x26faff:0xff52ba):red;
  k.box(x,h*.5-8,z,w,h+16,d,base);
  k.box(x,h*.5-7.5,z,w*.85,h+14.2,d+.04,glass);
  k.box(x,h*.5-7.5,z,w+.04,h+14.2,d*.72,glass);
  const n=Math.min(17,Math.floor((h+15)/1.58));
  for(let i=0;i<n;i++){
    const y=h-1.7-i*1.58;
    if(!night || random()>.52) k.box(x,y,z,w+.18,.36,d+.18,night?0x28194e:0xc8d9de);
    if(night){
      for(let j=0;j<4;j++){
        if(random()>.5) k.glow().box(x+w*(j-1.5)*.18,y+.52,z+d*.5+.06,w*.11,.38,.045,j%3?0x8561ad:color);
      }
    }
  }
  k.box(x,h+.29,z,w*1.07,.59,d*1.06,night?0x35326a:ivory);
  k.glow().box(x,h-.028,z,w*1.071,.14,d*1.061,color);
  k.box(x+w*.09,h+1.13,z,w*.58,1.16,d*.55,glass);
  k.box(x+w*.09,h+1.76,z,w*.64,.28,d*.6,base);
  k.tube(x,h+3,z,.095,3.4,iron);
  k.glow().tube(x,h+4.67,z,.14,.34,0xff392c);
  if(night) {
    const side=x>0?-1:1;
    k.glow().box(x+side*w*.475,h*.5,z+d*.5+.051,.18,h+1,.17,color);
    k.glow().box(x+side*w*.44,h*.5,z+d*.5+.051,.044,h+1,.17,color);
    k.glow().box(x+side*w*.5,h-.71,z,.1,.54,d*.54,color);
  }
}

function lookout(k,x,y,z) {
  k.box(x,y+1.31,z,3.21,2.58,2.8,ivory);
  k.box(x,y+1.46,z,3.29,1.03,2.86,0x22567d);
  for(const side of sides){
    k.box(x+side*1.59,y+1.43,z,.26,2.65,3.14,red);
    k.box(x+side*1.32,y+2.91,z,3.09,.47,4.52,ink,-side*.42);
    k.box(x+side*1.41,y+2.64,z,3.09,.16,4.48,gold,-side*.42);
  }
  k.box(x,y+3.53,z,.45,.41,4.88,steel);
  k.tube(x,y+4.36,z,.079,2.23,iron);
  k.box(x+.47,y+5.2,z,.92,.56,.084,red);
}

function sunport(k,s,index,r) {
  tower(k,s*(20+r()*7),5,6+r()*6,5+r()*17,false,r);
  tower(k,s*(29+r()*10),-4,6+r()*4,14+r()*19,false,r);
  if(index===1) tower(k,s*13,-6,6,7+r()*5,false,r);
  if(index===2 || index===0){
    const x=s*(12+4*r()), y=8+r()*5;
    island(k,x,y,-5,3.2+r()*1.4,r,index===0);
    if(index===2) {
      const cx=x-s*2.62;
      k.box(cx,(y-.61)/2,-1.96,.59,y+.87,.53,0x20cbe8);
      k.box(cx-s*.26,(y-.61)/2,-1.98,.28,y+.87,.57,0xb6fcf9);
      k.box(cx+s*.36,(y-.61)/2,-2.01,.23,y+.87,.43,0x62ffef);
      k.box(cx,-.87,-1.91,2.97,.44,2.39,steel);
      k.box(cx,-.61,-1.91,2.72,.103,2.16,0x11c4e8);
      for(let i=0;i<6;i++) k.lump(cx+.22*i-.66,-.53,-1.64,.39,.20+.17*(i%2),.37,0xcaffff);
    }
  }
  if(index!==2) {
    island(k,s*10,-1.99,4,4.76,r,true);
    blossom(k,s*12,-1.84,7,1.78,r,false);
    if(index===1) lookout(k,s*8.73,-1.65,1.76);
  }
  if(index===2) {
    // Elevated transfer platform on a pair of tapered supports.
    k.box(s*11.6,-1.42,0,8,.77,19,ivory);
    k.box(s*11.6,-1.78,0,8.1,.47,19.1,red);
    for(const b of sides){
      k.cone(s*11.6,-9,6*b,1.41,.8,14,0xa4c0cd);
      k.box(s*11.6,-.67,6*b,6.28,.97,5.63,0x34786d);
      k.box(s*11.6,-.179,6*b,6.26,.13,5.61,0x6ebe59);
      for(let i=0;i<4;i++) k.lump(s*8.91,-.032,6*b+i-1.5,.49,.37,.88,i%2?0x138766:0x40b863);
      blossom(k,s*10.26,-.2,6*b,1.67,r,b===1);
    }
  }
}

function mesa(k,x,z,w,h,r){
  let roof=h, radius=w*.86;
  const bands=[0xfba457,0xe36a3b,0xff9b4f,0xa63e35,0xd95131,0xac3331,0x82313a];
  for(let i=0;i<7;i++){
    const deep=i===6?roof+18:((i===0 || i===2)?.51:1.75+r()*2.6);
    const foot=radius+w*(r()*.14-.04);
    k.cone(x,roof-deep*.5,z,radius,foot,deep,bands[i],7);
    roof-=deep;radius=foot;
  }
}

function ridge(k,s,index,r,variant) {
  mesa(k,s*(22+r()*10),1,9+r()*4,12+r()*18,r);
  mesa(k,s*16,-6,4.2+r()*3,5+r()*13,r);
  const y=1.55*r()-2.14;
  mesa(k,s*11,5,5,y,r);
  for(let i=0;i<4;i++){
    const x=s*(9+3*r()),z=5-3*r(),h=1.39+3*r();
    k.lump(x-.52,y+.093,z+.43,.72,.51,.57,i%2?0xc65835:0xfe853d);
    k.tube(x,y+h*.5,z,.26,h,0x278673);
    k.lump(x,y+h,z,.27,.32,.27,0x49af76);
    for(const b of sides){
      k.box(x+.28*b,y+h*.54,z,.71,.30,.3,0x236b60);
      k.tube(x+.55*b,y+h*.54+.28,z,.15,.75,0x308874);
    }
  }
  if(variant===0){
    for(let i=0;i<=(s===1?6:7);i++){
      const a=i*Math.PI/14, x=s*13.4*Math.cos(a),y=5+11*Math.sin(a);
      k.lump(x,y,-5,3.24,2.85+r()*1.4,3.02,i%2?0xd55b38:0xbc492e,1,a);
    }
  }
}

function neon(k,s,index,r) {
  for(let i=0;i<3;i++) tower(k,s*(18+i*9+r()*4),i===1?8:-5,6+r()*6,10+i*5+r()*20,true,r);
  tower(k,s*(11+r()*3),6,5+r()*4,index===1?3:7+13*r(),true,r);
  const x=8.68*s,color=index===2?0xff288c:0x14ebff;
  k.box(x,4,10,2.87,6.35,.34,0x19153f);
  for(const edge of sides) {
    k.glow().box(x+edge*1.29,4,10.18,.07,6,.095,color);
    k.glow().box(x,4+edge*2.96,10.18,2.58,.069,.095,color);
  }
  k.glow().tube(x,5.36,10.23,.83,.14,color,Math.PI/2);
  k.box(x,5.24,10.32,2,.08,.04,ink);
  k.box(x,5.04,10.32,2,.13,.04,ink);
  k.box(x,4.78,10.32,2,.18,.04,ink);
  for(let i=0;i<3;i++) k.glow().box(x,2.32+i*.52,10.23,1.74,.27,.055,0xff6cae,.355);
}

function district(stage,variant) {
  const k=new Kit(), r=randomStream(1309+variant*73+stage*100);
  for(const side of sides) {
    const index=mod(variant+(side>0?2:0),3);
    [sunport,ridge,neon][stage](k,side,index,r,variant);
  }
  return k.build(['Sunport','Ember Ridge','Neon Heights'][stage]);
}

// Petals stay outside the centre lane. Their colour changes with the weather.
function wind(scene) {
  const count=128,r=randomStream(971),transform=new Node();
  const drift=new Instances(plane(.108,.062),{unlit:true,doubleSided:true},count);
  const seeds=Array.from({length:count},()=>[r()*6.28,r()*37,r()*4.9,r()*7,.44+.56*r()]);
  const tints=[0xffa6bb,0xffbf42,0x69fdff].map(rgb),color=[0,0,0];
  scene.add(drift);
  return (distance,time,stage,blend,menu)=>{
    const a=tints[stage],b=tints[(stage+1)%3];
    for(let i=0;i<3;i++)color[i]=a[i]+(b[i]-a[i])*blend;
    for(let i=0;i<count;i++){
      const [a,z,x,h,s]=seeds[i], f=a+time*s;
      const y=mod(h-.84*time+Math.sin(f*1.81)*.28,7);
      const scale=s*Math.min(1,y,7-y);
      transform.position.set((i%2?1:-1)*((menu?1.8:3.3)+x+Math.sin(f)*.85),y,mod(z+distance+time,37)-35);
      transform.rotation.set(f*2,.51*Math.sin(f),f);
      transform.scale.setScalar(scale);
      drift.set(i,transform,color);
    }
  };
}

export function createWorld(scene) {
  const sky=addSky(scene), breeze=wind(scene), track=guideway(), arch=gantry(false), nightArch=gantry(true);
  const segments=Array.from({length:8},()=>{
    const rail=track.clone(), gate=arch.clone(), luminous=nightArch.clone();
    gate.position.z=luminous.position.z=-11;
    rail.add(gate,luminous); scene.add(rail);
    return {rail,gate,luminous,city:null};
  });
  // Nine rows per district cover the eight visible segments, so rebinding
  // never allocates geometry or clones scene nodes in the animation loop.
  const palette=Array.from({length:3},(_,zone)=>{
    const forms=Array.from({length:3},(_,i)=>district(zone,i));
    return Array.from({length:9},(_,i)=>forms[i%3].clone());
  });
  function update(distance,time,stage,blend,menu=false) {
    if(!Number.isFinite(distance)||distance<0||!Number.isFinite(time)||!Number.isInteger(stage)||
       stage<0||stage>2||!Number.isFinite(blend)||blend<0||blend>1)
      throw new RangeError('Invalid district, transition or clock');
    sky(distance,time,stage,blend);
    breeze(distance,time,stage,blend,menu);
    const row=Math.floor(distance/25);
    for(let i=0;i<segments.length;i++){
      const id=row+i-1, seg=segments[mod(id,segments.length)];
      const zone=mod(stage+Math.floor(Math.max(0,id)/14)-Math.floor(row/14),3);
      const model=palette[zone][mod(id,9)];
      if(seg.city!==model) {
        if(seg.city) seg.rail.remove(seg.city);
        seg.city=model;seg.rail.add(seg.city);
      }
      seg.rail.position.z=distance-id*25-12.5;
      seg.gate.visible=id%2===0 && zone!==2;
      seg.luminous.visible=id%2===0 && zone===2;
    }
  }
  update(0,0,0,0,true);
  return {update};
}
