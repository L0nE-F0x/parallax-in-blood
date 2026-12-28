#version 410 core
layout(location=0) in vec3 point;
layout(location=2) in vec2 uv;
out vec2 tex;
layout(location=3) in mat4 model;
uniform mat4 lightSpace;
void main(){ tex=uv; gl_Position=lightSpace*model*vec4(point,1.); }
