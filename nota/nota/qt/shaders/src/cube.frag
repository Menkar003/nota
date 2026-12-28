// неоновый куб: вращающийся каркас, рёбра светятся
float seg(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h); }
vec2 proj(vec3 v, float t, float s) {
    v.xz = rot(t) * v.xz; v.yz = rot(t * 0.7) * v.yz; v.xy = rot(t * 0.3) * v.xy;
    return v.xy * s / (v.z + 3.0);
}
void main() {
    vec2 p = uvc();
    float t = iTime * 0.6, s = 1.6 + bass * 0.6;
    float d = 9.0;
    for (int i = 0; i < 8; i++) {
        float fi = float(i);
        vec3 a = vec3(mod(fi, 2.0) * 2.0 - 1.0, mod(floor(fi / 2.0), 2.0) * 2.0 - 1.0, floor(fi / 4.0) * 2.0 - 1.0);
        vec2 pa = proj(a, t, s);
        if (a.x < 0.0) d = min(d, seg(p, pa, proj(a + vec3(2.0, 0.0, 0.0), t, s)));
        if (a.y < 0.0) d = min(d, seg(p, pa, proj(a + vec3(0.0, 2.0, 0.0), t, s)));
        if (a.z < 0.0) d = min(d, seg(p, pa, proj(a + vec3(0.0, 0.0, 2.0), t, s)));
    }
    vec3 c = mix(hue(iTime * 0.05), tint.rgb, 0.4);
    vec3 col = c * 0.006 / (d + 0.004) * (0.5 + mid + beat * 0.5);
    col += c * 0.05 * bass / (length(p) + 0.3);
    outc(col);
}
