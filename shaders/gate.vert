#version 410 core
// A depth-tested, world-scale marker. The front gate faces the viewer
// horizontally. The preview faces the inbound leg, so turns are visible.
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect;
uniform vec4 gates[2]; // xyz centre and radius in metres
out vec2 local;
flat out int preview;
void main() {
    preview=gl_InstanceID;
    vec4 gate=gates[preview];
    vec2 direction=(preview==0?eye.xz:gates[0].xz)-gate.xz;
    vec2 right=length(direction)<.01 ? vec2(1,0) : normalize(vec2(direction.y,-direction.x));
    local=(vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.)*1.24;
    vec3 point=gate.xyz+gate.w*vec3(local.x*right.x,local.y,local.x*right.y);
    vec3 clip=(point-eye)*basis;
    gl_Position=vec4(clip.x/(aspect*.59),clip.y/.59,clip.z*1.00002-.20,clip.z);
}
