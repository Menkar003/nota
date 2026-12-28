#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): R/rainbow_left.glsl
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
#define main main_


vec3 hsv2rgb(vec3 c) {
    c.x = fract(c.x);     vec4 K = vec4(1.0, 2.0 / 3.0, 1.0 / 3.0, 3.0);
    vec3 p = abs(fract(c.xxx + K.xyz) * 6.0 - K.www);
    return c.z * mix(K.xxx, clamp(p - K.xxx, 0.0, 1.0), c.y);
}

void main() {
    vec2 uv = tc;
    float timeScale = 0.2;
    float spatialScale = 3.0;
    float hue = uv.x * spatialScale + time_f * timeScale;
    vec3 colorHue = hsv2rgb(vec3(hue, 1.0, 1.0));
    vec4 texColor = texture(samp, uv);
    vec4 finalColor = vec4(texColor.rgb * colorHue, texColor.a);
    color = finalColor;
}

#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
