// звёзды: полёт сквозь звёздное поле, бас — скорость, верха — блеск
float h21(vec2 p) { p = fract(p * vec2(233.34, 851.73)); p += dot(p, p + 23.45); return fract(p.x * p.y); }
void main() {
    vec2 p = uvc();
    p *= rot(iTime * 0.05);
    vec3 col = vec3(0.0);
    for (int l = 0; l < 6; l++) {
        float depth = fract(float(l) / 6.0 + iTime * 0.12);
        float sc = mix(18.0, 0.6, depth);
        float fade = depth * smoothstep(1.0, 0.85, depth);
        vec2 g = p * sc + float(l) * 17.0;
        vec2 id = floor(g), f = fract(g) - 0.5;
        float rnd = h21(id);
        vec2 off = vec2(h21(id + 1.3), h21(id + 7.1)) - 0.5;
        float d = length(f - off * 0.6);
        float s = smoothstep(0.08 + 0.1 * treb, 0.0, d) * step(0.55, rnd);
        float glow = 0.012 / (d * d + 0.01) * step(0.92, rnd) * (0.3 + band(rnd));
        col += (s + glow * 0.15) * fade * hue(rnd + iTime * 0.02) * (0.8 + beat);
    }
    col += tint.rgb * 0.12 * bass * smoothstep(1.2, 0.0, length(p));
    outc(col);
}
