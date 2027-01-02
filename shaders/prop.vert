#version 410 core
layout(location=0) in vec3 point;
layout(location=1) in vec3 facenormal;
layout(location=2) in vec2 uv;
layout(location=3) in mat4 model;
layout(location=7) in uvec4 bones;
layout(location=8) in vec4 weights;
layout(location=9) in vec4 ink; // linear vertex colour of a skinned model
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect;
uniform uvec4 selected;
uniform int motionBase;
uniform int kind;
uniform uvec4 tints[32]; // sRGB 0xRRGGBB per instance
flat out int surfaceTag;
out vec3 pos,n,local;
out vec2 tex;
flat out int activeProp;
flat out float foot; // height the object stands at
flat out int opens;   // may be cut where it hides the player of a game
flat out float hitFlash;
flat out int plank;
flat out vec3 tint;
out vec3 pigment; // vertex colour, blended over the triangle
uniform sampler2D joints; // three texels per joint, one row per object
uniform int rig;          // first row of this model, or -1
uniform vec2 gale;
uniform float sway; // of this model, 1 as usual and 0 for what is no plant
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
    surfaceTag=motionBase==0?1:motionBase+3*gl_InstanceID;
    vec3 at=point,facing=facenormal;
    if(rig>=0) {
        mat3x4 m=pose();
        at=vec4(point,1.)*m;
        // Cofactors keep normals right under stretch. The sign undoes a mirror.
        vec3 a=m[0].xyz,b=m[1].xyz,c=m[2].xyz;
        vec3 x=cross(b,c),y=cross(c,a),z=cross(a,b);
        facing=vec3(dot(x,facenormal),dot(y,facenormal),dot(z,facenormal))*(dot(a,x)<0.?-1.:1.);
    }
    local=point;
    pos=(model*vec4(at,1.)).xyz;
    if(sway>0. && gale.y>0.) pos+=sway*swaying(pos-model[3].xyz,model[3].xyz,length(model[1].xyz),gale);
    foot=model[3].y;
    n=transpose(inverse(mat3(model)))*facing;
    tex=uv;
    activeProp=0;
    // A row beyond the placements has its colour in the bottom row of its matrix.
    bool extra=model[0].w>0.;
    if(gl_InstanceID<128 && !extra) activeProp=int((selected[gl_InstanceID/32]>>(gl_InstanceID%32))&1u);
    tint=vec3(1.);
    opens=0;
    hitFlash=0.;
    if(kind==0 && (extra || gl_InstanceID<128)) {
        uint rgb=extra?uint(model[0].w)-1u+(uint(model[1].w)<<24):tints[gl_InstanceID/4][gl_InstanceID%4];
        opens=int(rgb>>24); // see veiled in look.glsl
        // Actors never open around the camera. Their shade bits carry
        // the impact on this one instance instead of a cutaway.
        if((opens&3)==0) { hitFlash=float(opens>>2)/31.; opens=0; }
        rgb&=0xffffffu;
        if(rgb!=0xffffffu) {
            vec3 s=vec3((rgb>>16)&255u,(rgb>>8)&255u,rgb&255u)/255.;
            tint=mix(pow((s+.055)/1.055,vec3(2.4)),s/12.92,lessThanEqual(s,vec3(.04045)));
        }
    }
    pigment=rig>=0?ink.rgb:vec3(1.);
    // Crate fragments have a thin local X axis. The intact crate is cubic.
    plank=dot(model[0].xyz,model[0].xyz)<0.25*dot(model[1].xyz,model[1].xyz)?gl_InstanceID:-1;
    vec3 p=(pos-eye)*basis;
    gl_Position=vec4(p.x/(aspect*.59),p.y/.59,p.z*1.00002-.20,p.z);
}
