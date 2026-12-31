#version 440
// Виниловая пластинка: крутится только «яблоко» с обложкой и едва заметная неровность дорожек, блики стоят на месте.
// Поля те же, что у disc.frag, — их можно менять местами.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float angle;     // поворот, радианы
    float speed;
    float px;        // размер точки экрана в долях пластинки
    float pad;       // во сколько раз картинка больше пластинки (место под тень)
    float has;       // 1 — есть обложка
    float aspect;    // ширина обложки / высота
    vec4 tint;
};
layout(binding = 1) uniform sampler2D art;
float beam(float a, float at, float w) { float d = sin(a - at) / w; return exp(-d * d); }
float ring(float r, float at, float w) { float d = (r - at) / w; return exp(-d * d); }
void main() {
    const float L = 0.178;                          // радиус «яблока»; вся пластинка — 0.5
    vec2 p = (qt_TexCoord0 - 0.5) * pad;
    float r = length(p), aa = px * 0.9, a = atan(p.y, p.x);
    float sh = 0.55 * (1.0 - smoothstep(0.45, 0.575, length(p - vec2(0.0, 0.016))));
    float c = cos(angle), s = sin(angle);
    vec2 q = vec2(c * p.x + s * p.y, -s * p.x + c * p.y);
    float qa = atan(q.y, q.x);

    // блики: два широких крыла и два узких, чуть дышат вместе с поворотом
    float sway = 0.045 * sin(angle);
    float b1 = beam(a, -0.80 + sway, 0.30), b2 = beam(a, 0.75 - sway, 0.13), core = beam(a, -0.80 + sway, 0.09);
    // дорожки: мелкие гаснут, когда точка экрана крупнее их; паузы между песнями видны всегда
    float fine = 1.0 - smoothstep(0.0012, 0.0045, px);
    float g = 0.5 + 0.5 * sin(r * 1150.0);
    float wob = 0.5 + 0.5 * sin(r * 78.0 + 1.3 * sin(r * 31.0));
    float gaps = ring(r, 0.262, 0.0022) + ring(r, 0.327, 0.0022) + ring(r, 0.381, 0.0022) + ring(r, 0.436, 0.0022);
    float smoothBand = smoothstep(0.205, 0.212, r) * (1.0 - smoothstep(0.482, 0.487, r));      // где вообще есть дорожки
    vec3 col = vec3(0.040, 0.039, 0.045) + tint.rgb * 0.018;
    col += smoothBand * (g - 0.5) * 0.030 * fine;
    float shine = (0.20 * b1 + 0.13 * b2 + 0.16 * core) * mix(0.75, 0.70 + 0.30 * wob + 0.20 * (g - 0.5) * fine, smoothBand);
    shine *= 1.0 + 0.10 * sin(qa * 3.0 + r * 40.0);                                            // видно, что крутится
    col += shine * mix(vec3(1.0), 0.6 + 0.8 * tint.rgb, 0.30);
    col = mix(col, col * 0.45 + 0.05 * (b1 + b2), clamp(gaps, 0.0, 1.0));
    col += (0.05 + 0.30 * (b1 + b2)) * smoothstep(0.488, 0.494, r);                            // кромка

    // «яблоко»
    vec2 uv = q / (2.0 * L);
    if (aspect > 1.0) uv.x /= aspect; else uv.y *= aspect;
    vec3 ink = mix(tint.rgb * (0.75 + 0.6 * q.y), texture(art, uv + 0.5).rgb, has);
    ink *= 0.93 + 0.14 * b1;
    ink *= 1.0 - 0.35 * ring(r, L, 0.004) - 0.10 * ring(r, 0.082, 0.0022);
    col = mix(ink, col, smoothstep(L - aa, L + aa, r));
    float peg = 1.0 - smoothstep(0.0125 - aa, 0.0125 + aa, r);
    col = mix(col, vec3(0.012), peg);

    float body = 1.0 - smoothstep(0.5 - aa * 2.0, 0.5, r);
    col = clamp(col, 0.0, 1.0) * body;
    fragColor = vec4(col, body + sh * (1.0 - body)) * qt_Opacity;
}
