// лазерное шоу: лучи из центра, каждый — своя частота
void main() {
    vec2 p = uvc() + vec2(0.0, 0.9);   // лучи снизу, как со сцены
    vec3 col = vec3(0.0);
    for (int i = 0; i < 12; i++) {
        float fi = float(i);
        float dirs = mod(fi, 2.0) < 0.5 ? 1.0 : -1.0;
        float ang = 1.5708 + sin(iTime * (0.3 + fi * 0.05) * dirs + fi) * 0.9;
        vec2 dir = vec2(cos(ang), sin(ang));
        float along = dot(p, dir);
        float perp = abs(dot(p, vec2(-dir.y, dir.x)));
        float e = band(fi / 12.0);
        col += hue(fi / 12.0 + iTime * 0.05) * 0.0025 / (perp + 0.002) * step(0.0, along) * (0.15 + e * 1.3);
    }
    col += tint.rgb * 0.05 * (bass + beat) / (length(p) + 0.2);
    outc(col * 0.5);
}
