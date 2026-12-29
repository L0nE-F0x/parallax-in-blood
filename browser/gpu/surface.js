// Some drivers accept a device, shader and every submission but leave the
// browser a black surface. Check one known colour through the canvas path
// before taking ownership of the caller's canvas. Never read a game frame.
export function checkSurface(canvas,device,format){
  const make=()=>{
    const c=canvas.ownerDocument?.createElement('canvas')??new OffscreenCanvas(2,2);
    c.width=c.height=2;
    return c;
  };
  const sample=make(),context=sample.getContext('webgpu'),read=make().getContext('2d',{willReadFrequently:true});
  if(!context||!read)throw new Error('WebGPU canvas check unavailable');
  try{
    context.configure({device,format,alphaMode:'opaque'});
    const commands=device.createCommandEncoder(),view=context.getCurrentTexture().createView();
    commands.beginRenderPass({colorAttachments:[
      {view,clearValue:[0,1,0,1],loadOp:'clear',storeOp:'store'}
    ]}).end();
    device.queue.submit([commands.finish()]);
    read.drawImage(sample,0,0);
    const [r,g,b,a]=read.getImageData(0,0,1,1).data;
    if(a<128||g<128||g<Math.max(r,b)+64)throw new Error('WebGPU canvas failed the colour check');
  }finally{context.unconfigure();}
}

// A compositor can fail to import the WebGPU swapchain yet accept a bitmap
// transferred from a separate offscreen surface on the same device. No pixel
// buffer is mapped by the application. The destination consumes the bitmap.
function bitmapSurface(canvas,device,format){
  const surface=new OffscreenCanvas(canvas.width,canvas.height);
  const context=surface.getContext('webgpu');
  const output=canvas.getContext('bitmaprenderer',{alpha:false});
  if(!context||!output)throw Error('WebGPU bitmap transfer is unavailable.');
  context.configure({device,format,alphaMode:'opaque'});
  return {
    presentation:'bitmap',
    getCurrentTexture(){
      if(surface.width!==canvas.width)surface.width=canvas.width;
      if(surface.height!==canvas.height)surface.height=canvas.height;
      return context.getCurrentTexture();
    },
    present(){
      const image=surface.transferToImageBitmap();
      try{output.transferFromImageBitmap(image);}finally{image.close();}
    },
    unconfigure(){context.unconfigure();output.transferFromImageBitmap(null);}
  };
}

export function playSurface(canvas,device,format){
  try{checkSurface(canvas,device,format);}
  catch(direct){
    if(typeof OffscreenCanvas==='undefined'||!canvas.ownerDocument)throw direct;
    const make=()=>{const c=canvas.ownerDocument.createElement('canvas');c.width=c.height=2;return c;};
    const sample=make(),probe=bitmapSurface(sample,device,format);
    try{
      const encoder=device.createCommandEncoder();
      encoder.beginRenderPass({colorAttachments:[{view:probe.getCurrentTexture().createView(),
        clearValue:[0,1,0,1],loadOp:'clear',storeOp:'store'}]}).end();
      device.queue.submit([encoder.finish()]);probe.present();
      const read=make().getContext('2d',{willReadFrequently:true});
      read.drawImage(sample,0,0);
      const [r,g,b,a]=read.getImageData(0,0,1,1).data;
      if(a<128||g<128||g<Math.max(r,b)+64)throw Error('WebGPU canvas and bitmap failed the colour check.');
    }finally{probe.unconfigure();}
    return bitmapSurface(canvas,device,format);
  }
  const context=canvas.getContext('webgpu');
  if(!context)throw Error('WebGPU canvas unavailable.');
  context.configure({device,format,alphaMode:'opaque'});
  return context;
}
