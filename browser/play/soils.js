// The creator's own pictures on the ground, see play/soils.blood and the part
// soil of shaders/look.glsl. Each is the material of a model that is already
// here, copied into a layer of three arrays: colour, relief and matter.
const LAYERS=4,ROW=8,SIDES=[2048,1024,512];

// Rows of px_soils with the materials they name, or null for a level without.
export function soilList(rows,slots){
  const list=[];
  for(let i=0;i<rows.length;i+=ROW){
    const [layer,slot,tiles,strength,r,g,b,vary]=rows.subarray(i,i+ROW),m=slots.get(slot)?.parts[0]?.material;
    if(m?.map)list.push({layer,tiles,strength,tint:[r,g,b],vary,m});
  }
  return list.length?list:null;
}
// What both kinds of stage need: `table` for the shader and `sheets`, for each
// array its side and the pictures of its layers.
export function soilPlan(list,tier){
  const table=new Float32Array(LAYERS*ROW),pictures=[[],[],[]];
  for(const [i,{layer,tiles,strength,tint,vary,m}] of list.entries()){
    const relief=tier<2&&m.normalMap?.map,matter=tier<2&&m.surfaceMap?.map;
    pictures[0][i]=m.map;pictures[1][i]=relief||null;pictures[2][i]=matter||null;
    table.set([tiles,strength,relief?1:0,(matter?1:0)+(vary?2:0),tint[0]*m.color[0],tint[1]*m.color[1],tint[2]*m.color[2],i],layer*ROW);
  }
  return {table,sheets:pictures.map((images,k)=>{
    const most=k?Math.min(1024,SIDES[tier]):SIDES[tier];
    let side=1;
    for(const p of images)if(p)while(side<most&&side<Math.max(p.width,p.height))side*=2;
    return {side,images,plain:k>0};
  })};
}
export const levelsOf=side=>1+Math.floor(Math.log2(side));

// For WebGL 2. `texture` gives the picture that the stage has uploaded.
export class SoilMaps{
  constructor(gl,list,tier,texture,aniso,filter){
    this.gl=gl;this.tier=tier;
    const {table,sheets}=soilPlan(list,tier),T=gl.TEXTURE_2D_ARRAY,frames=[gl.createFramebuffer(),gl.createFramebuffer()];
    this.table=table;
    const before=gl.getParameter(gl.FRAMEBUFFER_BINDING);
    gl.disable(gl.SCISSOR_TEST);gl.activeTexture(gl.TEXTURE0);
    this.maps=sheets.map(({side,images,plain})=>{
      const id=gl.createTexture();
      gl.bindTexture(T,id);
      gl.texStorage3D(T,levelsOf(side),plain?gl.RGBA8:gl.SRGB8_ALPHA8,side,side,list.length);
      for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.REPEAT],[gl.TEXTURE_WRAP_T,gl.REPEAT]])gl.texParameteri(T,k,v);
      if(aniso)gl.texParameterf(T,aniso.TEXTURE_MAX_ANISOTROPY_EXT,filter);
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER,frames[0]);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,frames[1]);
      for(const [i,image] of images.entries()){
        const from=image&&texture(image,plain);
        if(!from)continue;
        // From the level that is just larger, so that nothing flickers.
        let level=0;
        while(Math.min(image.width,image.height)>>level+1>=side)level++;
        gl.framebufferTexture2D(gl.READ_FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,from,level);
        gl.framebufferTextureLayer(gl.DRAW_FRAMEBUFFER,gl.COLOR_ATTACHMENT0,id,0,i);
        gl.blitFramebuffer(0,0,Math.max(1,image.width>>level),Math.max(1,image.height>>level),0,0,side,side,gl.COLOR_BUFFER_BIT,gl.LINEAR);
      }
      gl.generateMipmap(T);
      return id;
    });
    for(const f of frames)gl.deleteFramebuffer(f);
    gl.bindFramebuffer(gl.FRAMEBUFFER,before);
  }
  // Nothing else uses arrays of colour, so these units stay as they are.
  bind(){
    const gl=this.gl;
    for(const [i,unit] of UNITS.entries()){gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D_ARRAY,this.maps[i]);}
    gl.activeTexture(gl.TEXTURE0);
  }
  dispose(){for(const id of this.maps)this.gl.deleteTexture(id);}
}
const UNITS=[7,14,15],NONE=new Float32Array(LAYERS*ROW);
// Once for a program that takes the pictures.
export function soilUnits(gl,u){for(const [i,name] of ['soilColour','soilRelief','soilMatter'].entries())if(u[name])gl.uniform1i(u[name],UNITS[i]);}
// Before each draw with it. Without `maps` the ground is the usual one.
export function soilRows(gl,u,maps){if(u['soils[0]'])gl.uniform4fv(u['soils[0]'],maps?.table??NONE);}
