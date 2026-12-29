// Pack one demo into a standalone page the way tools/web_export.py does.
// DEMO is a name in demo.mjs or a scene in play/samples.
// usage: node bundle.mjs DEMO OUT.html [--plan FILE]
import {readFileSync,writeFileSync} from 'node:fs';
import {dirname,join,posix} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {game} from './demo.mjs';
import {sample,samples} from './samples.mjs';

const root=join(dirname(fileURLToPath(import.meta.url)),'../..');
const link=/\bfrom\s*['"](\.\.?\/[A-Za-z0-9_./-]+\.m?js)['"]/g;
function modules(start){
  const imports={},queue=[start];
  while(queue.length){
    const name=queue.pop(),key='px/'+name;
    if(imports[key])continue;
    const text=readFileSync(join(root,name),'utf8');
    const linked=text.replace(link,(_,to)=>{const dep=posix.normalize(posix.join(posix.dirname(name),to));queue.push(dep);return 'from "px/'+dep+'"';});
    imports[key]='data:text/javascript;base64,'+Buffer.from(linked).toString('base64');
  }
  return imports;
}
export function page(project){
  const folder=join(root,'play');
  let css=readFileSync(join(folder,'style.css'),'utf8');
  for(const font of ['anton-400-normal','barlow-700-normal','barlow-900-italic'])
    css=css.replaceAll(font+'.woff2','data:font/woff2;base64,'+readFileSync(join(root,'arcade',font+'.woff2')).toString('base64'));
  const boot='<script type="application/json" id="px-data">'+JSON.stringify(project).replaceAll('<','\\u003c')+'</script>'+
    '<script>window.parallax=JSON.parse(document.getElementById("px-data").textContent)</script>'+
    '<script type="importmap">'+JSON.stringify({imports:modules('play/main.js')})+'</script>'+
    '<script type="module">import "px/play/main.js"</script>';
  return readFileSync(join(folder,'index.html'),'utf8')
    .replace('<link rel="stylesheet" href="./style.css">',()=>'<style>'+css+'</style>')
    .replace('<script type="module" src="./main.js"></script>',()=>boot);
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const [name,out,...flags]=process.argv.slice(2),at=flags.indexOf('--plan');
  const wasm=readFileSync(join(root,'play/play.wasm')),{project}=samples.includes(name)?sample(name,wasm):game(name,wasm);
  if(at>=0)project.replay=JSON.parse(readFileSync(flags[at+1],'utf8'));
  writeFileSync(out,page(project));
  console.log(out);
}
