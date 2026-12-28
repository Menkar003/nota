// мандала: узор из лепестков в несколько кругов, дышит под бас
void main() {
    vec2 p = uvc() * (1.3 - bass * 0.25);
    float r = length(p), a = atan(p.y, p.x);
    vec3 col = vec3(0.0);
    for (int i = 0; i < 5; i++) {
        float fi = float(i);
        float n = 6.0 + fi * 2.0;
        float ring = 0.25 + fi * 0.22;
        float petal = abs(cos(a * n * 0.5 + iTime * (0.2 + fi * 0.05) * (mod(fi, 2.0) < 0.5 ? 1.0 : -1.0)));
        float shape = ring + 0.09 * petal * (1.0 + band(fi / 5.0));
        float d = abs(r - shape);
        col += hue(fi * 0.15 + iTime * 0.03) * 0.004 / (d + 0.003) * (0.4 + band(fi / 5.0));
    }
    col = mix(col, col * tint.rgb * 2.0, 0.3);
    outc(col * (0.7 + beat * 0.4));
}
