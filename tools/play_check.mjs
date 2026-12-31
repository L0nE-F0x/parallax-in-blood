// Validates a browser game before and after it is written. Only SDK modules are
// imported. The project object arrives as data on stdin, the plan with it.
// usage: node play_check.mjs SDK/browser [FOLDER]
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
const [base,folder]=process.argv.slice(2);
const load=name=>import(pathToFileURL(join(base,name)));
function bytes(uri){
  if(folder&&/^assets\/[0-9a-f]{64}\.(glb|wasm|bin|jpg|png)$/.test(uri))return new Uint8Array(readFileSync(join(folder,uri)));
  if(!uri.startsWith('data:'))throw new Error('Unknown resource');
  return new Uint8Array(Buffer.from(uri.slice(uri.indexOf(',')+1),'base64'));
}
try{
  // Match View.open and loadSlot. The GLB decides which reader to use,
  // including rigid attachments, animated nodes and every texture upload.
  const [{inspectModel},{readPayload,initPlay},{split},{replay},{openWorld},{unpack,complete}]=await Promise.all(
    ['skin/model.js','play/host.js','play/levels.js','play/replay.mjs','play/world.js','play/packed.js'].map(load));
  const {project,proof}=JSON.parse(readFileSync(0,'utf8'));
  const payload=bytes(project.payload),parts=split(payload),stages=project.levels??[project],slots=new Set(project.assets.map(a=>a.slot));
  if(parts.length!==stages.length)throw new Error('Levels differ from the payload');
  parts.forEach((part,i)=>{
    const {placements,settings}=stages[i],info=readPayload(part),rows=new Map(info.placements.map(p=>[p.id,p])),where=parts.length>1?' in level '+(i+1):'';
    if(settings.length!==48||settings.some((v,k)=>v!==info.values[k]))throw new Error('Settings differ from the payload'+where);
    if(placements.length!==rows.size||placements.some(p=>rows.get(p.id)?.slot!==p.slot||rows.get(p.id).height!==p.height||!slots.has(p.slot)))
      throw new Error('Placements differ from the payload'+where);
  });
  const shown=stages.map(()=>0),sum={models:0,vertices:0,primitives:0,triangles:0,pixels:0,instanceTriangles:0};
  for(const {slot,uri,sharp=[]} of project.assets){
    try{
      // As the page has it in the end, with the pictures that come behind the title.
      const first=await unpack(bytes(uri)),s=inspectModel(sharp.length?complete(first,new Map(sharp.map(p=>[p.image,bytes(p.uri)]))):first),{min,max}=s.bounds;
      if(max[1]-min[1]<1e-5)throw new Error('zero height');
      sum.models++;
      for(const k of ['vertices','primitives','triangles','pixels'])sum[k]+=s[k];
      // One level is on screen at a time, so the fullest one counts.
      stages.forEach((stage,i)=>{shown[i]+=s.triangles*stage.placements.filter(p=>p.slot===slot).length;});sum.instanceTriangles=Math.max(...shown);
      if(sum.triangles>1500000||sum.vertices>1500000||sum.primitives>2048||sum.pixels>(stages.some(s=>s.land)?50331648:33554432)||sum.instanceTriangles>5000000)
        throw new Error('the models together exceed the browser geometry or image limit');
    }catch(e){throw new Error('Model slot '+slot+': '+e.message);}
  }
  const open=initPlay(bytes(project.wasm));
  if(proof){const {seed,...plan}=proof;
    // Every square goes through the rules, which compare it with the index.
    const worlds=await Promise.all(stages.map(s=>s.land&&openWorld(s.land,{read:bytes})));
    for(const w of worlds)await w?.whole();
    sum.replay=replay(open,payload,plan,{seed,worlds}).report;
  }
  process.stdout.write(JSON.stringify(sum));
}catch(e){console.error(e.message);process.exitCode=1;}
