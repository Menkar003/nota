// осциллограф: зелёная линия на старом экране, с послесвечением и сеткой
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.0, 0.03, 0.01);
    vec2 g = abs(fract(p * 4.0) - 0.5);
    col += vec3(0.0, 0.12, 0.04) * smoothstep(0.02, 0.0, min(g.x, g.y) - 0.48 + 0.48);
    for (int k = 0; k < 5; k++) {
        float fk = float(k);
        float t = iTime - fk * 0.04;
        float y = 0.0;
        for (int i = 0; i < 6; i++) {
            float fi = float(i);
            y += sin(p.x * (2.0 + fi * 2.7) + t * (2.0 + fi)) * band(fi / 6.0) * 0.35;
        }
        float d = abs(p.y - y);
        col += vec3(0.2, 1.0, 0.4) * 0.003 / (d + 0.002) * (1.0 - fk * 0.2);
    }
    float vig = smoothstep(1.9, 0.6, length(p * vec2(0.8, 1.0)));
    col *= vig * (0.9 + 0.1 * sin(qt_TexCoord0.y * iRes.y * 2.0));
    outc(col * (0.8 + beat * 0.3));
}
