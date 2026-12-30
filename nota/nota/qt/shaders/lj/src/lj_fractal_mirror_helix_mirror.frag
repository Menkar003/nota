#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): F/fractal_mirror_helix_mirror.glsl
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
    float u_abass;   // nota: средние за всё время — для скоростей (время × громкость дрожало)
    float u_amid;
    float u_atreb;
    float u_aloud;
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

const float PI = 3.1415926535897932384626433832795;

void main(void) {
    float aLow = clamp(amp_low, 0.0, 1.0);
    float aMid = clamp(amp_mid, 0.0, 1.0);
    float aHigh = clamp(amp_high, 0.0, 1.0);
    float aPk = clamp(amp_peak, 0.0, 1.0);
    float t = time_f;
    float aspect = iResolution.x / iResolution.y;
    vec2 ctr = vec2(0.5);

    vec2 uv = 1.0 - abs(1.0 - 2.0 * tc);
    vec2 p = (uv - ctr) * vec2(aspect, 1.0);
    float rD = length(p);
    float ang = atan(p.y, p.x);

    float helixTwist = 3.0 + 2.0 * aMid;
    float helixPhase = t * 1.5 * (1.0 + u_abass * 0.5);
    ang += rD * helixTwist + helixPhase;

    float seg = 6.0;
    float step_ = 2.0 * PI / seg;
    ang = mod(ang, step_);
    ang = abs(ang - step_ * 0.5);

    vec2 helixUV = vec2(cos(ang), sin(ang)) * rD;
    helixUV.x /= aspect;
    helixUV += ctr;
    helixUV = 1.0 - abs(1.0 - 2.0 * fract(helixUV));

    vec4 tex = texture(samp, helixUV);
    tex.rgb *= 1.0 + aPk * 0.6;
    tex.rgb = mix(tex.rgb, tex.rgb * vec3(1.0 + aLow * 0.3, 1.0, 1.0 + aHigh * 0.25), aPk);
    color = tex;
}

#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
