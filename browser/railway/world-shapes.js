// Static scenery and props are built once per shape. Positions, normals and
// linear vertex colours share one index buffer per material in each chunk.
import {Node, Mesh, rgb, transform, normalize} from '../engine/scene.js';

const tints=new Map();
function linear(hex) {
  if(!tints.has(hex)) tints.set(hex,rgb(hex));
  return tints.get(hex);
}
const diff=([x,y,z],[a,b,c])=>[x-a,y-b,z-c];
const cross=([x,y,z],[a,b,c])=>[y*c-z*b,z*a-x*c,x*b-y*a];
const dot=([x,y,z],[a,b,c])=>x*a+y*b+z*c;

const axes=[[1,0,0],[0,1,0],[0,0,1]];
function geometry(){return {p:[],n:[],i:[],uv:[]};}

function face(g,vertices,normal) {
  const offset=g.p.length/3;
  for(let j=0;j<vertices.length;j++){
    g.p.push(...vertices[j]);
    g.n.push(...normal);
    g.uv.push(j===1||j===2?1:0,j>=2?1:0);
    if(j>=2)g.i.push(offset,offset+j-1,offset+j);
  }
}

// Planes face +Z. Box faces have independent corners for hard edges and UVs.
export function plane(width=1,height=1){
  if(![width,height].every(n=>n>0&&Number.isFinite(n)))throw new RangeError('Invalid plane size');
  const g=geometry(),x=width*.5,y=height*.5;
  face(g,[[-x,-y,0],[x,-y,0],[x,y,0],[-x,y,0]],axes[2]);
  return g;
}
export function box(width=1,height=1,depth=1){
  const g=geometry(),dim=[width,height,depth];
  if(!dim.every(n=>n>0&&Number.isFinite(n)))throw new RangeError('Invalid box size');
  for(let axis=0;axis<3;axis++) for(const sign of [-1,1]){
    const corner=(u,v)=>{
      const point=[];
      point[axis]=dim[axis]*.5*sign;
      point[(axis+1)%3]=dim[(axis+1)%3]*.5*u*sign;
      point[(axis+2)%3]=dim[(axis+2)%3]*.5*v;
      return point;
    };
    face(g,[corner(-1,-1),corner(1,-1),corner(1,1),corner(-1,1)],axes[axis].map(v=>sign*v));
  }
  return g;
}

export function cylinder(rt=1,rb=1,h=1,sides=10){
  if(!Number.isInteger(sides)||sides<3||sides>4096||!Number.isFinite(h)||h<=0||
     !Number.isFinite(rt)||!Number.isFinite(rb)||rt<0||rb<0||rt+rb===0)
    throw new RangeError('Cylinder requires positive height, nonnegative radii and 3–4096 sides');
  const g=geometry(),slope=(rb-rt)/h;
  for(let k=0;k<=sides;k++){
    const a=2*Math.PI*k/sides,x=Math.sin(a),z=Math.cos(a);
    const normal=normalize([x,slope,z]),j=k*2;
    g.p.push(rb*x,-h/2,rb*z,rt*x,h/2,rt*z);
    g.n.push(...normal,...normal);
    g.uv.push(k/sides,0,k/sides,1);
    if(k<sides){
      if(rb)g.i.push(j,j+2,j+1);
      if(rt)g.i.push(j+1,j+2,j+3);
    }
  }
  for(const sign of [-1,1]){
    const r=sign===1?rt:rb;
    if(!r)continue;
    const ring=g.p.length/3;
    for(let k=0;k<sides;k++){
      const a=sign*2*Math.PI*k/sides,x=Math.sin(a),z=Math.cos(a);
      g.p.push(x*r,sign*h/2,z*r);
      g.n.push(0,sign,0);
      g.uv.push(.5+.5*x,.5+.5*z);
      if(k>=2)g.i.push(ring,ring+k-1,ring+k);
    }
  }
  return g;
}

