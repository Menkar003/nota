#version 440
// Живой фон нового вида: размытая обложка медленно плывёт и переливается; навёл на плитку — фон тянется к её цветам.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float t;         // время, секунды
    float k;         // 0 прежняя обложка .. 1 новая
    float hover;     // насколько видны цвета плитки под мышью
    float side;      // 0 — плитка А, 1 — плитка Б
    float dark;      // множитель яркости
};
layout(binding = 1) uniform sampler2D was;
layout(binding = 2) uniform sampler2D now;
layout(binding = 3) uniform sampler2D tileA;
layout(binding = 4) uniform sampler2D tileB;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
// крошечная картинка 16×16, растянутая без квадратиков (кубический сплайн за четыре взгляда)
vec3 soft(sampler2D m, vec2 uv) {
    const float N = 16.0;
    vec2 x = clamp(uv, 0.0, 1.0) * (N - 3.0) + 1.5 - 0.5, i = floor(x), f = x - i;
    vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w1 = (4.0 - 6.0 * f * f + 3.0 * f * f * f) / 6.0;
    vec2 w3 = f * f * f / 6.0, w2 = 1.0 - w0 - w1 - w3;
    vec2 g0 = w0 + w1, g1 = w2 + w3;
    vec2 h0 = (i - 0.5 + w1 / g0) / N, h1 = (i + 1.5 + w3 / g1) / N;
    return g0.y * (g0.x * texture(m, vec2(h0.x, h0.y)).rgb + g1.x * texture(m, vec2(h1.x, h0.y)).rgb)
         + g1.y * (g0.x * texture(m, vec2(h0.x, h1.y)).rgb + g1.x * texture(m, vec2(h1.x, h1.y)).rgb);
}
vec3 rich(vec3 c, float sat, float cap) {        // сочнее, но не ярче cap: белые буквы должны читаться
    float l = dot(c, vec3(0.299, 0.587, 0.114));
    c = max(mix(vec3(l), c, sat), 0.0);
    l = dot(c, vec3(0.299, 0.587, 0.114));
    return c * (l > cap ? (cap + (l - cap) * 0.25) / l : 1.0);
}
void main() {
    vec2 uv = qt_TexCoord0;
    vec2 d = vec2(sin(t * 0.21 + uv.y * 2.6) + 0.6 * sin(t * 0.13 + uv.y * 4.1 + 1.7), cos(t * 0.17 + uv.x * 2.9) + 0.6 * cos(t * 0.11 + uv.x * 3.7 + 0.6));
    vec2 p = (uv - 0.5) * 0.80 + 0.5 + d * 0.062;
    vec3 c = mix(texture(was, p).rgb, texture(now, p).rgb, smoothstep(0.0, 1.0, clamp(k * 1.7 - 0.7 * (1.0 - uv.y + 0.12 * d.x), 0.0, 1.0)));
    c = rich(c * 1.65, 1.22, 0.235);
    if (hover > 0.003) {
        vec3 h = mix(soft(tileA, p), soft(tileB, p), side);
        h = rich(h * 0.60, 1.35, 0.235) * mix(1.0, 0.68, uv.y);
        c = mix(c, h, hover);
    }
    c *= dark;
    c += (hash(gl_FragCoord.xy) - 0.5) / 255.0;
    fragColor = vec4(clamp(c, 0.0, 1.0), 1.0) * qt_Opacity;
}
