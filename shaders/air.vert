#version 410 core
// Motes, fireflies and snow, the same ones as in the browser player.
layout(location=0) in vec4 seed;
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect,lens;
uniform vec4 look[24],weather[2];
out vec2 q;
flat out vec4 ink;
flat out int drop;
uniform int landOn;
#include look.glsl hills air
void main() {
    drop=RAIN>0.?1:0;
    if(drop==1){
        vec3 at=streak(basis[0],q,ink);
        if(landOn>1) at.y+=landHigh(at.xz);
        vec3 p=(at+vec3(0.,1.,0.)-eye)*basis;
        gl_Position=vec4(p.x/(aspect*lens),p.y/lens,p.z*1.00002-.20,p.z);
        return;
    }
    q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
    float seen;
    vec4 m=moteAt(seed,weather[0],seen);
    if(landOn>1) m.y+=landHigh(m.xz);
    ink=vec4(weather[1].rgb,weather[1].a*seen);
    vec3 p=(m.xyz+vec3(0.,1.,0.)-eye)*basis+vec3(q*m.w,0.);
    gl_Position=vec4(p.x/(aspect*lens),p.y/lens,p.z*1.00002-.20,p.z);
}