// Polygon planes of these two dual Platonic solids can be enumerated from
// the golden ratio. Choose the vertices furthest along each outward normal.
function crystal(dodeca){
  const phi=(1+Math.sqrt(5))*.5,points=[],normals=[];
  const cycle=(list,x,y,z)=>list.push(normalize([x,y,z]),normalize([z,x,y]),normalize([y,z,x]));
  for(const a of [-1,1])for(const b of [-1,1]){
    cycle(points,0,dodeca?a/phi:a,b*phi);
    cycle(normals,0,a*phi,dodeca?b:b/phi);
    for(const c of [-1,1])(dodeca?points:normals).push(normalize([a,b,c]));
  }
  const g=geometry();
  for(const n of normals){
    const high=Math.max(...points.map(v=>dot(n,v)));
    const polygon=points.filter(v=>dot(n,v)>high-1e-6);
    const u=normalize(cross(n,polygon[0])),v=cross(n,u);
    const angle=p=>Math.atan2(dot(p,v),dot(p,u));
    face(g,polygon.sort((a,b)=>angle(a)-angle(b)),n);
  }
  return g;
}
const block=box(),ball=crystal(true),pebble=crystal(false),tube=cylinder();

// Columns of the local XYZ basis. Transform normals by the inverse scale
// before applying this rotation, including non-uniform cliff and roof forms.
const pose=new Node(), matrix=new Float64Array(16);
const columns=[0,4,8].map(i=>matrix.subarray(i,i+3));
function rotation(x,y,z) {
  if(!(x||y||z))return axes;
  pose.rotation.set(x,y,z);
  transform(matrix,pose);
  return columns;
}
function apply(out,[u,v,w],a,b,c,x=0,y=0,z=0) {
  out.push(x+u[0]*a+v[0]*b+w[0]*c,y+u[1]*a+v[1]*b+w[1]*c,z+u[2]*a+v[2]*b+w[2]*c);
}

export function randomStream(seed) {
  return () => ((seed = Math.imul(1664525,seed)+1013904223>>>0) / 4294967296);
}

export class Kit {
  constructor(){
    this.parts=new Map();
    this.material='lit';
  }
  glow(){ this.material='light'; return this; }
  target(){
    const key=this.material;
    this.material='lit';
    if(!this.parts.has(key))this.parts.set(key,{p:[],n:[],c:[],i:[]});
    return this.parts.get(key);
  }
  put(g,x,y,z,w,h,d,color,basis=axes) {
    const {p,n,c,i}=this.target(),base=p.length/3,tint=linear(color);
    for(let j=0;j<g.p.length;j+=3){
      apply(p,basis,g.p[j]*w,g.p[j+1]*h,g.p[j+2]*d,x,y,z);
      const nx=g.n[j]/w,ny=g.n[j+1]/h,nz=g.n[j+2]/d;
      const inv=1/Math.sqrt(nx*nx+ny*ny+nz*nz);
      apply(n,basis,nx*inv,ny*inv,nz*inv);
      c.push(...tint);
    }
    for(const index of g.i)i.push(base+index);
  }
  box(x,y,z,w,h,d,color,rz=0,ry=0,rx=0) {
    this.put(block,x,y,z,w,h,d,color,rotation(rx,ry,rz));
  }
  beam(x0,y0,z0,x1,y1,z1,w,d,color) {
    const len=Math.hypot(x1-x0,y1-y0,z1-z0);
    if(len<.0001)return;
    const x=(x1-x0)/len,y=(y1-y0)/len,z=(z1-z0)/len;
    // Shortest rotation taking +Y to the beam direction.
    const f=y<-.9999999?0:1/(1+y);
    const basis=y<-.9999999?rotation(Math.PI,0,0):
      [[1-x*x*f,-x,-x*z*f],[x,y,z],[-x*z*f,-z,1-z*z*f]];
    this.put(block,(x0+x1)/2,(y0+y1)/2,(z0+z1)/2,w,len,d,color,basis);
  }
  lump(x,y,z,w,h,d,color,detail=0,tilt=0) {
    this.put(detail?ball:pebble,x,y,z,w,h,d,color,rotation(0,tilt,0));
  }
  tube(x,y,z,r,h,color,tilt=0) {
    this.put(tube,x,y,z,r,h,r,color,rotation(tilt,0,0));
  }
  cone(x,y,z,rt,rb,h,color,sides=8) {
    this.put(cylinder(rt,rb,1,sides),x,y,z,1,h,1,color);
  }
  quad(a,b,c,d,color) {
    const s=this.target(),base=s.p.length/3,t=linear(color);
    const r=normalize(cross(diff(b,a),diff(c,a)));
    for(const u of [a,b,c,d]){s.p.push(...u);s.n.push(...r);s.c.push(...t);}
    s.i.push(base,base+1,base+2,base,base+2,base+3);
  }
  build(name,cast=false,receive=false) {
    const group=new Node();
    group.name=name;
    for(const [key,t] of this.parts){
      const g={p:new Float32Array(t.p),n:new Float32Array(t.n),c:new Float32Array(t.c),
        i:t.p.length/3>65535?new Uint32Array(t.i):new Uint16Array(t.i)};
      const mesh=new Mesh(g,{unlit:key==='light',roughness:1});
      mesh.name=name+' · '+key;
      mesh.castShadow=cast && key==='lit';
      mesh.receiveShadow=receive && key==='lit';
      group.add(mesh);
    }
    return group;
  }
}

