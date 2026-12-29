// Fetch and decode one model. It runs in worker.js, or on the page when the
// browser has no module workers.
// Halved until it fits into 1,024 pixels, then shrink times more.
async function bitmap(bytes,shrink){
  if(!bytes.length)return null;
  const blob=new Blob([bytes],{type:bytes[0]===0x89?'image/png':'image/jpeg'});
  const plain={premultiplyAlpha:'none',colorSpaceConversion:'none'};
  const image=await createImageBitmap(blob,plain);
  let {width,height}=image;
  for(let left=shrink;width>1024||height>1024||left-->0;){width=Math.max(1,width>>1);height=Math.max(1,height>>1);}
  if(width===image.width&&height===image.height)return image;
  const size={resizeWidth:width,resizeHeight:height,resizeQuality:'high'};
  image.close();
  return createImageBitmap(blob,{...plain,...size});
}
export async function decodeModel(rules,slot,url,sha256,shrink=0,signal){
  const response=await fetch(url,{signal});
  if(!response.ok)throw new Error(`Model ${slot} could not be loaded (${response.status}).`);
  const bytes=new Uint8Array(await response.arrayBuffer());
  if(signal?.aborted)throw signal.reason??new DOMException('Canceled','AbortError');
  if(rules.hash(bytes)!==sha256)throw new Error(`Model ${slot} does not match the export. Export the world again.`);
  const {meshes,images,factors}=rules.model(slot,bytes);
  const decoded=[];
  try{
    for(const bytes of images){
      decoded.push(await bitmap(bytes,shrink));
      if(signal?.aborted)throw signal.reason??new DOMException('Canceled','AbortError');
    }
    return {meshes,factors,images:decoded};
  }catch(error){
    for(const image of decoded)image?.close();
    throw error;
  }
}
export function transferables({meshes,images}){
  return [...meshes.flatMap(m=>[m.vertices.buffer,m.indices.buffer]),...images.filter(Boolean)];
}
