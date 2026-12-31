// Shadows from the lamps that objects carry. The four that matter most at the
// focus each have the six sides of a cube in one layer. A layer is drawn again
// only when something that stands in its light has moved. LampShade is for
// WebGPU, cinema.js draws them with WebGL 2.
import {LOOK_FLOATS,SHINING} from './programs.js';

export const LAYERS=4,SIDE=256;
export const NEAR=1/160;
const FACES=6,STRIDE=1792,MID=[0,0,0];
// Right, up and forward of each side, the same as lampSide() in wgsl.js.
const sides=[[[0,0,1],[0,1,0],[1,0,0]],[[0,0,-1],[0,1,0],[-1,0,0]],[[1,0,0],[0,0,1],[0,1,0]],
  [[-1,0,0],[0,0,1],[0,-1,0]],[[-1,0,0],[0,1,0],[0,0,1]],[[1,0,0],[0,1,0],[0,0,-1]]];

// Which lamps have shadows, in the order of the lamps. By place alone, so a
// flame that flickers never swaps places. The last ones fade before they leave.
export function choose(frame,sees,most){
  const spot=frame[LOOK_FLOATS+SHINING*12+1]-1; // has a map of its own
  const n=Math.min(SHINING,frame[LOOK_FLOATS+SHINING*12]),found=[];
  for(let i=0;i<n;i++){
    const at=LOOK_FLOATS+i*12,x=frame[at],y=frame[at+1],z=frame[at+2],reach=frame[at+3];
    if(i===spot||!(reach>0)||frame[at+4]+frame[at+5]+frame[at+6]<=0||!sees(x,y,z,reach))continue;
    const gap=Math.hypot(x-frame[72],y-frame[73],z-frame[74]);
    found.push({index:i,x,y,z,reach,edge:frame[at+7],way:[frame[at+8],frame[at+9],frame[at+10]],mark:(reach/(reach+gap))**2,weight:1});
  }
  found.sort((a,b)=>b.mark-a.mark||a.index-b.index);
  const next=found[most]?.mark??0,kept=found.slice(0,most);
  if(next)for(const l of kept)l.weight=Math.min(1,Math.max(0,(l.mark/next-1)/.15));
  return kept.filter(l=>l.weight>0);
}

// The box around a model, for all its parts.
export function boxOf(parts){
  const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  for(const {geometry} of parts){
    const p=geometry.skin?.p??geometry.p;
    for(let i=0;i<p.length;i++){const k=i%3;if(p[i]<low[k])low[k]=p[i];if(p[i]>high[k])high[k]=p[i];}
  }
  return {low,high,mid:low.map((v,k)=>(v+high[k])/2),wide:Math.hypot(...low.map((v,k)=>high[k]-v))/2};
}

// A meadow, a path or a stream bed: much wider than high, so most of the picture stands in front of it.
export function isFloor(parts){
  const {low,high}=boxOf(parts);
  return high[1]-low[1]<.2*Math.max(high[0]-low[0],high[2]-low[2]);
}

// Rows of a batch in the picture itself, as [first, count] pairs. The batch also
// holds rows beside it, for their shadows. Bones may carry a shape out of its box,
// so what has them counts as seen.
export function inView(batch,row,stage,out=[]){
  if(batch.posed)return batch.count?[0,batch.count]:out;
  const {data,box}=batch,[cx,cy,cz]=box.mid;
  for(let n=0;n<batch.count;n++){
    const i=n*row,at=k=>data[i+k]*cx+data[i+k+1]*cy+data[i+k+2]*cz+data[i+k+3];
    let size=0;
    for(let k=0;k<3;k++)size=Math.max(size,data[i+k]**2+data[i+4+k]**2+data[i+8+k]**2);
    if(!stage.sees(at(0),at(4),at(8),box.wide*Math.sqrt(size)*1.05))continue;
    const last=out.length-2;
    if(last>=0&&out[last]+out[last+1]===n)out[last+1]++;else out.push(n,1);
  }
  return out;
}

