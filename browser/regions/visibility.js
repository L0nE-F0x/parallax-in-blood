// An optional second pass on the rows Blood has already chosen. Keep its
// batch order and fade pairing. Each camera or light independently drops
// only meshes whose oriented box misses one whole clip plane.
const HEADER=20, RUN=12, DRAW=5, ROW=40;
const code=`
struct Batch {
  first:u32, count:u32, draw:u32, draws:u32,
  center:vec4f, extent:vec4f,
}
struct View {
  camera:mat4x4f,
  ground:f32, capacity:u32, records:u32, unused:u32,
  batches:array<Batch>,
}
@group(0) @binding(0) var<storage,read> view:View;
@group(0) @binding(1) var<storage,read> source:array<u32>;
@group(0) @binding(2) var<storage,read_write> result:array<u32>;
// Five words per indirect draw, one for each material of a batch, followed by the retained source row indices.
// The latter stay on-device until an explicit snapshot after presentation.
@group(0) @binding(3) var<storage,read_write> commands:array<u32>;

fn load4(at:u32)->vec4f {
  return bitcast<vec4f>(vec4u(source[at],source[at+1u],source[at+2u],source[at+3u]));
}
fn turn(p:vec3f,q:vec4f)->vec3f {
  return p+2.*cross(q.xyz,cross(q.xyz,p)+q.w*p);
}
fn inside(row:u32,b:Batch)->bool {
  let p=load4(row*8u);
  let q=load4(row*8u+4u);
  let v=p.xyz+vec3f(0,view.ground,0);
  let h=b.extent.xyz*p.w;
  let c=view.camera*vec4f(turn(b.center.xyz*p.w,q)+v,1.);
  let x=view.camera*vec4f(turn(vec3f(h.x,0,0),q),0.);
  let y=view.camera*vec4f(turn(vec3f(0,h.y,0),q),0.);
  let z=view.camera*vec4f(turn(vec3f(0,0,h.z),q),0.);
  // clip() remaps z after projection. Test both z planes in the original
  // [-w, w] space. Include arithmetic error before translation cancels,
  // especially when the camera is far from the world origin.
  let span=length((abs(b.center.xyz)+b.extent.xyz)*p.w);
  let reach=abs(v)+vec3f(span);
  let err=abs(view.camera[0])*reach.x+abs(view.camera[1])*reach.y+
          abs(view.camera[2])*reach.z+abs(view.camera[3]);
  let pad=(err.xyz+err.www+1.)*0.000004;
  let low=c.www+c.xyz+abs(x.www+x.xyz)+abs(y.www+y.xyz)+abs(z.www+z.xyz);
  let high=c.www-c.xyz+abs(x.www-x.xyz)+abs(y.www-y.xyz)+abs(z.www-z.xyz);
  return !any(low< -pad)&&!any(high< -pad);
}

var<workgroup> mask:array<atomic<u32>,2>;
@compute @workgroup_size(64)
fn refine(@builtin(workgroup_id) group:vec3u,@builtin(local_invocation_index) lane:u32){
  let b=view.batches[group.x];
  var total=0u;
  // One workgroup owns one draw. Stream blocks of 64 with a stable prefix,
  // so two overlapping surfaces keep their depth tie order across frames.
  for(var start=0u;start<b.count;start+=64u){
    let row=b.first+start+lane;
    let keep=start+lane<b.count && inside(row,b);
    if(lane<2u){atomicStore(&mask[lane],0u);}
    workgroupBarrier();
    let bit=1u<<(lane%32u);
    if(keep){atomicOr(&mask[lane/32u],bit);}
    workgroupBarrier();
    let lo=atomicLoad(&mask[0]);
    let hi=atomicLoad(&mask[1]);
    let left=countOneBits(lo);
    let rank=select(0u,left,lane>=32u)+countOneBits(select(lo,hi,lane>=32u)&(bit-1u));
    if(keep){
      let dest=b.first+total+rank;
      for(var k=0u;k<8u;k++){result[dest*8u+k]=source[row*8u+k];}
      let mood=view.capacity*8u;
      result[mood+dest*2u]=source[mood+row*2u];
      result[mood+dest*2u+1u]=source[mood+row*2u+1u];
      commands[view.records+dest]=row;
    }
    total+=left+countOneBits(hi);
    workgroupBarrier();
  }
  if(lane==0u){
    // The CPU wrote the other words. Its firstInstance is zero, which is
    // portable. Both vertex bindings move instead.
    for(var k=0u;k<b.draws;k++){commands[(b.draw+k)*5u+1u]=total;}
  }
}
`;

