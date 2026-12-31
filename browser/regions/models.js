import {PAINT} from './rules.js';
import {unpack,complete} from '../play/packed.js';
import {sways} from './sway.js';
// Fetch and decode one model. It runs in worker.js, or on the page when the
// browser has no module workers.
// look: {shrink,relief,most}. A picture is halved until it fits into
// most pixels,
// then shrink times more. Without relief its pictures stay out.
async function bitmap(bytes,shrink,most){
  if(!bytes.length)return null;
  const blob=new Blob([bytes],{type:bytes[0]===0x89?'image/png':'image/jpeg'});
  const plain={premultiplyAlpha:'none',colorSpaceConversion:'none'};
  const image=await createImageBitmap(blob,plain);
  let {width,height}=image;
  for(let left=shrink;width>most||height>most||left-->0;){width=Math.max(1,width>>1);height=Math.max(1,height>>1);}
  if(width===image.width&&height===image.height)return image;
  const size={resizeWidth:width,resizeHeight:height,resizeQuality:'high'};
  image.close();
  return createImageBitmap(blob,{...plain,...size});
}
// A JPEG has no alpha, and neither has a PNG of plain grey or colour.
const mayHaveHoles=bytes=>bytes[0]===0x89&&bytes[25]>2;
function alphaOf(image){
  const {width,height}=image;
  const canvas=globalThis.OffscreenCanvas?new OffscreenCanvas(width,height):Object.assign(document.createElement('canvas'),{width,height});
  const pen=canvas.getContext('2d',{willReadFrequently:true});
  pen.drawImage(image,0,0);
  const {data}=pen.getImageData(0,0,width,height),alpha=new Uint8Array(width*height);
  for(let i=0;i<alpha.length;i++)alpha[i]=data[i*4+3];
  return alpha;
}
// `sharp` lists pictures that take the place of small ones, see packed.js.
export async function decodeModel(rules,slot,url,sha256,look={shrink:0,relief:true,most:1024},signal,sharp=[],given=null){
  const read=async url=>{
    const response=await fetch(url,{signal});
    if(!response.ok)throw new Error(`Model ${slot} could not be loaded (${response.status}).`);
    return new Uint8Array(await response.arrayBuffer());
  };
  const [first,...later]=await Promise.all([given?new Uint8Array(given):read(url),...sharp.map(row=>read(row.url))]);
  let bytes=await unpack(first);
  if(signal?.aborted)throw signal.reason??new DOMException('Canceled','AbortError');
  if(rules.hash(bytes)!==sha256)throw new Error(`Model ${slot} does not match the export. Export the world again.`);
  if(sharp.length){
    if(later.some((b,i)=>rules.hash(b)!==sharp[i].sha256))throw new Error(`A picture of model ${slot} does not match the export. Export the world again.`);
    bytes=complete(bytes,new Map(later.map((b,i)=>[sharp[i].image,b])));
  }
  const {meshes,images,paints,matter}=rules.model(slot,bytes);
  // All pictures at once: the browser decodes on several threads.
  const jobs=await Promise.allSettled([...images].map(async(bytes,i)=>i%4===1&&!look.relief?null:bitmap(bytes,look.shrink,look.most)));
  const decoded=jobs.map(job=>job.value??null);
  try{
    const failed=jobs.find(job=>job.status==='rejected');
    if(failed)throw failed.reason;
    if(signal?.aborted)throw signal.reason??new DOMException('Canceled','AbortError');
    for(let at=0;at<paints.length;at+=PAINT){
      const which=paints[at+11],image=decoded[which];
      const factors=image&&mayHaveHoles(images[which])&&rules.coverage(alphaOf(image),image.width,image.height,paints[at+3]);
      if(factors){paints[at+18]=1;paints.set(factors,at+20);}
    }
    let at=0;
    const {vertices,indices}=meshes[0];
    const leafy=sways(Array.from({length:paints.length/PAINT},(_,i)=>({vertices,holes:paints[i*PAINT+18]>0,indices:indices.subarray(at,at+=paints[i*PAINT+15])})));
    return {meshes,paints,matter,leafy,images:decoded};
  }catch(error){
    for(const image of decoded)image?.close();
    throw error;
  }
}
export function transferables({meshes,images}){
  return [...meshes.flatMap(m=>[m.vertices.buffer,m.indices.buffer]),...images.filter(Boolean)];
}
