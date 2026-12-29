// Small original models for the checks, written as GLB with flat colours.
// Metres, Y up, facing +Z, standing on Y = 0.
const TAU=Math.PI*2;
function hex(c){return [16,8,0].map(s=>{const v=(c>>s&255)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});}
export class Kit{
  constructor(){this.parts=new Map();}
  part(color,{rough=.62,metal=0,glow=0}={}){
    const key=[color,rough,metal,glow].join();
    if(!this.parts.has(key))this.parts.set(key,{color,rough,metal,glow,p:[],n:[],i:[]});
    return this.parts.get(key);
  }
  // A lathe: rings of [radius, y], optionally turned, squashed and moved.
  lathe(color,rings,{x=0,y=0,z=0,sides=14,sx=1,sz=1,rx=0,ry=0,rz=0,flat=false,...look}={}){
    const m=this.part(color,look),cx=Math.cos(rx),sn=Math.sin(rx),cy=Math.cos(ry),sy=Math.sin(ry),cz=Math.cos(rz),szr=Math.sin(rz);
    const turn=([a,b,c])=>{
      [a,b]=[a*cz-b*szr,a*szr+b*cz];[b,c]=[b*cx-c*sn,b*sn+c*cx];[a,c]=[a*cy+c*sy,c*cy-a*sy];return [a,b,c];
    };
    const put=(p,n)=>{const [a,b,c]=turn(p),d=turn(n),l=Math.hypot(...d)||1;m.p.push(a+x,b+y,c+z);m.n.push(d[0]/l,d[1]/l,d[2]/l);return m.p.length/3-1;};
    const lean=rings.slice(1).map(([r1,y1],j)=>{const [r0,y0]=rings[j],l=Math.hypot(r1-r0,y1-y0)||1;return [(y1-y0)/l,(r0-r1)/l];});
    // Neighbouring rings share a normal unless the edge between them is sharp.
    const soft=(j,k)=>{const a=lean[j],b=lean[k];if(flat||!b||a[0]*b[0]+a[1]*b[1]<.55)return a;const x=a[0]+b[0],y=a[1]+b[1],l=Math.hypot(x,y);return [x/l,y/l];};
    for(let j=1;j<rings.length;j++){
      const [r0,y0]=rings[j-1],[r1,y1]=rings[j],[up0,slope0]=soft(j-1,j-2),[up1,slope1]=soft(j-1,j);
      for(let k=0;k<sides;k++){
        const a=k*TAU/sides,b=(k+1)*TAU/sides,mid=(a+b)/2;
        const at=(t,r,h)=>[Math.sin(t)*r*sx,h,Math.cos(t)*r*sz],nm=(t,up,slope)=>[Math.sin(flat?mid:t)*up/sx,slope,Math.cos(flat?mid:t)*up/sz];
        const q=[put(at(a,r0,y0),nm(a,up0,slope0)),put(at(b,r0,y0),nm(b,up0,slope0)),put(at(b,r1,y1),nm(b,up1,slope1)),put(at(a,r1,y1),nm(a,up1,slope1))];
        if(r0>1e-6)m.i.push(q[0],q[1],q[2]);
        if(r1>1e-6)m.i.push(q[0],q[2],q[3]);
      }
    }
    return this;
  }
  ball(color,r,o={}){const rings=[];const n=o.bands??8;for(let i=0;i<=n;i++){const t=-Math.PI/2+i*Math.PI/n;rings.push([Math.max(0,Math.cos(t)*r),Math.sin(t)*r*(o.tall??1)]);}return this.lathe(color,rings,o);}
  tube(color,r,h,o={}){const b=o.bevel??Math.min(r,h)*.12;return this.lathe(color,[[0,0],[r-b,0],[r,b],[(o.top??r),h-b],[(o.top??r)-b,h],[0,h]],o);}
  cone(color,r,h,o={}){return this.lathe(color,[[0,0],[r,0],[0,h]],o);}
  box(color,w,h,d,{x=0,y=0,z=0,ry=0,bevel=.04,...look}={}){
    const m=this.part(color,look),b=Math.min(bevel,w/3,h/3,d/3),c=Math.cos(ry),s=Math.sin(ry);
    const quad=(pts,n)=>{
      const e=pts,u=e[1].map((v,i)=>v-e[0][i]),v=e[2].map((q,i)=>q-e[0][i]);
      const g=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
      if(g[0]*n[0]+g[1]*n[1]+g[2]*n[2]<0)pts=[...pts].reverse();
      const at=m.p.length/3,l=Math.hypot(...n);
      for(const [a,q,k] of pts){m.p.push(a*c+k*s+x,q+y+h/2,k*c-a*s+z);m.n.push((n[0]*c+n[2]*s)/l,n[1]/l,(n[2]*c-n[0]*s)/l);}
      for(let i=2;i<pts.length;i++)m.i.push(at,at+i-1,at+i);
    };
    const H=[w/2,h/2,d/2];
    for(let a=0;a<3;a++)for(const g of [-1,1]){
      const u=(a+1)%3,v=(a+2)%3,pt=(i,j)=>{const p=[];p[a]=g*H[a];p[u]=i*(H[u]-b);p[v]=j*(H[v]-b);return p;},n=[0,0,0];n[a]=g;
      quad([pt(-1,-1),pt(1,-1),pt(1,1),pt(-1,1)],n);
      for(const k of [-1,1]){
        const e=(i,flip)=>{const p=[];p[a]=g*(flip?H[a]-b:H[a]);p[u]=k*(flip?H[u]:H[u]-b);p[v]=i*(H[v]-b);return p;},q=[0,0,0];q[a]=g;q[u]=k;
        quad([e(-1,0),e(1,0),e(1,1),e(-1,1)],q);
        for(const w2 of [-1,1]){if(a)continue;const p=[0,0,0].map((_,t)=>{const r=[g*H[0],k*(H[1]-b),w2*(H[2]-b)],s2=[g*(H[0]-b),k*H[1],w2*(H[2]-b)],t2=[g*(H[0]-b),k*(H[1]-b),w2*H[2]];return [r,s2,t2][t];});quad(p,[g,k,w2]);}
      }
    }
    return this;
  }
  glb(){
    const bin=[],views=[],accessors=[],materials=[],primitives=[];let size=0;
    const add=(array,target,extra)=>{const b=Buffer.from(array.buffer);views.push({buffer:0,byteOffset:size,byteLength:b.length,target});accessors.push({bufferView:views.length-1,...extra});bin.push(b);size+=b.length;const pad=-size&3;if(pad){bin.push(Buffer.alloc(pad));size+=pad;}return accessors.length-1;};
    for(const m of this.parts.values()){
      const lo=[1/0,1/0,1/0],hi=[-1/0,-1/0,-1/0];
      m.p.forEach((v,i)=>{lo[i%3]=Math.min(lo[i%3],Math.fround(v));hi[i%3]=Math.max(hi[i%3],Math.fround(v));});
      const POSITION=add(new Float32Array(m.p),34962,{componentType:5126,count:m.p.length/3,type:'VEC3',min:lo,max:hi});
      const NORMAL=add(new Float32Array(m.n),34962,{componentType:5126,count:m.n.length/3,type:'VEC3'});
      const indices=add(m.p.length/3>65535?new Uint32Array(m.i):new Uint16Array(m.i),34963,{componentType:m.p.length/3>65535?5125:5123,count:m.i.length,type:'SCALAR'});
      const c=hex(m.color);
      materials.push({pbrMetallicRoughness:{baseColorFactor:[...c,1],roughnessFactor:m.rough,metallicFactor:m.metal},...(m.glow?{emissiveFactor:c.map(v=>Math.min(1,v*m.glow))}:{})});
      primitives.push({attributes:{POSITION,NORMAL},indices,material:materials.length-1});
    }
    let json=Buffer.from(JSON.stringify({asset:{version:'2.0',generator:'Parallax checks'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives}],materials,buffers:[{byteLength:size}],bufferViews:views,accessors}));
    json=Buffer.concat([json,Buffer.alloc(-json.length&3,32)]);
    const head=Buffer.alloc(20),tail=Buffer.alloc(8);
    head.write('glTF');head.writeUInt32LE(2,4);head.writeUInt32LE(28+json.length+size,8);head.writeUInt32LE(json.length,12);head.write('JSON',16);
    tail.writeUInt32LE(size);tail.write('BIN\0',4);
    return Buffer.concat([head,json,tail,...bin]);
  }
}

