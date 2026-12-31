// GLSL for the play stage. Colours are linear until the last line of each
// fragment shader. The light, the ground and the tone curve are the same text
// the desktop compiles, see shaders/look.glsl.
import {wind,base,shade,surface,open,cast,land,hills,soil,map,sky,bed,ground,pool,grass,blade,air,goal,gate,streak,near,airy} from './light.js';
import {skinVertex} from '../skin/palette.js';
export const LIGHTS=6;
// Lights that objects carry, see shine() in play/lamps.blood: 3 rows each.
export const SHINING=16,LOOK_FLOATS=32+(12+LIGHTS*2)*4;
export const FRAME_FLOATS=LOOK_FLOATS+SHINING*12+4;
// One uniform block holds everything a frame shares.
const frame=`
layout(std140) uniform Frame{mat4 camera,sunSpace;vec4 look[24];vec4 shining[48];vec4 shiningCount;};
#define LIGHT shining
#define LIGHTS int(shiningCount.x)
${base}`;
// LINEAR: the picture still goes through cinema.js, which applies the tone curve.
const finish=`
#ifdef CLASSIC
#define LINEAR false
#else
#define LINEAR (shiningCount.w>0.)
#endif
vec4 finish(vec3 c){return vec4(LINEAR?c:curve(c*EXPOSURE),1.);}`;
// LANDED is there for a game with a large world, whose scenery has shadows of its own.
const lighting=`${shade}
${cast}
#ifdef LANDED
${land}
#endif
float shadowAt(vec3 p,vec3 n){
#ifdef LANDED
  return min(castAt(p,n),landShade(p,n));
#else
  return castAt(p,n);
#endif
}`;

// BEDS is there for a game with streams and ponds below the ground.
const dug=`
#ifdef BEDS
${bed}
#endif
`;

