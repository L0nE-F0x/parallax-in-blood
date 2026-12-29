// Match the linear-light WebGL materials. Camera matrices use the SDK's
// OpenGL clip range. Apply the [0,1] depth transform once per raster pass.
export const surface=`
struct Frame {
    camera: mat4x4f,
    lightSpace: mat4x4f,
    eyeNear: vec4f,
    sunDirFar: vec4f,
    sky: vec4f,
    ground: vec4f,
    sun: vec4f,
    fog: vec4f,
}
struct ObjectData {
    model: mat4x4f,
    tintOpacity: vec4f,
    emissionGlow: vec4f,
    material: vec4f, // roughness, metallic, cutoff, receive shadow
    flags: vec4f,    // lit, rim, reserved, reserved
}
@group(0) @binding(0) var<uniform> frame: Frame;
@group(0) @binding(1) var<uniform> obj: ObjectData;
@group(1) @binding(0) var albedo: texture_2d<f32>;
@group(1) @binding(1) var tile: sampler;
@group(1) @binding(2) var depthMap: texture_depth_2d;
@group(1) @binding(3) var compareDepth: sampler_comparison;

struct Vertex {
    @location(0) p: vec3f,
    @location(1) n: vec3f,
    @location(2) c: vec3f,
    @location(3) uv: vec2f,
    @location(4) a: vec4f,
    @location(5) b: vec4f,
    @location(6) d: vec4f,
    @location(7) t: vec4f,
    @location(8) tint: vec3f,
}
struct Varying {
    @builtin(position) position: vec4f,
    @location(0) world: vec3f,
    @location(1) n: vec3f,
    @location(2) pigment: vec3f,
    @location(3) shadowCoord: vec3f,
    @location(4) uv: vec2f,
}
fn objectMatrix(v: Vertex) -> mat4x4f {
    return obj.model * mat4x4f(v.a, v.b, v.d, v.t);
}
fn clip(v: vec4f) -> vec4f {
    return vec4f(v.xy, 0.5 * (v.z + v.w), v.w);
}
@vertex fn shadow(v: Vertex) -> @builtin(position) vec4f {
    return clip(frame.lightSpace * (objectMatrix(v) * vec4f(v.p, 1)));
}
@vertex fn vertex(v: Vertex) -> Varying {
    let m = objectMatrix(v);
    let world = m * vec4f(v.p, 1);
    let a = m[0].xyz;
    let b = m[1].xyz;
    let c = m[2].xyz;
    let n = mat3x3f(cross(b,c), cross(c,a), cross(a,b)) * v.n;
    let normal = n * inverseSqrt(max(1e-18, dot(n,n)));
    let sun = frame.lightSpace * vec4f(world.xyz + normal * 0.015, 1);
    // WebGPU texture coordinates start at the top of the depth attachment.
    let lookup = sun.xyz * vec3f(0.5, -0.5, 0.5) + vec3f(0.5);
    return Varying(clip(frame.camera * world), world.xyz, normal, v.c * v.tint, lookup, v.uv);
}
fn visibility(q: vec3f) -> f32 {
    if(any(q <= vec3f(0)) || any(q >= vec3f(1))) {return 1;}
    let z = q.z - 0.00048;
    return 0.25 * (
        textureSampleCompareLevel(depthMap,compareDepth,q.xy,z,vec2i(-1,0)) +
        textureSampleCompareLevel(depthMap,compareDepth,q.xy,z,vec2i( 1,0)) +
        textureSampleCompareLevel(depthMap,compareDepth,q.xy,z,vec2i(0,-1)) +
        textureSampleCompareLevel(depthMap,compareDepth,q.xy,z,vec2i(0, 1)));
}
fn display(x: vec3f) -> vec3f {
    let v = clamp(x, vec3f(0), vec3f(1));
    return select(12.92 * v, 1.055 * pow(v, vec3f(1.0/2.4)) - 0.055, v >= vec3f(0.0031308));
}
@fragment fn color(v: Varying, @builtin(front_facing) front: bool) -> @location(0) vec4f {
    let texel = textureSample(albedo, tile, v.uv);
    if (texel.a < obj.material.z) {discard;}
    let base = obj.tintOpacity.rgb * v.pigment * texel.rgb;
    var col = base;
    var alpha = texel.a * obj.tintOpacity.a;
    let n = normalize(select(-v.n,v.n,front));
    let toEye = normalize(frame.eyeNear.xyz - v.world);
    if (obj.flags.x != 0) {
        let direction = frame.sunDirFar.xyz;
        let ndl = max(dot(n, direction), 0.0);
        var shade = 1.0;
        if (obj.material.w != 0 && ndl > 0) {shade = visibility(v.shadowCoord);}
        let bounce = mix(frame.ground.rgb, frame.sky.rgb, 0.5 + 0.5 * n.y);
        let sun = frame.sun.rgb;
        col = base * (bounce + sun * (ndl * shade)) * 0.31830989;
        let gloss = 1.0 - obj.material.x;
        let spec = pow(max(0.0, dot(n, normalize(toEye + direction))), mix(5.0,98.0,gloss));
        let metal = obj.material.y;
        col = mix(col, col * (0.58 + 0.42 * gloss), metal);
        col += sun * shade * ndl * spec * gloss * mix(vec3f(0.16),base,metal);
    }
    col += obj.emissionGlow.rgb + obj.emissionGlow.a * texel.rgb;
    if (obj.flags.y != 0) {
        alpha *= 0.065 + 0.92 * pow(1.0 - clamp(dot(n,toEye),0.0,1.0), 2.0);
    }
    let mist = smoothstep(frame.eyeNear.w, frame.sunDirFar.w, 1.0 / v.position.w);
    return vec4f(mix(display(col), display(frame.fog.rgb), mist), alpha);
}`;

// Build lower mips in linear light. Each level samples the preceding level
// through its own one-mip view, so it never reads its render attachment.
export const mip=`
@group(0) @binding(0) var image: texture_2d<f32>;
@group(0) @binding(1) var filterImage: sampler;
struct Sample {
    @builtin(position) p: vec4f,
    @location(0) uv: vec2f,
}
@vertex fn triangle(@builtin(vertex_index) i: u32) -> Sample {
    let uv = vec2f(f32((i << 1u) & 2u), f32(i & 2u));
    return Sample(vec4f(uv * vec2f(2,-2) + vec2f(-1,1), 0,1), uv);
}
@fragment fn average(v: Sample) -> @location(0) vec4f {
    return textureSample(image, filterImage, v.uv);
}`;
