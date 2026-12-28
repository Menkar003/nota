// волны: несколько светящихся линий-осциллографов, как лазеры
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.0);
    for (int i = 0; i < 7; i++) {
        float fi = float(i) / 7.0;
        float e = band(fi);
        float y = 0.55 * sin(p.x * (1.5 + fi * 3.0) + iTime * (1.0 + fi * 2.0) + fi * 6.0) * (0.25 + e)
                + 0.12 * sin(p.x * 9.0 - iTime * 3.0) * treb;
        float d = abs(p.y - y + (fi - 0.5) * 0.3 * (1.0 - bass));
        col += hue(fi * 0.6 + iTime * 0.04) * (0.004 + 0.012 * e) / (d + 0.003);
    }
    col = mix(col, col * tint.rgb * 2.0, 0.25);
    outc(col * (0.45 + beat * 0.4));
}
