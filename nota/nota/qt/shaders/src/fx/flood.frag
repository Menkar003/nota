#version 440
// Новый фон «заливает» окно снизу вверх, как жидкость (Main.qml, backdrop)
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float level;      // 0 — пусто, 1 — залито
    float t;          // секунды от начала
    float aspect;     // ширина / высота
    vec4 tint;        // цвет обложки
    vec4 seed;        // случайные 0..1 на каждую заливку: частоты и направление
    vec4 seed2;       // ещё случайные: высота, наклон, горб, изгиб
};
layout(binding = 1) uniform sampler2D src;

float h(float n) { return fract(sin(n * 12.9898 + dot(seed, vec4(78.233, 37.719, 11.135, 53.417)) + dot(seed2, vec4(23.14, 91.7, 47.3, 65.9))) * 4375.85); }

// четыре волны со своими частотой, фазой, скоростью и направлением; сумма всегда в пределах -1..1
float wave(float x, float s) {
    x += 0.22 * (seed2.w - 0.2) * sin(x * mix(1.5, 4.0, h(1.0)) + h(2.0) * 6.28318 + t);      // неровный шаг гребней
    float sum = 0.0, total = 0.0;
    float f = mix(2.0, 6.0, seed.x);
    for (int i = 0; i < 4; i++) {
        float n = float(i) * 5.0 + 3.0;
        float w = mix(0.35, 1.0, h(n)) / (1.0 + float(i) * mix(0.5, 1.6, seed.y));
        float dir = h(n + 1.0) < 0.5 ? s : -s;
        sum += w * sin(x * f + h(n + 2.0) * 6.28318 + t * dir * mix(2.2, 5.5, h(n + 3.0)));
        total += w;
        f *= mix(1.45, 2.2, h(n + 4.0));
    }
    return sum / total;
}
void main() {
    float x = qt_TexCoord0.x * aspect;
    float y = 1.0 - qt_TexCoord0.y;
    float mid = sin(3.14159 * clamp(level, 0.0, 1.0));            // 0 в начале и в конце — экран заливается целиком
    float u = qt_TexCoord0.x;
    float amp = 0.040 * (0.45 + mix(0.5, 1.7, seed2.x) * mid);
    float tilt = (seed2.y - 0.5) * 0.30 * (u - 0.5) * 2.0;        // один край впереди
    float c0 = (u - mix(0.15, 0.85, seed.w)) * mix(1.8, 4.0, seed.z);
    float hump = (seed2.z - 0.5) * 0.30 * (exp(-c0 * c0) - 0.4);  // горб или впадина в случайном месте
    float base = mix(-0.08, 1.16, level) + (tilt + hump) * mid;
    float front = base + amp * wave(x, 1.0);                      // сама жидкость
    float ahead = base + 0.045 + amp * wave(x + 2.7, -0.8);       // полупрозрачная волна чуть впереди
    float e = 0.004;
    float a = 1.0 - smoothstep(front - e, front + e, y);
    float b = (1.0 - smoothstep(ahead - e, ahead + e, y)) * 0.45;
    float k = max(a, b);
    float d = max(front - y, 0.0);
    float glow = a * (0.30 * exp(-d * 26.0) + 0.35 * exp(-d * 190.0));   // светлый край
    vec3 c = texture(src, qt_TexCoord0).rgb + tint.rgb * glow;
    fragColor = vec4(c * k, k) * qt_Opacity;
}
