// туманность: клубящиеся облака газа и звёзды
float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(nh2(i), nh2(i + vec2(1.0, 0.0)), f.x), mix(nh2(i + vec2(0.0, 1.0)), nh2(i + vec2(1.0, 1.0)), f.x), f.y); }
float fbm(vec2 p) { float v = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { v += a * vn(p); p = p * 2.03 + 1.7; a *= 0.5; } return v; }
void main() {
    vec2 p = uvc() * 1.4;
    vec2 q = vec2(fbm(p + iTime * 0.05), fbm(p - iTime * 0.04 + 3.1));
    float n = fbm(p + q * (1.5 + bass) + iTime * 0.02);
    vec3 col = mix(vec3(0.05, 0.0, 0.15), mix(hue(n * 0.6 + iTime * 0.02), tint.rgb, 0.35), smoothstep(0.35, 0.9, n));
    col *= 0.6 + band(n) * 0.8;
    col += step(0.997, nh2(floor(uvc() * 120.0))) * (0.6 + treb);
    outc(col * (0.9 + beat * 0.3));
}
