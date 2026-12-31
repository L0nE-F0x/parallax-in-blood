// Models are decoded here, so a large one never stops a frame.
import {loadRules,Rules} from './rules.js';
import {decodeModel,transferables} from './models.js';
let rules;
const pending=new Map();
self.onmessage=async({data})=>{
  if(data.cancel){pending.get(data.cancel)?.abort();return;}
  if(data.index){
    rules=(async()=>{const r=new Rules(await loadRules(data.wasm));r.open(data.index,1);return r;})();
    // A failure is reported with the first model that needs the rules.
    rules.catch(()=>{});
    return;
  }
  const {id,slot,url,sha256,look,sharp,given}=data;
  const ticket=new AbortController();
  pending.set(id,ticket);
  try{
    const model=await decodeModel(await rules,slot,url,sha256,look,ticket.signal,sharp,given);
    self.postMessage({id,model},transferables(model));
  }catch(error){self.postMessage({id,error:String(error?.message??error)});}
  finally{pending.delete(id);}
};
