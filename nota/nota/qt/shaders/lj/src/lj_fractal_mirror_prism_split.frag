#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): F/fractal_mirror_prism_split.glsl
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float u_time;
    float u_bass;
    float u_mid;
    float u_treb;
    float u_loud;
    float u_beat;
    vec2 u_res;
};
layout(binding = 1) uniform sampler2D u_src;
vec2 tc;
vec4 color;
#define samp u_src
#define time_f u_time
#define iResolution u_res
#define amp u_loud
#define amp_low u_bass
#define amp_mid u_mid
#define amp_high u_treb
#define amp_peak u_loud
#define amp_smooth u_loud
#define amp_rms u_loud
#define main main_

const float TAU = 6.28318530718;

vec2 reflectUV(vec2 uv, float segments, vec2 c, float aspect) {
    vec2 p = uv - c;
    p.x *= aspect;
    float ang = atan(p.y, p.x);
    float rad = length(p);
    float step_ = TAU / segments;
    ang = mod(ang, step_);
    ang = abs(ang - step_ * 0.5);
    vec2 r = vec2(cos(ang), sin(ang)) * rad;
    r.x /= aspect;
    return r + c;
}

void main(void) {
    float aLow = clamp(amp_low, 0.0, 1.0);
    float aMid = clamp(amp_mid, 0.0, 1.0);
    float aHigh = clamp(amp_high, 0.0, 1.0);
    float aPk = clamp(amp_peak, 0.0, 1.0);
    float t = time_f;
    float aspect = iResolution.x / iResolution.y;
    vec2 ctr = vec2(0.5);

    float seg = 6.0 + 4.0 * aMid;
    vec2 uv = reflectUV(tc, seg, ctr, aspect);
    uv = 1.0 - abs(1.0 - 2.0 * fract(uv));

    float chromaStr = 0.006 + 0.012 * aPk + 0.006 * aHigh;
    vec2 dir = normalize(uv - 0.5 + 1e-5);
    vec2 offR = dir * chromaStr;
    vec2 offB = -dir * chromaStr;
    vec2 offG = dir * chromaStr * 0.5;
    offG = vec2(-offG.y, offG.x);

    vec3 rC = texture(samp, fract(uv + offR)).rgb;
    vec3 gC = texture(samp, fract(uv + offG)).rgb;
    vec3 bC = texture(samp, fract(uv + offB)).rgb;
    vec3 col = vec3(rC.r, gC.g, bC.b);

    col *= 1.0 + aPk * 0.6;
    col = mix(col, col * vec3(1.0 + aLow * 0.3, 1.0, 1.0 + aHigh * 0.25), aPk);
    color = vec4(clamp(col, 0.0, 1.0), 1.0);
}

#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