// Parallax Arcade insignia, corresponding to mark.svg.
export function mark(k,x,y,z,w,c){
  const pt=(a,b)=>[x+(a-24)*w/48,y+(19-b)*w/48,z];
  k.glow().quad(pt(0,4),pt(5,11),pt(33,11),pt(48,4),c);
  k.glow().quad(pt(48,4),pt(33,11),pt(13,34),pt(22,34),c);
  k.glow().quad(pt(6,15),pt(11,21),pt(20,21),pt(25,15),c);
  k.glow().quad(pt(20,21),pt(11,21),pt(7,25),pt(11,31),c);
}

function texture(width,height,pixels){
  const image=document.createElement('canvas');
  image.width=width;
  image.height=height;
  const ctx=image.getContext('2d');
  const data=ctx.createImageData(width,height);
  data.data.set(pixels);
  ctx.putImageData(data,0,0);
  return image;
}

let contactMap;
function shadow(w,l,z,alpha){
  if(!contactMap){
    const size=64,pixels=new Uint8Array(size*size*4);
    for(let i=0;i<size*size;i++){
      const x=2*(i%size+.5)/size-1,y=2*(Math.floor(i/size)+.5)/size-1;
      const d=Math.pow(x**6+y**6,1/6);
      const t=Math.max(0,Math.min(1,(d-.38)/.62));
      pixels[4*i+3]=255*(1-t*t*(3-2*t));
    }
    contactMap=texture(size,size,pixels);
  }
  const mesh=new Mesh(plane(w,l),{map:contactMap,unlit:true,transparent:true,opacity:alpha});
  mesh.rotation.x=-Math.PI/2;
  mesh.position.set(0,.033,z);
  return mesh;
}

function arrow(k,x,y,z,sign,size,color) {
  const rise=.16*size*sign, span=.36*size;
  for(const d of [-1,1]) k.glow().beam(x+d*span,y-rise,z,x-d*.03*size,y+rise,z,.14*size,.036,color);
}

