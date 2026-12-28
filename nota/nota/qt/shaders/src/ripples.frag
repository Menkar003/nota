// капли на воде: на каждый удар — новый круг
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.01, 0.03, 0.06);
    for (int i = 0; i < 8; i++) {
        float fi = float(i);
        float tt = iTime * 0.7 + fi / 8.0;
        float age = fract(tt), n = floor(tt);
        vec2 c = vec2(nh(n * 3.0 + fi) * 3.0 - 1.5, nh(n * 5.0 + fi * 2.0) * 1.8 - 0.9);
        float r = length(p - c);
        float wave = sin((r - age * 1.5) * 30.0) * exp(-abs(r - age * 1.5) * 12.0) * (1.0 - age);
        col += mix(vec3(0.3, 0.6, 1.0), tint.rgb, 0.4) * max(wave, 0.0) * (0.4 + band(fi / 8.0) * 1.2);
    }
    outc(col * (0.8 + beat * 0.4));
}