// `bend` moves skinned vertices. Everything else passes through it unchanged.
export const modelVertex=`#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec3 color;
layout(location=3) in vec2 uv;
layout(location=4) in vec4 rowX;
layout(location=5) in vec4 rowY;
layout(location=6) in vec4 rowZ;
layout(location=7) in vec4 tint;   // rgb, and a tag: see veiled in look.glsl
layout(location=8) in vec4 effect; // flash, dissolve, glow, floor height
${frame}${skinVertex}
${wind}
uniform vec2 gale;
uniform float sway; // of this model, 1 as usual and 0 for what is no plant
uniform vec4 root;  // where its foot is in the file, and its height there
uniform bool casting;
#ifdef PX_SPOT_CAST
uniform bool castSpot;
uniform int bearer;
uniform mat4 spotSpace;
#endif
#ifdef PX_LAMP_CAST
uniform mat4 lampSpace;
#endif
out vec3 at,facing,paint,local;
out vec2 coord;
flat out vec4 fx;
flat out float opens;
#ifdef PICK
flat out highp uint row;
#endif
void main(){
#ifdef PICK
  row=uint(gl_InstanceID);
#endif
  vec3 q=position,m=normal;
  bend(q,m);
  vec4 p=vec4(q,1.);
  at=vec3(dot(rowX,p),dot(rowY,p),dot(rowZ,p));
  vec3 a=vec3(rowX.x,rowY.x,rowZ.x),b=vec3(rowX.y,rowY.y,rowZ.y),c=vec3(rowX.z,rowY.z,rowZ.z);
  if(sway>0.&&gale.y>0.){
    vec4 o=vec4(root.xyz,1.);
    vec3 foot=vec3(dot(rowX,o),dot(rowY,o),dot(rowZ,o));
    at+=sway*swaying(at-foot,foot,length(b)*root.w,gale);
  }
  vec3 n=cross(b,c)*m.x+cross(c,a)*m.y+cross(a,b)*m.z;
  facing=n*inversesqrt(max(1e-18,dot(n,n)));
  paint=color*tint.rgb;coord=uv;fx=effect;opens=tint.a;local=q;
  gl_Position=(casting?sunSpace:camera)*vec4(at,1.);
#ifdef PX_SPOT_CAST
  if(castSpot)gl_Position=gl_InstanceID==bearer?vec4(2.,2.,2.,1.):spotSpace*vec4(at,1.);
#endif
#ifdef PX_LAMP_CAST
  gl_Position=lampSpace*vec4(at,1.);
#endif
}`;
// Leaves and paths are pictures with holes, cut as in shaders/prop.frag. Bit 16 of the mask says
// that the picture can have some.
const holes=`in vec2 coord;
uniform int textureMask;
uniform highp sampler2D albedo;
bool holed(){return (textureMask&16)!=0&&texture(albedo,coord).a<.4;}`;
export const depthFragment=`#version 300 es
precision highp float;
in vec3 local;
flat in vec4 fx;
${holes}
void main(){if(fx.y>.35||holed())discard;}`;
// Keep every visibility discard shared with the replay inspection pass.
const coverage=`
float coverage(vec2 point){
  float burn=0.;
  if(fx.y>0.){
    float n=value(at.xz*7.+at.y*5.)*.6+value(at.yx*13.+at.z*9.)*.4;
    if(n<fx.y)discard;
    burn=smoothstep(fx.y+.16,fx.y,n);
  }
  int tag=int(opens);
  if(tag!=0&&(veiled(tag,point)||opened(at,point,!gl_FrontFacing)))discard;
  return burn;
}`;
const modelNormal=`// Use the deformed triangle and UV derivatives, like shaders/prop.frag.
// UV islands may be mirrored. Degenerate or absent UVs retain the normal.
vec3 bumped(vec3 normal,vec3 detail){
  vec3 dx=dFdx(at),dy=dFdy(at);
  vec2 u=dFdx(coord),v=dFdy(coord);
  float det=u.x*v.y-u.y*v.x;
  if(abs(det)<1e-13)return normal;
  vec3 tangent=(dx*v.y-dy*u.y)*sign(det);
  tangent-=normal*dot(tangent,normal);
  if(dot(tangent,tangent)<1e-18)return normal;
  tangent=normalize(tangent);
  vec3 bitangent=cross(normal,tangent);
  bitangent*=sign(dot(bitangent,(dy*u.x-dx*v.x)*sign(det)));
  vec3 n=mat3(tangent,bitangent,normal)*detail;
  return dot(n,n)<1e-18?normal:normalize(n);
}
vec3 modelNormal(){
  vec3 n=normalize(facing);
  if(!gl_FrontFacing)n=-n;
  if((textureMask&2)==0)return n;
  vec3 detail=texture(detailMap,coord).rgb*2.-1.;
  detail.xy*=mapFactors.x;
  return bumped(n,detail);
}`;
export const modelFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at,facing,paint,local;
flat in vec4 fx;
flat in float opens;
out vec4 pixel;
${frame}${finish}${lighting}${surface}${open}${goal}${coverage}
uniform vec3 base,emission;
uniform vec4 surface; // roughness, metallic, texture glow, unlit
${holes}
uniform highp sampler2D detailMap,surfaceMap,emissionMap;
uniform vec4 mapFactors; // normal scale, packed AO strength, roughness and metal overrides

