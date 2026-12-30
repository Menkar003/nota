"""Темп, тональность и караоке по словам — из разбора песни (instruments / separate.py).

Ничего не пересчитывает звук: берёт удары барабанов, ноты и громкость голоса из готового json.
"""
from __future__ import annotations

import base64
import math

import numpy as np
from .i18n import T
from . import report

KEY_NAMES = [T("до"), T("до♯"), T("ре"), T("ми♭"), T("ми"), T("фа"), T("фа♯"), T("соль"), T("ля♭"), T("ля"), T("си♭"), T("си")]
# профили Крумхансла–Кесслера: насколько каждая ступень «своя» в мажоре и миноре
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
FPS = 100  # сетка для поиска темпа: 10 мс


def tempo(data: dict) -> tuple[float, float] | None:
    """(ударов в минуту, время первой доли) или None, если ритма не видно."""
    dur = float(data.get("duration") or 0)
    if dur < 10:
        return None
    dr = data.get("drums") or {}
    events = [(t, v * w) for name, w in (("kick", 1.0), ("snare", 0.8), ("hat", 0.35)) for t, v in dr.get(name, [])]
    if len(events) < 40:  # без барабанов — по началам нот
        events = [(n[0], 0.6) for k in ("bass", "keys", "guitar") for n in data.get(k, [])]
    if len(events) < 40:
        return None
    n = int(dur * FPS) + 1
    x = np.zeros(n)
    for t, v in events:
        i = int(t * FPS)
        if 0 <= i < n:
            x[i] += v
    # чуть размыть, чтобы удары «рядом с долей» тоже считались
    x = np.convolve(x, np.array([0.25, 0.5, 1.0, 0.5, 0.25]), mode="same")
    x -= x.mean()
    lo, hi = int(FPS * 60 / 200), int(FPS * 60 / 60)
    m = 1 << (2 * n - 1).bit_length()  # автокорреляция через FFT (в лоб — секунды на песню)
    f = np.fft.rfft(x, m)
    ac = np.fft.irfft(f * np.conj(f), m)[:hi + 2]
    best, score = None, -1e9
    for lag in range(lo, hi + 1):
        bpm = 60 * FPS / lag
        # удвоение/половина часто тоже «похожи»: предпочитаем привычные 80…160
        pref = math.exp(-0.5 * (math.log2(bpm / 120) / 0.6) ** 2)
        s = ac[lag] * (0.6 + 0.4 * pref) + 0.5 * ac[min(2 * lag, len(ac) - 1)] * (2 * lag < len(ac))
        if s > score:
            best, score = lag, s
    if best is None or ac[0] <= 0 or ac[best] < 0.12 * ac[0]:
        return None
    # точнее: параболой по соседям
    if lo < best < hi:
        a, b, c = ac[best - 1], ac[best], ac[best + 1]
        den = a - 2 * b + c
        lag = best + (0.5 * (a - c) / den if den else 0)
    else:
        lag = best
    period = lag / FPS
    # фаза: сдвиг сетки долей, на который попадает больше всего ударов
    ts = np.array([t for t, _ in events])
    vs = np.array([v for _, v in events])
    phases = np.linspace(0, period, 48, endpoint=False)
    hits = [float((vs * np.cos(2 * np.pi * (ts - p) / period)).sum()) for p in phases]
    phase = float(phases[int(np.argmax(hits))])
    return 60 / period, phase


def key(data: dict) -> tuple[int, bool] | None:
    """(тоника 0…11, минор?) по нотам баса, гитары и синтов — или None, если нот мало."""
    hist = np.zeros(12)
    count = 0
    for k, w in (("bass", 1.2), ("guitar", 1.0), ("keys", 1.0)):
        for a, b, m in data.get(k, []):
            hist[int(m) % 12] += min(b - a, 2.0) * w
            count += 1
    if count < 30 or hist.sum() <= 0:
        return None
    best, score = None, -2
    for tonic in range(12):
        h = np.roll(hist, -tonic)
        for minor, prof in ((False, MAJOR), (True, MINOR)):
            r = float(np.corrcoef(h, prof)[0, 1])
            if r > score:
                best, score = (tonic, minor), r
    return best if score > 0.4 else None


