#version 410 core
// One quad of a water surface for each instance, see play/pool_mesh.blood.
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
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect,lens;
out vec4 place,flow;
out vec2 slope;
flat out vec4 tint;
void main() {
    int i=gl_VertexID;
    place=i==0?p0:i==1?p1:i==2?p2:p3;
    flow=i==0?f0:i==1?f1:i==2?f2:f3;
    slope=i==0?s01.xy:i==1?s01.zw:i==2?s23.xy:s23.zw;
    tint=ink;
    vec3 p=(place.xyz+vec3(0.,1.,0.)-eye)*basis;
    gl_Position=vec4(p.x/(aspect*lens),p.y/lens,p.z*1.00002-.20,p.z);
}
