// огненный вихрь: закрученное пламя
void main() {
    vec2 p = uvc();
    float r = length(p), a = atan(p.y, p.x);
    float sw = a + 2.5 / (r + 0.3) - iTime * 1.5;
    vec2 q = vec2(sw * 2.0, r * 3.0 - iTime * 2.0);
    float n = 0.0, amp = 0.5;
    for (int i = 0; i < 5; i++) {
        n += amp * (0.5 + 0.5 * sin(q.x + sin(q.y * 1.3)) * cos(q.y * 0.8 + sin(q.x * 0.5)));
        q = vec2(q.x * 2.0, q.y * 1.9) + vec2(1.7, 9.2);
        amp *= 0.5;
    }
    float f = n * (1.3 - r * 0.55) * (0.6 + bass * 0.9);
    vec3 col = vec3(1.5 * f, 0.6 * f * f, 0.15 * f * f * f);
    col = mix(col, col * tint.rgb * 2.0, 0.2);
    outc(col * (0.7 + beat * 0.4));
}
