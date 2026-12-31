// Scenery, ground, water and sky of a large world for both hosts. The desktop
// and the browser compile this one file with their own #version line and a
// STAGE_ define. The light is that of every game, see look.glsl. Keep it inside
// GLSL ES 3.00.
#ifdef WEB
// Match the game block in browser/play/programs.js. The stand-alone
// viewer supplies an empty list of lights in the same block.
layout(std140) uniform Frame{mat4 camera,sunSpace;vec4 look[24];vec4 shining[48];vec4 shiningCount;};
#define LIGHT shining
#define LIGHTS int(shiningCount.x)
#ifndef CLASSIC
#define PX_SHADES
#endif
#else
#define PX_SHADES       // see look.glsl
uniform mat4 camera;    // applied after subtracting the eye
uniform vec4 look[24];
#endif
uniform vec3 eye;       // where the host draws it, so its floor is at land.w

#if defined(STAGE_OBJECT_VERT) || defined(STAGE_DEPTH_VERT) || defined(STAGE_CUT_VERT)
uniform vec4 land;
uniform vec2 gale;      // see wind.glsl. Without strength in the far shadows
#include wind.glsl
#ifdef WEB
uniform mat4 light;
#endif
layout(location=0) in vec3 point;
layout(location=1) in vec3 facing;
layout(location=2) in vec2 uv;
layout(location=3) in vec4 place;   // x, y above the ground, z, height
layout(location=4) in vec4 spin;    // the turn as a quaternion
layout(location=5) in vec2 mood;    // fade, tone and above it what bends, see cull_all in regions/view.blood
out vec3 world,normal;
out vec2 tex;
flat out vec3 mark;                 // fade, tone, height of the foot
vec3 turned(vec3 p) { return p+2.*cross(spin.xyz,cross(spin.xyz,p)+spin.w*p); }
void main() {
    float kind=floor(mood.y*.5);        // 1 a plant of a meadow, 2 and more a tree
    vec3 q=turned(point*place.w);
    if(kind>1.5 && gale.y>0.) {
        float sway=(kind-1.)*.1;
#ifdef STAGE_OBJECT_VERT
        // Far away it is less than a pixel, and stands still.
        sway*=1.-smoothstep(90.,150.,distance(place.xz,eye.xz));
#endif
        q+=sway*swaying(q,place.xyz,place.w,gale);
    }
    world=q+place.xyz+vec3(0.,land.w,0.);
    normal=turned(facing);
    tex=uv;
    mark=vec3(mood.x,mood.y-2.*kind,place.y);
#ifdef STAGE_OBJECT_VERT
    // Plants of a meadow bend in the wind and away from the hero, like the
    // grass in look.glsl: the tips most, the feet never.
    float tip=kind==1.?point.y*point.y*place.w:0.;
    world.xz+=bending(place.xz,gale)*tip;
    vec2 push=place.xz-look[11].xz;
    if(look[11].y-place.y<.6) world.xz+=normalize(push+1e-3)*(1.-smoothstep(.25,1.3,length(push)))*.45*tip;
#endif
#ifdef WEB
#ifndef STAGE_OBJECT_VERT
    gl_Position=light*vec4(world,1.);
#else
    gl_Position=camera*vec4(world,1.);
#endif
#else
    gl_Position=camera*vec4(world-eye,1.);
#endif
}
#endif

#if defined(STAGE_DEPTH_FRAG)
void main() {}
#endif

#if defined(STAGE_OBJECT_FRAG) || defined(STAGE_CUT_FRAG)
uniform sampler2D albedoMap;
uniform vec4 tint;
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
#endif

// Leaves throw the shadow of a leaf, not of the card they are painted on.
#if defined(STAGE_CUT_FRAG)
in vec2 tex;
void main() { if(leaf(tex,texture(albedoMap,tex).a*tint.a)<.4) discard; }
#endif

