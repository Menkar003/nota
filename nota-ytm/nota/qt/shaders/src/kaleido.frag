// калейдоскоп: светящиеся линии в 6–10 зеркалах
void main() {
    vec2 p = uvc();
    float n = 6.0 + floor(mid * 4.0);
    float a = atan(p.y, p.x), r = length(p);
    a = mod(a, 6.28318 / n); a = abs(a - 3.14159 / n);
    p = vec2(cos(a), sin(a)) * r;
    vec3 col = vec3(0.0);
    for (int i = 0; i < 5; i++) {
        float fi = float(i);
        p = abs(p * rot(iTime * 0.1 + fi)) - 0.35 - 0.15 * bass;
        float d = abs(p.y + 0.12 * sin(p.x * 6.0 + iTime * 2.0 + fi));
        col += hue(fi * 0.17 + iTime * 0.04 + r * 0.3) * (0.006 + 0.02 * band(fi / 5.0)) / (d + 0.004);
    }
    col *= 0.35 * (1.0 + beat * 0.6);
    col = mix(col, col * tint.rgb * 2.0, 0.3);
    outc(col * smoothstep(1.9, 0.2, r));
}
