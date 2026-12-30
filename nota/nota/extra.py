"""Слова для песен, которых нет в сети: от другой версии этой же песни или «на слух» (tools/heard.py).

~/.cache/nota/lyrics-extra/<sha1 uid>.json: {"kind": "version" | "heard" | "instr" | "none", "lines": […], "from": …}
none — слушали, но моделям верить нельзя (гроул): второй раз не слушать."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import time
from pathlib import Path
from .kind import NAME

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "lyrics-extra"
MIN_AGREE = 0.60      # Qwen и Whisper услышали одно и то же (30 песен, 2026-12-25: выше — ошибка слов ~17 %)
LINE_AGREE = 0.40     # строка, где модели разошлись сильнее, выбрасывается


def _file(uid: str) -> Path:
    return CACHE / (hashlib.sha1(uid.encode()).hexdigest() + ".json")


def load(uid: str) -> dict | None:
    try:
        return json.loads(_file(uid).read_text())
    except Exception:
        return None


def save(uid: str, kind: str, lines=(), **kw):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = _file(uid)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"kind": kind, "lines": list(lines), "at": time.time(), **kw}, ensure_ascii=False))
    tmp.replace(f)


def words(s: str) -> list[str]:
    return re.findall(r"\w+", s.lower().replace("ё", "е").replace("'", "").replace("’", ""))


def phrases(text: str) -> list[str]:
    """Сплошной текст модели → строки по знакам препинания, 3–9 слов."""
    out, cur = [], ""
    for part in re.findall(r"[^,.!?;:…]+[,.!?;:…]*", text):
        ws = part.split()
        while len(ws) > 9:
            if cur:
                out.append(cur); cur = ""
            out.append(" ".join(ws[:7])); ws = ws[7:]
        p = " ".join(ws)
        if cur and len(cur.split()) + len(ws) > 9:
            out.append(cur); cur = ""
        cur = (cur + " " + p).strip()
        if len(cur.split()) >= 4 or re.search(r"[.!?…]$", cur):
            out.append(cur); cur = ""
    return [x.strip(" ,;:") for x in out + [cur] if words(x)]


def combine(qwen: list[str], whisper: str) -> tuple[float, list[str]]:
    """→ (согласие моделей 0..1, строки, которым можно верить). Повтор по кругу (зацикливание) режется."""
    lines = [p for t in qwen for p in phrases(t)]
    keep = []
    for l in lines:
        if len(keep) >= 6 and all(words(k) == words(l) for k in keep[-6:]):
            continue
        keep.append(l)
    a = [(i, w) for i, l in enumerate(keep) for w in words(l)]
    b = words(whisper)
    qa = [w for _, w in a]
    hit = [0] * len(keep)
    m = 0
    for x in difflib.SequenceMatcher(None, qa, b, autojunk=False).get_matching_blocks():
        m += x.size
        for k in range(x.a, x.a + x.size):
            hit[a[k][0]] += 1
    agree = 2 * m / max(len(qa) + len(b), 1)
    return agree, [l for l, h in zip(keep, hit) if h >= LINE_AGREE * len(words(l))]
