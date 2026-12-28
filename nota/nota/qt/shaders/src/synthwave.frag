// ретровейв: неоновая сетка-дорога и полосатое солнце
void main() {
    vec2 p = uvc();
    vec3 col = mix(vec3(0.05, 0.0, 0.12), vec3(0.35, 0.04, 0.3), clamp(p.y * 0.5 + 0.5, 0.0, 1.0)) * 0.6;
    vec2 sp = p - vec2(0.0, 0.25);
    float sr = 0.45 + bass * 0.08;
    float sun = smoothstep(sr, sr - 0.01, length(sp));
    float stripes = step(0.0, sin(sp.y * 60.0 - iTime * 2.0));
    sun *= sp.y > -0.05 ? 1.0 : stripes;
    vec3 sunc = mix(vec3(1.0, 0.2, 0.5), vec3(1.0, 0.85, 0.2), clamp(sp.y / sr * 0.5 + 0.5, 0.0, 1.0));
    col += sunc * sun * (0.8 + beat * 0.4) + sunc * 0.12 * bass / (length(sp) + 0.3);
    if (p.y < -0.05) {
        float h = -0.05 - p.y;
        float z = 0.3 / h;
        float x = p.x * z;
        float gz = fract(z + iTime * 2.0), gx = fract(x);
        float line = smoothstep(0.05, 0.0, min(gz, 1.0 - gz)) + smoothstep(0.05, 0.0, min(gx, 1.0 - gx));
        col = vec3(0.02, 0.0, 0.05) + mix(vec3(1.0, 0.2, 0.8), tint.rgb, 0.3) * line
              * (0.5 + band(fract(abs(x) * 0.08))) * smoothstep(0.0, 0.3, h);
    }
    outc(col);
}