${modelNormal}
void main(){
  // Derivatives and mip selection must run before per-fragment discard.
  vec3 tex=(textureMask&1)!=0?texture(albedo,coord).rgb:vec3(1.);
  bool cut=holed();
  vec3 c=base*paint*tex,n=modelNormal();
  vec2 finishFactors=surface.xy;
  float cavity=1.;
  if((textureMask&4)!=0){
    vec3 orm=texture(surfaceMap,coord).rgb;
    cavity=mix(1.,orm.r,mapFactors.y);
    finishFactors*=orm.gb;
    if(mapFactors.z>=0.)finishFactors.x=mapFactors.z;
    if(mapFactors.w>=0.)finishFactors.y=mapFactors.w;
  }
  vec3 glow=emission;
  if((textureMask&8)!=0)glow*=texture(emissionMap,coord).rgb;
  if(cut)discard;
  if(CINEMA)glow*=1.8;
  float burn=coverage(gl_FragCoord.xy);
  vec3 color=c;
  if(surface.w<.5)color=surfaceLight(at,n,normalize(EYE-at),c,finishFactors.x,finishFactors.y,cavity,fx.w);
  if((int(opens)&3)==2)color=waitingGoal(color,glow+surface.z*tex*base)+c*fx.z;
  else color+=glow+surface.z*tex*base+c*fx.z;
  color=mix(color,mix(vec3(1.),vec3(1.,.24,.2),.45)*1.25,clamp(fx.x,0.,1.)*.82);
  color+=ACCENT*burn*2.4;
  pixel=finish(hazed(color,at));
}`;

export const pickModelFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
flat in vec4 fx;
flat in float opens;
flat in uint row;
uniform uint firstRow,onlyRow;
uniform vec2 samplePoint;
out uvec4 result;
${frame}${open}${coverage}${holes}
void main(){
  if(holed())discard;
  if(onlyRow!=0u&&row+1u!=onlyRow)discard;
  coverage(samplePoint);
  result=uvec4(1u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

// Replay lighting uses the displayed map, normal maps, clipping and the
// same ground material function, including wake and rain derivatives.
const probe=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
out uvec4 result;
${frame}${cast}`;
export const probeModelFragment=probe+`
in vec3 facing;
flat in vec4 fx;
flat in float opens;
flat in uint row;
uniform uint onlyRow;
uniform vec2 samplePoint;
${holes}
uniform highp sampler2D detailMap;
uniform vec4 mapFactors;
uniform bool unlit;
${modelNormal}${open}${coverage}
void main(){
  vec3 n=modelNormal();
  if(holed())discard;
  if(onlyRow!=0u&&row+1u!=onlyRow)discard;
  coverage(samplePoint);
  result=floatBitsToUint(unlit?vec4(-3.,0.,0.,1.):castPoint(at,n));
}`;
export const probeGrassFragment=probe+`
void main(){result=floatBitsToUint(castPoint(at,vec3(0.,1.,0.)));}`;
export const probeGroundFragment=probe+`
${shade}
vec4 reading;
float shadowAt(vec3 p,vec3 n){reading=castPoint(p,n);return reading.w;}
${ground}
void main(){
  groundLight(at.xz,max(fwidth(at.xz),vec2(1e-4)));
  result=floatBitsToUint(reading);
}`;
export const probeCasterFragment=`#version 300 es
precision highp float;
precision highp int;
flat in vec4 fx;
flat in uint row;
uniform uint firstRow;
out uvec4 result;
${holes}
void main(){
  if(fx.y>.35||holed())discard;
  result=uvec4(1u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

export const pickSceneryFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 world;
in vec2 tex;
flat in vec3 mark;
flat in uint row;
uniform uint firstRow;
uniform vec2 samplePoint;
uniform highp sampler2D albedoMap;
uniform vec4 tint,land;
uniform vec4 cut;       // 1 for a picture with holes, 1 / the sharpness at a slant
uniform vec4 cover[3];  // factors for the alpha of its smaller copies
// The copy a picture is read from decides the factor, see coverage() in
// regions/simplify.blood.
float leaf(vec2 uv,float alpha) {
    vec2 size=vec2(textureSize(albedoMap,0)),u=dFdx(uv)*size,v=dFdy(uv)*size;
    float a=dot(u,u),b=dot(v,v);
    float level=clamp(.5*log2(max(max(min(a,b),max(a,b)*cut.y*cut.y),1e-9)),0.,10.99);
    int i=int(level);
    return alpha*mix(cover[i>>2][i&3],cover[(i+1)>>2][(i+1)&3],fract(level));
}
out uvec4 result;
${frame}${open}
void main(){
  float alpha=texture(albedoMap,tex).a*tint.a;
  if(cut.x>0.)alpha=leaf(tex,alpha);
  float grain=speckle(floor(samplePoint));
  if(mark.x>=0.?grain>=mark.x:grain<mark.x+2.)discard;
  if(alpha<.4||opened(world-vec3(0.,land.w,0.),samplePoint,!gl_FrontFacing))discard;
  result=uvec4(4u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

export const groundVertex=`#version 300 es
${frame}
out vec3 at;
void main(){
  vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  at=vec3(FOCUS.x+q.x*REACH,0.,FOCUS.z+q.y*REACH);
  gl_Position=camera*vec4(at,1.);
}`;
export const groundFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
out vec4 pixel;
${frame}${finish}${lighting}${dug}${soil}${ground}
void main(){
#ifdef SOILS
  soilX=dFdx(at.xz);soilY=dFdy(at.xz);
#endif
  pixel=finish(groundLight(at.xz,max(fwidth(at.xz),vec2(1e-4))));
#ifdef BEDS
  vec4 s=camera*vec4(bedHit,1.);
  gl_FragDepth=clamp(.5*s.z/s.w+.5,0.,1.);
#endif
}`;

