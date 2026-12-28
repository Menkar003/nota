// полёт над неоновыми горами: каркасные хребты, солнце, звёзды
void main() {
    vec2 p = uvc();
    vec3 col = mix(vec3(0.0, 0.0, 0.05), vec3(0.2, 0.0, 0.25), clamp(p.y + 0.3, 0.0, 1.0));
    col += step(0.996, nh2(floor(p * 90.0))) * 0.7;
    for (int i = 0; i < 6; i++) {
        float fi = 5.0 - float(i);
        float z = 1.0 + fi * 0.8 - fract(iTime * 0.4) * 0.8;
        float x = p.x * z + fi * 3.7;
        float h = (sin(x * 1.3) * 0.5 + sin(x * 3.1 + 1.0) * 0.25 + sin(x * 7.0) * 0.1) * (0.5 + band(fract(fi * 0.17)) * 0.6);
        float y = -0.15 + h * 0.6 / z - 0.25 / z;
        float line = smoothstep(0.012, 0.0, abs(p.y - y));
        float below = step(p.y, y);
        vec3 c = mix(vec3(1.0, 0.2, 0.8), tint.rgb, 0.3) / (0.6 + fi * 0.35);
        col = mix(col, vec3(0.0, 0.0, 0.03), below);
        col += c * line * (1.0 + beat * 0.6);
    }
    outc(col);
}
