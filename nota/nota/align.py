"""Точное время строк и букв: готовый текст ищется прямо в голосе (forced alignment, модель MMS_FA).

Голос (Demucs) → вероятности букв по 20 мс (tools/align.py, видеокарта) → здесь самый вероятный путь
по буквам текста. Между строками стоит «*» — туда уходят проигрыши и спетое, чего нет в тексте.

Хранится в ~/.cache/nota/align/<sha1 uid>.json:
{"v", "text": ключ текста, "ref": ключ времени с сайта или "", "verdict", "times": [с…], "chars": [[сотые с…]…], "q", "shift"}.
verdict: ok    — время строк поставлено по голосу;
         keep  — время с сайта верное, буквы по голосу;
         shift — время с сайта было сдвинуто целиком, поправлено на shift;
         low   — голос не разобрать: время с сайта (если есть) не трогаем, своего не придумываем.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
from pathlib import Path

import numpy as np
from .kind import NAME

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "align"
BETTER = CACHE.with_name("align-w2v")      # то же от w2v-bert (tools/tochnee.py), «Точнее» в «Настройках»
VERSION = 1
FRAME = 0.02
MIN_Q = 0.20          # ниже — чаще гроул/скрим, времени не верим (подобрано на 30 песнях, 2026-12-25)
VOCAB = {c: i for i, c in enumerate("-aienoutsrmkldghybpwcvjzf'qx")}
STAR = len(VOCAB)

_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
               "a b v g d e yo zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya i yi ye g".split()))
_TR.update({"æ": "ae", "ø": "o", "ð": "d", "þ": "th", "ß": "ss", "ł": "l", "đ": "d", "œ": "oe", "’": "'", "`": "'"})


# ---------------- хранение ----------------
def text_key(texts) -> str:
    return hashlib.sha1("\n".join(t.strip() for t in texts if t.strip()).encode()).hexdigest()


def ref_key(times) -> str:
    return hashlib.sha1(",".join(f"{t:.2f}" for t in times).encode()).hexdigest() if times is not None else ""


def _file(uid: str, better=False) -> Path:
    return (BETTER if better else CACHE) / (hashlib.sha1(uid.encode()).hexdigest() + ".json")


def load(uid: str, texts, ref=None, better=False) -> dict | None:
    """Разбор для этого же текста (и того же времени с сайта) или None."""
    try:
        d = json.loads(_file(uid, better).read_text())
    except Exception:
        return None
    if d.get("v") != VERSION or d.get("text") != text_key(texts) or d.get("ref") != ref_key(ref):
        return None
    n = sum(1 for t in texts if t.strip())
    return d if d["verdict"] == "low" or len(d.get("times", ())) == len(d.get("chars", ())) == n else None


def save(uid: str, texts, ref, res: dict, better=False):
    f = _file(uid, better)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"v": VERSION, "text": text_key(texts), "ref": ref_key(ref), "at": time.time(), **res}))
    tmp.replace(f)


# ---------------- буквы ----------------
def _unsung(line: str) -> set[int]:
    """Номера букв в пометках: [Припев], (x2)."""
    skip = set()
    for m in re.finditer(r"\[[^\]]*\]|\([^)]*\)", line):
        if m.group()[0] == "[" or m.group() != line.strip():
            skip.update(range(*m.span()))
    return skip


def romanize(line: str, uk: bool) -> list[tuple[int, int]]:
    """[(номер буквы в строке, код для модели)]; пометки в скобках ([Припев], (x2)) не поются."""
    skip = _unsung(line)
    out = []
    for i, c in enumerate(line):
        if i in skip:
            continue
        c = c.lower()[:1]
        s = {"г": "h", "и": "y"}.get(c) if uk else None
        s = s or _TR.get(c) or unicodedata.normalize("NFKD", c)
        out += [(i, VOCAB[x]) for x in s if x in VOCAB and x != "-"]
    return out


def is_uk(texts) -> bool:
    return sum(c in "іїєґ" for t in texts for c in t.lower()) > 3


def align(texts: list[str], em: np.ndarray):
    """em: [кадры, 28] лог-вероятности. → (начала строк, начала букв каждой строки, уверенность строк) или None."""
    uk = is_uk(texts)
    tok, own = [STAR], [(-1, -1)]
    has = 0
    for li, t in enumerate(texts):
        r = romanize(t, uk)
        has += bool(r)
        tok += [c for _, c in r] + ([STAR] if r else [])
        own += [(li, i) for i, _ in r] + ([(-1, -1)] if r else [])
    if has < max(3, 0.7 * len(texts)):
        return None                      # иероглифы и т. п. — в буквы модели не перевести
    return _path(texts, tok, own, np.pad(em.astype(np.float32), ((0, 0), (0, 1))))


def align_words(texts: list[str], em: np.ndarray, vocab: dict):
    """То же для w2v-bert: буквы как написаны, между словами «|» (на него же ложатся проигрыши)."""
    gap = vocab["|"]
    tok, own, has = [gap], [(-1, -1)], 0
    for li, line in enumerate(texts):
        skip = _unsung(line)
        n = len(tok)
        for m in re.finditer(r"\S+", line):
            c = [(i, vocab[x]) for i in range(*m.span()) if i not in skip
                 for x in unicodedata.normalize("NFKC", line[i]).lower().replace("ґ", "г").replace("’", "'").replace("`", "'")
                 if x != "|" and vocab.get(x, 0) > 1]
            if c:
                tok += [x for _, x in c] + [gap]
                own += [(li, i) for i, _ in c] + [(-1, -1)]
        has += len(tok) > n
    if has < max(3, 0.7 * len(texts)):
        return None
    return _path(texts, tok, own, em.astype(np.float32))


def _path(texts, tok, own, lp):
    """Самый вероятный путь по кодам tok; own — (строка, буква) каждого кода."""
    import torch
    import torchaudio.functional as F
    rep = sum(a == b for a, b in zip(tok, tok[1:]))
    if len(tok) + rep >= len(lp):
        return None                      # текста больше, чем может поместиться в песню
    lp = torch.from_numpy(lp)
    path, sc = F.forced_align(lp[None], torch.tensor([tok]), blank=0)
    sp = F.merge_tokens(path[0], sc[0].exp())
    if len(sp) != len(tok):
        return None
    ch = [{} for _ in texts]
    end = [0.0] * len(texts)
    q = [[] for _ in texts]
    for s, (li, i) in zip(sp, own):
        if li >= 0:
            ch[li].setdefault(i, s.start * FRAME)
            end[li] = s.end * FRAME
            q[li].append(s.score)
    start = np.array([min(c.values()) if c else np.nan for c in ch])
    ok = ~np.isnan(start)
    start = np.interp(np.arange(len(texts)), np.flatnonzero(ok), start[ok])
    chars = []
    for li, t in enumerate(texts):       # пробелы и знаки — вместе с предыдущей буквой; в конце — когда строка допета
        cur, row = start[li], []
        for i in range(len(t)):
            cur = ch[li].get(i, cur)
            row.append(cur)
        chars.append(row + [max(end[li], cur)])
    return start, chars, np.array([float(np.mean(x)) if x else 0.0 for x in q])


# ---------------- решение ----------------
def decide(texts, ref, al, strict=False) -> dict:
    """Что показывать: сверяет разбор со временем с сайта (ref — список или None). strict — спорит с сайтом, значит low."""
    low = {"verdict": "low", "q": 0.0}
    if al is None:
        return low
    start, chars, q = al
    Q = float(np.median(q))
    low["q"] = round(Q, 3)
    out = {"q": round(Q, 3), "shift": 0.0}
    if ref is not None:
        ref = np.asarray(ref, float)
        d = start - ref
        s = float(np.median(d))
        near = float(np.mean(np.abs(d - s) < 0.7))         # сколько строк сдвинуто одинаково
        out["near"] = round(near, 2)
        if near >= 0.5 and (Q >= MIN_Q or near >= 0.7):
            use = abs(s) >= 0.6
            base = ref + s if use else ref
            res = _pack(base, chars, start, tol=1.0)
            return {**out, **res, "verdict": "shift" if use else "keep", "shift": round(s, 2) if use else 0.0}
        if strict or Q < 0.30:
            return low
    elif Q < MIN_Q:
        return low
    return {**out, **_pack(start, chars, start, tol=1.0), "verdict": "ok"}


def _pack(base, chars, start, tol) -> dict:
    """Буквы внутри строки: где разбор согласен со временем строки — по голосу, иначе пусто (nota прикинет сама)."""
    base = np.maximum(np.maximum.accumulate(base), 0.0)
    rows = [[int(round(max(x, b) * 100)) for x in c] if abs(s - b) <= tol else [] for c, s, b in zip(chars, start, base)]
    return {"times": [round(float(b), 2) for b in base], "chars": rows}
