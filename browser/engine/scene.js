// Parallax browser scene. Y up, metres, radians, right-handed column vectors.
// Mesh clones share immutable geometry and material, never world transforms.
export const rgb = hex => [16,8,0].map(shift=>{
  const s=((hex>>shift)&255)/255;
  return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;
});
export class Vector {
  constructor(x=0,y=0,z=0){this.set(x,y,z);}
  set(x,y,z,order='XYZ'){this.x=x;this.y=y;this.z=z;this.order=order;return this;}
  setScalar(s){return this.set(s,s,s);}
  copy(v){return this.set(v.x,v.y,v.z,v.order);}
}
export function multiply(out,a,b) {
  if(out===a)a=a.slice();
  for(let j=0;j<16;j+=4){
    const x=b[j],y=b[j+1],z=b[j+2],w=b[j+3];
    for(let i=0;i<4;i++)out[j+i]=a[i]*x+a[4+i]*y+a[8+i]*z+a[12+i]*w;
  }
  return out;
}
export function transform(out,node,j=0) {
  const {position:p,rotation:r,scale:s}=node;
  const a=Math.cos(r.x),b=Math.sin(r.x),c=Math.cos(r.y),d=Math.sin(r.y),e=Math.cos(r.z),f=Math.sin(r.z);
  if(r.order==='ZXY'){
    out[j]=(c*e-d*f*b)*s.x;out[j+1]=(c*f+d*e*b)*s.x;out[j+2]=-a*d*s.x;
    out[j+4]=-a*f*s.y;out[j+5]=a*e*s.y;out[j+6]=b*s.y;
    out[j+8]=(d*e+c*f*b)*s.z;out[j+9]=(d*f-c*e*b)*s.z;out[j+10]=a*c*s.z;
  }else if(r.order==='XYZ'){
    out[j]=c*e*s.x;out[j+1]=(a*f+b*e*d)*s.x;out[j+2]=(b*f-a*e*d)*s.x;
    out[j+4]=-c*f*s.y;out[j+5]=(a*e-b*f*d)*s.y;out[j+6]=(b*e+a*f*d)*s.y;
    out[j+8]=d*s.z;out[j+9]=-b*c*s.z;out[j+10]=a*c*s.z;
  }else throw new Error('Unsupported Euler order '+r.order);
  out[j+3]=out[j+7]=out[j+11]=0;
  out[j+12]=p.x;out[j+13]=p.y;out[j+14]=p.z;out[j+15]=1;
  return out;
}

export class Node {
  constructor(){
    this.name='';this.visible=true;
    this.children=[];this.parent=null;
    this.position=new Vector();this.rotation=new Vector();this.scale=new Vector(1,1,1);
    this.local=new Float32Array(16);this.world=new Float32Array(16);
  }
  add(...nodes){
    for(const child of nodes){
      if(!(child instanceof Node))throw new TypeError('Expected scene node');
      for(let n=this;n;n=n.parent)if(n===child)throw new Error('Scene hierarchy cycle');
      child.parent?.remove(child);this.children.push(child);child.parent=this;
    }
    return this;
  }
  remove(child){
    const slot=this.children.indexOf(child);
    if(slot>=0){this.children.splice(slot,1);child.parent=null;}
    return this;
  }
  traverse(callback){callback(this);for(const c of this.children)c.traverse(callback);}
  clone(){
    const n=this.geometry?new Mesh(this.geometry,this.material):new Node();
    n.position.copy(this.position);n.rotation.copy(this.rotation);n.scale.copy(this.scale);
    n.visible=this.visible;n.name=this.name;
    n.castShadow=this.castShadow;n.receiveShadow=this.receiveShadow;
    for(const c of this.children)n.add(c.clone());
    return n;
  }
}
export class Mesh extends Node {
  constructor(geometry,material={}){
    super();
    this.geometry=geometry;this.material=material;
    this.castShadow=false;this.receiveShadow=false;
  }
}
export class Instances extends Mesh {
  constructor(geometry,material,capacity){
    super(geometry,material);
    if(!Number.isInteger(capacity)||capacity<1||capacity>65536)throw new RangeError('Invalid batch capacity');
    this.data=new Float32Array(19*capacity);
    this.capacity=capacity;this.count=capacity;
  }
  set(index,node,color){
    if(!Number.isInteger(index)||index<0||index>=this.capacity)throw new RangeError('Instance index');
    const at=index*19;
    transform(this.data,node,at);
    for(let i=0;i<3;i++)this.data[at+16+i]=color?.[i]??1;
  }
  clone(){
    const n=new Instances(this.geometry,this.material,this.capacity);
    n.count=this.count;n.data.set(this.data);
    n.position.copy(this.position);n.rotation.copy(this.rotation);n.scale.copy(this.scale);
    n.visible=this.visible;n.name=this.name;n.castShadow=this.castShadow;n.receiveShadow=this.receiveShadow;
    for(const c of this.children)n.add(c.clone());
    return n;
  }
}

