// Which models bend in the wind, and how much. The same rules as
// regions/sway.blood, cards_of() in regions/simplify.blood and play/sway.blood.
const CARD=24,FEW=100,SLENDER=.18;
const cross=(v,a,b,c)=>{
  const px=v[b]-v[a],py=v[b+1]-v[a+1],pz=v[b+2]-v[a+2],qx=v[c]-v[a],qy=v[c+1]-v[a+1],qz=v[c+2]-v[a+2];
  return [py*qz-pz*qy,pz*qx-px*qz,px*qy-py*qx];
};
// The corners that are no leaves. Vertices have 8 numbers: place, normal and uv.
function bare(v,tri){
  const n=v.length/8,low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  for(let i=0;i<v.length;i+=8)for(let k=0;k<3;k++){low[k]=Math.min(low[k],v[i+k]);high[k]=Math.max(high[k],v[i+k]);}
  const span=Math.max(...high.map((h,k)=>h-low[k]));
  if(!(span>0))return tri;
  const of=Uint32Array.from({length:n},(_,i)=>i),spots=new Map();
  const root=i=>{while(of[i]!==i){of[i]=of[of[i]];i=of[i];}return i;};
  for(const i of tri){
    if(of[i]!==i)continue;
    let key=0;
    for(let k=0;k<3;k++)key=key*131072+Math.trunc((v[i*8+k]-low[k])/span*131071);
    const j=spots.get(key);
    if(j===undefined)spots.set(key,i);else of[i]=j;
  }
  for(let t=0;t<tri.length;t+=3){
    const a=root(tri[t]);
    for(let k=1;k<3;k++)of[root(tri[t+k])]=a;
  }
  const many=new Uint32Array(n),facing=new Uint32Array(n),boxy=new Uint8Array(n),sum=new Float64Array(n*4);
  for(let t=0;t<tri.length;t+=3)many[root(tri[t])]++;
  const same=(a,b)=>v[a*8+3]*v[b*8+3]+v[a*8+4]*v[b*8+4]+v[a*8+5]*v[b*8+5];
  const size=i=>Math.hypot(v[i*8+3],v[i*8+4],v[i*8+5])||1;
  for(const i of tri){
    const r=root(i);
    if(!facing[r]){facing[r]=i+1;continue;}
    if(Math.abs(same(i,facing[r]-1))/size(i)/size(facing[r]-1)<.3)boxy[r]=1;
  }
  for(let t=0;t<tri.length;t+=3){
    const r=root(tri[t]);
    if(!boxy[r])continue;
    const q=cross(v,tri[t]*8,tri[t+1]*8,tri[t+2]*8);
    for(let k=0;k<3;k++)sum[r*4+k]+=q[k];
    sum[r*4+3]+=Math.hypot(...q);
  }
  for(let r=0;r<n;r++)if(boxy[r]&&Math.hypot(sum[r*4],sum[r*4+1],sum[r*4+2])>sum[r*4+3]*.6)boxy[r]=0;
  let flat=true;
  for(let t=0;t<tri.length&&flat;t+=3){
    const [a,b,c]=[tri[t]*8+6,tri[t+1]*8+6,tri[t+2]*8+6];
    flat=Math.abs((v[b]-v[a])*(v[c+1]-v[a+1])-(v[b+1]-v[a+1])*(v[c]-v[a]))<=1e-6;
  }
  let pieces=0,small=0;
  for(let r=0;r<n;r++)if(many[r]&&many[r]<=CARD&&!boxy[r]){pieces++;small+=many[r];}
  if(pieces<FEW||small*5<tri.length/3*(flat?2:4))return tri;
  const rest=[];
  for(let t=0;t<tri.length;t+=3){const r=root(tri[t]);if(many[r]>CARD||boxy[r])rest.push(tri[t],tri[t+1],tri[t+2]);}
  return rest;
}
// parts: {vertices,indices,holes} for each material.
export function sways(parts){
  let wide=0,tall=0,total=0,leaves=0,area=0,arm=0;
  for(const {vertices:v,indices} of parts){
    total+=indices.length;
    for(let i=0;i<v.length;i+=8){wide=Math.max(wide,Math.abs(v[i]),Math.abs(v[i+2]));tall=Math.max(tall,v[i+1]);}
  }
  if(total<180||!(tall>0)||wide>tall*2)return false;
  for(const {vertices:v,indices,holes} of parts){
    const rest=holes?[]:indices.length>=300?bare(v,indices):indices;
    leaves+=indices.length-rest.length;
    for(let t=0;t<rest.length;t+=3){
      const [a,b,c]=[rest[t]*8,rest[t+1]*8,rest[t+2]*8],size=Math.hypot(...cross(v,a,b,c));
      area+=size;arm+=size*Math.hypot((v[a]+v[b]+v[c])/3,(v[a+2]+v[b+2]+v[c+2])/3);
    }
  }
  if(leaves<180||leaves*4<total||area>0&&arm>area*SLENDER*tall)return false;
  return wide<=tall||leaves*20>=total*19;
}
// Percent for a model. rows: [slot, percent] of the scene.
export const swayOf=(rows,slot,leafy)=>rows.findLast(r=>r[0]===slot)?.[1]??(leafy?100:0);
// Strength of the wind, 1 is a light breeze. room: the row of the scene, or none.
export function breeze(room,rain,cloud){
  const wind=room?.[3]??0,part=v=>Math.min(1,Math.max(0,v));
  return wind>0?.5+wind/50*(.45+.55*Math.max(part(rain),part(cloud)*.6)):1;
}
export const WIND_STEPS=30;
