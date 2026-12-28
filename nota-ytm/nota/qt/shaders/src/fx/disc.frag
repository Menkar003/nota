#version 440
// Компакт-диск с обложкой: крутится только печать, блик и тень стоят на месте (свет в комнате неподвижен).
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float angle;     // поворот печати, радианы
    float speed;     // 0 стоит .. 1 полный ход
    float px;        // размер точки экрана в долях диска
    float pad;       // во сколько раз картинка больше диска (место под тень)
    float has;       // 1 — есть обложка
    float aspect;    // ширина обложки / высота
    vec4 tint;
};
layout(binding = 1) uniform sampler2D art;

vec3 rainbow(float h) { return clamp(abs(fract(h + vec3(0.0, 0.667, 0.333)) * 6.0 - 3.0) - 1.0, 0.0, 1.0); }

// полоса блика в обе стороны от середины: a — угол точки, at — куда смотрит, w — ширина
float beam(float a, float at, float w) { float d = sin(a - at) / w; return exp(-d * d); }

void main() {
    vec2 p = (qt_TexCoord0 - 0.5) * pad;            // диск: радиус 0.5
    float r = length(p), aa = px * 0.9;
    // тень под диском
    vec2 sp = p - vec2(0.0, 0.018);
    float sh = 0.62 * (1.0 - smoothstep(0.44, 0.575, length(sp)));
    float hole = smoothstep(0.0625 - aa, 0.0625 + aa, r), disc = 1.0 - smoothstep(0.5 - aa * 2.0, 0.5, r);
    sh *= smoothstep(0.03, 0.11, r);

    // печать
    float c = cos(angle), s = sin(angle);
    vec2 q = vec2(c * p.x + s * p.y, -s * p.x + c * p.y);
    vec2 uv = q;
    if (aspect > 1.0) uv.x /= aspect; else uv.y *= aspect;
    vec3 ink = mix(tint.rgb * (0.55 + 0.25 * q.y), texture(art, uv + 0.5).rgb, has);

    float a = atan(p.y, p.x), sway = 0.05 * sin(angle);
    float b1 = beam(a, -0.72 + sway, 0.20), b2 = beam(a, 0.95 + sway, 0.13), wide = beam(a, -0.72 + sway, 0.55);
    float off = sin(a + 0.72);
    vec3 spec = rainbow(r * 2.1 + off * 1.3 + 0.1) * (0.30 * b1 + 0.16 * b2) + vec3(1.0) * (0.13 * b1 + 0.07 * b2 + 0.05 * wide);
    float grooves = 0.985 + 0.015 * sin(r * 520.0) * step(px, 0.003);

    vec3 lit = ink * (0.90 + 0.10 * wide) * grooves;
    lit += spec * (1.0 - 0.45 * dot(lit, vec3(0.299, 0.587, 0.114)));
    // зеркальное кольцо у середины и прозрачный пластик
    float mirror = smoothstep(0.128 - aa, 0.128 + aa, r) * (1.0 - smoothstep(0.150 - aa, 0.150 + aa, r));
    vec3 steel = vec3(0.50, 0.52, 0.56) * (0.55 + 0.7 * wide) + rainbow(r * 9.0 + off) * 0.35 * (b1 + b2);
    lit = mix(lit, steel, mirror);
    float clear = 1.0 - smoothstep(0.128 - aa, 0.128 + aa, r);
    vec3 plastic = vec3(0.62, 0.65, 0.72) * (0.45 + 0.9 * b1 + 0.5 * b2);
    float e1 = (r - 0.092) / 0.004, e2 = (r - 0.0655) / 0.003;
    float rib = exp(-e1 * e1) + exp(-e2 * e2);
    plastic += rib * 0.28;
    lit = mix(lit, plastic, clear);
    float body = mix(1.0, 0.34 + 0.3 * rib + 0.25 * b1, clear) * hole * disc;
    // кромка
    lit += (0.10 + 0.40 * (b1 + b2)) * smoothstep(0.490, 0.496, r);

    body = clamp(body, 0.0, 1.0);
    vec3 col = clamp(lit, 0.0, 1.0) * body;
    fragColor = vec4(col, body + sh * (1.0 - body)) * qt_Opacity;
}
