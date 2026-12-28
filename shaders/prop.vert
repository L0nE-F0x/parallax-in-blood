#version 410 core
layout(location=0) in vec3 point;
layout(location=1) in vec3 facenormal;
layout(location=2) in vec2 uv;
layout(location=3) in mat4 model;
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect;
uniform int selected,motionBase;
flat out int surfaceTag;
out vec3 pos,n,local;
out vec2 tex;
flat out int activeProp;
flat out int plank;
void main() {
    surfaceTag=motionBase==0?1:motionBase+3*gl_InstanceID;
    local=point;
    pos=(model*vec4(point,1.)).xyz;
    n=transpose(inverse(mat3(model)))*facenormal;
    tex=uv;
    activeProp=int(gl_InstanceID==selected);
    // Crate fragments have a thin local X axis. The intact crate is cubic.
    plank=dot(model[0].xyz,model[0].xyz)<0.25*dot(model[1].xyz,model[1].xyz)?gl_InstanceID:-1;
    vec3 p=(pos-eye)*basis;
    gl_Position=vec4(p.x/(aspect*.59),p.y/.59,p.z*1.00002-.20,p.z);
}
