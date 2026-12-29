#version 410 core
// A model on its own, seen from the front right, for Studio's shelf and lists.
layout(location=0) in vec3 point;
layout(location=1) in vec3 facenormal;
layout(location=2) in vec2 uv;
layout(location=7) in uvec4 bones;
layout(location=8) in vec4 weights;
layout(location=9) in vec4 ink;
uniform sampler2D joints; // three texels per joint, as in prop.vert
uniform int rig;
uniform vec3 middle;
uniform mat3 basis;       // screen right, screen up, towards the viewer
uniform vec3 fit;
out vec3 n;
out vec2 tex;
out vec3 tint;
void main() {
    vec3 at=point;
    n=facenormal;
    tint=vec3(1.);
    if(rig>0) {
        mat3x4 m=mat3x4(0.);
        for(int i=0;i<4;i++) for(int k=0;k<3;k++) m[k]+=weights[i]*texelFetch(joints,ivec2(int(bones[i])*3+k,0),0);
        at=vec4(point,1.)*m;
        n=vec3(dot(m[0].xyz,facenormal),dot(m[1].xyz,facenormal),dot(m[2].xyz,facenormal));
        tint=ink.rgb;
    }
    tex=uv;
    vec3 p=(at-middle)*basis;
    gl_Position=vec4(p*fit*vec3(1.,1.,-1.),1.);
}
