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
uniform vec2 gale;
uniform float sway; // as in prop.vert
#include wind.glsl
mat3x4 pose() {
    // Rows of an affine matrix, blended over the four joints of this vertex.
    mat3x4 m=mat3x4(0.);
    int row=model[0].w>0.?int(model[2].w):rig+gl_InstanceID;
    // Somebody in a crowd mixes two rows of a sheet while its gait changes.
    int older=(row>>12)&255;
    float left=float(row>>20)/16.;
    row&=4095;
    older+=row&~255;
    for(int i=0;i<4;i++) {
        int at=int(bones[i])*3;
        for(int k=0;k<3;k++) {
            vec4 now=texelFetch(joints,ivec2(at+k,row),0);
            if(left>0.) now=mix(now,texelFetch(joints,ivec2(at+k,older),0),left);
            m[k]+=weights[i]*now;
        }
    }
    return m;
}
void main() {
    tex=uv;
    // Keep rig rows aligned even when other bearers share this mesh.
    if(gl_InstanceID+1==omit) { gl_Position=vec4(0.,0.,2.,1.); return; }
    vec3 at=rig>=0?vec4(point,1.)*pose():point;
    mat4 m=model;
    m[0].w=m[1].w=m[2].w=0.; // the look of an extra row, not its shape
    vec4 pos=m*vec4(at,1.);
    if(sway>0. && gale.y>0.) pos.xyz+=sway*swaying(pos.xyz-m[3].xyz,m[3].xyz,length(m[1].xyz),gale);
    gl_Position=lightSpace*pos;
}