// Water of the basins, one quad for each instance. See play/pool_mesh.blood.
export const poolVertex=`#version 300 es
layout(location=0) in vec4 p0;
layout(location=1) in vec4 f0;
layout(location=2) in vec4 p1;
layout(location=3) in vec4 f1;
layout(location=4) in vec4 p2;
layout(location=5) in vec4 f2;
layout(location=6) in vec4 p3;
layout(location=7) in vec4 f3;
layout(location=8) in vec4 s01;
layout(location=9) in vec4 s23;
layout(location=10) in vec4 ink;
${frame}
out vec4 place,flow;
out vec2 slope;
flat out vec4 tint;
void main(){
  int i=gl_VertexID;
  place=i==0?p0:i==1?p1:i==2?p2:p3;
  flow=i==0?f0:i==1?f1:i==2?f2:f3;
  slope=i==0?s01.xy:i==1?s01.zw:i==2?s23.xy:s23.zw;
  tint=ink;
  gl_Position=camera*vec4(place.xyz,1.);
}`;
export const poolFragment=`#version 300 es
precision highp float;
precision highp int;
in vec4 place,flow;
in vec2 slope;
flat in vec4 tint;
out vec4 pixel;
${frame}${finish}${lighting}
#ifdef LANDED
uniform int landOn;
#define LAND_UNDER(p) (landOn>1?landHigh(p):0.)
${hills}
#endif
${dug}${ground}${pool}
void main(){
  vec3 w=fwidth(place.xyz);
  vec4 c=poolLight(place.xyz,max(vec2(max(w.x,w.z),flow.w<-.5?w.y:0.),vec2(1e-4)),place.w,flow.xy,flow.z,flow.w,tint,slope);
  pixel=vec4(finish(c.rgb).rgb*c.a,c.a);
}`;

