#version 440
// Переведено для nota из github.com/lostjared/shaders (MIT License, Copyright (c) 2026 Jared Bruni): H/huri2.glsl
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


mat3 rotationMatrixX(float angle) {
    return mat3(
        1.0, 0.0, 0.0,
        0.0, cos(angle), -sin(angle),
        0.0, sin(angle), cos(angle)
    );
}

vec2 vortexDistortion(vec2 uv, float time) {
    vec2 center = vec2(0.5, 0.5);
    vec2 offset = uv - center;
    float distance = length(offset);
    float angle = atan(offset.y, offset.x) + sin(time + distance * 10.0) * 
0.5;
    return center + vec2(cos(angle), sin(angle)) * distance;
}

void main(void) {
    vec2 uv = tc;

    float angle = time_f * 0.5;
    mat3 rotation = rotationMatrixX(angle);
    uv = (rotation * vec3(uv - 0.5, 1.0)).xy + 0.5;

    uv = vortexDistortion(uv, time_f);
    vec4 texColor = texture(samp, uv);
    color = texColor;
}


#undef main
void main() {
    tc = qt_TexCoord0;
    color = vec4(0.0, 0.0, 0.0, 1.0);
    main_();
    fragColor = vec4(color.rgb, 1.0) * qt_Opacity;
}