function barricade(k,hang){
  const y=hang?1.84:.56, h=hang?1.42:.86;
  const hot=hang?0x08d2ff:0xff550c, white=0xfffae4, dark=0x132039;
  for(const s of [-1,1]){
    k.box(s*1.15,.1,0,.34,.2,.78,dark);
    k.box(s*1.15,.225,0,.29,.14,.62,0x7087a0);
    k.box(s*1.15,y*.5+.16,0,.15,y,.22,0x364963);
    if(hang){
      k.glow().box(s*1.15,.74,.12,.063,.68,.04,hot);
      k.box(s*1.15,1.09,0,.24,.14,.34,hot);
    }
    k.box(s*1.075,y+h/2+(hang?.062:-.107),0,.255,.14,.26,dark);
    k.glow().box(s*1.075,y+h/2+(hang?.15:-.032),0,.19,.082,.19,hang?0x78fbff:0xffc62f);
  }
  k.box(0,y,0,2.53,h,.39,dark);
  k.box(0,y,.202,2.39,h-.095,.038,hot);
  for(const s of [-1,1]) {
    k.glow().box(0,y+s*(h/2-.066),.232,2.4,.042,.026,hang?0x57f3ff:0xffca39);
    for(let i=0;i<2;i++) k.box(s*(.71+i*.29),y,.23,.148,h-.235,.02,white,s*(hang?-.22:.32));
  }
  k.box(0,y,.27,1.025,h+.01,.14,dark);
  if(hang){
    arrow(k,0,y+.24,.36,-1,1.07,0x26e5ff);
    arrow(k,0,y-.27,.36,-1,1.07,white);
  } else arrow(k,0,y,.36,1,1.08,0xffed70);
}

// A tapered nose with a continuous beltline, wraparound smoked glass and
// a mechanical undercarriage. Positive Z faces the player.
function train(k) {
  const chalk=0xfffae8, trim=0xcd2534, roof=0xf74832, steel=0x415575, dark=0x13233e;
  // Cross sections, in counterclockwise order when viewed from +Z.
  function section(z,w,b,t,lip=.23) {
    return [[-w+.17,b,z],[w-.17,b,z],[w,b+.22,z],[w,t-.3,z],[w-lip,t,z],[-w+lip,t,z],[-w,t-.3,z],[-w,b+.22,z]];
  }
  const rings=[section(-4.98,1.235,.3,3.75),section(3.37,1.235,.3,3.75),
    section(3.63,1.215,.3,3.56,.37),section(4.44,1.16,.3,2.06,.22),section(4.94,1.105,.3,1.55,.174)];
  for(let j=1;j<rings.length;j++) for(let i=0;i<8;i++){
    const a=rings[j-1], b=rings[j], n=(i+1)%8;
    k.quad(a[i],a[n],b[n],b[i],i===0?steel:j===3&&i>=3&&i<=5?dark:
      (j<=2 && i>=3 && i<=5) || (j===4 && i>=3 && i<=5)?roof:chalk);
  }
  const f=rings[4];
  k.quad(f[7],f[2],f[3],f[6],chalk);
  k.quad(f[0],f[1],f[2],f[7],dark);
  k.quad(f[6],f[3],f[4],f[5],roof);
  k.box(0,2,-4.981,2.13,3.3,.01,steel);
  k.box(0,.23,-.05,1.80,.45,9.3,dark);
  k.box(0,3.8,-.16,1.47,.14,5.6,steel);
  for(let i=0;i<10;i++) k.box(0,3.878,2.2-i*.51,1.34,.055,.096,0x789bb9);
  // The windshield follows the cab's slope, with two reflected sky ribbons.
  const window=(lo,hi,w,tint,dy)=>{
    const top=3.56,bottom=2.06;
    const a=bottom+(top-bottom)*lo,b=bottom+(top-bottom)*hi;
    const z=4.44-.81*lo+dy,z2=4.44-.81*hi+dy;
    const wa=w-.125*lo,wb=w-.125*hi;
    k.quad([-wa,a,z],[wa,a,z],[wb,b,z2],[-wb,b,z2],tint);
  };
  window(.035,.966,.93,dark,.019);
  window(.16,.88,.854,0x15456b,.032);
  window(.69,.88,.854,0x2f8eac,.043);
  window(.49,.53,.854,0x75c7cd,.044);
  window(.08,.13,.849,steel,.056);
  k.box(0,1.18,4.949,2.188,.37,.036,dark);
  k.box(0,1.921,4.574,1.99,.048,.057,trim);
  k.box(0,3.562,3.625,.86,.122,.072,dark);
  k.glow().box(0,3.562,3.668,.772,.061,.033,0xffd735);
  for(const s of [-1,1]){
    k.box(s*.772,1.268,4.942,.53,.33,.091,dark,-s*.18);
    k.box(s*1.23,2.49,3.55,.029,1.23,.51,dark,0,.088*s);
    k.box(s*1.24,2.51,3.53,.036,1.01,.44,0x2276a2,0,.088*s);
    k.box(s*1.253,2.84,3.53,.037,.16,.44,0x74bcd0,0,.088*s);
    k.glow().box(s*.772,1.289,4.992,.424,.168,.046,0xfffdc9,-s*.18);
    k.box(s*.817,.835,4.957,.39,.115,.043,steel);
    k.glow().box(s*.823,.84,4.987,.29,.075,.03,0xffad33);
    k.box(s*1.236,1.21,-.82,.016,.66,8.29,roof);
    k.box(s*1.236,2.53,-.82,.02,1.33,8.28,dark);
    for(let i=0;i<6;i++){
      k.box(s*1.25,2.55,2.73-i*1.4,.015,1,1.225,0x2276a2);
      k.box(s*1.26,2.86,2.73-i*1.4,.01,.16,1.225,0x74bcd0);
    }
    k.box(s*1.239,.57,-.815,.042,.14,8.23,dark);
    k.box(s*1.18,1.21,3.87,.093,.39,1.072,roof,0,.081*s);
    k.box(s*1.12,1.18,4.61,.08,.37,.69,dark,0,.105*s);
    k.box(s*1.18,.57,3.87,.093,.15,1.072,dark,0,.081*s);
  }
  k.box(0,.841,4.96,.78,.39,.084,dark);
  for(let i=0;i<3;i++) k.box(0,.714+.107*i,5.01,.68,.035,.03,steel);
  k.box(0,.443,4.96,2.01,.19,.123,steel);
  mark(k,0,1.259,4.99,.42,chalk);
}

