#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): R/rainbow_x_prism_pulse.glsl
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
#define time_f (u_time * 0.4)   // nota: без этого узор меняется каждый кадр — рябь
#define iResolution u_res
#define amp_peak u_loud
#define amp_rms u_loud
#define amp_smooth u_loud
#define amp_low u_bass
#define amp_mid u_mid
#define amp_high u_treb
#define iamp u_loud
#define main main_


vec3 hsv2rgb(vec3 c) {
    vec4 K = vec4(1.0, 2.0 / 3.0, 1.0 / 3.0, 3.0);
    vec3 p = abs(fract(c.xxx + K.xyz) * 6.0 - K.www);
    return c.z * mix(K.xxx, clamp(p - K.xxx, 0.0, 1.0), c.y);
}

float pingPong(float x, float length) {
    float modVal = mod(x, length * 2.0);
    return modVal <= length ? modVal : length * 2.0 - modVal;
}

void main(void) {
    float aLow  = clamp(amp_low,  0.0, 1.0);
    float aMid  = clamp(amp_mid,  0.0, 1.0);
    float aHigh = clamp(amp_high, 0.0, 1.0);
    float aPk   = clamp(amp_peak, 0.0, 1.0);
    float aRms  = clamp(amp_rms,  0.0, 1.0);

    float time_z = pingPong(time_f, 4.0) + 0.5;
    vec2 uv = gl_FragCoord.xy / iResolution.xy;
    vec2 normPos = uv * 2.0 - 1.0 * time_z;
    float dist = length(normPos);

    float phaseSpeed = mix(3.0, 6.0, u_aloud);
    float phase = sin(dist * (10.0 + u_abass * 8.0) - time_f * phaseSpeed);
    vec2 tcAdjusted = tc + (normPos * 0.305 * phase);

    float dispersionScale = 0.02 + aPk * 0.04;
    vec2 dispersionOffset = normPos * dist * dispersionScale;

    float r = texture(samp, tcAdjusted - dispersionOffset).r;
    float g = texture(samp, tcAdjusted).g;
    float b = texture(samp, tcAdjusted + dispersionOffset).b;
    vec3 texColor = vec3(r, g, b);

    float angle = atan(normPos.y, normPos.x) + time_f * (1.0 + u_atreb);
    float hue = mod((angle + aHigh * 3.14159) / 6.28318, 1.0);
    vec3 rainbowColor = hsv2rgb(vec3(hue, 0.8 + aMid * 0.2, 1.0));

    float mixAmt = 0.3 + 0.4 * aMid;
    vec3 finalColor = mix(texColor, texColor * rainbowColor, mixAmt);

    finalColor *= 1.0 + aPk * 0.7;
    finalColor = mix(finalColor,
                     finalColor * vec3(1.0 + aLow * 0.3, 1.0, 1.0 + aHigh * 0.3),
                     aPk);

    float time_t = pingPong(time_f, 8.0) + 2.0;
    color = vec4(sin(finalColor * time_t), 1.0);
}

#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