const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export function normalize(v){
  const length=Math.hypot(...v);
  if(!Number.isFinite(length)||length<1e-9)throw new RangeError('Empty direction');
  return v.map(x=>x/length);
}
export function lookAt(eye,target){
  const z=normalize(eye.map((x,i)=>x-target[i]));
  const x=normalize(cross(Math.abs(z[1])>.99999?[0,0,1]:[0,1,0],z)),y=cross(z,x);
  return new Float32Array([x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,
    -dot(x,eye),-dot(y,eye),-dot(z,eye),1]);
}
export function perspective(fov,aspect,near=.05,far=240){
  if(![fov,aspect,near,far].every(Number.isFinite)||!(fov>0&&fov<179&&aspect>0&&far>near&&near>0))throw new RangeError('Invalid camera');
  const s=1/Math.tan(fov*Math.PI/360),k=1/(near-far);
  return new Float32Array([s/aspect,0,0,0,0,s,0,0,0,0,(far+near)*k,-1,0,0,2*near*far*k,0]);
}

export function vertexData({p,n,c,i,uv}){
  if(!p||p.length<9||p.length%3||p.length>12000000)throw new RangeError('Invalid vertex positions');
  const count=p.length/3;
  if(i==null)i=Array.from({length:count},(_,k)=>k);
  if(!i.length||i.length%3||i.length>24000000)
    throw new RangeError('Invalid triangle index');
  for(let k=0;k<i.length;k++)if(!Number.isInteger(i[k])||i[k]<0||i[k]>=count)throw new RangeError('Invalid triangle index');
  if(!n){
    n=new Float32Array(p.length);
    for(let k=0;k<i.length;k+=3){
      const a=i[k]*3,b=i[k+1]*3,d=i[k+2]*3;
      const u=p[b]-p[a],v=p[b+1]-p[a+1],w=p[b+2]-p[a+2],x=p[d]-p[a],y=p[d+1]-p[a+1],z=p[d+2]-p[a+2];
      for(let j=k;j<k+3;j++){
        const t=i[j]*3;
        n[t]+=v*z-w*y;n[t+1]+=w*x-u*z;n[t+2]+=u*y-v*x;
      }
    }
  }
  if(n.length!==p.length||(c&&c.length!==p.length)||(uv&&uv.length!==count*2))throw new RangeError('Invalid vertex attributes');
  const vertices=new Float32Array(count*11);
  for(let v=0;v<count;v++){
    const j=v*3,offset=v*11;
    for(let k=0;k<3;k++){
      vertices[offset+k]=p[j+k];vertices[offset+3+k]=n[j+k];vertices[offset+6+k]=c?c[j+k]:1;
    }
    vertices[offset+9]=uv?uv[v*2]:0;vertices[offset+10]=uv?uv[v*2+1]:0;
  }
  if(!vertices.every(Number.isFinite))throw new RangeError('Non-finite mesh');
  return {vertices,indices:count>65535?new Uint32Array(i):new Uint16Array(i)};
}
