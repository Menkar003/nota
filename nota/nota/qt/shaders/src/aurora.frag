// северное сияние: ленты света, звёзды
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.0, 0.02, 0.05) * (1.0 - p.y * 0.3);
    vec2 g = floor(p * 60.0);
    col += step(0.995, nh2(g)) * 0.6 * (0.5 + 0.5 * sin(iTime * 3.0 + nh2(g) * 20.0));
    for (int i = 0; i < 4; i++) {
        float fi = float(i);
        float y = 0.15 + fi * 0.12 + 0.18 * sin(p.x * (1.2 + fi * 0.3) + iTime * (0.4 + fi * 0.1)) + 0.06 * sin(p.x * 4.0 - iTime);
        float d = p.y - y;
        float curtain = exp(-d * d * 60.0);
        float rays = exp(-max(-d, 0.0) * 4.0) * step(d, 0.0) * (0.6 + 0.4 * sin(p.x * 40.0 + fi * 3.0 + iTime));
        col += mix(vec3(0.1, 1.0, 0.5), vec3(0.6, 0.3, 1.0), fi / 4.0) * (curtain * 0.6 + rays * 0.45) * (0.35 + band(fi / 4.0) * 1.2);
    }
    outc(col * 0.75);
}
