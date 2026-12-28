#version 410 core
layout(location=0) in vec4 system;
uniform mat3 basis;
uniform float distanceToCore, time;
uniform vec2 resolution;
out float hop;
void main(){
    vec3 p=system.xyz;
    float angle=20.*time*inversesqrt(25.+dot(p.xz,p.xz));
    p.xz=mat2(cos(angle),sin(angle),-sin(angle),cos(angle))*p.xz;
    p.y*=cos(angle);
    vec3 rel=transpose(basis)*p;
    gl_Position=vec4(rel.xy*vec2(resolution.y/resolution.x,1.)/.4452286853,0.,distanceToCore-rel.z);
    gl_PointSize=system.w==0. ? 22. : 6.;
    hop=system.w;
}
