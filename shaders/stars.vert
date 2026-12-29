#version 410 core
layout(location=0) in vec4 star;
uniform sampler2D clouds;
uniform mat3 basis;
uniform float distanceToCore,time,weight;
uniform vec2 resolution;
out vec3 tint;
out float size;
void main() {
    vec3 p=star.xyz;
    float r2=dot(p.xz,p.xz);
    float angle=20.*time*inversesqrt(25.+r2);
    p.xz=mat2(cos(angle),sin(angle),-sin(angle),cos(angle))*p.xz;
    p.y*=cos(angle);
    vec3 rel=transpose(basis)*p;
    float z=distanceToCore-rel.z;
    gl_Position=vec4(rel.xy*vec2(resolution.y/resolution.x,1.)/.4452286853,0.,z);
    float lum=pow(star.w,32.);
    float classId=fract(star.w*4382.47);
    vec3 rgb=mix(vec3(.33,.65,1.),vec3(1.,.74,.54),classId);
    rgb=mix(rgb,vec3(1.,.74,.41),exp(-.0015*r2));
    float a=textureLod(clouds,star.xz/256.+.5,0.).a;
    float opacity=exp(-a*2.7*(1.-smoothstep(-1.,1.,star.y*sign(basis[2].y))));
    float magnification=clamp(175./max(1.,z),.6,8.);
    size=(2.+2.8*lum+24.*pow(lum,11.))*resolution.y/900.*sqrt(magnification);
    gl_PointSize=clamp(size,1.,45.);
    tint=rgb*weight*opacity*(.081+.76*lum+.12*classId)*magnification;
}
