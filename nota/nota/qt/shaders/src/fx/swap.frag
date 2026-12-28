#version 440
// Смена обложки волной: фронт идёт по картинке, за ним уже новая; у фронта картинка колышется и чуть светится.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float t;         // 0 — старая, 1 — новая
    float kind;      // 0 волна сбоку, 1 круги по воде, 2 раскрытие от середины, 3 чернила, 4 полосы вразнобой,
                     // 5 огонь, 6 лёд, 7 кровь, 8 помехи, 9 кубики
    vec4 rnd;        // угол, частота, точка x, y
    vec4 tint;
};
layout(binding = 1) uniform sampler2D from;
layout(binding = 2) uniform sampler2D to;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float fbm(vec2 p) { return 0.55 * noise(p) + 0.28 * noise(p * 2.1 + 7.0) + 0.17 * noise(p * 4.3 + 19.0); }
vec4 A(vec2 p) { return texture(from, clamp(p, 0.0, 1.0)); }
vec4 B(vec2 p) { return texture(to, clamp(p, 0.0, 1.0)); }

vec4 fire(vec2 p) {          // горит снизу вверх: обугливается, раскалённая кромка, языки пламени, под ней — новая
    float d = (1.0 - p.y) * 0.72 + 0.42 * fbm(p * vec2(5.0, 4.0) + rnd.zw * 30.0) - 0.07;
    float x = (t * 1.42 - 0.17 - d);                    // <0 ещё цела
    vec2 heat = vec2(sin(p.y * 38.0 + t * 40.0), 0.0) * 0.006 * smoothstep(-0.30, -0.02, x) * step(x, 0.0);
    vec3 old = A(p + heat).rgb, fresh = B(p).rgb;
    old = mix(old, old * vec3(0.10, 0.06, 0.05), smoothstep(-0.13, -0.015, x));
    float coals = noise(p * 46.0 + t * 3.0);
    fresh *= smoothstep(0.02, 0.26, x + 0.10 * coals);     // проступает из темноты и пепла
    vec3 c = mix(old, fresh, step(0.0, x));
    float edge = exp(-x * x * 2600.0) + 0.55 * exp(-abs(x) * 34.0) * (0.5 + coals);
    float up = fbm(vec2(p.x * 9.0 + rnd.z * 9.0, p.y * 6.0 + t * 13.0));
    float tongue = smoothstep(-0.25, 0.0, x) * smoothstep(0.05, 0.0, x) * smoothstep(0.42, 0.80, up + 0.28 * smoothstep(-0.25, 0.0, x));
    float live = smoothstep(0.0, 0.10, t) * smoothstep(1.0, 0.88, t);
    c += (vec3(1.0, 0.42, 0.08) * edge + vec3(1.0, 0.85, 0.45) * exp(-x * x * 9000.0) + mix(vec3(1.0, 0.30, 0.04), vec3(1.0, 0.86, 0.35), up) * tongue * 1.1) * live;
    vec2 g = vec2(p.x * 34.0, p.y * 34.0 + t * 26.0), gi = floor(g);           // искры
    float sp = step(0.965, hash(gi + rnd.z)) * smoothstep(0.32, 0.05, length(fract(g) - 0.5)) * smoothstep(-0.55, -0.05, x) * step(x, 0.05);
    c += vec3(1.0, 0.62, 0.2) * sp * live;
    return vec4(c, 1.0);
}
vec4 ice(vec2 p) {           // иней от краёв, трещины, осколки разлетаются
    vec2 g = p * (5.0 + rnd.y * 1.5) + rnd.zw * 20.0, gi = floor(g), gf = fract(g), cell = vec2(0.0), at = vec2(0.0);
    float d1 = 9.0, d2 = 9.0;
    for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
        vec2 o = vec2(float(i), float(j)), h = vec2(hash(gi + o), hash(gi + o + 31.7)), r = o + h - gf;
        float d = dot(r, r);
        if (d < d1) { d2 = d1; d1 = d; cell = gi + o; at = r; } else if (d < d2) d2 = d;
    }
    float crack = sqrt(d2) - sqrt(d1), rim = min(min(p.x, 1.0 - p.x), min(p.y, 1.0 - p.y)) * 2.0;
    float frost = smoothstep(0.0, 0.35, t * 2.6 - rim * 0.9 - 0.5 * fbm(p * 7.0));
    float go = smoothstep(0.0, 0.30, t * 1.55 - 0.68 - 0.52 * hash(cell + 5.0));       // когда улетает этот осколок
    vec2 slide = (vec2(hash(cell + 2.0) - 0.5, 0.35 + hash(cell + 3.0)) * 0.35) * go * go;
    vec3 old = A(p - slide).rgb;
    float grain = 0.6 * fbm(p * 26.0) + 0.4 * noise(p * vec2(90.0, 60.0));
    old = mix(old, mix(old * 0.55 + 0.30, vec3(0.80, 0.90, 1.0), 0.35 + 0.45 * grain), frost * 0.78);
    float lines = smoothstep(0.075, 0.0, crack) * smoothstep(0.30, 0.52, t);
    old += vec3(0.75, 0.90, 1.0) * lines * 0.7;
    vec3 fresh = B(p).rgb;
    fresh = mix(fresh, fresh * 0.7 + vec3(0.16, 0.22, 0.30), 1.0 - smoothstep(0.62, 1.0, t));
    float gone = smoothstep(0.45, 0.75, go + (0.5 - crack) * 0.25 * step(0.01, go));
    return vec4(mix(old, fresh, gone), 1.0);
}
vec4 blood(vec2 p) {         // стекает сверху потёками, за ней — новая
    float col = noise(vec2(p.x * (7.0 + rnd.y * 3.0) + rnd.z * 50.0, 1.0)), fine = noise(vec2(p.x * 26.0 + rnd.w * 50.0, 4.0));
    float reach = t * 2.35 - 0.62 + (pow(col, 1.6) * 0.55 + fine * 0.10) * smoothstep(0.0, 0.25, t);
    float head = reach - p.y;                           // >0 кровь уже дошла
    float tail = t * 2.2 - 1.15 + 0.16 * noise(vec2(p.x * 9.0 + 3.0, p.y * 2.0)) - p.y;     // >0 уже стекла
    float wet = smoothstep(0.0, 0.012, head), clean = smoothstep(0.0, 0.10, tail);
    float body = smoothstep(0.0, 0.07, head);
    vec3 red = mix(vec3(0.62, 0.02, 0.03), vec3(0.26, 0.0, 0.01), 0.55 * fbm(vec2(p.x * 14.0, p.y * 3.0 - t * 4.0)) + 0.45 * body);
    float shine = noise(vec2(p.x * 21.0 + 1.5 * noise(p * 5.0), p.y * 3.2 - t * 6.0));
    red *= 0.75 + 0.5 * noise(vec2(p.x * 11.0 + 9.0, p.y * 2.2 - t * 5.0));
    red += vec3(1.0, 0.55, 0.50) * smoothstep(0.74, 0.96, shine) * 0.32 + vec3(0.9, 0.35, 0.3) * exp(-pow((head - 0.018) / 0.010, 2.0)) * 0.45;     // блеск
    vec3 fresh = B(p + vec2(0.0, 0.02 * (1.0 - smoothstep(0.0, 0.3, tail)))).rgb;
    fresh = mix(fresh * vec3(0.8, 0.25, 0.22), fresh, smoothstep(0.02, 0.32, tail));
    return vec4(mix(mix(A(p).rgb, red, wet), fresh, clean), 1.0);
}
vec4 glitch(vec2 p) {        // цифровые помехи: полосы рвутся, цвета расходятся
    float k = floor(t * 17.0), force = sin(t * 3.14159);
    force *= force;
    float row = floor(p.y * (9.0 + 20.0 * hash(vec2(k, 3.0)))), h = hash(vec2(row, k + rnd.z * 90.0));
    float dx = (h - 0.5) * step(0.45, hash(vec2(row + 9.0, k))) * 0.42 * force;
    vec2 blk = floor(p * vec2(7.0, 13.0)), u = fract(p + vec2(dx, 0.0));
    float pick = step(hash(blk + rnd.zw * 60.0) * 0.55 + 0.45 * hash(vec2(row, 7.0 + rnd.z)), t * 1.24 - 0.12);
    float s = 0.035 * force * (0.4 + h);
    vec3 a = vec3(A(u + vec2(s, 0.0)).r, A(u).g, A(u - vec2(s, 0.0)).b), b = vec3(B(u + vec2(s, 0.0)).r, B(u).g, B(u - vec2(s, 0.0)).b);
    vec3 c = mix(a, b, pick);
    float dead = step(0.955, hash(blk + k * 1.7)) * force;
    c = mix(c, tint.rgb * (0.5 + h), dead * 0.8);
    c *= 1.0 - 0.22 * force * step(0.5, fract(p.y * 110.0));
    return vec4(c + (hash(p * 400.0 + k) - 0.5) * 0.14 * force, 1.0);
}
vec4 cubes(vec2 p) {         // кубики: старые по одному вываливаются, новые встают на место
    float n = 12.0;
    vec2 c = floor(p * n), f = fract(p * n);
    float when = 0.55 * (1.0 - c.y / n) + 0.45 * hash(c + rnd.zw * 30.0), x = clamp((t * 1.45 - when) / 0.45, 0.0, 1.0);
    float px = 8.0, turn = x < 0.5 ? 1.0 - x * 2.0 : x * 2.0 - 1.0;            // сжался — раскрылся другой стороной
    float w = max(turn, 0.001);
    vec2 o = (f - 0.5) / w + 0.5;
    vec2 fine = (c + o) / n, blocky = (c + (floor(o * px) + 0.5) / px) / n;
    vec2 uv = mix(fine, blocky, smoothstep(1.0, 0.75, turn));
    vec3 col = (x < 0.5 ? A(uv) : B(uv)).rgb;
    float inside = step(abs(o.x - 0.5), 0.5) * step(abs(o.y - 0.5), 0.5), busy = smoothstep(0.0, 0.08, x) * smoothstep(1.0, 0.92, x);
    float bevel = (step(o.y, 0.125) + step(o.x, 0.125)) * 0.13 - (step(0.875, o.y) + step(0.875, o.x)) * 0.16;
    col += bevel * busy;
    return vec4(mix(vec3(0.03, 0.03, 0.045), col, inside), 1.0);
}
void main() {
    vec2 p = qt_TexCoord0, q = p - 0.5;
    if (kind > 4.5) {
        vec4 r = kind < 5.5 ? fire(p) : kind < 6.5 ? ice(p) : kind < 7.5 ? blood(p) : kind < 8.5 ? glitch(p) : cubes(p);
        r = mix(A(p), r, smoothstep(0.0, 0.04, t));                 // без рывка в начале и в конце
        r = mix(r, B(p), smoothstep(0.94, 1.0, t));
        fragColor = vec4(clamp(r.rgb, 0.0, 1.0), 1.0) * qt_Opacity;
        return;
    }
    vec2 dir = vec2(cos(rnd.x), sin(rnd.x)), side = vec2(-dir.y, dir.x);
    float along = dot(q, dir) / (abs(dir.x) + abs(dir.y)) + 0.5, across = dot(q, side);
    float wob = 0.06 * sin(across * rnd.y * 6.283 + t * 5.0) + 0.03 * sin(across * rnd.y * 14.0 - t * 7.0 + 1.7);
    float d = along + wob;
    vec2 push = dir;
    if (kind > 0.5 && kind < 1.5) {
        vec2 c = p - rnd.zw;
        d = length(c) / 1.05 + wob * 0.35;
        push = c / max(length(c), 0.001);
    } else if (kind > 1.5 && kind < 2.5) {
        d = abs(along - 0.5) * 2.0 + wob * 1.3;
        push = dir * sign(along - 0.5);
    } else if (kind > 2.5 && kind < 3.5) {
        d = 0.62 * (0.65 * noise(p * rnd.y * 2.2 + rnd.zw * 40.0) + 0.35 * noise(p * rnd.y * 5.5)) * 1.25 + 0.38 * along;
    } else if (kind > 3.5) {
        float k = floor((across + 1.0) * (rnd.y * 3.0 + 4.0));
        d = along * 0.7 + 0.3 * hash(vec2(k, rnd.z * 91.0));
    }
    float x = (t * 1.5 - 0.25 - d) / 0.13;                 // <0 — фронт ещё не дошёл, >0 — прошёл
    float m = smoothstep(-0.7, 0.7, x), ring = exp(-x * x * 0.55) * smoothstep(0.0, 0.08, t) * smoothstep(1.0, 0.92, t);
    vec2 shift = push * ring * 0.045 * sin(x * 2.2 + 1.2);
    vec4 a = texture(from, clamp(p + shift, 0.0, 1.0)), b = texture(to, clamp(p - shift, 0.0, 1.0));
    vec4 c = mix(a, b, m);
    c.rgb += tint.rgb * ring * 0.15 * c.a;
    fragColor = min(c, vec4(1.0)) * qt_Opacity;
}
