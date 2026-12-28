#version 410 core
uniform sampler2D atlas;
in vec2 local;
flat in vec4 box;
flat in vec4 ink;
out vec4 color;

void main() {
    // Negative widths denote images, glyphs or solid triangles. Other
    // vertices carry local pixel coordinates and rounded-rectangle bounds.
    if (box.x == -2.) {
        color = textureLod(atlas, local, 0.);
        return;
    }
    float a = ink.a;
    if (box.x == -1.) {
        float coverage = texture(atlas, local, -.35).r;
        a *= min(1., coverage * (1. + .34 * (1. - coverage)));
    } else if (box.x >= 0.) {
        vec2 d = abs(local) - box.xy + box.z;
        float sd = length(max(d, 0.)) + min(max(d.x, d.y), 0.) - box.z;
        if (box.w > 0.) sd = abs(sd) - .5 * box.w;
        a *= clamp(.5 - sd, 0., 1.);
    }
    color = vec4(ink.rgb * a, a);
}
