// кольца: спектр по кругу, каждая полоса — свой светящийся пульс
void main() {
    vec2 p = uvc();
    float r = length(p), a = atan(p.y, p.x) / 6.28318 + 0.5;
    float x = abs(a * 2.0 - 1.0);              // симметрично: бас сверху, верха снизу
    float e = band(x);
    float rad = 0.45 + e * 0.55;
    float ring = 0.01 / abs(r - rad) ;
    float ring2 = 0.006 / abs(r - (0.3 + bass * 0.25));
    float wave = 0.004 / abs(r - 1.2 - 0.08 * sin(a * 40.0 + iTime * 3.0) * mid);
    vec3 col = hue(x * 0.5 + iTime * 0.03) * ring * (0.5 + e)
             + tint.rgb * ring2 * (1.0 + beat)
             + hue(iTime * 0.05 + 0.5) * wave * 0.6;
    col += hue(r * 0.4 - iTime * 0.1) * 0.05 * bass / (r + 0.2);
    outc(col * 0.6);
}
