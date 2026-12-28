// океан: волны с бликами луны, бас — высота волн
void main() {
    vec2 p = uvc();
    vec3 sky = mix(vec3(0.02, 0.03, 0.1), vec3(0.1, 0.05, 0.2), clamp(p.y, 0.0, 1.0));
    vec3 col = sky;
    vec2 m = vec2(0.5, 0.45);
    col += vec3(1.0, 0.95, 0.8) * smoothstep(0.13, 0.12, length(p - m)) + tint.rgb * 0.08 / (length(p - m) + 0.1);
    if (p.y < 0.0) {
        float z = 0.25 / (-p.y + 0.02);
        float x = p.x * z;
        float h = 0.0;
        for (int i = 0; i < 4; i++) {
            float fi = float(i);
            h += sin(x * (1.0 + fi) + z * (2.0 + fi * 1.3) - iTime * (1.0 + fi * 0.4)) / (1.0 + fi);
        }
        h *= 0.5 + bass;
        float glint = pow(max(0.0, h * 0.5 + 0.5), 6.0) * smoothstep(0.9, 0.0, abs(p.x - m.x) * (1.0 + z * 0.1));
        col = vec3(0.01, 0.04, 0.09) + vec3(0.05, 0.15, 0.3) * (0.5 + 0.3 * h) + vec3(1.0, 0.9, 0.7) * glint * (0.6 + treb);
        col *= smoothstep(0.0, 0.15, -p.y + 0.05) * 0.8 + 0.2;
    }
    outc(col);
}
