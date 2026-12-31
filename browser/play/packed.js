// Models of a web folder travel packed, see tools/web_pack.py: the numbers of
// their shapes in an order that packs well, to the last bit, and small pictures
// first. The sharp ones follow while the title already stands.
const check=(ok,message)=>{if(!ok)throw new Error('Packed model: '+message);};
const MOST=1<<26;

export const packed=bytes=>bytes.length>8&&bytes[0]===0x50&&bytes[1]===0x58&&bytes[2]===0x5a&&bytes[3]===0x31;   // PXZ1

// The numbers of one view. `width` bytes a number, `lanes` numbers a row. The file
// has the first number of all rows, then the second, each as steps from row to row,
// and of the steps the lowest bytes first.
function restore(from,to,width,lanes){
  const rows=from.length/width/lanes;
  let at=0;
  const out=width===4?new Uint32Array(to.buffer,to.byteOffset,rows*lanes):width===2?new Uint16Array(to.buffer,to.byteOffset,rows*lanes):to;
  for(let lane=0;lane<lanes;lane++,at+=rows*width){
    let v=0;
    if(width===4)for(let i=0,a=at,b=a+rows,c=b+rows,d=c+rows,o=lane;i<rows;i++,o+=lanes){
      const z=(from[a+i]|from[b+i]<<8|from[c+i]<<16|from[d+i]<<24)>>>0;
      out[o]=v=v+(z>>>1^-(z&1))|0;
    }else if(width===2)for(let i=0,o=lane;i<rows;i++,o+=lanes){
      const z=from[at+i]|from[at+rows+i]<<8;
      out[o]=v=v+(z>>>1^-(z&1))|0;
    }else for(let i=0,o=lane;i<rows;i++,o+=lanes){
      const z=from[at+i];
      out[o]=v=v+(z>>>1^-(z&1))|0;
    }
  }
}

/** The GLB file inside, byte for byte. */
export async function unpack(bytes){
  if(!packed(bytes))return bytes;
  const size=new DataView(bytes.buffer,bytes.byteOffset).getUint32(4,true);
  check(size>=32&&size<=MOST,'invalid size');
  const stream=new Blob([bytes.subarray(8)]).stream().pipeThrough(new DecompressionStream('deflate')),raw=new Uint8Array(size);
  let got=0;
  for(const reader=stream.getReader();;){
    const {done,value}=await reader.read();
    if(done)break;
    check(got+value.length<=size,'longer than it says');
    raw.set(value,got);got+=value.length;
  }
  check(got===size,'incomplete');
  const head=new DataView(raw.buffer),count=head.getUint32(0,true),start=4+16*count;
  check(count<=65536&&start+28<=size,'invalid list');
  // A copy, so that every number lies on a multiple of four.
  const file=raw.slice(start);
  for(let i=0;i<count;i++){
    const [offset,length,width,lanes]=[0,4,8,12].map(k=>head.getUint32(4+16*i+k,true));
    check([1,2,4].includes(width)&&lanes>0&&lanes<=16&&offset%4===0&&offset+length<=file.length&&length%(width*lanes)===0,'invalid row');
    restore(raw.subarray(start+offset,start+offset+length),file.subarray(offset,offset+length),width,lanes);
  }
  return file;
}

/** The file with other pictures, a Map from the number of an image to its bytes. */
export function complete(file,pictures){
  const view=new DataView(file.buffer,file.byteOffset,file.length),length=view.getUint32(12,true);
  const doc=JSON.parse(new TextDecoder().decode(file.subarray(20,20+length))),data=[file.subarray(28+length)];
  let size=data[0].length;
  for(const [image,bytes] of pictures){
    check(doc.images?.[image],'unknown picture');
    doc.images[image].bufferView=doc.bufferViews.push({buffer:0,byteOffset:size,byteLength:bytes.length})-1;
    doc.images[image].mimeType=bytes[0]===0x89?'image/png':'image/jpeg';
    data.push(bytes,new Uint8Array(-bytes.length&3));size+=bytes.length+(-bytes.length&3);
  }
  doc.buffers[0].byteLength=size;
  let text=new TextEncoder().encode(JSON.stringify(doc));
  const room=text.length+(-text.length&3),out=new Uint8Array(28+room+size),to=new DataView(out.buffer);
  out.fill(32,20,20+room);out.set(text,20);
  [0x46546c67,2,out.length,room,0x4e4f534a].forEach((v,i)=>to.setUint32(4*i,v,true));
  to.setUint32(20+room,size,true);to.setUint32(24+room,0x4e4942,true);
  let at=28+room;
  for(const part of data){out.set(part,at);at+=part.length;}
  return out;
}
