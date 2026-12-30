"""Время строк, отмеченное руками (T в zen). Это труд юзера, поэтому лежит не в кэше: ~/.local/share/nota/manual."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .align import text_key
from .kind import NAME

DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / NAME / "manual"


def _file(uid: str) -> Path:
    return DIR / (hashlib.sha1(uid.encode()).hexdigest() + ".json")


def load(uid: str, texts) -> list[float] | None:
    try:
        d = json.loads(_file(uid).read_text())
    except Exception:
        return None
    n = sum(1 for t in texts if t.strip())
    return d["times"] if d.get("text") == text_key(texts) and len(d.get("times", ())) == n else None


def save(uid: str, texts, times):
    DIR.mkdir(parents=True, exist_ok=True)
    f = _file(uid)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"uid": uid, "text": text_key(texts), "at": time.time(),
                               "times": [round(float(t), 2) for t in times],
                               "lrc": "\n".join(f"[{int(t // 60):02d}:{t % 60:05.2f}] {s}" for t, s in zip(times, texts))},
                              ensure_ascii=False, indent=0))
    tmp.replace(f)


def remove(uid: str) -> bool:
    """Убрать разметку (прошлая остаётся рядом как .old)."""
    f = _file(uid)
    if not f.exists():
        return False
    f.replace(f.with_suffix(".old"))
    return True
