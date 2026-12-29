// The scenes in play/samples as pages. Every role gets a model that suits it,
// so a sample can be judged as a game. Needs bin/play.
import {execFileSync} from 'node:child_process';
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {readPayload,ROLES} from '../host.js';
import {split} from '../levels.js';
import {shapes} from './shapes.mjs';

const root=join(dirname(fileURLToPath(import.meta.url)),'../../..');
export const samples=['minimal','rich','runner','climb','waves','slide'];
const models={scenery:'tree',player:'hero',pickup:'gem',goal:'portal',hazard:'spikes',enemy:'slime',wall:'wall',door:'door',key:'key',switch:'plate',
  checkpoint:'flag',spawner:'portal',turret:'turret',power:'heart',crate:'crate',zone:'crate',shot:'bolt',platform:'slab',ally:'ghost'};
const special={runner:{hazard:'rock'},slide:{pickup:'star',hazard:'rock'},climb:{pickup:'coin'},waves:{wall:'crate',spawner:'plate'}};
const uri=(mime,data)=>'data:'+mime+';base64,'+Buffer.from(data).toString('base64');

// A scene with its models by name, as rows of words.
function read(name){
  const rows=readFileSync(join(root,'play/samples',name+'.pxs'),'utf8').trimEnd().split('\n').map(r=>r.split(' '));
  const [objects,components,rules]=rows[2].map(Number),at=4+objects,role=new Map(rows.slice(at,at+components).map(c=>[c[0],ROLES[c[1]]]));
  const texts=[];
  for(const [i,...t] of rows.slice(at+components+rules))texts[+i]=t.join(' ').replaceAll('~',' ');
  const looks=rows.slice(4,at).map(o=>{const kind=role.get(o[5])??'scenery';return special[name]?.[kind]??models[kind];});
  return {rows,objects:rows.slice(4,at),names:looks,texts:Array.from({length:37},(_,i)=>texts[i]??'')};
}
// bin/play packs one scene, or several as the levels of one game.
function build(list,wasm,project){
  const scenes=list.map(read),used=[...new Set(scenes.flatMap(s=>s.names))],files=used.map(m=>shapes[m]()),work=mkdtempSync(join(tmpdir(),'px-web-'));
  try{
    const out=join(work,'game.bin'),paths=scenes.map(({rows,objects,names},i)=>{
      objects.forEach((o,k)=>{o[4]=String(used.indexOf(names[k]));});
      rows[1]=rows[1].map((v,k)=>k<4?v:-1);
      const path=join(work,i+'.pxs');writeFileSync(path,rows.map(r=>r.join(' ')).join('\n')+'\n');return path;
    });
    const glbs=files.map((f,i)=>{const p=join(work,i+'.glb');writeFileSync(p,f);return p;});
    execFileSync(join(root,'bin/play'),['pack',...paths,...glbs,'--out',out],{stdio:'pipe'});
    const payload=new Uint8Array(readFileSync(out)),parts=split(payload).map((bytes,i)=>{
      const info=readPayload(bytes);
      return {placements:info.placements.map(({id,slot,height})=>({id,slot,height})),texts:scenes[i].texts,settings:info.values,light:{exposure:0,sun:6,cover:0}};
    });
    return {payload,project:{mode:'play',world:'grid',wasm:uri('application/wasm',wasm),payload:uri('application/octet-stream',payload),
      assets:files.map((f,slot)=>({slot,uri:uri('model/gltf-binary',f),roughness:-1,metallic:-1,glow:0})),backend:'webgl2',...project(parts)}};
  }finally{rmSync(work,{recursive:true,force:true});}
}
export const sample=(name,wasm)=>build([name],wasm,([only])=>({name:'Sample'+name,...only}));
export const series=(list,names,wasm)=>build(list,wasm,parts=>({name:'Series'+list.join(''),levels:parts.map((p,i)=>({name:names[i],...p}))}));
