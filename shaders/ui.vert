#version 410 core
layout(location=0) in vec2 pos;
layout(location=1) in vec2 attr;
layout(location=2) in vec4 shape;
layout(location=3) in vec4 rgba;
uniform vec2 projection;
out vec2 local;
flat out vec4 box;
flat out vec4 ink;
void main() {
    gl_Position=vec4(pos * projection - sign(projection), 0., 1.);
    local=attr;
    box=shape;
    ink=rgba;
}
