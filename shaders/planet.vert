#version 410 core
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
layout(location=3) in mat4 model;
uniform vec2 resolution;
uniform mat3 basis;
uniform vec3 eye;
out vec3 local,world,n;
out vec2 tex;
void main() {
    local=position;
    world=(model*vec4(position,1.)).xyz;
    n=normalize(mat3(model)*normal);
    tex=uv;
    vec3 p=transpose(basis)*(world-eye);
    float z=-p.z;
    // Positive distance in front of the camera, near .002, far 256.
    gl_Position=vec4(p.xy*vec2(resolution.y/resolution.x,1.)/.4452286853,1.000015625*z-.00400003,z);
}
