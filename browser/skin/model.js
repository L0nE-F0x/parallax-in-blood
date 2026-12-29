// Any model file a scene may hold. A file with a skeleton or clips goes to the
// character reader, everything else to the static one.
import {inspectGLB,loadGLB} from '../crew/glb.js';
import {isCharacter,loadCharacter,measureCharacter} from './character.js';

/** {children, bounds, dispose, rig}. rig is null for a still model. Hosts that
 * do not pose a character show it standing. */
export async function loadModel(bytes){
  if(isCharacter(bytes))return loadCharacter(bytes);
  return Object.assign(await loadGLB(bytes,{surfaceMaps:true}),{rig:null});
}
/** Budget numbers for the exporter, without decoding images. */
export const inspectModel=bytes=>isCharacter(bytes)?measureCharacter(bytes):inspectGLB(bytes,{surfaceMaps:true});
