// Read and write whole save files in Node, the same bytes the desktop uses.
// PLAY.md section 11: PXSAVE02, SHA-256 of payload and State, then the State bytes.
import {readFileSync,writeFileSync} from 'node:fs';
import {pack,unpack} from './save.js';

export function writeSave(file,payload,state){writeFileSync(file,pack(payload,state),{flag:'wx'});}
// The State bytes for px_load. Throws when the file is not a save of this game.
export function readSave(file,payload){
  const state=unpack(payload,new Uint8Array(readFileSync(file)));
  if(!state)throw new Error(file+' does not belong to this game or is damaged');
  return state;
}
