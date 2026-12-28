// кристаллы: грани (ячейки Вороного), края вспыхивают на верхах и долях
void main() {
    vec2 p = rot(iTime * 0.05) * uvc() * (3.0 - bass);
    vec2 g = floor(p), f = fract(p);
    float d1 = 8.0, d2 = 8.0;
    vec2 best = vec2(0.0);
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            vec2 o = vec2(float(x), float(y));
            vec2 h = 0.5 + 0.5 * sin(iTime * 0.6 + 6.28318 * nh22(g + o));
            vec2 r = o + h - f;
            float d = dot(r, r);
            if (d < d1) { d2 = d1; d1 = d; best = g + o; }
            else if (d < d2) { d2 = d; }
        }
    }
    float edge = sqrt(d2) - sqrt(d1);
    float id = nh2(best);
    vec3 col = hue(id * 0.6 + iTime * 0.03) * (0.15 + 0.6 * band(id)) * (1.0 - sqrt(d1) * 0.8);
    col += hue(id + 0.3) * smoothstep(0.06, 0.0, edge) * (0.4 + treb + beat * 0.5);
    outc(col * 0.7);
}
