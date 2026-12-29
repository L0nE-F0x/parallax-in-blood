import {createActor} from './actors.js';

// Lantern Vale uses the same playback path as imported guest characters.
export async function createFox(bytes){
  const fox=createActor(bytes,{idle:'idle',move:'move',dash:'dash',hurt:'hurt',cheer:'cheer'});
  fox.root.name='Fox';
  return fox;
}