// The GPU sees each actual LOD mesh. Coarse meshes can have different
// bounds. Measure once at upload and keep the bound only as long as the mesh.
export function meshBox(vertices){
  if(!vertices.length||vertices.length%8)throw Error('Expected eight floats per region vertex.');
  const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  for(let i=0;i<vertices.length;i+=8){
    for(let j=0;j<3;j++){
      const n=vertices[i+j];
      low[j]=Math.min(low[j],n);high[j]=Math.max(high[j],n);
    }
  }
  const box=new Float32Array(8);
  for(let j=0;j<3;j++){
    box[j]=(low[j]+high[j])/2;
    box[j+4]=Math.max(high[j]-box[j],box[j]-low[j]);
    if(!Number.isFinite(box[j]+box[j+4]))throw Error('Non-finite region mesh bounds.');
  }
  return box;
}

export function unavailable(device,rules){
  const {most,batches}=rules,l=device.limits;
  if(!Number.isInteger(most)||most<1||most>65536||!Number.isInteger(batches)||batches<1||batches>1536)
    return 'Invalid region visibility budget.';
  if(l.maxStorageBuffersPerShaderStage<4||l.maxComputeWorkgroupSizeX<64||l.maxComputeInvocationsPerWorkgroup<64||
    l.maxComputeWorkgroupsPerDimension<batches||l.maxComputeWorkgroupStorageSize<8)
    return 'Device compute limits are too small for region visibility.';
  const biggest=Math.max(most*ROW,(HEADER+RUN*batches)*4,(DRAW*batches+most)*4);
  if(biggest>l.maxBufferSize||biggest>l.maxStorageBufferBindingSize)return 'Device storage is too small for region visibility.';
  return '';
}

export class Visibility {
  constructor(device,rules,source,pipeline=null){
    const error=unavailable(device,rules);
    if(error)throw Error(error);
    this.device=device;
    this.pipeline=pipeline??device.createComputePipeline({label:'Region visibility',layout:'auto',
      compute:{module:device.createShaderModule({label:'Region visibility',code}),entryPoint:'refine'}});
    this.floats=new Float32Array(HEADER+RUN*rules.batches);
    this.words=new Uint32Array(this.floats.buffer);
    this.bytes=0;
    const B=GPUBufferUsage;
    const buffer=(size,flags)=>{
      this.bytes+=size;
      return device.createBuffer({size,usage:B.STORAGE|flags});
    };
    try{
      this.table=buffer(this.words.byteLength,B.COPY_DST);
      this.data=buffer(rules.most*ROW,B.VERTEX);
      this.source=source;this.most=rules.most;
      this.reserve(rules.batches);
    }catch(error){this.dispose();throw error;}
  }

  // Models of several materials can need more draws than there are batches.
  reserve(draws){
    if(draws*DRAW<=(this.draws?.length??0))return 0;
    const size=(DRAW*draws+this.most)*4,B=GPUBufferUsage;
    const old=this.commands?.size??0;
    this.commands?.destroy();
    this.commands=this.device.createBuffer({size,usage:B.STORAGE|B.INDIRECT|B.COPY_SRC|B.COPY_DST});
    this.draws=new Uint32Array(DRAW*draws);
    this.bytes+=size-old;
    this.group=this.device.createBindGroup({layout:this.pipeline.getBindGroupLayout(0),
      entries:[this.table,this.source,this.data,this.commands].map((buffer,binding)=>({binding,resource:{buffer}}))});
    return size-old;
  }

