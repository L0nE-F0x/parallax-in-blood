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
    if (box.x == -6.) {
        color = texture(atlas, local, -.4);
        return;
    }
    float a = ink.a;
    if (box.x == -1.) {
        float coverage = texture(atlas, local, -.35).r;
        float soft = min(1., coverage * (1. + .34 * (1. - coverage)));
        // Headlines are larger than the atlas. Narrow the stretched edge back
        // to about one pixel.
        vec2 texels = fwidth(local) * vec2(textureSize(atlas, 0));
        float grown = 1. / max(.05, max(texels.x, texels.y));
        float hard = clamp((coverage - .5) * grown * 1.3 + .5, 0., 1.);
        a *= mix(soft, hard, clamp(2.5 * grown - 3., 0., 1.));
    } else if (box.x == -4.) {
        // A soft border, clear in the middle.
        vec2 q = abs(local);
        a *= smoothstep(.55, 1.25, length(q * q * q));
    } else if (box.x == -5.) {
        // Solid behind the words, then gone well before the right edge.
        float k = clamp(.8 - .8 * local.x, 0., 1.);
        a *= k * k * (3. - 2. * k);
    } else if (box.x >= 0.) {
        vec2 d = abs(local) - box.xy + box.z;
        float sd = length(max(d, 0.)) + min(max(d.x, d.y), 0.) - box.z;
        if (box.w > 0.) sd = abs(sd) - .5 * box.w;
        a *= clamp(.5 - sd, 0., 1.);
    }
    color = vec4(ink.rgb * a, a);
}
