#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): P/peak_inversion_metal3.glsl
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
#define amp_peak u_loud
#define amp_high u_treb
#define main main_



void main(void) {
    vec4 source = texture(samp, tc);
    float luma = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    vec3 steel = mix(vec3(luma), source.rgb, 0.28);
    steel = smoothstep(vec3(0.08), vec3(0.92), steel);
    float sheen = 0.82 + 0.28 * sin((tc.x + tc.y) * 38.0 - time_f * 2.0);
    steel *= vec3(0.78, 0.9, 1.08) * sheen;
    float peak = clamp(max(amp_peak, amp_high * 0.75), 0.0, 1.0);
    float invert = smoothstep(0.58, 0.92, peak);
    vec3 result = mix(steel, vec3(1.0) - steel, invert);
    color = vec4(clamp(result, 0.0, 1.0), source.a);
}

#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
