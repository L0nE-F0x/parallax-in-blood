#version 410 core
layout(location=0) in ivec4 tile;
uniform sampler2D atlas;
uniform sampler2DArray horizons;
uniform float fidelity;
uniform int biome;
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect;
out vec3 position;

float elevation(ivec2 p) {
    if(fidelity>=1.) return texelFetch(atlas,p,0).r;
    float h=textureLod(horizons,vec3(.5+(vec2(p)*2.-2048.)/4112.,biome),0.).r;
    return fidelity<=0.?h:mix(h,texelFetch(atlas,p,0).r,fidelity);
}
void main() {
    const ivec2 corner[6]=ivec2[](ivec2(0,0),ivec2(0,1),ivec2(1,0),
                                   ivec2(1,0),ivec2(0,1),ivec2(1,1));
    int side=64/tile.z;
    int cell=gl_VertexID/6;
    ivec2 ij=ivec2(cell%side,cell/side)+corner[gl_VertexID%6];
    ivec2 p=tile.xy+ij*tile.z;
    float h=elevation(p);
    int xjoin=ij.x==0?1:(ij.x==side?2:0);
    int zjoin=ij.y==0?4:(ij.y==side?8:0);
    if ((tile.w & xjoin)!=0 && (ij.y&1)==1) {
        ivec2 off=ivec2(0,tile.z);
        h=(elevation(p-off)+elevation(p+off))*.5;
    }
    if ((tile.w & zjoin)!=0 && (ij.x&1)==1) {
        ivec2 off=ivec2(tile.z,0);
        h=(elevation(p-off)+elevation(p+off))*.5;
    }
    vec2 xz=vec2(p)*2.-2048.;
    position=vec3(xz.x,h,xz.y);
    vec3 clip=(position-eye)*basis;
    gl_Position=vec4(clip.x/(aspect*.59),clip.y/.59,clip.z*1.00002-.20,clip.z);
}