function headlampBloom(){
  const w=128,h=32,pixels=new Uint8Array(w*h*4);
  for(let y=0;y<h;y++) for(let x=0;x<w;x++){
    const u=Math.abs((x+.5)/w-.5)*3.6-.772,v=(y+.5)/h-.5;
    const falloff=Math.exp(-6*u*u-19*v*v)+.42*Math.exp(-2*u*u-341*v*v);
    const i=4*(x+y*w);
    pixels[i]=255; pixels[i+1]=238; pixels[i+2]=143; pixels[i+3]=Math.min(255,falloff*166);
  }
  const m=new Mesh(plane(3.6,1.1),{
    map:texture(w,h,pixels),unlit:true,transparent:true,additive:true
  });
  m.position.set(0,1.289,5.037);
  return m;
}

const obstacleCache=new Map();
export function makeObstacle(kind) {
  if(!obstacleCache.has(kind)) {
    const kit=new Kit(), isTrain=kind==='train';
    if(isTrain) train(kit);
    else if(kind==='gate' || kind==='barrier') barricade(kit,kind==='gate');
    else throw new RangeError('Unknown obstacle '+kind);
    const obj=kit.build(kind,true,true);
    if(isTrain) obj.add(shadow(3.24,11.8,-.08,.71),headlampBloom());
    else if(kind==='gate') {
      for(const side of [-1,1]) { const s=shadow(.74,1.1,0,.64);s.position.x=side*1.15;obj.add(s); }
    } else obj.add(shadow(3.35,1.52,0,.59));
    obstacleCache.set(kind,obj);
  }
  return obstacleCache.get(kind).clone();
}
