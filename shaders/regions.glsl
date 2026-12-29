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
#else
uniform mat4 camera;    // applied after subtracting the eye
uniform vec4 look[24];
#endif
uniform vec3 eye;       // where the host draws it, so its floor is at land.w

#if defined(STAGE_OBJECT_VERT) || defined(STAGE_DEPTH_VERT)
uniform vec4 land;
#ifdef WEB
uniform mat4 light;
#endif
layout(location=0) in vec3 point;
layout(location=1) in vec3 facing;
layout(location=2) in vec2 uv;
layout(location=3) in vec4 place;   // x, y above the ground, z, height
layout(location=4) in vec4 spin;    // the turn as a quaternion
layout(location=5) in vec2 mood;    // fade, tone
out vec3 world,normal;
out vec2 tex;
flat out vec3 mark;                 // fade, tone, height of the foot
vec3 turned(vec3 p) { return p+2.*cross(spin.xyz,cross(spin.xyz,p)+spin.w*p); }
void main() {
    world=turned(point*place.w)+place.xyz+vec3(0.,land.w,0.);
    normal=turned(facing);
    tex=uv;
    mark=vec3(mood,place.y);
#ifdef WEB
#ifdef STAGE_DEPTH_VERT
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

#if defined(STAGE_GROUND_VERT)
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

#if defined(STAGE_OBJECT_FRAG) || defined(STAGE_GROUND_FRAG) || defined(STAGE_SKY_FRAG)
#define GROUND_MAP
#include look.glsl shade surface open cast land map sky ground
out vec4 color;

// The scenery and the game's own things throw shadows on each other.
float shadowAt(vec3 p,vec3 n) {
    vec3 q=p+vec3(0.,land.w,0.);
    return min(landShade(q,n),castAt(q,n));
}
vec4 finish(vec3 c) {
#ifdef WEB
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
uniform sampler2D albedoMap,surfaceMap;
uniform vec4 tint;
uniform vec4 gloss;     // roughness, metal and occlusion factors
void main() {
    // Dithered levels of detail share one threshold, so no pixel is empty.
    float grain=speckle(floor(gl_FragCoord.xy));
    if(mark.x>=0.?grain>=mark.x:grain<mark.x+2.) discard;
    vec4 base=texture(albedoMap,tex)*tint;
    if(base.a<.4) discard;
    vec3 at=world-vec3(0.,land.w,0.),V=normalize(EYE-at),N=normalize(normal);
    if(opened(at,gl_FragCoord.xy,!gl_FrontFacing)) discard;
    vec3 maps=texture(surfaceMap,tex).rgb;
    base.rgb*=mix(vec3(.86,.88,.82),vec3(1.12,1.07,1.02),mark.y);
    if(dot(N,V)<0.) N=-N;
    color=finish(hazed(surfaceLight(at,N,V,base.rgb,maps.g*gloss.x,maps.b*gloss.y,mix(1.,maps.r,gloss.z),mark.z),at));
}
#endif

#if defined(STAGE_GROUND_FRAG)
in vec2 world;
void main() { color=finish(groundLight(world,max(fwidth(world),vec2(1e-4)))); }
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
