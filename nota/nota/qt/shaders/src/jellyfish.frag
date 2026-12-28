// медузы: светящиеся купола со щупальцами плывут вверх
void main() {
    vec2 p = uvc();
    vec3 col = vec3(0.0, 0.02, 0.06) * (1.0 - p.y * 0.4);
    for (int i = 0; i < 6; i++) {
        float fi = float(i);
        vec2 c = vec2(sin(fi * 2.3 + iTime * 0.2) * 1.2, fract(nh(fi) + iTime * 0.05 * (0.6 + nh(fi + 3.0))) * 2.6 - 1.3);
        float pulse = 1.0 + 0.15 * sin(iTime * 3.0 + fi) + band(fi / 6.0) * 0.3;
        vec2 q = (p - c) / (0.18 * pulse);
        float dome = smoothstep(1.0, 0.8, length(vec2(q.x, max(q.y, 0.0) * 1.3))) * step(-0.05, q.y);
        float rim = smoothstep(0.12, 0.0, abs(length(vec2(q.x, max(q.y, 0.0) * 1.3)) - 0.95)) * step(-0.05, q.y);
        float tent = 0.0;
        for (int k = 0; k < 4; k++) {
            float fk = float(k) - 1.5;
            float tx = fk * 0.4 + 0.15 * sin(q.y * 3.0 + iTime * 2.0 + fk);
            tent += smoothstep(0.08, 0.0, abs(q.x - tx)) * step(q.y, 0.0) * smoothstep(-3.0, 0.0, q.y);
        }
        vec3 hc = mix(hue(nh(fi * 5.0)), tint.rgb, 0.3);
        col += hc * (dome * 0.25 + rim * 0.8 + tent * 0.35) * (0.6 + bass * 0.6);
    }
    outc(col);
}
