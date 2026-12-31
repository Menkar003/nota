#version 440
// zen «обложка и волна»: АЧХ песни во всю ширину позади обложки — слева басы, справа верха.
// Горбы стоят на месте: каждый — своя полоса частот, его высота = громкость этой полосы сейчас.
// Вид и характер (сколько горбов, разброс цвета, сдвиг, переворот) у каждой песни случайные — rnd.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float squeeze;   // во сколько раз сжата шкала под обложкой (1 — ровно: обложка крутится и всё видно)
    float kind;      // 0 лепестки, 1 пучок, 2 три линии
    vec2 res;
    float bold;      // 1 — новый вид: линии толще и без свечения
    vec2 cover;      // середина обложки по x и половина её ширины, в точках
    vec4 tint;
    vec4 rnd;        // частота горбов, разброс цвета, сдвиг, направление ±1
    vec4 f0; vec4 f1; vec4 f2; vec4 f3; vec4 f4; vec4 f5;      // 24 полосы, быстро
    vec4 s0; vec4 s1; vec4 s2; vec4 s3; vec4 s4; vec4 s5;      // они же, плавно
};
const float PI = 3.14159265;
// без целых % и индексов: GLSL ES 1.00 (окно на Wayland) их не умеет
float at(vec4 v, float k) { return k < 0.5 ? v.x : k < 1.5 ? v.y : k < 2.5 ? v.z : v.w; }
float fastB(float i) { vec4 v = i < 3.5 ? f0 : i < 7.5 ? f1 : i < 11.5 ? f2 : i < 15.5 ? f3 : i < 19.5 ? f4 : f5; return at(v, i - 4.0 * floor(i / 4.0 + 0.01)); }
float slowB(float i) { vec4 v = i < 3.5 ? s0 : i < 7.5 ? s1 : i < 11.5 ? s2 : i < 15.5 ? s3 : i < 19.5 ? s4 : s5; return at(v, i - 4.0 * floor(i / 4.0 + 0.01)); }
vec2 lev(float u) {          // x — быстро, y — плавно
    u = clamp(u, 0.0, 1.0) * 23.0;
    float i = min(floor(u), 22.0);
    float t = smoothstep(0.0, 1.0, u - i);
    return vec2(mix(fastB(i), fastB(i + 1.0), t), mix(slowB(i), slowB(i + 1.0), t));
}
// место на шкале частот; под неподвижной обложкой шкала сжата, чтобы почти всё было на виду
float freq(float px) {
    float l = max(cover.x - cover.y, 1.0), r = max(res.x - cover.x - cover.y, 1.0), c = 2.0 * cover.y, k = squeeze;
    return (min(px, l) + k * clamp(px - l, 0.0, c) + max(px - l - c, 0.0)) / (l + r + k * c);
}
vec3 hue(vec3 c, float a) { const vec3 k = vec3(0.57735); return clamp(c * cos(a) + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - cos(a)), 0.0, 1.0); }
// линия с мягким ореолом; d — наклон, чтобы толщина была ровной
float line(float y, float f, float d, float th) {
    th *= 1.0 + 1.1 * bold;
    float r = abs(y - f) / sqrt(1.0 + d * d);
    return max(1.0 - smoothstep(th - 0.6, th + 0.7, r), 0.30 * (1.0 - bold) * exp(-r / (th * 4.0) - abs(y - f) / (th * 9.0)));      // второе слагаемое — чтобы у острых верхушек не было разводов
}
float ends(float px) { float x = px / res.x; return smoothstep(0.0, 0.07, x) * smoothstep(0.0, 0.07, 1.0 - x); }
float hills(float px, int i) {      // −1..1: линия i в точке px
    float u = freq(px), fi = float(i);
    vec2 L = lev(u);
    float n = 11.0 * rnd.x * (i == 0 ? 1.0 : i == 1 ? 0.8 : 1.3);
    return ends(px) * rnd.w * (i == 0 ? L.x : i == 1 ? L.y * 0.85 : mix(L.x, L.y, 0.5) * 0.7) * sin(PI * n * u + rnd.z + fi * 2.1);
}
void main() {
    float px = qt_TexCoord0.x * res.x, y = (qt_TexCoord0.y - 0.5) * res.y;
    float H = res.y * 0.42;
    vec3 c = vec3(0.0);
    float a = 0.0;
    int m = int(kind + 0.5);
    if (m == 0) {
        vec2 L = lev(freq(px)) * ends(px);
        for (int i = 0; i < 3; i++) {     // плавный слой шире всех, поверх — быстрые, порезанные на лепестки
            float cut = i == 0 ? 1.0 : 0.35 + 0.65 * abs(sin(PI * 5.5 * rnd.x * freq(px) + rnd.z + float(i) * 0.9));
            float A = H * (i == 0 ? L.y * 0.95 : i == 1 ? L.x : L.x * 0.7) * cut;
            float al = (1.0 - smoothstep(A * 0.35, A + 1.0, abs(y))) * smoothstep(0.5, 3.0, A) * (i == 0 ? 0.38 : 0.55);
            c += hue(tint.rgb, i == 1 ? 0.0 : i == 0 ? 0.75 * rnd.y : -0.75 * rnd.y) * al * (1.0 - c);
            a += al * (1.0 - a);
        }
        float l = line(y, 0.0, 0.0, 0.9) * 0.6 * ends(px);
        c += tint.rgb * l * (1.0 - a);
        a += l * (1.0 - a);
    } else if (m == 1) {
        float f = H * hills(px, 0), d = H * (hills(px + 1.0, 0) - hills(px - 1.0, 0)) * 0.5;
        for (int i = 0; i < 9; i++) {
            float g = 1.0 - float(i) / 4.0;
            float al = (i == 0 ? 0.95 : 0.18 + 0.32 * abs(g)) * line(y, f * g, d * g, i == 0 ? 2.0 : 0.9);
            a += al * (1.0 - a);
        }
        c = tint.rgb * a;
    } else {
        for (int i = 0; i < 3; i++) {
            float f = H * hills(px, i), d = H * (hills(px + 1.0, i) - hills(px - 1.0, i)) * 0.5;
            float al = (i == 0 ? 0.95 : i == 1 ? 0.7 : 0.5) * line(y, f, d, i == 0 ? 2.0 : 1.4);
            c += hue(tint.rgb, i == 0 ? 0.0 : i == 1 ? 0.6 * rnd.y : -0.6 * rnd.y) * al * (1.0 - a);
            a += al * (1.0 - a);
        }
    }
    fragColor = vec4(c, a) * qt_Opacity;
}
