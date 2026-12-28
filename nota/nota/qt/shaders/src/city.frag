// город-эквалайзер: дома растут под спектр, три слоя уходят вдаль, окна мигают
void main() {
    vec2 p = uvc();
    vec3 col = mix(vec3(0.02, 0.0, 0.06), vec3(0.15, 0.02, 0.2), clamp(p.y * 0.5 + 0.5, 0.0, 1.0));
    for (int i = 0; i < 3; i++) {
        float l = 2.0 - float(i);                 // от дальнего к ближнему
        float sc = 5.0 + l * 6.0;
        float x = p.x * sc + iTime * (0.4 + l * 0.25);
        float id = floor(x);
        float h = band(fract(id * 0.0731 + l * 0.37)) * (0.9 - l * 0.2) + 0.08 + 0.1 * nh(id + l);
        float y0 = -0.7 + l * 0.18;
        float inside = step(y0, p.y) * step(p.y, y0 + h) * step(0.08, fract(x)) * step(fract(x), 0.92);
        vec2 w = vec2(fract(x) * 4.0, (p.y - y0) * sc * 2.0);
        float win = step(0.35, fract(w.x)) * step(0.4, fract(w.y)) * step(0.6, nh2(floor(w) + id + floor(iTime * 0.5)));
        vec3 bc = mix(vec3(0.03, 0.02, 0.08), vec3(0.08, 0.05, 0.15), l * 0.3);
        vec3 lit = hue(id * 0.1 + l * 0.3) * (0.4 + band(fract(id * 0.13)));
        float top = smoothstep(0.012, 0.0, abs(p.y - (y0 + h))) * step(0.08, fract(x)) * step(fract(x), 0.92);
        col = mix(col, bc + lit * win * 0.8, inside);
        col += hue(l * 0.2 + iTime * 0.02) * top * (0.6 + beat);
    }
    outc(col);
}
