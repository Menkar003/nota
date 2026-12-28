// фейерверк: взрывы искр, на сильный бас — ярче
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.0);
    for (int k = 0; k < 5; k++) {
        float fk = float(k);
        float tt = iTime * 0.45 + fk * 0.2;
        float t = fract(tt), n = floor(tt);
        vec2 c = vec2(nh(n * 7.0 + fk) * 2.4 - 1.2, nh(n * 3.0 + fk * 5.0) * 1.0 - 0.3);
        vec3 hc = hue(nh(n + fk * 11.0));
        for (int j = 0; j < 24; j++) {
            float fj = float(j);
            float ang = fj / 24.0 * 6.28318 + nh(fj + n);
            float sp = 0.6 + 0.4 * nh(fj * 3.1 + n);
            vec2 q = c + vec2(cos(ang), sin(ang)) * t * 0.7 * sp - vec2(0.0, t * t * 0.25);
            vec2 d = p - q;
            col += hc * 0.0006 / (dot(d, d) + 0.0004) * (1.0 - t) * (0.4 + band(fj / 24.0));
        }
    }
    outc(col * (0.5 + bass * 0.7 + beat * 0.3));
}
