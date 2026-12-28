// неоновый туннель: кольца летят навстречу, поворот от середины, вспышка на долю
void main() {
    vec2 p = uvc();
    p *= rot(iTime * 0.25 + mid * 0.6);
    float r = length(p), a = atan(p.y, p.x);
    float z = 1.6 / max(r, 0.02) + iTime * 2.4;
    float seg = 8.0 + floor(bass * 4.0);
    float rings = smoothstep(0.07, 0.0, 0.5 - abs(fract(z) - 0.5));
    float spokes = smoothstep(0.04, 0.0, 0.5 - abs(fract(a / 6.28318 * seg + z * 0.15) - 0.5)) * 0.5;
    float e = band(fract(z * 0.13));
    vec3 col = hue(z * 0.05 + iTime * 0.03) * (rings * (0.6 + 2.2 * e) + spokes * (0.3 + treb));
    col = mix(col, col * tint.rgb * 2.0, 0.35);
    col *= smoothstep(0.0, 0.35, r) * (1.0 + beat * 0.8);
    col += tint.rgb * 0.08 * bass / (r * 6.0 + 0.3);
    outc(col * 0.8);
}
