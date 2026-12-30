"""Время каждого слова из открытых API: Better Lyrics (docs.betterlyrics.org), а чего там нет — LRCMux (lrcmux.dev/docs).
Буквы загораются вместе с голосом без разбора песни.

Better Lyrics: ключ не нужен для песен, что у них уже есть; нет песни — ответ 401. LRCMux: ключа нет, 45 запросов в час.
Нет нигде — спросим через неделю. Пользуемся только описанными в документации адресами, частоту («429») уважаем. Принимаем, только если это та же песня: сходятся длина и слова.
Хранится в ~/.cache/nota/words/<sha1 uid>.json: {"v", "at", "dur", "level": word/line, "lines": [[начало, конец, текст, [сотые секунды букв]]…]} или {"miss"}.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import os
import re
import statistics
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from .net import fetch_json
from .kind import NAME

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "words"
API = "https://api.betterlyrics.org/getLyrics?"
MUX = "https://api.lrcmux.dev/get?"
VERSION = 2                     # 2 — появилась вторая база: прежние «нет такой» переспросить
MISS_RETRY = 7 * 24 * 3600
UA = "nota/0.4 (music player)"
_quiet = {API: 0.0, MUX: 0.0}   # до этого времени не спрашивать: просили реже
_ROLE = "{http://www.w3.org/ns/ttml#metadata}role"
_TIMING = "timing"
_BAD = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def _file(uid: str) -> Path:
    return CACHE / (hashlib.sha1(uid.encode()).hexdigest() + ".json")


def _sec(s) -> float | None:
    """«1:44.387», «0:01:44.387», «20.716», «20.716s» → секунды."""
    m = re.fullmatch(r"(?:(?:(\d{1,2}):)?(\d{1,3}):)?(\d{1,5}(?:\.\d{1,6})?)s?", (s or "").strip())
    return int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + float(m[3]) if m else None


def parse(ttml: str) -> dict | None:
    """TTML → строки с временем букв. Подпевки (x-bg), переводы и латиница пропускаются."""
    if re.search(r"<!(DOCTYPE|ENTITY)", ttml, re.I):       # настоящему тексту не нужны, а разбор ими вешают
        return None
    root = ET.fromstring(ttml)
    name = lambda e: e.tag.rsplit("}", 1)[-1]
    body = next((e for e in root.iter() if name(e) == "body"), None)
    if body is None:
        return None
    lines, timed = [], 0
    for p in [e for e in body.iter() if name(e) == "p"][:4000]:
        b, e = _sec(p.get("begin")), _sec(p.get("end"))
        text, row, own = [], [], 0

        def put(s, t0, t1):
            s = _BAD.sub(" ", s or "")
            for k, c in enumerate(s):
                if c == " " and (not text or text[-1] == " "):
                    continue
                text.append(c)
                row.append(t0 + (t1 - t0) * k / len(s))

        put(p.text, b or 0.0, b or 0.0)
        last = b or 0.0
        for sp in p:
            t0, t1 = _sec(sp.get("begin")), _sec(sp.get("end"))
            if not sp.get(_ROLE) and t0 is not None and t1 is not None and t1 >= t0:
                put("".join(sp.itertext()), t0, t1)
                last, own = t1, own + 1
            elif not sp.get(_ROLE):
                put("".join(sp.itertext()), last, last)
            put(sp.tail, last, last)
        while text and text[-1] == " ":
            text.pop(), row.pop()
        if not text or len(text) > 1000 or (b is None and not own):
            continue
        b = row[0] if own else b
        e = max(last, b) if own else max(e or b, b)
        for k in range(1, len(row)):
            row[k] = max(row[k], row[k - 1])
        timed += bool(own)
        lines.append([round(b, 2), round(e, 2), "".join(text), [int(round(x * 100)) for x in row + [max(e, row[-1])]] if own else []])
    if not lines or (not timed and not any(x[0] for x in lines)):
        return None
    lines.sort(key=lambda x: x[0])
    return {"dur": _sec(body.get("dur")) or 0.0, "level": "word" if timed >= 0.6 * len(lines) else "line", "lines": lines}


def _read(uid: str) -> dict | None:
    try:
        d = json.loads(_file(uid).read_text())
        return d if d.get("v") == VERSION and (not d.get("miss") or time.time() - d["at"] < MISS_RETRY) else None
    except Exception:  # noqa: BLE001 — нет или испорчено
        return None


def parse_mux(d) -> dict | None:
    """Ответ LRCMux → то же, что parse. Берём только со временем слов."""
    if not isinstance(d, dict) or d.get("meta", {}).get("level") != "word":
        return None
    lines, timed = [], 0
    for x in d["lines"][:4000]:
        if x.get("start") is None or not (x.get("text") or "").strip():
            continue
        b, e = x["start"] / 1000, max(x.get("end") or 0, x["start"]) / 1000
        text, row, t1 = [], [], b
        for w in (x.get("words") or [])[:400]:
            t0, t1 = w["start"] / 1000, max(w["end"], w["start"]) / 1000
            s = _BAD.sub(" ", w["text"])
            for k, c in enumerate(s):
                if c != " " or (text and text[-1] != " "):
                    text.append(c)
                    row.append(t0 + (t1 - t0) * k / len(s))
        while text and text[-1] == " ":
            text.pop(), row.pop()
        if len(text) > 1000:
            continue
        if text:
            timed += 1
            for k in range(1, len(row)):
                row[k] = max(row[k], row[k - 1])
            lines.append([round(row[0], 2), round(max(e, t1), 2), "".join(text), [int(round(v * 100)) for v in row + [max(t1, row[-1])]]])
        else:
            lines.append([round(b, 2), round(e, 2), _BAD.sub(" ", x["text"]).strip()[:1000], []])
    if not lines or timed < 0.6 * len(lines):
        return None
    lines.sort(key=lambda x: x[0])
    return {"dur": float((d.get("track") or {}).get("duration") or 0), "level": "word", "lines": lines}


def _ask(api, q, read, none) -> tuple[dict | None, bool]:
    """(ответ, ясно ли): не ясно — нет сети, сайт сломан или просит реже, это не «нет такой песни»."""
    if time.monotonic() < _quiet[api]:
        return None, False
    try:
        return read(fetch_json(api + urllib.parse.urlencode(q), 12, {"User-Agent": UA}, 2_000_000)), True
    except urllib.error.HTTPError as e:
        if e.code in none:
            return None, True
        wait = (e.headers.get("Retry-After") or "") if e.headers else ""
        if e.code == 429 or api == API:            # LRCMux отвечает 503 и на одну песню — остальные спрашивать можно
            _quiet[api] = time.monotonic() + max(60, min(int(wait), 3600) if wait.isdigit() and len(wait) < 6 else 0)
        return None, False
    except (OSError, TimeoutError):
        return None, False
    except Exception as e:  # noqa: BLE001
        print("нота: время слов не разобралось:", type(e).__name__, str(e)[:120])
        return None, True


def fetch(uid: str, artist: str, title: str, album: str, duration: float) -> bool:
    """Спросить сайты, если ещё не спрашивали. True — появилось новое."""
    if _read(uid) or not artist or not title:
        return False
    q = {"s": title, "a": artist, **({"al": album} if album else {}), **({"d": int(round(duration))} if duration else {})}
    got, sure = _ask(API, q, lambda a: parse(a["ttml"]) if isinstance(a, dict) and isinstance(a.get("ttml"), str) else None, (401, 404, 422))
    if not got or got["level"] != "word":
        q = {"title": title, "artist": artist, "level": "word", "strict": "true", **({"album": album} if album else {}), **({"duration": int(round(duration))} if duration else {})}
        more, sure2 = _ask(MUX, q, parse_mux, (400, 404, 422))
        got, sure = more or got, sure and sure2
    if not got and not sure:
        return False                               # в другой раз
    CACHE.mkdir(parents=True, exist_ok=True)
    f = _file(uid)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"v": VERSION, "at": time.time(), **(got or {"miss": True})}, ensure_ascii=False))
    tmp.replace(f)
    return bool(got)


def _key(s: str) -> str:
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", s.casefold().replace("ё", "е"))
    return " ".join(re.findall(r"[^\W_]+", s.replace("'", "").replace("’", "")))


def load(uid: str, texts, ref, duration: float):
    """[(время, текст)], [время букв] — или None. texts, ref — строки и время, что уже есть (могут быть None): по ним проверка и сдвиг."""
    d = _read(uid)
    if not d or d.get("miss"):
        return None
    try:
        rows, dur = d["lines"], d["dur"]
        off = abs(dur - duration) if dur and duration else None
        if d["level"] != "word" and ref is not None:
            return None                            # время строк уже есть, лучше не станет
        shift = 0.0
        if texts:
            a = set(_key(" ".join(texts)).split())
            b = set(_key(" ".join(r[2] for r in rows)).split())
            if len(a & b) < 0.6 * max(len(a), len(b), 1):
                return None                        # другая песня, другой язык или другая версия
        if texts and ref is not None:              # время с YouTube — про эту самую запись, ему и верим
            ka, kb = [_key(t) for t in texts], [_key(r[2]) for r in rows]
            m = [(ref[x.a + k], rows[x.b + k][0]) for x in difflib.SequenceMatcher(None, ka, kb, False).get_matching_blocks() for k in range(x.size) if ka[x.a + k]]
            if len(m) < max(3, 0.3 * min(len(ka), len(kb))):
                return None
            dif = [x - y for x, y in m]
            s = statistics.median(dif)
            if sum(abs(x - s) < 1.0 for x in dif) < 0.6 * len(dif):
                return None                        # то спешит, то отстаёт: другая запись
            shift = s if abs(s) >= 0.6 else 0.0
        elif off is None or off > (4 if texts else 2.5):
            return None
        lines, chars = [], []
        for i, (t0, t1, text, row) in enumerate(rows):
            t0, t1 = max(t0 + shift, 0.0), max(t1 + shift, 0.0)
            if not (math.isfinite(t0) and isinstance(text, str)) or (row and len(row) != len(text) + 1):
                return None
            lines.append((t0, text))
            chars.append([max(int(c + shift * 100), 0) for c in row])
            if i + 1 < len(rows) and rows[i + 1][0] + shift - t1 >= 7:      # проигрыш
                lines.append((t1 + 0.5, ""))
                chars.append([])
        return lines, chars
    except Exception as e:  # noqa: BLE001 — испорченный кэш
        print("нота: время слов:", type(e).__name__, str(e)[:120])
        return None
