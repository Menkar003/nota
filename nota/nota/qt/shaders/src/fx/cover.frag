#version 440
// картинка со скруглёнными углами, обрезанная по центру под свой прямоугольник (Art.qml)
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    vec2 res;
    vec2 crop;      // какая доля картинки видна по ширине и высоте
};
layout(binding = 1) uniform sampler2D source;
void main() {
    float r = min(radius, min(res.x, res.y) * 0.5);
    vec2 p = abs(qt_TexCoord0 * res - res * 0.5) - (res * 0.5 - r);
    float d = length(max(p, 0.0)) + min(max(p.x, p.y), 0.0) - r;
    fragColor = texture(source, (qt_TexCoord0 - 0.5) * crop + 0.5) * clamp(0.5 - d, 0.0, 1.0) * qt_Opacity;
}
