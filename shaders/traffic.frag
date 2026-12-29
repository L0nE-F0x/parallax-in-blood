#version 410 core
in vec3 light;
in vec2 coords;
out vec4 color;
void main(){
    color=vec4(light*exp(-3.*coords.y*coords.y-3.6*coords.x),1.);
}
