// Camera-facing halos and floor markers, shared between both backends.
import {Mesh,rgb} from './scene.js';
import {disk,ring} from './forms.js';
const tau=2*Math.PI,sin=Math.sin,cos=Math.cos;
export function circle(parent,x,y,z,r,t,color,opacity=1){
  const shape=new Mesh(t?ring(r,t):disk(r,0,48),{color:rgb(color),unlit:true,transparent:opacity<1,opacity});
  shape.position.set(x,y,z);shape.rotation.x=-Math.PI/2;parent.add(shape);
  return shape;
}
function softDisc(){
  // Radial falloff in the vertex colours supports both GPU backends.
  const p=[],c=[],i=[];
  for(let b=0;b<=12;b++){
    const r=b/12,f=(1-r)**3;
    for(let j=0;j<=24;j++){
      const a=j*tau/24,n=p.length/3;
      p.push(r*cos(a),r*sin(a),0);c.push(f,f,f);
      if(b&&j)i.push(n-26,n-1,n,n-26,n,n-25);
    }
  }
  return {p,i,c};
}
const glowShape=softDisc();
export function glow(parent,x,y,z,size,color,alpha=.65,floor=false){
  const obj=new Mesh(glowShape,{color:rgb(color),unlit:true,additive:true,doubleSided:true,transparent:true,opacity:alpha});
  obj.position.set(x,y,z);obj.scale.setScalar(size);obj.rotation.x=floor?-Math.PI/2:-.65;
  parent.add(obj);return obj;
}

