"""Своё время строк для текста без таймингов («примерная синхронизация»).

1) Whisper распознаёт слова в вырезанном голосе (Demucs) → надёжные совпадения со словами текста
   становятся опорами («эта строка начинается здесь»).
2) Остальные строки раскладываются по паузам голоса: динамика подбирает начала строк так, чтобы
   время пения между ними было пропорционально длине строки, и проходит через опоры.

Хранится отдельно от кэша текстов: ~/.cache/nota/lyrsync/<sha1 пути>.json
{"lrc": "[mm:ss.xx] строка\\n…", "text": sha1 исходного текста, "anchors": N, "lines": M, "at": …}.
Если текст песни поменялся (другой sha1) — запись не используется.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path

import numpy as np
from .kind import NAME

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "lyrsync"
MIN_ANCHORS, MIN_SHARE = 3, 0.15
BLOCK_CHARS, LONG_WORD = 8, 7       # надёжная опора: ≥2 слова подряд и столько букв, или одно длинное слово
ANCHOR_W, ANCHOR_CAP = 1.0, 4.0   # опора: штраф (отход/1,2 с)², не больше 4
RATE = 20          # громкость голоса: 20 значений в секунду (как env в separate.py)
VERSION = 1


# ---------------- хранение ----------------
def text_key(lines: list[str]) -> str:
    return hashlib.sha1("\n".join(l.strip() for l in lines if l.strip()).encode()).hexdigest()


def _file(path: str) -> Path:
    return CACHE / (hashlib.sha1(path.encode()).hexdigest() + ".json")


def load(path: str, lines: list[str]) -> list[tuple[float, str]] | None:
    """Готовые времена для этих строк (только непустые), если текст тот же."""
    try:
        d = json.loads(_file(path).read_text())
    except Exception:
        return None
    if d.get("text") != text_key(lines) or not d.get("times"):
        return None
    texts = [l.strip() for l in lines if l.strip()]
    if len(d["times"]) != len(texts):
        return None
    return list(zip(d["times"], texts))


def tried(path: str, lines: list[str]) -> bool:
    """Для этого текста уже считали (удачно или нет) — второй раз не надо."""
    try:
        return json.loads(_file(path).read_text()).get("text") == text_key(lines)
    except Exception:
        return False


def enough(n_anchors: int, n_lines: int) -> bool:
    """Мало опор (гроул/скрим — Whisper слов не узнал) → по одному голосу ошибка 20–30 с: лучше не двигать."""
    return n_anchors >= max(MIN_ANCHORS, MIN_SHARE * n_lines)


def save_fail(path: str, lines: list[str], anchors: int):
    CACHE.mkdir(parents=True, exist_ok=True)
    _file(path).write_text(json.dumps({"v": VERSION, "text": text_key(lines), "fail": True,
                                       "anchors": int(anchors), "at": time.time()}))


def save(path: str, lines: list[str], times: list[float], anchors: int):
    CACHE.mkdir(parents=True, exist_ok=True)
    texts = [l.strip() for l in lines if l.strip()]
    _file(path).write_text(json.dumps({
        "v": VERSION, "text": text_key(lines), "times": [round(float(t), 2) for t in times],
        "anchors": int(anchors), "lines": len(texts), "at": time.time(),
        "lrc": "\n".join(f"[{int(t // 60):02d}:{t % 60:05.2f}] {s}" for t, s in zip(times, texts)),
    }, ensure_ascii=False, indent=0))


# ---------------- опоры по словам ----------------
def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower().replace("ё", "е"))


def _sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4]:
        return 0.6
    return 0.0


def _align(a: list[str], b: list[str]) -> list[tuple[int, int]]:
    """Глобальное выравнивание по порядку (Нидлман–Вунш): пары (слово текста, слово распознанного).
    В отличие от «самого длинного совпадения» повторы припева встают каждый на своё место."""
    n, m = len(a), len(b)
    GAP = -0.25
    H = [[0.0] * (m + 1) for _ in range(n + 1)]
    D = [[0] * (m + 1) for _ in range(n + 1)]       # 0 — по диагонали, 1 — пропуск слова текста, 2 — пропуск распознанного
    for i in range(1, n + 1):
        H[i][0], D[i][0] = H[i - 1][0] + GAP, 1
    for j in range(1, m + 1):
        H[0][j], D[0][j] = H[0][j - 1] + GAP, 2
    for i in range(1, n + 1):
        ai, Hi, Hp, Di = a[i - 1], H[i], H[i - 1], D[i]
        for j in range(1, m + 1):
            s = _sim(ai, b[j - 1])
            d = Hp[j - 1] + (s if s > 0 else -0.6)
            u = Hp[j] + GAP
            l = Hi[j - 1] + GAP
            if d >= u and d >= l:
                Hi[j], Di[j] = d, 0
            elif u >= l:
                Hi[j], Di[j] = u, 1
            else:
                Hi[j], Di[j] = l, 2
    out, i, j = [], n, m
    while i > 0 and j > 0:
        k = D[i][j]
        if k == 0:
            if _sim(a[i - 1], b[j - 1]) > 0:
                out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif k == 1:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def anchors(texts: list[str], words: list[tuple[float, float, str]]) -> dict[int, float]:
    """{номер строки: время начала} по надёжным совпадениям слов:
    ≥2 совпавших слова подряд (≥BLOCK_CHARS букв вместе) или одно длинное слово (≥LONG_WORD)."""
    lw = [(i, _norm(w)) for i, t in enumerate(texts) for w in t.split() if _norm(w)]
    a = [w for _, w in lw]
    tw = [_norm(w) for _, _, w in words]
    if not a or not tw:
        return {}
    first = {}
    for k, (li, _) in enumerate(lw):
        first.setdefault(li, k)
    pairs = _align(a, tw)
    pm = dict(pairs)
    match = {}
    for ia, jb in pairs:
        run = [x for x in (ia - 1, ia, ia + 1) if x in pm and abs(pm[x] - jb) == abs(x - ia)]
        chars = sum(len(a[x]) for x in run)
        if (len(run) >= 2 and chars >= BLOCK_CHARS) or len(a[ia]) >= LONG_WORD:
            match[ia] = jb
    out = {}
    for k, (li, _) in enumerate(lw):
        if li in out or k not in match:
            continue
        pos = k - first[li]
        if pos <= 2:     # первое-третье слово строки: начало строки чуть раньше
            out[li] = max(words[match[k]][0] - 0.3 * pos, 0.0)
    # времена обязаны расти (выравнивание это и так даёт, но Whisper иногда путает время слов)
    keep, last = {}, -1.0
    for li in sorted(out):
        if out[li] > last + 0.3:
            keep[li] = out[li]
            last = out[li]
    return keep


# ---------------- раскладка по голосу ----------------
def _voiced(env: bytes):
    x = np.frombuffer(env, dtype=np.uint8).astype(float)
    x = np.convolve(x, np.ones(5) / 5, mode="same")
    floor, peak = np.percentile(x, 20), np.percentile(x, 97)
    if peak - floor < 4:
        return None
    return x > floor + 0.22 * (peak - floor)


def place(texts: list[str], env: bytes | None, fixed: dict[int, float] | None = None,
          step=5, pen=0.6, gap=0.3) -> list[float] | None:
    """Начала строк. Кандидаты — начала фраз после паузы (без штрафа) и каждые 0,25 с пения (со штрафом);
    опора тянет строку к себе (мягко: если по голосу выходит совсем иначе, голос может перевесить)."""
    fixed = fixed or {}
    nl = len(texts)
    on = _voiced(env) if env else None
    if on is None or nl == 0:
        return None
    idx = np.flatnonzero(on)
    if len(idx) < RATE:
        return None
    starts, prev_on = set(), -999
    for i in idx:
        if i - prev_on > gap * RATE:
            starts.add(int(i))
        prev_on = i
    extra = {int(round(t * RATE)) for t in fixed.values()}
    cand = sorted(starts | set(idx[::step].tolist()) | extra)
    C = np.array(cand)
    P = np.array([0.0 if c in starts or c in extra else pen for c in cand])
    cv = np.concatenate([[0], np.cumsum(on)]) / RATE
    end = int(idx[-1]) + 1
    m = len(C)
    if m < nl:
        return None
    w = np.array([len(t) + 6 for t in texts], float)
    exp = w * max(cv[end] - cv[C[0]], 1.0) / w.sum()
    BIG = 1e9
    AP = np.zeros((nl, m))   # штраф за отход от опоры
    for li, t in fixed.items():
        if 0 <= li < nl:
            AP[li] = ANCHOR_W * np.minimum(((C / RATE - t) / 1.2) ** 2, ANCHOR_CAP)
    cost = np.full((nl, m), BIG)
    back = np.zeros((nl, m), int)
    cost[0] = P + 0.002 * np.arange(m) + AP[0]
    for li in range(1, nl):
        prev = cost[li - 1]
        e = exp[li - 1]
        for b in range(li, m):
            v = cv[C[b]] - cv[C[li - 1:b]]
            c = prev[li - 1:b] + np.log((v + 0.5) / (e + 0.5)) ** 2 + P[b] + AP[li, b]
            k = int(np.argmin(c))
            cost[li, b], back[li, b] = c[k], k + li - 1
    fin = cost[nl - 1] + np.log((cv[end] - cv[C] + 0.5) / (exp[-1] + 0.5)) ** 2
    b = int(np.argmin(fin))
    if fin[b] >= BIG:
        return None
    out = [b]
    for li in range(nl - 1, 0, -1):
        b = back[li, b]
        out.append(b)
    times = [C[j] / RATE for j in reversed(out)]
    for li, t in fixed.items():     # опора точнее сетки
        if 0 <= li < nl and abs(times[li] - t) <= 1.0:
            times[li] = t
    return times


def env_from_audio(y, sr=16000) -> bytes:
    hop = sr // RATE
    n = len(y) // hop
    r = np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(1))
    top = float(np.percentile(r, 98)) + 1e-9
    return np.clip(r / top * 255, 0, 255).astype(np.uint8).tobytes()


def env_b64(s: str) -> bytes:
    return base64.b64decode(s)
