// плазма: текучие цветные разводы, бас раздувает
void main() {
    vec2 p = uvc() * (1.6 - bass * 0.5);
    float t = iTime * 0.6;
    float v = sin(p.x * 3.0 + t) + sin(p.y * 3.4 - t * 1.3)
            + sin((p.x + p.y) * 2.6 + t * 0.7) + sin(length(p * 4.0) - t * 2.0);
    vec2 q = p;
    for (int i = 0; i < 3; i++) q += 0.3 * vec2(sin(q.y * 2.1 + t), cos(q.x * 1.9 - t));
    v += sin(length(q) * 5.0 - t * 1.5) * (0.5 + mid);
    vec3 col = hue(v * 0.12 + iTime * 0.02) * (0.45 + 0.9 * band(fract(v * 0.1 + 0.5)));
    col = mix(col, tint.rgb * (0.8 + v * 0.1), 0.25);
    outc(col * (0.35 + beat * 0.25 + treb * 0.2));
}
