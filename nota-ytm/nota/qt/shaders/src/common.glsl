#version 440
// Общее для всех эффектов визуализатора nota. Входы задаёт ZenView.qml (ShaderEffect).
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float iTime;      // своё время: бежит быстрее под громкую музыку
    float bass;       // 0..1
    float mid;
    float treb;
    float beat;       // 1 на долю, дальше спадает
    vec2 iRes;        // размер в пикселях
    vec4 b0; vec4 b1; vec4 b2; vec4 b3;   // 16 полос спектра
    vec4 tint;        // цвет обложки
};

float bandAt(float k) {   // только дробные числа: в GLSL ES 1.0 нельзя смешивать int и float
    vec4 v = k < 3.5 ? b0 : (k < 7.5 ? b1 : (k < 11.5 ? b2 : b3));
    float j = k - floor(k / 4.0 + 0.001) * 4.0;
    return j < 0.5 ? v.x : (j < 1.5 ? v.y : (j < 2.5 ? v.z : v.w));
}
// спектр в точке x (0 — бас, 1 — верха), плавно между полосами
float band(float x) {
    float i = clamp(x, 0.0, 1.0) * 15.0;
    float k = floor(i);
    return mix(bandAt(k), bandAt(min(k + 1.0, 15.0)), fract(i));
}
vec3 hue(float h) { return 0.5 + 0.5 * cos(6.28318 * (h + vec3(0.0, 0.33, 0.67))); }
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
// координаты: центр экрана (0,0), по высоте −1..1
vec2 uvc() { vec2 p = vec2(qt_TexCoord0.x, 1.0 - qt_TexCoord0.y) * iRes; return (2.0 * p - iRes) / iRes.y; }   // y вверх
void outc(vec3 c) { c = 1.0 - exp(-c * 1.4); fragColor = vec4(c, 1.0) * qt_Opacity; }
float nh(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float nh2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 nh22(vec2 p) { return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }
