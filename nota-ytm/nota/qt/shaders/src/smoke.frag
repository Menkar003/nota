// дым: цветные клубы поднимаются вверх
float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(nh2(i), nh2(i + vec2(1.0, 0.0)), f.x), mix(nh2(i + vec2(0.0, 1.0)), nh2(i + vec2(1.0, 1.0)), f.x), f.y); }
float fbm(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 6; i++) { v += a * vn(p); p = p * 2.0 + 1.3; a *= 0.5; } return v; }
void main() {
    vec2 p = uvc();
    vec2 q = p * 1.5 + vec2(0.0, -iTime * 0.3);
    float n = fbm(q + fbm(q + iTime * 0.1) * (1.0 + mid));
    float dens = smoothstep(0.4, 0.9, n) * smoothstep(1.4, -0.6, p.y);
    vec3 col = mix(hue(n + iTime * 0.02), tint.rgb, 0.5) * dens * (0.5 + bass);
    outc(col * (0.9 + beat * 0.3));
}
