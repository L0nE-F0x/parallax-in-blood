#version 410 core
// Between the scene and the finish of a cinematic game, at half width. See the
// part near of look.glsl. Nothing here remembers the last frame.
uniform sampler2D image,sceneDepth;
uniform mat3 basis;
uniform vec3 eye;       // where the host draws it, its floor is at y=1
uniform float aspect,lens;
uniform vec4 look[24];
uniform int landOn;
in vec2 uv;
layout(location=0) out vec4 near;   // sun in the haze, open share, metres ahead
layout(location=1) out vec4 blaze;
#include look.glsl shade cast land near
float shadowAt(vec3 p,vec3 n){return 1.;}
void main() { nearLight(near,blaze); }
