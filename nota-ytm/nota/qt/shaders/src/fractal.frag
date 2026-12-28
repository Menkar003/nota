// фрактал: множество Жюлиа — завитки плавно меняют форму, бас толкает зум
void main() {
    vec2 z = rot(iTime * 0.05) * uvc() * (1.25 - bass * 0.25);
    vec2 c = 0.7885 * vec2(cos(iTime * 0.15), sin(iTime * 0.15));
    float it = 0.0;
    for (int i = 0; i < 80; i++) {
        z = vec2(z.x * z.x - z.y * z.y, 2.0 * z.x * z.y) + c;
        if (dot(z, z) > 16.0) break;
        it += 1.0;
    }
    float v = (it - log2(log2(max(dot(z, z), 1.0001))) + 4.0) / 80.0;
    vec3 col = it > 79.0 ? tint.rgb * 0.08 : hue(v * 3.0 + iTime * 0.05) * pow(clamp(v, 0.0, 1.0), 0.6) * (0.4 + band(fract(v * 4.0)) * 1.2);
    outc(col * (0.9 + beat * 0.4));
}
