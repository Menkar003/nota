// цифровой дождь: падающие столбики символов
void main() {
    vec2 uv = vec2(qt_TexCoord0.x, 1.0 - qt_TexCoord0.y);
    float cols = floor(iRes.x / 14.0);
    float cx = floor(uv.x * cols);
    float speed = 0.3 + nh(cx) * 0.7;
    float head = fract(nh(cx * 3.1) + iTime * speed * 0.25);
    float y = 1.0 - uv.y;
    float d = fract(head - y);
    float trail = exp(-d * (6.0 - bass * 3.0));
    vec2 cell = vec2(cx, floor(uv.y * iRes.y / 16.0));
    float glyph = step(0.35, nh2(cell + floor(iTime * (2.0 + nh(cx) * 6.0))));
    vec2 f = fract(vec2(uv.x * cols, uv.y * iRes.y / 16.0));
    float shape = step(0.15, f.x) * step(f.x, 0.85) * step(0.1, f.y) * step(f.y, 0.9);
    vec3 green = mix(vec3(0.1, 1.0, 0.35), tint.rgb, 0.25);
    vec3 col = green * trail * glyph * shape * (0.4 + band(fract(cx * 0.07)) * 1.2);
    col += vec3(0.8, 1.0, 0.9) * smoothstep(0.02, 0.0, d) * glyph * shape;
    outc(col * (0.8 + beat * 0.3));
}
