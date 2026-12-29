#version 410 core
layout(location=0) in vec3 point;
layout(location=2) in vec2 uv;
out vec2 tex;
layout(location=3) in mat4 model;
layout(location=7) in uvec4 bones;
layout(location=8) in vec4 weights;
uniform mat4 lightSpace;
uniform sampler2D joints; // three texels per joint, one row per object
uniform int omit;         // 1-based bearer within this batch, or 0 for none
uniform int rig;          // first row of this model, or -1
mat3x4 pose() {
    // Rows of an affine matrix, blended over the four joints of this vertex.
    mat3x4 m=mat3x4(0.);
    int row=rig+gl_InstanceID;
    for(int i=0;i<4;i++) {
        int at=int(bones[i])*3;
        for(int k=0;k<3;k++) m[k]+=weights[i]*texelFetch(joints,ivec2(at+k,row),0);
    }
    return m;
}
void main() {
    tex=uv;
    // Keep rig rows aligned even when other bearers share this mesh.
    if(gl_InstanceID+1==omit) { gl_Position=vec4(0.,0.,2.,1.); return; }
    vec3 at=rig>=0?vec4(point,1.)*pose():point;
    gl_Position=lightSpace*model*vec4(at,1.);
}
