// Author the Lantern Vale fox in metres. All surfaces, gradients, weights
// and motion are generated locally. No asset downloads or DCC dependencies.
import {writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {crc32,deflateSync} from 'node:zlib';
import {rgb} from '../engine/scene.js';

const {sin,cos,PI,acos,atan2,hypot}=Math,tau=2*PI;
const add=(a,b)=>a.map((v,i)=>v+b[i]),sub=(a,b)=>a.map((v,i)=>v-b[i]);
const mul=(a,k)=>a.map(v=>v*k),unit=a=>mul(a,1/(hypot(...a)||1));
const cross=([x,y,z],[a,b,c])=>[y*c-z*b,z*a-x*c,x*b-y*a];
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
const clamp=t=>Math.min(1,Math.max(0,t));
const turn=([x,y,z],a=0,b=0,c=0)=>{
  [x,y]=[cos(c)*x-sin(c)*y,sin(c)*x+cos(c)*y];
  [x,z]=[cos(b)*x+sin(b)*z,-sin(b)*x+cos(b)*z];
  return [x,cos(a)*y-sin(a)*z,sin(a)*y+cos(a)*z];
};
function quaternion(x=0,y=0,z=0){
  const a=cos(x/2),b=sin(x/2),c=cos(y/2),d=sin(y/2),e=cos(z/2),f=sin(z/2);
  return [b*c*e+a*d*f,a*d*e-b*c*f,a*c*f+b*d*e,a*c*e-b*d*f];
}

const cream=0xffefc5,white=0xfff9e4,apricot=0xffb54e,orange=0xff7321,copper=0xd74212,
  red=0xaf2d14,umber=0x532637,dark=0x291d38,ink=0x100f2a,blush=0xff7964,
  gold=0xffbf3c,lemon=0xffeb87,teal=0x00cfbf,shade=0x075775,mint=0x61ffda;
const joints=[],positions=[],normals=[],colors=[],weights=[],bones=[],indices=[];
function bone(name,pos,parent){
  const id=joints.length;
  joints.push({name,pos,parent,translation:parent===undefined?pos:sub(pos,joints[parent].pos)});
  return id;
}
const pair=(a,b,t)=>[[a,1-t],[b,t]];
let map=v=>v;
function vertex(p,color,skin){
  positions.push(...map(p));normals.push(0,0,0);
  colors.push(...(Array.isArray(color)?color:rgb(color)));
  const influence=Array.isArray(skin)?skin:[[skin,1]];
  for(let j=0;j<4;j++){
    bones.push(influence[j]?.[0]??0);
    weights.push(influence[j]?.[1]??0);
  }
  return positions.length/3-1;
}
function tri(a,b,c){
  if(a===b||b===c||c===a)return;
  const point=i=>positions.slice(i*3,i*3+3),p=point(a);
  const normal=cross(sub(point(b),p),sub(point(c),p));
  if(hypot(...normal)<1e-10)throw new Error('Degenerate surface');
  for(const id of [a,b,c])for(let j=0;j<3;j++)normals[id*3+j]+=normal[j];
  indices.push(a,b,c);
}
// Rings [centre, half width, half depth, colour, weights]. Set either
// radius to zero to close a tip. Flexible sweeps follow the local tangent.
function loft(rows,segments=12,follow=false,rotation=[0,0,0],ruffle,silkUV){
  let prev,distance=0;
  for(let i=0;i<rows.length;i++){
    const [center,rx,rz,color,skin]=rows[i];
    const axis=follow?unit(sub(rows[Math.min(rows.length-1,i+1)][0],rows[Math.max(0,i-1)][0])):turn([0,1,0],...rotation);
    const v=follow?unit(cross(axis,Math.abs(axis[0])<.96?[1,0,0]:[0,0,1])):turn([0,0,-1],...rotation);
    const u=unit(cross(v,axis)),ring=[];
    // Unroll the ribbons along the centreline. Mirroring on the narrow
    // reverse face keeps the weave continuous without a duplicate seam.
    if(silkUV&&i)distance+=hypot(...sub(center,rows[i-1][0]));
    if(!rx||!rz){
      ring.push(vertex(center,color,skin));
      silkUV?.push([distance/.96,1/3]);
    }else for(let j=0;j<segments;j++){
      const t=tau*j/segments;
      const point=add(center,add(mul(u,cos(t)*rx),mul(v,sin(t)*rz)));
      ring.push(vertex(ruffle?ruffle(point,i,t,axis):point,color,skin));
      silkUV?.push([distance/.96,1/3+rx*cos(t)/.48]);
    }
    if(prev)for(let j=0;j<segments;j++){
      const a=prev[j%prev.length],b=prev[(j+1)%prev.length],c=ring[j%ring.length],d=ring[(j+1)%ring.length];
      tri(a,b,c);tri(b,d,c);
    }
    prev=ring;
  }
}
function orb(center,r,color,skin,sides=12,rings=7,rot=[0,0,0]){
  const rows=[];
  for(let i=0;i<=rings;i++){
    const t=PI*(i/rings-.5),h=sin(t),w=i===0||i===rings?0:cos(t);
    const point=add(center,turn([0,h*r[1],0],...rot));
    rows.push([point,w*r[0],w*r[2],typeof color==='function'?color(h):color,typeof skin==='function'?skin(h):skin]);
  }
  loft(rows,sides,false,rot);
}
function line(path,r,color,skin,sides=6){
  const rows=path.map((p,i)=>[p,r,r,color,skin]);
  rows[0][1]=rows.at(-1)[1]=0;
  loft(rows,sides,true);
}
function star(center,w,h,c,skin){
  const front=vertex(add(center,[0,0,.019]),lemon,skin),ring=[];
  for(let j=0;j<8;j++){
    const k=j%2?.34:1;
    ring.push(vertex(add(center,[w*k*cos(j*PI/4),h*k*sin(j*PI/4),0]),c,skin));
  }
  for(let j=0;j<8;j++)tri(front,ring[j],ring[(j+1)%8]);
}
const root=bone('Stride',[0,.46,0]),spine=bone('Spine',[0,.50,-.12],root);
const chest=bone('Chest',[0,.57,.18],spine);
const head=bone('Head',[0,.74,.34],chest),origin=[0,.882,.365];
const face=p=>add(origin,turn(p,-.265));
const ears=[],eyes=[],legs=[],tails=[],ribbons=[];
const sides=[-1,1];

// The shoulders and back deform as a single surface.
loft([
  [[0,.51,-.548],0,0,red,spine],
  [[0,.51,-.496],.172,.157,copper,spine],
  [[0,.52,-.364],.247,.229,orange,spine],
  [[0,.52,-.20],.248,.247,orange,pair(spine,chest,.12)],
  [[0,.533,-.045],.219,.22,orange,pair(spine,chest,.39)],
  [[0,.545,.12],.239,.261,orange,pair(spine,chest,.77)],
  [[0,.565,.26],.255,.274,apricot,chest],
  [[0,.55,.396],.173,.201,cream,chest],
  [[0,.54,.465],0,0,cream,chest]
],16,true);
orb([0,.475,.344],[.183,.22,.141],h=>h>0?cream:white,chest,14,8);
for(const s of sides)for(const front of [true,false]){
  const x=s*.16,z=front?.246:-.305;
  const hip=[x,.48,z],knee=[x,.275,z+(front?-.14:.166)],foot=[x,.075,z+.016];
  const name=(front?'Fore':'Hind')+(s<0?'R':'L');
  const thigh=bone(name,hip,root),shin=bone(name+'Hock',knee,thigh),paw=bone(name+'Paw',foot,shin);
  legs.push({s,front,hip,knee,foot,thigh,shin,paw});
  const r=front?1.08:1.24;
  // Bend two thirds of the available limb at the elbow, then taper into
  // the dark paw. Rows near both flex points share neighbouring joints.
  loft([
    [add(hip,[0,.135,0]),0,0,orange,root],
    [add(hip,[0,.056,0]),.097*r,.121*r,orange,pair(root,thigh,.48)],
    [hip,.109*r,.135*r,orange,pair(root,thigh,.79)],
    [mix(hip,knee,.44),.091*r,.108*r,orange,thigh],
    [mix(hip,knee,.82),.073,.086,copper,pair(thigh,shin,.15)],
    [knee,.069,.076,umber,pair(thigh,shin,.47)],
    [mix(knee,foot,.26),.065,.071,dark,pair(thigh,shin,.91)],
    [mix(knee,foot,.68),.059,.064,umber,shin],
    [foot,.058,.055,dark,pair(shin,paw,.41)],
    [add(foot,[0,-.036,0]),0,0,dark,paw]
  ].reverse(),10);
  orb(add(foot,[0,-.004,.027]),[.086,.071,.12],h=>h>0?umber:dark,paw,10,6);
  if(front)orb(add(foot,[0,.066,-.04]),[.067,.023,.073],gold,shin,10,4,[-.47,0,0]);
}

// A broad brush tail with alternating light and dark flame rings. The
// centre line doubles as the control polygon of the six tail joints.
const brush=[
  [[0,.462,-.339],0,copper],[[.02,.398,-.50],.090,red],
  [[.047,.394,-.64],.121,copper],[[.088,.438,-.816],.178,orange],
  [[.154,.545,-.988],.239,orange],[[.207,.681,-1.088],.270,orange],
  [[.253,.841,-1.138],.276,apricot],[[.273,.942,-1.134],.274,orange],
  [[.284,.972,-1.132],.268,cream],[[.31,1.097,-1.089],.217,white],
  [[.365,1.184,-1.01],.139,cream],[[.463,1.236,-.88],.062,white],
  [[.496,1.258,-.829],.028,white],[[.523,1.29,-.764],0,white]
];
for(let i=0;i<12;i+=2)tails.push(bone('Plume'+i/2,brush[i][0],i?tails.at(-1):spine));
function plume(i){
  const joint=Math.min(5,Math.floor(i/2));
  return i%2&&joint<5?pair(tails[joint],tails[joint+1],.5):tails[joint];
}
// At the tip, stagger the ivory border into four scalloped locks.
loft(brush.map(([p,w,c],i)=>[p,w,w*1.04,c,plume(i)]),32,true,undefined,(point,i,t,axis)=>{
  const profile=({6:.55,7:1,8:1,9:.45})[i]??0;
  return add(point,mul(axis,-profile*(.035+.116*Math.abs(cos(t*2))**5)));
});
// Woven band at the root of the tail. Reference the same two joints as
// the underlying plume, so the tiny band travels as part of the coat.
loft([[-.35,.106,orange],[-.275,.119,gold],[-.145,.125,lemon],[-.13,.125,shade],
  [.04,.131,teal],[.19,.143,teal],[.20,.144,gold],[.31,.149,lemon],[.38,.134,orange]]
  .map(([k,w,c])=>[mix(brush[2][0],brush[3][0],k),w,w*1.045,c,pair(tails[1],tails[2],clamp(k*.5))]),18,true);
// Constellation on the saddle. Its rotation faces the overhead play camera.
map=([x,y,z])=>[x,.778+z-.90*y*y-1.8*x*x,-.226-y];
star([0,0,.003],.079,.121,cream,spine);
for(const s of sides){
  orb([s*.087,.061,.005],[.018,.02,.012],cream,spine,8,4);
  for(let j=0;j<3;j++){
    const x=.148+.022*j;
    orb([s*x,-.076+.071*j,-.009],[.014,.024,.018],apricot,spine,8,4);
  }
}
map=v=>v;

// Teal scarf, two silk tails and the little brass compass.
const cut=()=>({vertex:positions.length/3,index:indices.length});
const scarf=cut();
orb([0,.618,.265],[.347,.162,.309],h=>h<-.2?shade:teal,chest,20,8,[.16,0,.09]);
orb([0,.596,.274],[.349,.084,.308],h=>h>0?mint:teal,chest,20,6,[-.07,0,-.2]);
const clasp=cut();
orb([0,.556,.563],[.088,.085,.039],h=>h>0?lemon:gold,chest,12,6);
orb([0,.56,.588],[.06,.06,.022],shade,chest,12,5);
star([0,.56,.613],.043,.053,gold,chest);
const silk=cut(),silkUV=[];
for(let j=0;j<2;j++){
  const p=[-.216,.634,.26],q=[-.389,.68-j*.075,-.084];
  const a=bone('Silk'+j,p,chest),b=bone('SilkTip'+j,q,a);
  ribbons.push([a,b]);
  const end=[-.557-j*.071,.664-j*.17,-.68+j*.164];
  loft([[p,0,0,shade,a],[mix(p,q,.46),.091,.045,shade,a],
    [q,.108,.039,teal,pair(a,b,.52)],[mix(q,end,.52),.115,.038,teal,b],
    [mix(q,end,.73),.104,.033,mint,b],[mix(q,end,.758),.103,.034,gold,b],
    [mix(q,end,.837),.087,.029,gold,b],[mix(q,end,.85),.082,.029,teal,b],
    [end,0,0,teal,b]],8,true,undefined,undefined,silkUV);
}

// Face tilted toward the camera. A warm coloured mask breaks into pale
// cheek tufts at the corners, leaving the forehead star clear from above.
const maskStart=cut();
map=face;
const mask=[
  [[0,-.314,0],0,0,cream,head],[[0,-.271,.016],.234,.19,white,head],
  [[0,-.197,.011],.344,.284,white,head],[[0,-.128,.005],.409,.325,cream,head],
  [[0,-.108,.005],.411,.331,apricot,head],[[0,-.018,0],.397,.344,orange,head],
  [[0,.109,-.015],.375,.327,orange,head],[[0,.226,-.03],.318,.271,orange,head],
  [[0,.301,-.052],.229,.211,apricot,head],[[0,.351,-.07],.141,.127,apricot,head],
  [[0,.376,-.072],0,0,orange,head]
 ];
loft(mask,32);
// Conform the eyes, brows and face paint to the cheek surface. Keeping
// the relief shallow preserves the silhouette from a low side angle.
function detail([x,y,z]){
  const j=mask.findIndex(([p])=>p[1]>=y);
  const [a,w,d]=mask[j-1],[b,r,h]=mask[j],t=(y-a[1])/(b[1]-a[1]);
  const depth=(d+(h-d)*t)*Math.sqrt(Math.max(0,1-(x/(w+(r-w)*t))**2));
  return face([x,y,a[2]+(b[2]-a[2])*t+depth+z]);
}
for(const s of sides){
  const ear=bone('Ear'+(s<0?'R':'L'),face([s*.227,.216,-.028]),head);
  ears.push(ear);
  const edge=pair(head,ear,.59);
  loft([
    [[s*.207,.103,-.039],0,0,orange,head],
    [[s*.221,.198,-.041],.152,.121,orange,edge],
    [[s*.248,.273,-.042],.165,.111,orange,ear],
    [[s*.291,.393,-.055],.129,.08,apricot,ear],
    [[s*.352,.50,-.07],.073,.046,orange,ear],
    [[s*.36,.518,-.07],.064,.042,umber,ear],
    [[s*.385,.578,-.075],.035,.028,dark,ear],
    [[s*.407,.625,-.079],0,0,ink,ear]
  ],14);
  for(let j=0;j<2;j++){
    const base=j?blush:cream,bright=j?0xff985d:white;
    const dz=j?.024:0,f=j?.77:1;
    loft([
      [[s*.25,.216+j*.018,.054+dz],0,0,base,edge],
      [[s*.264,.268+j*.012,.049+dz],.119*f,.054,base,ear],
      [[s*.29,.353,.035+dz],.091*f,.049,base,ear],
      [[s*.33,.439-j*.019,.004+dz],.051*f,.031,bright,ear],
      [[s*.377,.544-j*.056,-.022+dz],0,0,bright,ear]
    ],10);
  }
  for(let j=0;j<2;j++){
    const h=-.083-j*.104;
    loft([
      [[s*.282,h-.101,.042],0,0,cream,head],
      [[s*.327,h-.041,.09],.105,.121,j?white:cream,head],
      [[s*.405,h+.019,.099],.067,.075,j?cream:apricot,head],
      [[s*(j?.472:.518),h+.092-j*.044,.068],0,0,j?white:apricot,head]
    ],10);
  }
  map=detail;
  const pupil=bone('Gaze'+(s<0?'R':'L'),detail([s*.169,.02,.01]),head);
  eyes.push(pupil);
  const slope=[0,0,-s*.09];
  orb([s*.169,.02,.001],[.086,.121,.031],h=>h<-.72?0x782c29:ink,pupil,20,12,slope);
  orb([s*.169,-.031,.017],[.067,.064,.016],h=>h<-.65?0xffbb53:h<-.30?0xae412b:0x542540,pupil,16,8,slope);
  orb([s*.169,.021,.022],[.059,.079,.017],ink,pupil,16,8,slope);
  orb([s*.169-.023,.060,.037],[.027,.028,.007],white,pupil,12,6);
  orb([s*.169+.028,-.017,.036],[.011,.012,.006],cream,pupil,10,5);
  orb([s*.159,.174,.004],[.061,.023,.009],cream,head,14,6,[0,0,s*.19]);
  orb([s*.279,-.082,.004],[.052,.021,.011],blush,head,14,6,[0,0,-s*.1]);
  map=face;
  orb([s*.162,-.151,.297],[.155,.083,.053],cream,head,12,6,[.06,s*.56,s*.12]);
}
orb([0,-.143,.321],[.169,.12,.119],white,head,16,8);
for(const s of sides){
  orb([s*.064,-.135,.377],[.095,.072,.072],white,head,10,6);
  line([[0,-.124,.449],[s*.011,-.154,.449],[s*.048,-.172,.442],
    [s*.078,-.164,.445],[s*.094,-.146,.444]],.008,ink,head);
}
loft([
  [[0,-.136,.446],0,0,ink,head],[[0,-.113,.45],.041,.029,ink,head],
  [[0,-.085,.448],.064,.04,dark,head],[[0,-.064,.441],.052,.024,ink,head],
  [[0,-.061,.441],0,0,ink,head]
],12);
orb([-.015,-.081,.482],[.016,.006,.005],0xc3948c,head,8,4);
map=detail;
star([0,.139,.006],.059,.102,cream,head);
for(const s of sides)orb([s*.056,.204,.005],[.013,.019,.008],lemon,head,8,4);
map=face;
for(let i=0;i<3;i++){
  const x=(i-1)*.076;
  loft([
    [[x,.258,.018],0,0,orange,head],[[x,.302,.043],.09,.106,orange,head],
    [[x+.035,.372,.01],.057,.079,apricot,head],
    [[x+.098,.408-(i===0?.03:0),-.047],0,0,cream,head]
  ],10);
}
map=v=>v;
for(let i=0;i<normals.length;i+=3){
  const normal=unit(normals.slice(i,i+3));
  if(hypot(...normal)<.99)throw new Error('Empty surface normal '+i);
  for(let k=0;k<3;k++)normals[i+k]=normal[k];
}

// Solve a sagittal two-link leg in local coordinates. Hold each grounded
// paw in world space for 36% of a 1.35 m stride. The opposite pair lifts.
function gait(leg,t,bob){
  const {front,s,hip,knee,foot}=leg;
  const a=sub(knee,hip),b=sub(foot,knee),u=hypot(...a),v=hypot(...b);
  const phase=(t+(front===(s===1)?0:.5))%1,air=clamp((phase-.36)/.64);
  const stride=phase<.36?(.18-phase)*1.35:-.243*cos(air*PI);
  const y=hip[1]-foot[1]+bob-.15*sin(PI*air)**2,z=foot[2]-hip[2]+stride;
  const d=hypot(y,z),base=atan2(-z,y),sgn=front?1:-1;
  const upper=base+sgn*acos(clamp((u*u+d*d-v*v)/(2*d*u)))-atan2(-a[2],-a[1]);
  const lower=base-sgn*acos(clamp((v*v+d*d-u*u)/(2*d*v)))-atan2(-b[2],-b[1]);
  return [upper,lower-upper,-lower+.17*sin(tau*air)];
}
function motion(kind,t){
  const frame=new Map();
  const rotate=(id,x,y=0,z=0)=>frame.set(id+':rotation',quaternion(x,y,z));
  const wave=sin(tau*t),lift=sin(PI*t)**2;
  const idle=kind==='idle',run=kind==='move',dash=kind==='dash',hit=kind==='hurt',joy=kind==='cheer';
  let bob=0;
  if(run)bob=.032*sin(tau*(t-.17))**2;
  if(joy)bob=.241*lift;
  if(hit)bob=-.079*lift;
  if(dash)bob=.046*lift;
  frame.set(root+':translation',add(joints[root].translation,[0,bob,0]));
  rotate(spine,idle?-.033*wave:run?.043*sin(tau*2*t):hit?.12*lift:joy?-.14*lift:.085*lift,0,run?.049*wave:0);
  rotate(chest,idle?-.038*wave:run?-.023*wave:0,0,hit?.09*wave:0);
  rotate(head,
    idle?-.047*wave:run?.054*cos(tau*2*t):dash?.17*lift:hit?-.23*lift:-.15*lift,
    idle?.108*sin(tau*t):run?.038*wave:hit?.19*wave:0,
    idle?.087*cos(tau*t):run?-.06*wave:hit?-.25*wave:joy?.21*wave:0);
  for(let i=0;i<2;i++){
    const s=sides[i],f=sin(tau*(t*2+i*.18));
    rotate(ears[i],idle?.075*f:run?.14*f:dash?.69*lift:hit?.51*lift:-.11*f,0,
      -s*(idle?.12*Math.max(0,sin(tau*(t+.09*i)))**6:run?.055*f:hit?.46*lift:joy?.13*lift:0));
    if(idle||hit){
      const open=idle?1-.94*clamp(1-Math.abs(t-.75)*24):1-.92*lift;
      frame.set(eyes[i]+':scale',[1,open,1]);
    }
    const [a,b]=ribbons[i];
    rotate(a,run?.26+.19*f:dash?.41*lift:.13*wave,.13*f);
    rotate(b,.22*cos(tau*(t*2+i*.31)),.12*wave);
  }
  for(const leg of legs){
    const {thigh,shin,paw,front,s}=leg;
    const [a,b,c]=run?gait(leg,t,bob):
      dash?[(front?-1:1)*lift,(front?.24:-.27)*lift,(front?.19:-.25)*lift]:
      joy?[front?-.91*lift:.29*lift,front?.61*lift:-.73*lift,.21*wave]:
      hit?[(front?.31:-.30)*lift,(front?-.58:.56)*lift,(front?.27:-.26)*lift]:[0,0,0];
    rotate(thigh,a,0,joy&&front?.32*s*lift:0);rotate(shin,b);rotate(paw,c);
  }
  tails.forEach((id,i)=>{
    const k=tau*(t-i*.057),flex=i?.41:1;
    rotate(id,flex*(run?.142*sin(k*2):dash?-.228*lift:hit?-.28*lift:joy?.206*sin(k):.063*cos(k*2)),
      flex*(run?.154*sin(k):idle?.301*sin(k):dash?.093*wave:.193*cos(k)),.054*sin(k));
  });
  return frame;
}

// An original woven star chart for the scarf and a dial engraved with hour
// marks. Draw in sRGB at four samples per texel, then embed as opaque PNG.
function textile(u,v){
  const x=u*6,y=v*3;
  const dx=Math.abs(x-Math.round(x)),dy=Math.abs(y-Math.round(y));
  const diamond=Math.abs(.5-dx-dy);
  if(dx+dy+Math.min(dx,dy)*2<.29)return [255,231,138];
  if(1-dx-dy<.071)return [192,255,250];
  if(diamond<.022)return [98,232,217];
  const t=.57+.37*cos(tau*(v-.44))+.09*cos(tau*(x+y))+.08*cos(tau*(x-y));
  return mix([7,80,118],[0,223,202],clamp(t));
}
function dial(u,v){
  const x=u-.5,y=v-.5,r=hypot(x,y);
  const tick=Math.abs(sin(12*atan2(x,y)));
  const mark=r>.345&&r<.433&&tick<.32||Math.abs(r-.32)<.017;
  const k=mark?.61:.94+.06*cos(8*atan2(x,y));
  return [k*255,k*254,k*245];
}
function pattern(w,h,ink){
  const raw=Buffer.alloc(h*(1+3*w));
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const rgb=[0,0,0];
    for(const a of [.25,.75])for(const b of [.25,.75]){
      const c=ink((x+a)/w,(y+b)/h);
      for(let k=0;k<3;k++)rgb[k]+=.25*c[k];
    }
    raw.set(rgb.map(Math.round),y*(1+3*w)+1+3*x);
  }
  function word(v){const b=Buffer.alloc(4);b.writeUInt32BE(v);return b;}
  function chunk(name,data){
    const bytes=Buffer.concat([Buffer.from(name),data]);
    return Buffer.concat([word(data.length),bytes,word(crc32(bytes))]);
  }
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),
    chunk('IHDR',Buffer.concat([word(w),word(h),Buffer.from([8,2,0,0,0])])),
    chunk('IDAT',deflateSync(raw,{level:9})),chunk('IEND',Buffer.alloc(0))]);
}

