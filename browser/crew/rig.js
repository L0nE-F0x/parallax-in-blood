// Parallax browser rigid parts. Lengths in metres and angles in radians.
import {Node, Mesh, rgb} from '../engine/scene.js';

const {sin,cos,abs,max,min,PI}=Math,TAU=2*PI;
const signed = (v,p) => Math.sign(v)*Math.pow(abs(v),p);

export class Part extends Node {
  constructor(parent, name, x=0, y=0, z=0) {
    super();
    this.name=name;
    this.position.set(x,y,z);
    parent.add(this);
    this.batches=[null,null];
  }
  // Loft rounded cross-sections. Rows are [y, radiusX, radiusZ, offsetX,
  // offsetZ, paint]. Profiles can taper, bend and carry baked edge tints.
  form(color, x,y,z, rows, power=.72, sides=16, rot=null, light=false) {
    if(!this.batches)throw new Error('Cannot append to finished part');
    if(!Number.isInteger(sides)||sides<3||sides>256||!Array.isArray(rows)||
      rows.length<2||rows.length>1024||!Number.isFinite(power)||power<=0||
      ![x,y,z].every(Number.isFinite)||!rows.every(row=>Array.isArray(row)&&
        row.length>=3&&row.length<=6&&row.every(Number.isFinite))||
      (rot!==null&&(!Array.isArray(rot)||rot.length!==3||!rot.every(Number.isFinite))))
      throw new RangeError('Invalid loft profile');
    const type=light ? 1 : 0;
    const b=this.batches[type] ??= {p:[],c:[],i:[]};
    const offset=b.p.length/3;
    if(offset+rows.length*sides>1000000)throw new RangeError('Rigid part budget exceeded');
    // Intrinsic XYZ is Rx * Ry * Rz. Cache this transform for the whole loft.
    const [ax,ay,az]=rot??[0,0,0];
    const cx=cos(ax),sx=sin(ax),cy=cos(ay),sy=sin(ay),cz=cos(az),sz=sin(az);
    for (let r=0;r<rows.length;r++) {
      const [h,rx,rz,dx=0,dz=0,tint=color]=rows[r];
      const c=rgb(tint);
      for (let i=0;i<sides;i++) {
        const a=i/sides*TAU;
        const u=dx+rx*signed(cos(a),power),w=dz+rz*signed(sin(a),power);
        const qx=cz*u-sz*h,qy=sz*u+cz*h,qz=cy*w-sy*qx;
        b.p.push(x+cy*qx+sy*w,y+cx*qy-sx*qz,z+sx*qy+cx*qz);
        b.c.push(c[0],c[1],c[2]);
        if(r) {
          const j=offset+r*sides+i, k=offset+r*sides+(i+1)%sides;
          b.i.push(j-sides,j,k, j-sides,k,k-sides);
        }
      }
    }
    const last=offset+sides*(rows.length-1);
    for(let i=1;i<sides-1;i++){
      b.i.push(offset,offset+i,offset+i+1, last,last+i+1,last+i);
    }
  }
  box(col,x,y,z,w,h,d,r=.015,rot=null,light=false) {
    const a=w*.5,b=h*.5,c=d*.5;
    r=min(r,min(a,b,c)*.93);
    this.form(col,x,y,z,[[-b,a-r,c-r],[-b+r*.25,a-r*.3,c-r*.3],[-b+r,a,c],
      [b-r,a,c],[b-r*.25,a-r*.3,c-r*.3],[b,a-r,c-r]],.35,w>.16 ? 16 : 8,rot,light);
  }
  drum(col,x,y,z,rx,h,rz=rx,rot=null,light=false) {
    const d=h*.5;
    this.form(col,x,y,z,[[-d,.8*rx,.8*rz],[-d*.72,rx,rz],[d*.72,rx,rz],[d,.8*rx,.8*rz]],1,14,rot,light);
  }
  ball(col,x,y,z,rx,ry,rz,p=1,rot=null,light=false) {
    const rows=[];
    for(let i=-4;i<=4;i++){
      const a=PI*i/8;
      rows.push([ry*signed(sin(a),p),rx*max(.001,cos(a)**p),rz*max(.001,cos(a)**p)]);
    }
    this.form(col,x,y,z,rows,p,16,rot,light);
  }
  finish(materials) {
    this.batches.forEach((b,i)=>{
      if(!b) return;
      const mesh=new Mesh({p:new Float32Array(b.p),c:new Float32Array(b.c),
        i:b.p.length/3>65535 ? new Uint32Array(b.i) : new Uint16Array(b.i)},materials[i]);
      mesh.name=this.name+(i ? ' · lights' : ' · shell');
      mesh.castShadow=mesh.receiveShadow=!i;
      this.add(mesh);
    });
    delete this.batches;
  }
}

// Point a two-link joint at (down, z). The parent owns local translation.
// Clamp unreachable targets to the leg's reachable annulus. The small bend
// at maximum extension keeps a pole direction even when the limb is straight.
export function solveHinge(a,b,down,z,target) {
  if(!(a>=1e-6&&b>=1e-6&&a<=1e6&&b<=1e6) || !Number.isFinite(a+b) || !Number.isFinite(down) || !Number.isFinite(z))
    throw new RangeError('Expected finite hinge target and positive limb lengths');
  const epsilon=min(.0001,.01*min(a,b));
  const d=max(abs(a-b)+epsilon,min(a+b-epsilon,Math.hypot(down,z)));
  const hip=Math.atan2(-z,down)+Math.acos(max(-1,min(1,(d*d+a*a-b*b)/(2*d*a))));
  const knee=-Math.acos(max(-1,min(1,(d*d-a*a-b*b)/(2*a*b))));
  target.hip=hip;
  target.knee=knee;
  return target;
}