#if defined(STAGE_GROUND_VERT) && defined(HILLS)
// Land with a shape, without a buffer: rings of squares around the eye with
// cells of 2, 4, 8 and 16 m. Each instance is a strip, `hills.z` cells long.
// Towards its edge a ring turns into the next one, so nothing cracks or jumps.
uniform vec4 land;
uniform vec4 hills;     // x and z of the eye, cells in an eighth of a ring's half
#ifdef WEB
uniform mat4 light;
#endif
// As in the part hills of look.glsl, which this stage cannot take in.
uniform highp isampler2D heightMap;
float landLine(ivec2 c){return float(texelFetch(heightMap,(c+32)&1023,0).r)*.01;}
// The two triangles of play/terrain.blood.
float landHigh(vec2 p){
  vec2 c=floor(p*.5),f=p*.5-c;
  ivec2 i=ivec2(c);
  float b=landLine(i+ivec2(1,0)),d=landLine(i+ivec2(0,1));
  if(f.x+f.y<=1.){float a=landLine(i);return a+f.x*(b-a)+f.y*(d-a);}
  float e=landLine(i+ivec2(1,1));
  return e+(1.-f.x)*(d-e)+(1.-f.y)*(b-e);
}
out vec2 world;
out vec4 shape;         // height and normal
const ivec2 RING[12]=ivec2[12](ivec2(0,0),ivec2(1,0),ivec2(2,0),ivec2(3,0),ivec2(0,1),ivec2(3,1),
                               ivec2(0,2),ivec2(3,2),ivec2(0,3),ivec2(1,3),ivec2(2,3),ivec2(3,3));
vec2 rise(ivec2 c,int s) { return vec2(landLine(c-ivec2(s,0))-landLine(c+ivec2(s,0)),landLine(c-ivec2(0,s))-landLine(c+ivec2(0,s)))/float(4*s); }
void main() {
    int b=int(hills.z),row=gl_InstanceID,ring=0;
    ivec2 block;
    if(row<16*b) block=ivec2((row/b)&3,row/b>>2);
    else { row-=16*b; ring=1+row/(12*b); row%=12*b; block=RING[row/b]; }
    ivec2 cell=(block-2)*b+ivec2(gl_VertexID>>1,row%b+(gl_VertexID&1));
    // The middle moves in steps of the widest cells, so every ring stays on its grid.
    ivec2 middle=ivec2(floor(hills.xy/32.+.5))*16,at=middle+cell*(1<<ring);
    vec2 away=abs(vec2(at*2)-hills.xy);
    float far=max(away.x,away.y),reach=float((4*b)<<ring)-16.,turn=ring==3?0.:clamp((far-.72*reach)/(.28*reach),0.,1.);
    ivec2 wide=at-(cell&1)*(1<<ring);
    world=mix(vec2(at),vec2(wide),turn)*2.;
    vec2 slope=mix(rise(at,1<<ring),rise(wide,2<<ring),turn);
    float high=landHigh(world);
    // Beyond the squares that are here it is flat, to the horizon.
    float rest=1.-smoothstep(float(b)*24.,float(b)*30.,far);
    if(ring==3 && max(abs(cell.x),abs(cell.y))==2*b) world=hills.xy+(world-hills.xy)*9000./float(32*b);
    shape=vec4(high*rest,normalize(vec3(slope.x*rest,1.,slope.y*rest)));
    vec3 p=vec3(world.x,land.w+shape.x,world.y);
#if defined(WEB) && defined(SHADE)
    gl_Position=light*vec4(p,1.);
#elif defined(WEB)
    gl_Position=camera*vec4(p,1.);
#else
    gl_Position=camera*vec4(p-eye,1.);
#endif
}
#elif defined(STAGE_GROUND_VERT)
uniform vec4 land;
out vec2 world;
void main() {
    vec2 corner=vec2(float(gl_VertexID&1),float(gl_VertexID>>1))*2.-1.;
    world=eye.xz+corner*9000.;
#ifdef WEB
    gl_Position=camera*vec4(world.x,land.w,world.y,1.);
#else
    gl_Position=camera*vec4(corner.x*9000.,land.w-eye.y,corner.y*9000.,1.);
#endif
}
#endif

#if defined(STAGE_SKY_VERT)
uniform mat3 rays;
out vec3 world;
void main() {
    vec2 at=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2))*2.-1.;
    world=rays*vec3(at,1.);
    gl_Position=vec4(at,1.,1.);
}
#endif

#if defined(STAGE_OBJECT_FRAG) || defined(STAGE_GROUND_FRAG) || defined(STAGE_SKY_FRAG) || defined(STAGE_RISE_FRAG)
#define GROUND_MAP
#include look.glsl shade surface open cast land hills soil map sky bed ground
out vec4 color;

// The scenery and the game's own things throw shadows on each other.
float shadowAt(vec3 p,vec3 n) {
    vec3 q=p+vec3(0.,land.w,0.);
    return min(landShade(q,n),castAt(q,n));
}
vec4 finish(vec3 c) {
#ifdef WEB
#ifndef CLASSIC
    // The game's own finish follows, see browser/play/cinema.js.
    if(shiningCount.w>0.) return vec4(c,1.);
#endif
    return vec4(curve(c*EXPOSURE),1.);
#else
    return vec4(c,1.);
#endif
}
#endif