export const skyVertex=`#version 300 es
uniform mat3 rays; // right, up and back scaled by the field of view
out vec3 ray;
void main(){
  vec2 q=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
  ray=rays*vec3(q,-1.);
  gl_Position=vec4(q,1.,1.);
}`;
export const skyFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 ray;
out vec4 pixel;
${frame}${finish}
${cast}${sky}
void main(){pixel=finish(skyView(normalize(ray)))+vec4(vec3((speckle(gl_FragCoord.xy)-.5)/255.),0.);}`;

export const spriteVertex=`#version 300 es
layout(location=0) in vec4 place; // xyz, size
layout(location=1) in vec4 ink;   // rgb, alpha
layout(location=2) in vec4 form;  // rotation, shape, additive, mode
${frame}
#ifdef LANDED
uniform int landOn;
${hills}
#endif
uniform mat3 basis;
out vec2 q;
out vec3 at;
flat out vec4 color;
flat out vec2 kind;
flat out vec3 anchor;
void main(){
  q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  float c=cos(form.x),s=sin(form.x);
  vec2 r=vec2(q.x*c-q.y*s,q.x*s+q.y*c)*place.w;
  if(form.w<.5)at=place.xyz+basis[0]*r.x+basis[1]*r.y;
  else if(form.w<1.5){
    at=place.xyz+vec3(r.x,0.,-r.y);
#ifdef LANDED
    if(landOn>1)at.y+=landHigh(at.xz)-landHigh(place.xz);
#endif
  }
  else at=place.xyz+basis[0]*q.x*place.w+vec3(0.,(q.y+1.)*form.x,0.);
  color=ink;kind=form.yz;
  anchor=place.xyz;
  gl_Position=camera*vec4(at,1.);
  // Lights, rings and smoke are flat pictures. They take the depth of their near
  // side, or the ground would cut them off in a straight line. shaders/spark.vert does the same.
  int k=int(form.y+.5);
  if(form.w<.5&&(k==0||k==2||k==4||k==5)){
    vec3 back=look[0].xyz-at;float far=length(back);
    vec4 front=camera*vec4(at+back*min(place.w,max(0.,far-.25))/far,1.);
    gl_Position.z=front.z/front.w*gl_Position.w;
  }
}`;
export const spriteFragment=`#version 300 es
precision highp float;
precision highp int;
in vec2 q;
in vec3 at;
flat in vec4 color;
flat in vec2 kind;
flat in vec3 anchor;
out vec4 pixel;
${frame}${finish}${gate}${streak}
void main(){
  float r=length(q),a=0.;int k=int(kind.x+.5);
  if(k==12){
    vec4 sparkInk=amberStreak(q,color.rgb);
    a=sparkInk.a*color.a*(1.-mist(at));
    pixel=vec4(finish(sparkInk.rgb).rgb*a,a);
    return;
  }
  if(k==10||k==11){
    vec4 badge=gateMark(q,k==11);
    if(k==11)badge.a*=lockVisibility(anchor);
    pixel=vec4(finish(badge.rgb).rgb*badge.a,badge.a);return;
  }
  if(k==13){
    float noise=value(q*2.6+at.xz)-.5;
    float tuft=1.-smoothstep(.25,1.,r+.5*noise);
    // Web sprites intersect the floor at Y=0. Dissolve their lower rim
    // before depth testing would slice off the whole puff.
    a=.86*tuft*(1.-smoothstep(.82,.99,r))*smoothstep(.0,.17,at.y);
  }
  else if(k==0)a=pow(max(0.,1.-r),2.2);
  else if(k==1)a=1.-smoothstep(.8,1.,r);
  else if(k==2)a=(1.-smoothstep(.0,.1,abs(r-.86)))+.16*smoothstep(.2,.86,r)*step(r,.86);
  else if(k==3){float d=abs(q.x)*3.4+abs(q.y);a=1.-smoothstep(.55,1.,d);}
  else if(k==4){vec2 e=abs(q);a=max(0.,1.-r)*(.05/(e.x*e.y*6.+.05));}
  else if(k==5)a=smoothstep(1.,.25,r+.55*(value(q*2.6+at.xz)-.5))*.8;
  else if(k==6)a=step(max(abs(q.x)*1.5,abs(q.y)),.95);
  else if(k==7){float y=q.y*.5+.5;a=pow(max(0.,1.-abs(q.x)),1.5)*(1.-y)*(1.-y);}
  else if(k==8)a=1.-smoothstep(.1,1.,r);
  else{float t=atan(q.y,q.x);a=(1.-smoothstep(.02,.07,abs(r-.9)))*step(.32,fract(t*1.9098593))+(1.-smoothstep(.015,.05,abs(r-.74)))*.7;}
  a*=color.a*(1.-mist(at));
  if(a<.004)discard;
  vec3 c=color.rgb*EXPOSURE;
  // Keep bright ink bright, but never let a glow clip to flat white.
  c=c/(1.+max(0.,max(c.r,max(c.g,c.b))-1.)*.6);
  c=LINEAR?c/EXPOSURE:mix(12.92*c,1.055*pow(max(c,vec3(0.)),vec3(1./2.4))-.055,step(.0031308,c));
  pixel=vec4(c*a,a*(1.-kind.y));
}`;

export const grassVertex=`#version 300 es
layout(location=0) in vec3 blade;
layout(location=1) in vec4 tuft;
${frame}
#ifdef LANDED
#define GROUND_MAP
#define MAP_THERE land.z>0.
uniform int landOn;
#define HERO_UP (landOn>1?HERO.y-landHigh(HERO.xz):HERO.y)
#define LEAN(p) (landOn>1?landLean(p):0.)
${hills}
#endif
${soil}
#ifdef LANDED
${map}
#endif
${dug}${grass}
out vec3 at,paint;
void main(){
  at=grassAt(blade,tuft,paint);
#ifdef LANDED
  if(landOn>1)at.y+=landHigh(at.xz);
#endif
  gl_Position=camera*vec4(at,1.); // a tuft that does not grow is a point
}`;
export const grassFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at,paint;
out vec4 pixel;
${frame}${finish}${lighting}${blade}
// The mark tells the part near of look.glsl to leave a blade out.
void main(){pixel=finish(grassLight(at,paint));if(LINEAR)pixel.a=.5;}`;
export const airVertex=`#version 300 es
layout(location=0) in vec4 seed;
${frame}
#ifdef LANDED
uniform int landOn;
${hills}
#define LIFT(p) if(landOn>1)p.y+=landHigh(p.xz)
#else
#define LIFT(p)
#endif
${air}
uniform mat3 basis;
uniform vec4 weather,ink;
out vec2 q;
flat out vec4 color;
flat out int drop;
void main(){
  drop=RAIN>0.?1:0;
  if(drop==1){vec3 s=streak(basis[0],q,color);LIFT(s);gl_Position=camera*vec4(s,1.);return;}
  q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  float seen;vec4 p=moteAt(seed,weather,seen);LIFT(p);
  color=vec4(ink.rgb,ink.a*seen);
  gl_Position=camera*vec4(p.xyz+(basis[0]*q.x+basis[1]*q.y)*p.w,1.);
}`;
export const airFragment=`#version 300 es
precision highp float;
precision highp int;
in vec2 q;
flat in vec4 color;
flat in int drop;
out vec4 pixel;
${frame}${finish}
// The colours are those of the screen. LINEAR needs the light that looks alike, as shaders/air.frag.
void main(){
  if(drop==1){
    float fade=color.a*(1.-q.x*q.x)*(1.-q.y*q.y);
    pixel=vec4((LINEAR?pow(color.rgb,vec3(2.2))/EXPOSURE:color.rgb)*fade,fade);
    return;
  }
  float a=pow(max(0.,1.-length(q)),1.6)*color.a;
  pixel=vec4(LINEAR?pow(color.rgb*a,vec3(2.2))/EXPOSURE:color.rgb*a,a*.25);
}`;
export const lampVertex=modelVertex.replace('\n','\n#define PX_LAMP_CAST\n');

// The two whole-screen steps of cinema.js.
export const wholeVertex=`#version 300 es
out vec2 uv;
void main(){
  vec2 q=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
  uv=q*.5+.5;
  gl_Position=vec4(q,0.,1.);
}`;
const whole=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
in vec2 uv;
uniform sampler2D image,sceneDepth;
uniform vec2 span; // metres ahead are span.x/(span.y-depth)
#define AHEAD(d) (span.x/max(1e-6,span.y-(d)))
#define FLOOR_Y 0.
${frame}`;
export const nearFragment=whole+`
#ifdef QUICK
#define NEAR_TAPS 5
#define NEAR_SHUT .576
#define NEAR_STEPS 12
#endif
#define eye EYE
uniform mat3 basis;
uniform float aspect,lens;
uniform int landOn;
layout(location=0) out vec4 nearInk;
layout(location=1) out vec4 blazeInk;
${lighting}
${near}
void main(){nearLight(nearInk,blazeInk);}`;
export const finalFragment=whole+`
uniform sampler2D nearLight,blaze;
out vec4 pixel;
${airy}
void main(){
  vec3 c=aired(textureLod(image,uv,0.).rgb,uv);
  float grain=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.005837))));
  pixel=vec4(curve(c*EXPOSURE)+(grain-.5)*.004,1.);
}`;
