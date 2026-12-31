// Turn clips into evenly spaced joint matrices, and make motions for the
// states a file has no clip for. The same steps as assets/motion.blood.
import {states} from './names.js';

export const LOOP=0,HOLD=1,ONCE=2,STRIDE=3;
const TAKES=states.length,TAU=Math.PI*2,FLOATS=4194304;
const clamp=(v,a=0,b=1)=>v<a?a:v>b?b:v;
const {sin,cos,abs,sqrt,min,max}=Math;
const fail=why=>{throw new Error(why);};
const round=x=>Math.floor(x+.5);

export const identity=()=>[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
export function product(a,b){
  const out=new Array(16);
  for(let c=0;c<16;c+=4)for(let r=0;r<4;r++)out[c+r]=a[r]*b[c]+a[4+r]*b[c+1]+a[8+r]*b[c+2]+a[12+r]*b[c+3];
  return out;
}
function cofactor([a,b,c,d,e,f,g,h,i]){
  return [e*i-f*h,f*g-d*i,d*h-e*g,h*c-i*b,i*a-g*c,g*b-h*a,b*f-c*e,c*d-a*f,a*e-b*d];
}

// Shortest arc. Falls back to a normalized blend for nearly equal keys.
function unit(q){
  const l=sqrt(q[0]*q[0]+q[1]*q[1]+q[2]*q[2]+q[3]*q[3]);
  return l<1e-9?[0,0,0,1]:q.map(v=>v/l);
}
function slerp(a,b,t){
  let dot=a[0]*b[0]+a[1]*b[1]+a[2]*b[2]+a[3]*b[3],u=1-t,v=t;
  const sign=dot<0?-1:1;
  dot*=sign;
  if(dot<.9995){const theta=Math.acos(dot),inv=1/sin(theta);u=sin(u*theta)*inv;v=sin(v*theta)*inv;}
  return unit(a.map((x,i)=>u*x+v*sign*b[i]));
}
function sample(track,t,out){
  const {times,values:q,path,mode}=track,n=times.length,lanes=path===1?4:3,at=path===0?0:path===1?3:7;
  let lo=0,hi=n;
  while(lo+1<hi){const mid=lo+hi>>1;if(times[mid]<=t)lo=mid;else hi=mid;}
  // A cubic key stores its in-tangent, value and out-tangent.
  const cubic=mode===2,value=cubic?lanes:0,size=cubic?lanes*3:lanes;
  if(mode===1||t<=times[0]||lo+1===n){for(let k=0;k<lanes;k++)out[at+k]=q[lo*size+value+k];return;}
  const span=times[lo+1]-times[lo],u=(t-times[lo])/span,a=lo*size+value,b=(lo+1)*size+value;
  if(cubic){
    const u2=u*u,u3=u2*u;
    for(let k=0;k<lanes;k++)out[at+k]=(2*u3-3*u2+1)*q[a+k]+(u3-2*u2+u)*span*q[a+lanes+k]+(3*u2-2*u3)*q[b+k]+(u3-u2)*span*q[b-lanes+k];
    if(lanes===4){const r=unit([out[3],out[4],out[5],out[6]]);for(let k=0;k<4;k++)out[3+k]=r[k];}
  }else if(lanes===4){
    const r=slerp([q[a],q[a+1],q[a+2],q[a+3]],[q[b],q[b+1],q[b+2],q[b+3]],u);
    for(let k=0;k<4;k++)out[3+k]=r[k];
  }else for(let k=0;k<3;k++)out[at+k]=q[a+k]+(q[b+k]-q[a+k])*u;
}
export function trsMatrix([tx,ty,tz,x,y,z,w,sx,sy,sz]){
  const k=2/(x*x+y*y+z*z+w*w);
  return [sx*(1-k*(y*y+z*z)),sx*k*(x*y+w*z),sx*k*(x*z-w*y),0,sy*k*(x*y-w*z),sy*(1-k*(x*x+z*z)),sy*k*(y*z+w*x),0,
    sz*k*(x*z+w*y),sz*k*(y*z-w*x),sz*(1-k*(x*x+y*y)),0,tx,ty,tz,1];
}
// Joint matrices in the file's space at one instant. No clip gives the rest pose.
function poseJoints(book,joints,clip,t,world){
  const trs=book.limbs.map(l=>l.trs.slice());
  if(clip)for(const track of clip.tracks)sample(track,t,trs[track.limb]);
  for(const id of book.order){
    const {matrix,parent}=book.limbs[id],local=matrix??trsMatrix(trs[id]);
    world[id]=parent<0?local:product(world[parent],local);
  }
  return joints.map(j=>product(world[j.limb],j.inverse));
}

// Whole-body gesture around the feet: lift, forward shift, turns and stretch.
const gesture=(g={})=>({y:0,z:0,yaw:0,pitch:0,roll:0,tall:1,...g});
function gestureMatrix({y,z,yaw,pitch,roll,tall}){
  const a=sin(yaw),b=cos(yaw),c=sin(pitch),d=cos(pitch),e=sin(roll),f=cos(roll),w=1/sqrt(tall);
  return [(b*f+a*c*e)*w,d*e*w,(b*c*e-a*f)*w,0,(a*c*f-b*e)*tall,d*f*tall,(a*e+b*c*f)*tall,0,a*d*w,-c*w,b*d*w,0,0,y,z,1];
}
const ease=x=>{const t=clamp(x);return t*t*(3-2*t);};
function between(u,...keys){
  const i=u<keys[1][0]?0:u<keys[2][0]?1:2,a=keys[i][1],b=keys[i+1][1],t=ease((u-keys[i][0])/(keys[i+1][0]-keys[i][0])),out={};
  for(const k in a)out[k]=a[k]+(b[k]-a[k])*t;
  return out;
}
function act(state,u,side){
  const wave=sin(u*TAU),still=gesture();
  switch(state){
    case 0:return gesture({tall:1+.012*wave});
    case 1:return gesture({y:.05*abs(wave),roll:.09*wave,yaw:.1*cos(u*TAU),pitch:.05});
    case 2:return gesture({pitch:.3*ease(u/.6),tall:1-.04*ease(u/.6)});
    case 3:return between(u,[0,still],[.25,gesture({pitch:-.38,z:-.1,tall:.84})],[.6,gesture({pitch:.08,tall:1.05})],[1,still]);
    case 4:return gesture({y:.16*abs(wave),roll:.12*wave,yaw:.25*wave,tall:.92+.14*abs(wave)});
    case 5:return between(u,[0,still],[.28,gesture({pitch:-.2,z:-.07,tall:.93})],[.5,gesture({pitch:.42,z:.22,tall:1.08})],[1,still]);
    case 6:return between(u,[0,gesture({tall:.86})],[.35,gesture({pitch:-.05,tall:1.16})],[.7,gesture({pitch:.08,tall:1.06})],[1,gesture({pitch:.08,tall:1.06})]);
    default:{
      // Topple onto one side, bounce once and lie still.
      const fall=min(1,u/.75),angle=-1.5*fall*fall+.1*sin(Math.PI*clamp((u-.75)/.25));
      return gesture({roll:angle,y:side*abs(sin(angle))+.06*sin(Math.PI*min(1,u/.5))});
    }
  }
}
const gestureTicks=[288,72,12,42,96,44,36,84];
const modes=[LOOP,STRIDE,HOLD,ONCE,LOOP,ONCE,HOLD,HOLD,STRIDE];
export const motion=(first,steps,ticks,mode,stride=0,source='')=>({first,steps,ticks,mode,stride:Math.fround(stride),source});

// Matrices are kept as rows of four, so a texel or vec4 holds one row.
const pushRows=(out,m)=>{for(let r=0;r<3;r++)for(let c=0;c<4;c++)out.push(Math.fround(m[c*4+r]));};
function pushGesture(frames,joints,sample,g){
  for(let j=0;j<joints;j++){
    const at=(sample*joints+j)*12;
    for(let r=0;r<3;r++)for(let c=0;c<4;c++)
      frames.push(Math.fround(g[r]*frames[at+c]+g[4+r]*frames[at+4+c]+g[8+r]*frames[at+8+c]+(c===3?g[12+r]:0)));
  }
}
// Every state gets a motion. Sample 0 is the pose a gesture bends.
function fillMotions(frames,joints,motions,side){
  const size=joints*12,have=motions.map(Boolean);
  for(let state=0;state<8;state++){
    if(have[state])continue;
    const first=frames.length/size;
    if(state===2&&have[1]){
      // Lean into the character's own fastest gait.
      const gait=motions[8]??motions[1],lean=gestureMatrix(act(2,1,side));
      for(let f=0;f<=gait.steps;f++)pushGesture(frames,joints,gait.first+f,lean);
      motions[2]=motion(first,gait.steps,gait.ticks,STRIDE,gait.stride);
      continue;
    }
    const ticks=gestureTicks[state],steps=ticks/2;
    for(let f=0;f<=steps;f++)pushGesture(frames,joints,0,gestureMatrix(act(state,f/steps,side)));
    motions[state]=motion(first,steps,ticks,modes[state],state===1?.9:0);
  }
  // Without a run cycle the walk speeds up instead.
  motions[8]??={...motions[1]};
}

// Distance per loop, from how fast the feet slide back while they carry weight.
function measureStride(origins,n,steps){
  let floor=1e20,sum=0,count=0;
  const low=new Array(n).fill(1e20),high=new Array(n).fill(-1e20);
  for(let f=0;f<=steps;f++)for(let j=0;j<n;j++){
    const y=origins[(f*n+j)*3+1];
    low[j]=min(low[j],y);high[j]=max(high[j],y);floor=min(floor,y);
  }
  for(let j=0;j<n;j++){
    if(low[j]>floor+.1||high[j]-low[j]<.02)continue;
    for(let f=0;f<steps;f++){
      const a=(f*n+j)*3,b=a+n*3;
      if((origins[a+1]+origins[b+1])*.5>low[j]+.25*(high[j]-low[j]))continue;
      const dx=origins[b]-origins[a],dz=origins[b+2]-origins[a+2];
      sum+=sqrt(dx*dx+dz*dz);count++;
    }
  }
  const stride=count?sum/count*steps:0;
  return stride<.2?.9:min(stride,4);
}
const point=(m,x,y,z)=>[m[0]*x+m[4]*y+m[8]*z+m[12],m[1]*x+m[5]*y+m[9]*z+m[13],m[2]*x+m[6]*y+m[10]*z+m[14]];

function bakeMotion(book,joints,clip,state,frame,wish,frames){
  const n=joints.length,length=clip.end-clip.begin,world=[],origins=[];
  const ticks=max(1,round(length*120)),room=max(8,Math.floor(FLOATS/(TAKES*12*n)))-1;
  const steps=clamp(ticks+1>>1,1,min(600,room)),start=frames.length,first=start/(n*12);
  for(let f=0;f<=steps;f++){
    const pose=poseJoints(book,joints,clip,clip.begin+length*f/steps,world);
    for(let j=0;j<n;j++){
      const m=product(frame,pose[j]),o=world[joints[j].limb];
      if(!m.every(v=>abs(v)<=1e6))fail('A clip moves a joint too far.');
      pushRows(frames,m);origins.push(...point(frame,o[12],o[13],o[14]));
    }
  }
  // The game moves the character. Keep a clip's travel out of it.
  const drift=[0,0];
  for(let j=0;j<n;j++)for(let k=0;k<2;k++)drift[k]+=(origins[(steps*n+j)*3+k*2]-origins[j*3+k*2])/n;
  const travel=sqrt(drift[0]*drift[0]+drift[1]*drift[1]);
  if(travel>.08&&state!==7)for(let f=0;f<=steps;f++)for(let j=0;j<n;j++){
    const part=f/steps,at=start+(f*n+j)*12,o=(f*n+j)*3;
    frames[at+3]=Math.fround(frames[at+3]-Math.fround(drift[0]*part));frames[at+11]=Math.fround(frames[at+11]-Math.fround(drift[1]*part));
    origins[o]-=drift[0]*part;origins[o+2]-=drift[1]*part;
  }
  if(state===6){
    // Height comes from the game too, so the lowest joint stays down.
    let ground=0;
    for(let f=0;f<=steps;f++){
      let low=1e20;
      for(let j=0;j<n;j++)low=min(low,origins[(f*n+j)*3+1]);
      if(f===0)ground=low;
      if(low>ground)for(let j=0;j<n;j++){const at=start+(f*n+j)*12+7;frames[at]=Math.fround(frames[at]-Math.fround(low-ground));}
    }
  }
  const stride=![1,2,8].includes(state)?0:wish>0?wish:travel>.25?travel:measureStride(origins,n,steps);
  return motion(first,steps,ticks,modes[state],stride);
}

// A walk has no standing moment, but its mean is one: feet together, arms down.
function meanPose(clip){
  const tracks=clip.tracks.map(track=>{
    const lanes=track.path===1?4:3,at=track.path===0?0:track.path===1?3:7,sum=[0,0,0,0];
    for(let i=0;i<16;i++){
      const now=new Array(10).fill(0);
      sample(track,clip.begin+(clip.end-clip.begin)*i/16,now);
      // Both signs of a quaternion are the same turn.
      let dot=0;
      for(let k=0;k<lanes;k++)dot+=sum[k]*now[at+k];
      for(let k=0;k<lanes;k++)sum[k]+=(lanes===4&&dot<0?-1:1)*now[at+k];
    }
    return {limb:track.limb,path:track.path,mode:1,times:[0],values:lanes===4?unit(sum):sum.slice(0,3).map(v=>v/16)};
  });
  return {tracks,begin:0,end:0};
}

// flesh: bind (8 floats a vertex), joints and weights, runs and corners.
// Returns the standing pose as static vertices and everything a host samples.
export function bakeSkin(book,flesh,clips,used,wishes,names){
  const {joints,bind,bones,weights,count}=flesh,n=joints.length,world=[];
  // Most clips start from a natural stance. A bind pose has its arms out.
  const stance=[0,3,5,4,6,7,1].map(s=>used[s]).find(c=>c>=0);
  const lead=stance===undefined?null:stance===used[1]?meanPose(clips[stance]):clips[stance];
  const turn=gestureMatrix(gesture({yaw:wishes.yaw*Math.PI/180}));
  const rest=poseJoints(book,joints,lead,lead?.begin??0,world),pose=rest.map(m=>product(turn,m));
  const co=pose.map(m=>cofactor([m[0],m[1],m[2],m[4],m[5],m[6],m[8],m[9],m[10]]));
  const sign=pose.map((m,j)=>m[0]*co[j][0]+m[1]*co[j][1]+m[2]*co[j][2]<0?-1:1);
  const low=[1e20,1e20,1e20],high=[-1e20,-1e20,-1e20],at=new Float64Array(count*6);
  for(let i=0;i<count;i++){
    for(let k=0;k<4;k++){
      const share=weights[i*4+k]/65535;
      if(!share)continue;
      const j=bones[i*4+k],v=i*8,p=point(pose[j],bind[v],bind[v+1],bind[v+2]),c=co[j],s=share*sign[j];
      for(let a=0;a<3;a++){
        at[i*6+a]+=share*p[a];
        at[i*6+3+a]+=s*(c[a]*bind[v+3]+c[3+a]*bind[v+4]+c[6+a]*bind[v+5]);
      }
    }
    for(let a=0;a<3;a++){low[a]=min(low[a],at[i*6+a]);high[a]=max(high[a],at[i*6+a]);}
  }
  const height=high[1]-low[1];
  if(!Number.isFinite(height)||height<1e-6||height>1e6)fail('The character has no height.');
  const mid=[(low[0]+high[0])*.5,low[1],(low[2]+high[2])*.5],h=1/height;
  const frame=product([h,0,0,0,0,h,0,0,0,0,h,0,-mid[0]/height,-mid[1]/height,-mid[2]/height,1],turn);
  const vertices=new Float32Array(count*8);
  let radius2=0,side=0;
  for(let i=0;i<count;i++){
    const o=i*8,a=i*6,x=(at[a]-mid[0])/height,y=(at[a+1]-mid[1])/height,z=(at[a+2]-mid[2])/height;
    radius2=max(radius2,x*x+z*z);side=max(side,x);
    const l=sqrt(at[a+3]*at[a+3]+at[a+4]*at[a+4]+at[a+5]*at[a+5]);
    vertices.set([x,y,z,...(l<1e-12?[0,1,0]:[at[a+3]/l,at[a+4]/l,at[a+5]/l]),bind[o+6],bind[o+7]],o);
  }
  if(!(radius2>0&&radius2<=1e8))fail("The character's proportions are out of range.");
  // Mirrored parts turn their triangles inside out.
  for(const [begin,slot,from,length] of flesh.runs){
    let j=bones[begin*4],best=weights[begin*4];
    for(let k=1;k<4;k++)if(weights[begin*4+k]>best){best=weights[begin*4+k];j=bones[begin*4+k];}
    if(sign[j]>0)continue;
    const c=flesh.corners[slot];
    for(let t=from;t<from+length;t+=3)[c[t+1],c[t+2]]=[c[t+2],c[t+1]];
  }
  // The standing pose is sample 0, whatever clips follow.
  const frames=[],motions=new Array(TAKES).fill(null);
  for(const m of rest)pushRows(frames,product(frame,m));
  for(let state=0;state<TAKES;state++){
    const own=used[state];
    if(own<0||state===8&&own===used[1])continue;
    const twin=state!==2?-1:own===used[1]?1:own===used[8]?8:-1;
    if(twin>=0&&motions[twin]){motions[state]={...motions[twin]};continue;}
    const m=bakeMotion(book,joints,clips[own],state,frame,(state===8?wishes.run_stride:wishes.stride)/height,frames);
    if(twin>=0)m.mode=STRIDE;
    m.source=names[own];
    motions[state]=m;
  }
  fillMotions(frames,n,motions,side);
  return {vertices,radius:Math.fround(sqrt(radius2)),frames:new Float32Array(frames),motions};
}
