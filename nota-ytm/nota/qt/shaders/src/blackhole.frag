// чёрная дыра: светящийся диск закручивается в воронку
void main() {
    vec2 p = uvc();
    float r = length(p), a = atan(p.y, p.x);
    float rs = 0.22 + bass * 0.05;
    float sw = a + 0.9 / (r + 0.05) + iTime * 0.8;
    float disk = pow(0.5 + 0.5 * cos(3.0 * sw + r * 8.0), 3.0) * smoothstep(1.4, rs, r) * smoothstep(rs, rs + 0.08, r);
    vec3 col = mix(vec3(1.0, 0.5, 0.15), tint.rgb, 0.4) * disk * (0.5 + band(clamp((r - rs) / 1.2, 0.0, 1.0)) * 1.5);
    col += vec3(1.0, 0.8, 0.6) * 0.02 / (abs(r - rs * 1.15) + 0.005) * (0.5 + beat);
    col *= smoothstep(rs * 0.95, rs, r);
    outc(col * 0.6);
}
