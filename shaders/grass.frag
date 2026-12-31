#version 410 core
uniform vec4 look[24];
in vec3 at,paint;
out vec4 color;
#define PX_SPOT
#define PX_SHADES
#include look.glsl shade cast blade
float shadowAt(vec3 p,vec3 n) { return castAt(p+vec3(0.,1.,0.),n); }
void main() { color=vec4(grassLight(at,paint),.5); }
