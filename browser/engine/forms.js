// Parametric surfaces in the XY plane facing +Z.
export function surface(cols,rows,point){
  const p=[],i=[];
  for(let y=0;y<=rows;y++)for(let x=0;x<=cols;x++){
    const j=p.length/3;
    p.push(...point(x/cols*2*Math.PI,y/rows));
    if(y&&x)i.push(j-cols-2,j-cols-1,j,j-cols-2,j,j-1);
  }
  return {p,i};
}
export function disk(radius,z=0,segments=32){
  const p=[0,0,z],i=[];
  for(let k=0;k<segments;k++){
    const a=k*2*Math.PI/segments;
    p.push(radius*Math.cos(a),radius*Math.sin(a),z);
    i.push(0,k+1,1+(k+1)%segments);
  }
  return {p,i};
}
export function ring(r,tube,z=0){
  return surface(32,8,(a,u)=>{
    const t=2*Math.PI*u,s=r+tube*Math.cos(t);
    return [s*Math.cos(a),s*Math.sin(a),z+tube*Math.sin(t)];
  });
}
export function sphere(){
  const g=surface(28,18,(a,u)=>{
    const t=(u-.5)*Math.PI,r=Math.cos(t);
    return [Math.cos(a)*r,Math.sin(a)*r,Math.sin(t)];
  });
  g.n=g.p;
  return g;
}
