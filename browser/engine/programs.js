// WebGL 2 programs. All material/light values are linear. The colour buffer
// is sRGB encoded once, after fog and lighting. Shadow depths stay linear.
export const vertex=`#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec3 color;
layout(location=3) in vec2 uv;
layout(location=4) in mat4 instance;
layout(location=8) in vec3 tint;
uniform mat4 model, camera, lightSpace;
uniform bool batched;
out vec3 worldPosition, surfaceNormal, pigment;
out vec4 shadowCoord;
out vec2 texcoord;
void main(){
  mat4 object=batched?model*instance:model;
  vec4 v=object*vec4(position,1.);
  worldPosition=v.xyz;
  vec3 a=object[0].xyz,b=object[1].xyz,c=object[2].xyz;
  vec3 n=mat3(cross(b,c),cross(c,a),cross(a,b))*normal;
  surfaceNormal=n*inversesqrt(max(1e-18,dot(n,n)));
  pigment=batched?color*tint:color;
  texcoord=uv;
  shadowCoord=lightSpace*vec4(v.xyz+surfaceNormal*.015,1.);
  gl_Position=camera*v;
}`;
export const depth=`#version 300 es
precision highp float;
void main(){}
`;
export const fragment=`#version 300 es
precision highp float;
precision highp sampler2DShadow;
in vec3 worldPosition,surfaceNormal,pigment;
in vec4 shadowCoord;
in vec2 texcoord;
out vec4 pixel;
uniform vec3 eye,sky,ground,sun,sunDir,fog,tintBase,emission;
uniform vec2 rangeFog;
uniform float roughness,metallic,glow,opacity,cutoff;
uniform bool textured,lit,receive,rim;
uniform sampler2D albedo;
uniform sampler2DShadow depthMap;
vec3 displayRGB(vec3 x){
  x=clamp(x,0.,1.);
  return mix(12.92*x,1.055*pow(x,vec3(1./2.4))-.055,step(.0031308,x));
}
float visibility(){
  vec3 s=shadowCoord.xyz*.5+.5;
  if(any(lessThanEqual(s,vec3(0.)))||any(greaterThanEqual(s,vec3(1.))))return 1.;
  s.z-=.00048;
  return .25*(textureOffset(depthMap,s,ivec2(-1,0))+textureOffset(depthMap,s,ivec2(1,0))+
              textureOffset(depthMap,s,ivec2(0,-1))+textureOffset(depthMap,s,ivec2(0,1)));
}
void main(){
  vec4 texel=textured?texture(albedo,texcoord):vec4(1.);
  if(texel.a<cutoff)discard;
  vec3 base=tintBase*pigment*texel.rgb;
  vec3 col=base,n=normalize(surfaceNormal);
  if(!gl_FrontFacing)n=-n;
  vec3 toEye=normalize(eye-worldPosition);
  float alpha=texel.a*opacity;
  if(lit){
    float ndl=max(dot(n,sunDir),0.);
    float shade=receive && ndl>0.?visibility():1.;
    vec3 bounce=mix(ground,sky,.5+.5*n.y);
    col=base*(bounce+sun*(ndl*shade))*.31830989;
    // Normalized dielectric lobe for painted metal and lacquer.
    float gloss=1.-roughness;
    float spec=pow(max(0.,dot(n,normalize(toEye+sunDir))),mix(5.,98.,gloss));
    col=mix(col,col*(.58+.42*gloss),metallic);
    col+=sun*shade*ndl*spec*gloss*mix(vec3(.16),base,metallic);
  }
  col+=emission+glow*texel.rgb;
  if(rim)alpha*=.065+.92*pow(1.-clamp(dot(n,toEye),0.,1.),2.);
  float mist=smoothstep(rangeFog.x,rangeFog.y,1./gl_FragCoord.w);
  pixel=vec4(mix(displayRGB(col),displayRGB(fog),mist),alpha);
}`;