def key_name(k: tuple[int, bool] | None) -> str:
    if not k:
        return ""
    return KEY_NAMES[k[0]] + " " + (T("минор") if k[1] else T("мажор"))


def describe(data: dict | None) -> dict:
    """Всё сразу (считается один раз на песню)."""
    if not data:
        return {}
    out = {}
    try:
        t = tempo(data)
        if t:
            out["bpm"], out["phase"] = float(t[0]), float(t[1])
        out["key"] = key_name(key(data))
    except Exception:
        report.oops("темп и тональность")
    return out


def beat_line(info: dict, pos: float, playing: bool) -> list[tuple[str, str]]:
    """Кусочки строки «♩ 128 · ля минор  ● ○ ○ ○»: (текст, стиль)."""
    if not info.get("bpm") and not info.get("key"):
        return []
    parts = []
    if info.get("bpm"):
        bpm = info["bpm"]
        period = 60 / bpm
        x = (pos - info["phase"]) / period
        k = int(math.floor(x)) % 4
        frac = x - math.floor(x)
        on = playing and frac < 0.18
        parts.append(("♩ ", "bold #ffd166" if on else "#8a7a50"))
        parts.append((f"{bpm:.0f} BPM", "bold #e8e8f0"))
        if info.get("key"):
            parts.append(("  ·  ", "#4a4a60"))
    if info.get("key"):
        parts.append((info["key"], "#8de0d0"))
    if info.get("bpm"):
        parts.append(("   ", ""))
        for j in range(4):
            lit = playing and j == k
            parts.append(("● " if lit else "○ ", ("bold #ffd166" if j == 0 else "bold #e8e8f0") if lit else "#3a3a50"))
    return parts


def karaoke(line: str, vocals: bytes | None, t0: float, t1: float, pos: float) -> float:
    """Доля спетого в строке, целыми словами: слово загорается, когда голос до него «дошёл».

    Время между t0 и t1 делится по громкости голоса (там, где поют, время «идёт»),
    без данных — поровну. Возвращает долю символов (до конца последнего спетого слова)."""
    if not line or pos <= t0:
        return 0.0
    end = min(t1, t0 + 12.0)
    frac = None
    if vocals:
        a, b = int(t0 * 20), int(end * 20)
        seg = np.frombuffer(vocals[a:b], dtype=np.uint8).astype(float) if b > a else np.zeros(0)
        if len(seg) >= 4:
            floor = np.percentile(seg, 20)
            e = np.maximum(seg - floor, 0) + 1.0  # +1: и в тишине время чуть идёт
            cum = np.cumsum(e)
            i = int((pos - t0) * 20)
            frac = float(cum[min(max(i, 0), len(cum) - 1)] / cum[-1]) if cum[-1] > 0 else None
            # голос обычно кончается чуть раньше следующей строки: дотягиваем к 92 % строки
            frac = min(frac / 0.92, 1.0) if frac is not None else None
    if frac is None:
        frac = min(max((pos - t0) / min(end - t0, 8.0), 0), 1) if end > t0 else 1.0
    # слово загорается, когда «голос» прошёл его середину (раньше — с первой буквы: спешило)
    n = len(line)
    c = int(n * frac)
    if c <= 0:
        return 0.0
    if c >= n:
        return 1.0
    a = c
    while a > 0 and not line[a - 1].isspace():
        a -= 1
    b = c
    while b < n and not line[b].isspace():
        b += 1
    if c < (a + b) / 2:          # середину текущего слова ещё не пропели — светятся только прошлые
        b = a - 1 if a > 0 else 0
        if b <= 0:
            return 0.0
    return min((b + 0.5) / n, 1.0)


def vocals_env(data: dict | None) -> bytes | None:
    try:
        return base64.b64decode(data["env"]["vocals"]) if data and data.get("env", {}).get("vocals") else None
    except Exception:
        report.oops("громкость голоса")
        return None