const eyes=(k,y,z,gap,r=.07)=>{for(const s of [-1,1]){k.ball(0xffffff,r*1.35,{x:gap*s,y,z,rough:.3});k.ball(0x14131f,r*.8,{x:gap*s,y,z:z+r*.85,rough:.2});}return k;};
export const shapes={
  // A round little robot with a visor, a pack and an antenna.
  hero(){
    const k=new Kit(),shell=0xf3f1ea,trim=0xff8a3c,dark=0x263238;
    for(const s of [-1,1]){
      k.lathe(dark,[[0,0],[.15,.02],[.17,.12],[.12,.2],[0,.22]],{x:.18*s,z:.04,sz:1.3});k.tube(trim,.07,.2,{x:.18*s,y:.16});
      k.tube(dark,.055,.3,{x:.4*s,y:.44,rz:.35*s});k.ball(trim,.1,{x:.46*s,y:.42});
    }
    k.lathe(shell,[[0,.3],[.2,.32],[.33,.44],[.36,.62],[.28,.8],[.16,.86],[0,.87]],{sides:22,rough:.35});
    k.lathe(trim,[[.35,.5],[.375,.53],[.375,.6],[.35,.63]],{sides:22,rough:.4});
    k.ball(0x35e0d0,.075,{y:.68,z:.31,glow:.9});
    k.box(trim,.36,.34,.2,{y:.46,z:-.36,bevel:.07,rough:.5});k.tube(dark,.05,.2,{x:.1,y:.76,z:-.36});
    k.lathe(shell,[[0,.86],[.3,.88],[.42,1],[.46,1.2],[.4,1.42],[.24,1.54],[0,1.58]],{sides:24,sx:1.12,rough:.3});
    k.lathe(dark,[[0,-.05],[.26,-.04],[.3,.02],[.24,.08],[0,.1]],{y:1.2,z:.385,rx:Math.PI/2,sides:24,sx:1.25,sz:.82,rough:.15});
    for(const s of [-1,1]){k.ball(0x8bfff0,.062,{x:.14*s,y:1.21,z:.475,tall:1.5,glow:1});k.tube(trim,.12,.1,{x:.46*s,y:1.2,rz:-Math.PI/2*s,rough:.45});}
    k.tube(dark,.025,.2,{y:1.55});k.ball(trim,.075,{y:1.8,glow:.6});
    return k.glb();
  },
  slime(){const k=new Kit();k.lathe(0x7fdc5a,[[0,0],[.5,.02],[.56,.16],[.48,.42],[.28,.62],[0,.68]],{sides:20,rough:.25});k.ball(0xc6ff9a,.09,{x:-.2,y:.5,z:.2,rough:.2});return eyes(k,.36,.45,.17,.075).glb();},
  ghost(){const k=new Kit();k.lathe(0x9a86ff,[[0,.12],[.3,.16],[.44,.06],[.42,.5],[.34,.86],[.16,1.02],[0,1.05]],{sides:18,rough:.4,glow:.35});return eyes(k,.66,.34,.14,.08).glb();},
  beetle(){const k=new Kit();k.ball(0xd4394f,.44,{y:.34,tall:.7,sz:1.2,rough:.25});k.box(0x2a1824,.05,.5,1,{y:.17,bevel:.02});k.ball(0x2a1824,.24,{y:.3,z:.5});for(const s of [-1,1])for(const z of [-.3,0,.3])k.tube(0x2a1824,.05,.26,{x:.42*s,z,y:0,rz:.35*s});return eyes(k,.38,.66,.1,.05).glb();},
  coin(){const k=new Kit();k.lathe(0xffc52e,[[0,-.08],[.36,-.08],[.44,-.05],[.44,.05],[.36,.08],[0,.08]],{y:.46,rx:Math.PI/2,sides:24,rough:.25,metal:.55,glow:.12});k.lathe(0xfff0a0,[[0,-.1],[.2,-.1],[.2,.1],[0,.1]],{y:.46,rx:Math.PI/2,sides:4,rough:.2,metal:.4,glow:.2});return k.glb();},
  gem(){const k=new Kit();k.lathe(0x42e0ff,[[0,0],[.34,.44],[.24,.66],[0,.7]],{sides:6,flat:true,rough:.08,glow:.45});return k.glb();},
  star(){const k=new Kit(),m=k.part(0xffd84a,{rough:.3,glow:.5});const ring=[];for(let i=0;i<10;i++){const a=i*Math.PI/5,r=i%2?.22:.5;ring.push([Math.sin(a)*r,.5+Math.cos(a)*r,0]);}
    for(const s of [-1,1])for(let i=0;i<10;i++){const tri=[[0,.5,.16*s],ring[i],ring[(i+1)%10]];if(s>0)tri.reverse();const u=tri[1].map((v,j)=>v-tri[0][j]),v=tri[2].map((q,j)=>q-tri[0][j]),n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],l=Math.hypot(...n),at=m.p.length/3;for(const p of tri){m.p.push(...p);m.n.push(...n.map(q=>q/l));}m.i.push(at,at+1,at+2);}
    return k.glb();},
  heart(){const k=new Kit();for(const s of [-1,1])k.ball(0xff4d6d,.26,{x:.17*s,y:.52,rough:.25,glow:.2});k.lathe(0xff4d6d,[[0,.05],[.4,.46],[.38,.52],[0,.56]],{sz:.6,sides:16,rough:.25,glow:.2});return k.glb();},
  key(){const k=new Kit();k.lathe(0xffcf4a,[[.12,-.05],[.24,-.05],[.24,.05],[.12,.05],[.12,-.05]],{y:.76,rx:Math.PI/2,sides:18,metal:.6,rough:.25,glow:.15});k.box(0xffcf4a,.09,.52,.09,{y:.02,metal:.6,rough:.25,glow:.15,bevel:.02});for(const y of [.06,.22])k.box(0xffcf4a,.18,.08,.08,{x:.11,y,metal:.6,rough:.25,glow:.15,bevel:.02});return k.glb();},
  tree(){const k=new Kit();k.tube(0x6d4630,.16,.8,{top:.11});k.cone(0x2f7d4f,.86,1.15,{y:.6,sides:9,flat:true,rough:.9});k.cone(0x3b9359,.68,1,{y:1.2,sides:9,flat:true,rough:.9});k.cone(0x55ad68,.46,.86,{y:1.8,sides:9,flat:true,rough:.9});return k.glb();},
  oak(){const k=new Kit();k.tube(0x7a5236,.2,1.1,{top:.14});k.ball(0x4c9b4d,.78,{y:1.7,sides:10,bands:6,rough:.95});k.ball(0x5fb257,.55,{x:.5,y:1.5,z:.2,sides:9,bands:6,rough:.95});k.ball(0x3f8a49,.58,{x:-.48,y:1.45,z:-.1,sides:9,bands:6,rough:.95});return k.glb();},
  rock(){const k=new Kit();k.lathe(0x8b8fa0,[[0,0],[.62,0],[.7,.3],[.42,.68],[0,.76]],{sides:7,flat:true,sx:1.1,rough:.95});k.lathe(0x767a8c,[[0,0],[.34,0],[.36,.18],[.2,.36],[0,.4]],{x:.62,z:.3,sides:6,flat:true,rough:.95});return k.glb();},
  wall(){const k=new Kit();k.box(0xc8b79c,2,.9,.5,{bevel:.05,rough:.9});for(const x of [-.75,0,.75])k.box(0xb09c80,.44,.22,.56,{x,y:.88,bevel:.05,rough:.9});k.box(0x9c886d,2.06,.14,.58,{bevel:.03,rough:.95});return k.glb();},
  crate(){const k=new Kit();k.box(0xb97a45,.86,.86,.86,{y:.07,bevel:.02,rough:.85});for(const y of [0,.84])for(const s of [-1,1]){k.box(0x8a5530,1,.16,.16,{y,z:.42*s,bevel:.03});k.box(0x8a5530,.16,.16,1,{y,x:.42*s,bevel:.03});}for(const a of [-1,1])for(const b of [-1,1])k.box(0x8a5530,.16,1,.16,{x:.42*a,z:.42*b,bevel:.03});return k.glb();},
  door(){const k=new Kit();for(const s of [-1,1])k.box(0x5b4a86,.2,1.9,.4,{x:.95*s,bevel:.05});for(const x of [-.6,-.2,.2,.6])k.box(0x8d6bd1,.36,1.7,.22,{x,bevel:.05});k.box(0xffcf4a,1.72,.12,.28,{y:.4,metal:.5,rough:.3});k.box(0xffcf4a,1.72,.12,.28,{y:1.2,metal:.5,rough:.3});return k.glb();},
  portal(){const k=new Kit();k.lathe(0x47506e,[[0,0],[1,0],[1.05,.1],[.82,.2],[0,.22]],{sides:24});for(let i=0;i<14;i++){const a=(i+.5)*TAU/14-Math.PI/2;k.box(i%2?0x6f7aa3:0x8b97c4,.42,.34,.34,{x:Math.cos(a)*.86,y:1.02+Math.sin(a)*.86,bevel:.06});}k.lathe(0x55f0d0,[[0,-.02],[.7,-.02],[.7,.02],[0,.02]],{y:1.2,rx:Math.PI/2,sides:24,glow:.9});return k.glb();},
  spikes(){const k=new Kit();k.box(0x3d3a4d,1,.1,1,{bevel:.03});for(const x of [-.3,0,.3])for(const z of [-.3,0,.3])k.cone(0xd7dbe8,.13,.52,{x,y:.08,z,sides:8,metal:.6,rough:.3});return k.glb();},
  saw(){const k=new Kit(),pts=[];for(let i=0;i<24;i++)pts.push(i);k.lathe(0xc9cfdd,[[0,-.05],[.4,-.05],[.4,.05],[0,.05]],{y:.5,rx:Math.PI/2,sides:24,metal:.7,rough:.25});for(const i of pts)if(i%2)k.cone(0xe9edf6,.08,.16,{x:Math.sin(i*TAU/24)*.38,y:.5+Math.cos(i*TAU/24)*.38,rz:-i*TAU/24,sides:4,metal:.7,rough:.25});k.lathe(0xd4394f,[[0,-.09],[.14,-.09],[.14,.09],[0,.09]],{y:.5,rx:Math.PI/2,sides:16});return k.glb();},
  bolt(){const k=new Kit();k.ball(0xfff3b0,.3,{y:.3,sz:1.7,glow:1,rough:.2});return k.glb();},
  turret(){const k=new Kit();k.tube(0x3a4163,.5,.34,{sides:8,flat:true});k.tube(0x59628c,.32,.34,{y:.3,sides:12});k.ball(0x7c87b8,.34,{y:.76,rough:.35});k.lathe(0x2a2f47,[[0,0],[.13,0],[.15,.6],[.1,.62],[0,.5]],{y:.78,z:.2,rx:Math.PI/2});k.ball(0xff5a4d,.09,{y:1.05,z:.12,glow:1});return k.glb();},
  plate(){const k=new Kit();k.tube(0x4a5378,.62,.12,{sides:20});k.tube(0xff8b3d,.44,.24,{sides:20,glow:.3});return k.glb();},
  flag(){const k=new Kit();k.tube(0x59628c,.34,.12,{sides:14});k.tube(0xe6e9f4,.05,1.7,{});k.ball(0xffcf4a,.09,{y:1.74,metal:.5,rough:.3});k.box(0x35e0d0,.72,.44,.05,{x:.39,y:1.18,bevel:.02,glow:.25});return k.glb();},
  slab(){const k=new Kit();k.box(0x6fae62,3,.3,1.6,{y:.7,bevel:.08,rough:.95});k.box(0x8a6446,2.9,.72,1.5,{bevel:.1,rough:.95});return k.glb();},
  lamp(){const k=new Kit();k.tube(0x2f3550,.22,.14,{sides:10});k.tube(0x2f3550,.06,1.7,{});k.ball(0xffd98a,.2,{y:1.8,glow:1});return k.glb();}
};