// Rows of a batch that stand in the light of a lamp, as [first, count] pairs.
// What holds the lamp inside itself, as a lantern does, throws no shadow. With
// `side` only what one side of the cube sees.
export function near(batch,row,lamp,out=[],side=-1){
  const {data,box}=batch;
  for(let n=0;n<batch.count;n++){
    const i=n*row,[cx,cy,cz]=box.mid;
    let size=0,inside=true,gap=0;
    const d=[lamp.x-data[i+3],lamp.y-data[i+7],lamp.z-data[i+11]];
    for(let k=0;k<3;k++){
      const a=data[i+k],b=data[i+4+k],c=data[i+8+k],l=a*a+b*b+c*c;
      size=Math.max(size,l);
      const at=l>0?(a*d[0]+b*d[1]+c*d[2])/l:Infinity,room=.08*(box.high[k]-box.low[k])+1e-4;
      if(at<box.low[k]-room||at>box.high[k]+room)inside=false;
    }
    let along=0;const mid=MID;
    for(let k=0;k<3;k++){
      const q=i+k*4,off=data[q]*cx+data[q+1]*cy+data[q+2]*cz-d[k];
      mid[k]=off;gap+=off*off;if(lamp.edge>0)along+=off*lamp.way[k];
    }
    const r=box.wide*Math.sqrt(size)*1.15;
    if(inside||Math.sqrt(gap)>lamp.reach+r)continue;
    // A cone needs only what stands in it.
    if(lamp.edge>0&&Math.sqrt(Math.max(0,gap-along*along))*lamp.edge-along*Math.sqrt(1-lamp.edge*lamp.edge)>r)continue;
    if(side>=0){
      const f=side>>1,ahead=side&1?-mid[f]:mid[f];
      if(ahead<=-r||Math.abs(mid[(f+1)%3])-ahead>=r*1.45||Math.abs(mid[(f+2)%3])-ahead>=r*1.45)continue;
    }
    const last=out.length-2;
    if(last>=0&&out[last]+out[last+1]===n)out[last+1]++;else out.push(n,1);
  }
  return out;
}

export function sideMatrix(out,at,lamp,side){
  const [r,u,f]=sides[side],far=lamp.reach,close=far*NEAR,k=1-4/SIDE;
  const a=(far+close)/(far-close),b=-2*far*close/(far-close),p=[lamp.x,lamp.y,lamp.z];
  const dot=v=>v[0]*p[0]+v[1]*p[1]+v[2]*p[2];
  for(let j=0;j<3;j++){out[at+j*4]=k*r[j];out[at+j*4+1]=k*u[j];out[at+j*4+2]=a*f[j];out[at+j*4+3]=f[j];}
  out[at+12]=-k*dot(r);out[at+13]=-k*dot(u);out[at+14]=b-a*dot(f);out[at+15]=-dot(f);
  return out;
}

