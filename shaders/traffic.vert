#version 410 core
layout(location=0) in vec4 site;
layout(location=1) in vec4 velocity;
uniform vec3 center,eye;
uniform mat3 basis;
uniform vec2 resolution;
uniform float phase;
out vec3 light;
out vec2 coords;
void main() {
    vec2 v[6]=vec2[](vec2(0,-1),vec2(0,1),vec2(1,-1),vec2(1,-1),vec2(0,1),vec2(1,1));
    vec2 uv=v[gl_VertexID];
    vec3 p=(center+site.xyz+velocity.xyz*phase-eye)*basis;
    float z=-p.z;
    vec3 dir=velocity.xyz*basis;
    vec2 axis=normalize(dir.xy*z+dir.z*p.xy+vec2(.000001));
    float span=clamp(resolution.y*.0015/max(z,.01),.85,3.5);
    p-=dir*uv.x*.037;
    z=-p.z;
    vec2 screen=p.xy/.4452286853+vec2(-axis.y,axis.x)*uv.y*span*z*2./resolution.y;
    gl_Position=vec4(screen*vec2(resolution.y/resolution.x,1.),1.000015625*z-.00400003,z);
    coords=uv;
    vec3 colors[4]=vec3[](vec3(.24,1.12,1.75),vec3(1.62,.6,.15),vec3(.78,.44,1.75),vec3(.16,1.4,.77));
    light=colors[int(site.w)]*(.26+.7*min(1.,velocity.w*7.));
}
