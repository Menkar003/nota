// жидкий металл: переливы и блики, бас качает волны
void main() {
    vec2 p = uvc() * 1.5;
    float t = iTime * 0.5;
    for (int i = 1; i < 6; i++) {
        float fi = float(i);
        p += vec2(0.6 / fi * sin(fi * p.y + t + 0.3 * fi) + 0.3 * bass,
                  0.6 / fi * sin(fi * p.x + t + 0.3 * fi + 1.6));
    }
    float v = 0.5 + 0.5 * sin(p.x + p.y);
    float spec = pow(v, 8.0);
    vec3 col = mix(vec3(0.12, 0.13, 0.16), vec3(0.7, 0.73, 0.8), v) * 0.55
             + spec * (0.6 + treb) + tint.rgb * 0.3 * pow(1.0 - v, 3.0) * (1.0 + beat);
    outc(col * 0.7);
}