  // Return just the CPU->GPU control bytes. Instance uploads are accounted
  // separately by RegionLayer. No CPU wait or readback on the drawing path.
  prepare(layer,frame,which,runs,visible){
    this.active=this.length=this.start=0;
    if(!visible)return 0;
    const {ground}=layer,{words,floats}=this,capacity=layer.instances[which].capacity;
    floats.set(frame.subarray(0,16));floats[16]=ground;
    words[17]=capacity;
    let next=HEADER,end=0,draws=0;
    for(let i=0;i<runs.length/2;i++)if(runs[i*2+1])draws+=layer.kinds[i/3|0]?.draws?.[which][i%3].length??0;
    layer.stats.bytes+=this.reserve(draws);
    draws=0;
    for(let i=0;i<runs.length/2;i++){
      const first=runs[i*2],count=runs[i*2+1];
      if(!count)continue;
      if(first!==end||first+count>visible||next+RUN>words.length)
        throw Error('Inconsistent region batch ranges.');
      const part=layer.kinds[i/3|0]?.parts[i%3];
      if(!part?.box)throw Error('Region model disappeared during a draw.');
      const list=layer.kinds[i/3|0].draws[which][i%3];
      words[next]=first;words[next+1]=count;words[next+2]=draws;words[next+3]=list.length;
      for(const d of list)this.draws.set([d.count,0,d.first,0,0],DRAW*draws++);
      floats.set(part.box,next+4);next+=RUN;end+=count;
      this.active++;
    }
    if(end!==visible||visible>capacity||capacity*ROW>this.data.size)
      throw Error('Region visibility exceeds the instance buffer.');
    words[18]=this.start=draws*DRAW;
    this.length=words[18]+visible;
    this.device.queue.writeBuffer(this.table,0,words,0,next);
    this.device.queue.writeBuffer(this.commands,0,this.draws,0,this.start);
    return (next+this.start)*4;
  }
  dispatch(pass){
    pass.setPipeline(this.pipeline);pass.setBindGroup(0,this.group);
    pass.dispatchWorkgroups(this.active);
  }
  encode(encoder,sample,layer,frame){
    const bytes=this.prepare(layer,frame,0,layer.runs,layer.stats.visible);
    if(bytes){
      const pass=encoder.beginComputePass({label:'Region camera visibility',timestampWrites:sample?.stamp('visibility')});
      this.dispatch(pass);pass.end();
    }
    return bytes;
  }
  // The compacted draw has different instance indices. Copy its row
  // mapping directly to the one-pixel replay pass, without reading it back.
  copyRows(encoder,out,count){
    const first=this.start;
    if(this.length!==first+count)throw Error('Region visibility changed. Seek again before picking.');
    encoder.copyBufferToBuffer(this.commands,first*4,out,0,count*4);
  }
  // Used only after the scene was submitted, on the serialized replay queue.
  // Read at most 286 KiB, validate every indirect count and row, and release
  // mapped storage before returning the mask to the caller.
  async retained(countsOnly=false){
    const start=this.start,rows=this.length-start;
    const keep=countsOnly?{submitted:0,culled:0,triangles:0,trianglesCulled:0}:new Uint8Array(rows);
    if(!rows)return keep;
    const d=this.device,B=GPUBufferUsage,size=(countsOnly?start:this.length)*4;
    const read=d.createBuffer({size,usage:B.MAP_READ|B.COPY_DST});
    try{
      const encoder=d.createCommandEncoder();
      encoder.copyBufferToBuffer(this.commands,0,read,0,size);
      d.queue.submit([encoder.finish()]);
      await read.mapAsync(GPUMapMode.READ);
      try{
        const values=new Uint32Array(read.getMappedRange());
        for(let i=0;i<this.active;i++){
          const at=HEADER+i*RUN,first=this.words[at],count=this.words[at+1];
          const from=this.words[at+2]*DRAW,to=from+this.words[at+3]*DRAW,shown=values[from+1];
          let tris=0;
          for(let k=from;k<to;k++){
            if(k%DRAW===0)tris+=values[k]/3;
            if(k%DRAW===1?values[k]!==shown||shown>count:values[k]!==this.draws[k])throw Error('Invalid indirect region draw.');
          }
          if(countsOnly){
            keep.submitted+=shown;keep.culled+=count-shown;
            keep.triangles+=shown*tris;keep.trianglesCulled+=(count-shown)*tris;
            continue;
          }
          let previous=first-1;
          for(let k=0;k<shown;k++){
            const row=values[start+first+k];
            if(row<=previous||row>=first+count)throw Error('Invalid region visibility order.');
            keep[row]=1;previous=row;
          }
        }
      }finally{read.unmap();}
    }finally{read.destroy();}
    return keep;
  }
  dispose(){
    this.table?.destroy();this.commands?.destroy();this.data?.destroy();
  }
}

