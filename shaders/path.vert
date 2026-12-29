#version 410 core
uniform mat3 basis;
uniform vec3 eye;
uniform vec2 resolution;
uniform float radius;
void main(){
    float a=float(gl_VertexID)*6.2831853/512.;
    vec3 p=transpose(basis)*(vec3(cos(a),0.,sin(a))*radius-eye);
    gl_Position=vec4(p.xy*vec2(resolution.y/resolution.x,1.)/.4452286853,-1.000015625*p.z-.00400003,-p.z);
}
