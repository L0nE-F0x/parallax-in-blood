#version 410 core
// Grass on the meadow, the tufts of the browser player.
layout(location=0) in vec3 blade;
layout(location=1) in vec4 tuft;
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect,lens;
uniform vec4 look[24];
out vec3 at,paint;
uniform int landOn;
#define GROUND_MAP
#define MAP_THERE landOn!=0
#include look.glsl map grass
void main() {
    at=grassAt(blade,tuft,paint);
    vec3 p=(at+vec3(0.,1.,0.)-eye)*basis;
    // A tuft that does not grow is a point. Choosing w here breaks the colours on some drivers.
    gl_Position=vec4(p.x/(aspect*lens),p.y/lens,p.z*1.00002-.20,p.z);
}
