// GPU skinning for any WebGL 2 host. Joint matrices live in one RGBA32F
// texture: a row per object, three texels per joint. Attributes 9 to 11 are
// taken: joints, weights and the object's row. Row -1 leaves a mesh as it is,
// so one program draws characters and everything else.

import {SHEET} from './cast.js';

export const skinVertex=`
layout(location=9) in vec4 bones;
layout(location=10) in vec4 weights;
layout(location=11) in float actor;
uniform highp sampler2D joints;
void bend(inout vec3 p,inout vec3 n){
  if(actor<-.5)return;
  vec4 a=vec4(0.),b=vec4(0.),c=vec4(0.);
  // Somebody in a crowd mixes two rows of a sheet while its gait changes.
  int code=int(actor+.5),row=code&4095,older=(row&~255)+((code>>12)&255);
  float left=float(code>>20)/16.;
  for(int k=0;k<4;k++){
    float w=weights[k];
    if(w<=0.)continue;
    int x=int(bones[k]+.5)*3;
    float v=w*(1.-left);
    a+=v*texelFetch(joints,ivec2(x,row),0);b+=v*texelFetch(joints,ivec2(x+1,row),0);c+=v*texelFetch(joints,ivec2(x+2,row),0);
    if(left<=0.)continue;
    w*=left;
    a+=w*texelFetch(joints,ivec2(x,older),0);b+=w*texelFetch(joints,ivec2(x+1,older),0);c+=w*texelFetch(joints,ivec2(x+2,older),0);
  }
  vec4 v=vec4(p,1.);
  p=vec3(dot(a,v),dot(b,v),dot(c,v));
  // Rows of the cofactor matrix, which keeps normals right under any scale.
  n=vec3(dot(cross(b.xyz,c.xyz),n),dot(cross(c.xyz,a.xyz),n),dot(cross(a.xyz,b.xyz),n));
  n*=inversesqrt(max(1e-18,dot(n,n)));
}`;

/** Add a part's joints and weights to the bound vertex array. */
export function attach(gl,{bones,weights}){
  const buffer=gl.createBuffer();
  // Let the caller handle allocation failure before an unbound upload raises a second error.
  if(!buffer)return null;
  const data=new Uint8Array(bones.length+weights.byteLength);
  data.set(bones);data.set(new Uint8Array(weights.buffer,weights.byteOffset,weights.byteLength),bones.length);
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
  gl.enableVertexAttribArray(9);gl.vertexAttribPointer(9,4,gl.UNSIGNED_BYTE,false,4,0);
  gl.enableVertexAttribArray(10);gl.vertexAttribPointer(10,4,gl.UNSIGNED_SHORT,true,8,bones.length);
  return buffer;
}
/** Read each instance's row, one float, from the bound buffer. Every mesh the
 * program draws needs it, also one without a skin. Write -1 there. */
export function rows(gl,offset=0,stride=4){
  // A mesh without a skin leaves 9 and 10 off. Their value must still be set
  // once, even to the default: Chrome on NVIDIA drew such meshes black in half
  // of all launches, although the shader never uses it for row -1.
  gl.vertexAttrib4f(9,0,0,0,1);gl.vertexAttrib4f(10,0,0,0,1);
  gl.enableVertexAttribArray(11);gl.vertexAttribPointer(11,1,gl.FLOAT,false,stride,offset);gl.vertexAttribDivisor(11,1);
}

/** The poses of one Cast on the GPU. Make a new one after a lost context. */
export class Palette{
  constructor(gl,unit,cast){
    this.gl=gl;this.unit=unit;this.cast=cast;this.data=new Float32Array(cast.joints*12*cast.limit);this.#make();
  }
  #make(){
    const {gl,cast}=this;
    this.texture=gl.createTexture();
    this.bind();
    this.height=cast.height;this.known=new Set();
    gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA32F,cast.joints*3,this.height);
    for(const key of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,key,gl.NEAREST);
    this.empty=true;
  }
  bind(){this.gl.activeTexture(this.gl.TEXTURE0+this.unit);this.gl.bindTexture(this.gl.TEXTURE_2D,this.texture);}
  /** Upload what changed and leave the texture bound to its unit. */
  update(){
    const {gl,cast}=this;
    this.bind();
    if(!cast.dirty&&!this.empty)return;
    if(cast.height>this.height){this.dispose();this.#make();}
    const n=cast.fill(this.data,cast.joints*12);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    if(n)gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,cast.joints*3,n,gl.RGBA,gl.FLOAT,this.data);
    cast.fillSheets(this.known,cast.joints*12,(row,data)=>gl.texSubImage2D(gl.TEXTURE_2D,0,0,row,cast.joints*3,SHEET,gl.RGBA,gl.FLOAT,data));
    this.empty=false;
  }
  dispose(){this.gl.deleteTexture(this.texture);}
}
