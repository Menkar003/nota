// гипнотическая спираль
void main() {
    vec2 p = uvc();
    float r = length(p), a = atan(p.y, p.x);
    float s = sin(a * 3.0 + log(r + 0.001) * (6.0 + mid * 4.0) - iTime * 3.0);
    float arms = smoothstep(0.0, 0.25, s) * smoothstep(0.0, 0.3, r);
    vec3 col = mix(hue(iTime * 0.04 + r * 0.3), tint.rgb, 0.3) * arms * (0.5 + band(fract(r * 0.6)) * 1.2);
    col += tint.rgb * 0.15 * bass / (r * 4.0 + 0.2);
    outc(col * (0.8 + beat * 0.4));
}
