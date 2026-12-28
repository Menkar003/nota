#version 440
// скругление углов окна + тонкая светлая рамка, как у окон GNOME (своя шапка, Main.qml)
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    vec2 res;
};
layout(binding = 1) uniform sampler2D source;
void main() {
    vec2 p = abs(qt_TexCoord0 * res - res * 0.5) - (res * 0.5 - radius);
    float d = length(max(p, 0.0)) + min(max(p.x, p.y), 0.0) - radius;   // < 0 — внутри окна
    float inside = clamp(0.5 - d, 0.0, 1.0);
    float edge = clamp(d + 1.5, 0.0, 1.0) * 0.10;
    vec3 c = mix(texture(source, qt_TexCoord0).rgb, vec3(1.0), edge);
    fragColor = vec4(c, 1.0) * inside * qt_Opacity;
}