#if defined(STAGE_OBJECT_FRAG)
in vec3 world,normal;
in vec2 tex;
flat in vec3 mark;
uniform sampler2D surfaceMap,glowMap,reliefMap;
uniform vec4 gloss;     // roughness, metal and occlusion factors, strength of the relief or 0
uniform vec4 glow;      // its own light, and 1 with a picture of it
// The relief of a material. Its tangents come from the picture on the screen, so
// a model needs none, and mirrored coordinates keep their relief upright.
vec3 bumped(vec3 at,vec2 uv,vec3 N,vec3 detail) {
    vec3 dx=dFdx(at),dy=dFdy(at);
    vec2 u=dFdx(uv),v=dFdy(uv);
    float det=u.x*v.y-u.y*v.x;
    if(abs(det)<1e-13) return N;
    vec3 T=(dx*v.y-dy*u.y)*sign(det);
    T-=N*dot(T,N);
    if(dot(T,T)<1e-18) return N;
    T=normalize(T);
    vec3 B=cross(N,T);
    B*=sign(dot(B,(dy*u.x-dx*v.x)*sign(det)));
    return normalize(mat3(T,B,N)*detail);
}
void main() {
    // Dithered levels of detail share one threshold, so no pixel is empty.
    float grain=speckle(floor(gl_FragCoord.xy));
    if(mark.x>=0.?grain>=mark.x:grain<mark.x+2.) discard;
    vec4 base=texture(albedoMap,tex)*tint;
    if(cut.x>0.) base.a=leaf(tex,base.a);
    if(base.a<.4) discard;
    vec3 at=world-vec3(0.,land.w,0.),V=normalize(EYE-at),N=normalize(normal);
    if(opened(at,gl_FragCoord.xy,!gl_FrontFacing)) discard;
    vec3 maps=texture(surfaceMap,tex).rgb;
    base.rgb*=mix(vec3(.86,.88,.82),vec3(1.12,1.07,1.02),mark.y);
    if(dot(N,V)<0.) N=-N;
    // Light comes through what is cut out of a picture.
    if(CINEMA && cut.x>0.) thin=.8;
    float rough=maps.g*gloss.x;
    if(gloss.w!=0.) {
        vec3 relief=texture(reliefMap,tex).xyz*2.-1.;
        // Relief too fine for a pixel averages to a short normal. It widens
        // the highlight instead of glittering.
        float spread=clamp(1./max(length(relief),.4)-1.03,0.,.5);
        rough=pow(min(pow(rough,4.)+spread*min(gloss.w*gloss.w,1.),1.),.25);
        N=bumped(world,tex,N,vec3(relief.xy*gloss.w,relief.z));
    }
    vec3 shine=glow.rgb;
    if(CINEMA) shine*=1.8;
    if(glow.w>0.) shine*=texture(glowMap,tex).rgb;
    color=finish(hazed(surfaceLight(at,N,V,base.rgb,rough,maps.b*gloss.y,mix(1.,maps.r,gloss.z),mark.z)+shine,at));
}
#endif

#if defined(STAGE_GROUND_FRAG)
in vec2 world;
#ifdef HILLS
in vec4 shape;
#endif
void main() {
#ifdef HILLS
    landY=shape.x;
    landN=normalize(shape.yzw);
#endif
#ifdef SOILS
    soilX=dFdx(world);
    soilY=dFdy(world);
#ifdef HILLS
    soilRise=vec2(dFdx(landY),dFdy(landY));
#endif
#endif
    color=finish(groundLight(world,max(fwidth(world),vec2(1e-4))));
#ifdef BEDS
    // Only a game with hollows pays for a depth of its own.
#ifdef HILLS
    bedHit.y+=bedHit.y<0.?landHigh(bedHit.xz):landY;
#endif
#ifdef WEB
    vec4 s=camera*vec4(bedHit+vec3(0.,land.w,0.),1.);
#else
    vec4 s=camera*vec4(bedHit+vec3(0.,land.w,0.)-eye,1.);
#endif
    gl_FragDepth=clamp(.5*s.z/s.w+.5,0.,1.);
#endif
}
#endif

#if defined(STAGE_RISE_FRAG)
in vec2 world;
// The land throws no shadow into its own hollows.
void main() {
    bedNear(world,0.);
    if(bedDeep(world)>.02) discard;
    color=vec4(0.);
}
#endif

#if defined(STAGE_SKY_FRAG)
in vec3 world;
void main() {
    color=finish(skyView(normalize(world)));
#ifdef WEB
    color.rgb+=(speckle(gl_FragCoord.xy)-.5)/255.;
#endif
}
#endif
