// молнии: разряды бьют на удары, между ними — грозовое свечение
float seg(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h); }
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.02, 0.0, 0.06) + tint.rgb * 0.05 * (1.0 - p.y * 0.3);
    float strike = floor(iTime * 1.5);
    float flash = max(beat, bass * 0.5);
    for (int k = 0; k < 3; k++) {
        float fk = float(k);
        vec2 a = vec2(nh(strike * 1.7 + fk) * 2.6 - 1.3, 1.1);
        float d = 9.0;
        for (int i = 0; i < 10; i++) {
            float fi = float(i);
            vec2 b = a + vec2((nh(strike + fi * 7.3 + fk * 13.0) - 0.5) * 0.45, -0.22);
            d = min(d, seg(p, a, b));
            a = b;
        }
        col += vec3(0.7, 0.8, 1.0) * (0.004 / (d + 0.003)) * flash * (0.5 + band(fk / 3.0));
    }
    col += vec3(0.4, 0.4, 0.7) * flash * 0.15;
    outc(col);
}