export class LampShade{
  constructor(stage){
    const d=stage.gl.device,T=GPUTextureUsage;
    this.stage=stage;this.device=d;
    this.map=d.createTexture({label:'Lamp shadows',size:[SIDE*3,SIDE*2,LAYERS],format:'depth24plus',usage:T.TEXTURE_BINDING|T.RENDER_ATTACHMENT});
    this.view=this.map.createView({dimension:'2d-array'});
    this.bytes=SIDE*SIDE*FACES*LAYERS*4;
    this.frames=stage.buffer(STRIDE*FACES*LAYERS,GPUBufferUsage.UNIFORM);
    this.rows=new Float32Array(16);this.words=new Int32Array(1);this.real=new Float32Array(this.words.buffer);
    this.layers=Array.from({length:LAYERS},(_,i)=>({view:this.map.createView({dimension:'2d',baseArrayLayer:i,arrayLayerCount:1}),
      groups:sides.map((_,j)=>stage.bindCaster({buffer:this.frames,offset:(i*FACES+j)*STRIDE,size:stage.uniform.byteLength})),
      key:'',sum:0,lamp:null,used:false}));
    this.drawn=0;
  }
  // What a layer shows: the place of its lamp and of everything near it.
  #sum(lists){
    const {stage:{batches},words,real}=this;
    let h=0x811c9dc5|0;
    lists.forEach((runs,k)=>{
      const {data}=batches[k],row=data.length/batches[k].capacity;
      for(let r=0;r<runs.length;r+=2)for(let i=runs[r]*row,end=i+runs[r+1]*row;i<end;i++){
        const at=i%row;
        // Tints and glow change no shadow. The pose of a figure in a crowd does.
        if(at>11&&at!==17&&at!==20)continue;
        real[0]=data[i];h=Math.imul(h^words[0],0x01000193);h^=h>>>15;
      }
      h=Math.imul(h^runs.length^k<<8,0x01000193);
    });
    return h;
  }
  // Fill `slots` for the shader and draw the layers that changed.
  cast(encoder,frame,slots,most,timestamps){
    const {stage}=this,{batches}=stage,lamps=choose(frame,(x,y,z,r)=>stage.sees(x,y,z,r),most);
    slots.fill(0);this.drawn=0;
    for(const l of this.layers)l.used=false;
    const waiting=[];
    for(const lamp of lamps){
      lamp.key=[lamp.x,lamp.y,lamp.z,lamp.reach,lamp.edge,...lamp.way].join(' ');
      const layer=this.layers.find(l=>!l.used&&l.key===lamp.key);
      if(layer){layer.used=true;layer.lamp=lamp;}else waiting.push(lamp);
    }
    for(const lamp of waiting){
      const layer=this.layers.find(l=>!l.used&&!l.key)??this.layers.find(l=>!l.used);
      layer.used=true;layer.lamp=lamp;layer.key='';
    }
    const work=[];
    this.layers.forEach((layer,i)=>{
      if(!layer.used)return;
      const {lamp}=layer,lists=batches.map(b=>near(b,b.data.length/b.capacity,lamp));
      const sum=this.#sum(lists),poses=stage.moved&&batches.some((b,k)=>lists[k].length&&b.posed);
      slots.set([lamp.index+1,lamp.weight,lamp.reach*NEAR,lamp.reach],i*4);
      if(layer.key===lamp.key&&layer.sum===sum&&!poses)return;
      layer.key=lamp.key;layer.sum=sum;work.push([i,layer,lists]);
    });
    work.forEach(([i,layer,lists],n)=>{
      for(let j=0;j<FACES;j++){
        sideMatrix(this.rows,0,layer.lamp,j);
        this.device.queue.writeBuffer(this.frames,(i*FACES+j)*STRIDE+64,this.rows);
        this.device.queue.writeBuffer(this.frames,(i*FACES+j)*STRIDE+331*4,stage.uniform,331,1);
      }
      const stamp=timestamps&&(work.length===1?timestamps:n===0?{querySet:timestamps.querySet,beginningOfPassWriteIndex:timestamps.beginningOfPassWriteIndex}:
        n===work.length-1?{querySet:timestamps.querySet,endOfPassWriteIndex:timestamps.endOfPassWriteIndex}:undefined);
      const pass=encoder.beginRenderPass({label:'Lamp shadow '+i,timestampWrites:stamp,colorAttachments:[],
        depthStencilAttachment:{view:layer.view,depthLoadOp:'clear',depthClearValue:1,depthStoreOp:'store'}});
      for(let j=0;j<FACES;j++){
        pass.setViewport(j%3*SIDE,(j/3|0)*SIDE,SIDE,SIDE,0,1);
        pass.setBindGroup(0,layer.groups[j]);
        lists.forEach((runs,k)=>{if(runs.length)stage.drawRuns(pass,batches[k],runs);});
      }
      pass.end();this.drawn++;
    });
    return work.length>0;
  }
  dispose(){this.map.destroy();this.frames.destroy();}
}