export function generateFox(keeper=false){
  const nodes=joints.map(({name,translation},i)=>{
    const children=[];
    joints.forEach(({parent},j)=>{if(parent===i)children.push(j);});
    return children.length?{name,translation,children}:{name,translation};
  });
  nodes.push({name:'Fox',mesh:0,skin:0});
  const indicesOfBones=joints.map((_,i)=>i);
  const doc={asset:{version:'2.0',generator:'Parallax Lantern Vale'},
    scene:0,scenes:[{nodes:[root,joints.length]}],nodes,accessors:[],bufferViews:[],
    materials:[{name:'Moonlit coat',pbrMetallicRoughness:{metallicFactor:0,roughnessFactor:.8}}],
    animations:[]};
  const chunks=[];
  let size=0;
  const stream=(values,type,componentType=5126,target,range=false)=>{
    const n={SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16}[type],width=componentType===5126?4:componentType===5123?2:1;
    const bytes=Buffer.alloc((values.length*width+3)&~3);
    const min=Array(n).fill(Infinity),max=Array(n).fill(-Infinity);
    values.forEach((v,i)=>{
      if(!Number.isFinite(v))throw new Error('Invalid sample');
      if(width===4)bytes.writeFloatLE(v,i*4);else if(width===2)bytes.writeUInt16LE(v,i*2);else bytes[i]=v;
      min[i%n]=Math.min(min[i%n],v);max[i%n]=Math.max(max[i%n],v);
    });
    const bufferView=doc.bufferViews.push({buffer:0,byteOffset:size,byteLength:values.length*width,target})-1;
    size+=bytes.length;chunks.push(bytes);
    return doc.accessors.push({bufferView,componentType,type,count:values.length/n,...range?{min,max}:{}})-1;
  };
  function surface(start,end,material,project){
    const range=(values,n)=>values.slice(start.vertex*n,end.vertex*n);
    const p=range(positions,3);
    const attributes={POSITION:stream(p,'VEC3',5126,34962,true),NORMAL:stream(range(normals,3),'VEC3',5126,34962),
      ...(material===1?{}:{COLOR_0:stream(range(colors,3),'VEC3',5126,34962)}),
      JOINTS_0:stream(range(bones,4),'VEC4',5121,34962),WEIGHTS_0:stream(range(weights,4),'VEC4',5126,34962)};
    if(project){
      const uv=[];
      for(let i=0;i<p.length;i+=3)uv.push(...project(p[i],p[i+1],i/3));
      attributes.TEXCOORD_0=stream(uv,'VEC2',5126,34962);
    }
    const local=indices.slice(start.index,end.index).map(i=>i-start.vertex);
    return {attributes,indices:stream(local,'SCALAR',5123,34963),material};
  }
  const first={vertex:0,index:0};
  if(!keeper)doc.meshes=[{primitives:[surface(first,cut(),0)]}];
  else{
    doc.asset.generator='Parallax Star Keeper';
    doc.images=[pattern(256,128,textile),pattern(128,128,dial)].map(png=>{
      const bufferView=doc.bufferViews.push({buffer:0,byteOffset:size,byteLength:png.length})-1;
      const pad=Buffer.alloc((-png.length)&3);
      chunks.push(png,pad);size+=png.length+pad.length;
      return {mimeType:'image/png',bufferView};
    });
    doc.textures=[{source:0},{source:1}];
    doc.materials.push(
      {name:'Star silk',pbrMetallicRoughness:{baseColorTexture:{index:0},metallicFactor:0,roughnessFactor:.54}},
      {name:'Astrolabe',pbrMetallicRoughness:{baseColorTexture:{index:1},metallicFactor:.46,roughnessFactor:.29}});
    doc.meshes=[
      {primitives:[surface(first,scarf,0)]},
      {primitives:[
        surface(scarf,clasp,1,(x,y)=>[.5+x/.74,.5+(.605-y)/.38]),
        surface(clasp,silk,2,(x,y)=>[.5+x/.19,.5+(.556-y)/.19]),
        surface(silk,maskStart,1,(_,__,i)=>silkUV[i])
      ]},
      {primitives:[surface(maskStart,cut(),0)]}
    ];
    for(const [name,mesh] of [['Star silk',1],['Mask',2]]){
      doc.scenes[0].nodes.push(nodes.push({name,mesh,skin:0})-1);
    }
  }
  const inv=joints.flatMap(({pos:[x,y,z]})=>[1,0,0,0, 0,1,0,0, 0,0,1,0, -x,-y,-z,1]);
  doc.skins=[{joints:indicesOfBones,skeleton:root,inverseBindMatrices:stream(inv,'MAT4')}];
  for(const [name,steps,duration] of [['idle',48,3.6],['move',24,1],['dash',10,.2],['hurt',12,.35],['cheer',24,.66]]){
    const times=[],frames=[];
    for(let i=0;i<=steps;i++){
      times.push(duration*i/steps);frames.push(motion(name,i/steps));
    }
    const input=stream(times,'SCALAR',5126,undefined,true);
    const channels=[],samplers=[];
    for(const [key,first] of frames[0]){
      const [id,path]=key.split(':');
      if(frames.every(frame=>frame.get(key).every((x,i)=>Math.abs(first[i]-x)<1e-7))&&
        first.every((x,i)=>Math.abs(x-(path==='translation'?joints[id].translation[i]:path==='scale'?1:i===3?1:0))<1e-7))continue;
      const output=stream(frames.flatMap(frame=>frame.get(key)),path==='rotation'?'VEC4':'VEC3');
      const sampler=samplers.push({input,output,interpolation:'LINEAR'})-1;
      channels.push({sampler,target:{node:+id,path}});
    }
    doc.animations.push({name,channels,samplers});
  }
  doc.buffers=[{byteLength:size}];
  const json=Buffer.from(JSON.stringify(doc)),padded=(json.length+3)&~3;
  const out=Buffer.alloc(28+padded+size,32);
  [0x46546c67,2,out.length,padded,0x4e4f534a].forEach((v,i)=>out.writeUInt32LE(v,i*4));
  json.copy(out,20);out.writeUInt32LE(size,20+padded);out.writeUInt32LE(0x004e4942,24+padded);
  Buffer.concat(chunks).copy(out,28+padded);
  return out;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const keeper=process.argv[2]==='--keeper';
  const bytes=generateFox(keeper);
  writeFileSync(new URL(keeper?'keeper.glb':'fox.glb',import.meta.url),bytes);
  console.log(positions.length/3,'vertices',indices.length/3,'triangles',joints.length,'joints',bytes.length,'bytes');
}
