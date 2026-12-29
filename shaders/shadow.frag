#version 410 core
uniform sampler2D albedoMap;
uniform bool textured;
uniform float alphaFactor;
in vec2 tex;
void main() { if(textured && texture(albedoMap,tex).a*alphaFactor<.4) discard; }
