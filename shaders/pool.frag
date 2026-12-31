#version 410 core
// The water of a basin, over whatever was drawn before it.
uniform vec4 look[24];
in vec4 place,flow;
in vec2 slope;
flat in vec4 tint;
out vec4 color;
#define PX_SPOT
#define BEDS
#define PX_SHADES
uniform int landOn;
#define LAND_UNDER(p) (landOn>1?landHigh(p):0.)
#include look.glsl shade cast hills soil bed ground pool
float shadowAt(vec3 p,vec3 n) { return castAt(p+vec3(0.,1.,0.),n); }
void main() {
    vec3 w=fwidth(place.xyz);
    vec4 c=poolLight(place.xyz,max(vec2(max(w.x,w.z),flow.w<-.5?w.y:0.),vec2(1e-4)),place.w,flow.xy,flow.z,flow.w,tint,slope);
    color=vec4(c.rgb*c.a,c.a);
}