// Counts are camera submissions, including complementary LOD fades. Neither
// frustum pass decides what the depth test or a transparent material will hide.
export async function inspectVisibility(layer,tick,id=0){
  if(!Number.isInteger(id)||id<0||id>2147483646)throw Error('Use 0 or a positive streamed placement ID up to 2147483646.');
  const mode=layer?(layer.projector?'gpu':'blood'):'none';
  const result={mode,tick,candidates:0,submitted:0,culled:0,triangles:0,trianglesCulled:0,
    candidatesByLod:[0,0,0],byLod:[0,0,0],ids:[],culledIds:[]};
  if(id)result.target={id,status:'unavailable',instances:[]};
  if(!layer)return {...result,reason:'This level has no streamed scenery.'};
  if(mode==='blood')result.reason=layer.stats.cullReason||'WebGL 2 uses Blood camera selection.';
  const {runs,instances,projector,rules,kinds,stats:{visible}}=layer;
  const {drawnCount,drawnRevision}=layer;
  const stale=()=>layer.lost||layer.runs!==runs||layer.count!==drawnCount||rules.changeRevision!==drawnRevision;
  if(!runs||stale())throw Error('Draw the scene before inspecting visibility.');
  result.candidates=visible;
  const ids=rules.cullIds(visible);
  if(!ids)result.idReason='Re-export with the current region module to inspect placement IDs.';
  else if(id)result.target.status='outside-candidates';
  // Read the actual atlas only. Never re-cull from the camera row mask,
  // which would omit valid shadow casters outside the player's view.
  const {shadowInfo:atlas}=layer;
  if(atlas&&layer.lights){
    const {mode,tick,candidates,triangles}=atlas;
    const summary={submitted:candidates,culled:0,triangles,trianglesCulled:0};
    const [near,far]=mode==='gpu'&&candidates
      ?await Promise.all(layer.shadowFilters.map(f=>f.retained(true))):[summary,{...summary}];
    result.shadows={mode,tick,cached:!layer.redrawn,candidates,near,far};
  }
  const keep=projector?await projector.retained():null;
  if(stale()||layer.shadowInfo!==atlas||keep&&keep.length!==visible)
    throw Error('Scene changed during visibility inspection.');
  const data=visible?new Float32Array(instances[0].words.buffer):null;
  const submitted=new Set(),culled=new Set();
  for(let i=0;i<runs.length/2;i++){
    const first=runs[i*2],count=runs[i*2+1];
    if(!count)continue;
    const slot=i/3|0,lod=i%3,triangles=kinds[slot].parts[lod].count/3;
    result.candidatesByLod[lod]+=count;
    for(let row=first;row<first+count;row++){
      const shown=!keep||!!keep[row];
      if(shown){result.submitted++;result.byLod[lod]++;result.triangles+=triangles;}
      else{result.culled++;result.trianglesCulled+=triangles;}
      if(!ids||!ids[row])continue; // a plant of a meadow has no ID
      (shown?submitted:culled).add(ids[row]);
      if(ids[row]!==id)continue;
      if(shown)result.target.status='submitted';
      else if(result.target.status!=='submitted')result.target.status='culled';
      if(result.target.instances.length<2){
        const at=row*8;
        result.target.instances.push({slot,lod,submitted:shown,x:data[at],y:data[at+1],z:data[at+2],height:data[at+3]});
      }
    }
  }
  if(id&&result.target.status==='outside-candidates'){
    const removed=rules.gameRemoval?.(id);
    if(removed)result.target.removed=removed;
  }
  for(const n of submitted){result.ids.push(n);if(result.ids.length===24)break;}
  // A single placement may have two fading rows. A partial rejection does
  // not make it an example of a fully omitted object.
  for(const n of culled)if(!submitted.has(n)){result.culledIds.push(n);if(result.culledIds.length===24)break;}
  return result;
}
