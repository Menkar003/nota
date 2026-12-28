// соты: шестиугольники загораются под спектр
void main() {
    vec2 p = uvc() * 5.0;
    vec2 s = vec2(1.0, 1.7320508);
    vec2 a = mod(p, s) - s * 0.5, b = mod(p - s * 0.5, s) - s * 0.5;
    vec2 g = dot(a, a) < dot(b, b) ? a : b;
    vec2 id = p - g;
    float hexd = max(abs(g.x), dot(abs(g), normalize(vec2(1.0, 1.7320508))));
    float edge = smoothstep(0.05, 0.0, abs(hexd - 0.45));
    float e = band(fract(length(id) * 0.08 - iTime * 0.1));
    float fill = smoothstep(0.45, 0.0, hexd) * e;
    vec3 col = hue(length(id) * 0.05 + iTime * 0.05) * (edge * (0.3 + treb) + fill * 0.8);
    col = mix(col, col * tint.rgb * 2.0, 0.3);
    outc(col * (0.8 + beat * 0.5));
}
