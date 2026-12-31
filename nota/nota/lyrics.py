"""Тексты песен: из тегов файла, из .lrc рядом с файлом или с lrclib.net (бесплатно, без ключа).

Синхронный текст (с временем строк) подсвечивается по ходу песни, обычный — прокручивается
пропорционально прогрессу. Скачанное кэшируется в ~/.cache/nota/lyrics.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .net import fetch_json

import mutagen
from .kind import NAME
from . import report

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "lyrics"
MISS_RETRY = 7 * 24 * 3600  # «не нашлось» переспрашиваем через неделю
UA = "nota (music player)"
MISS_V = 2                  # 2 — появился поиск текста в YouTube Music: прежние «не нашлось» переспросить
better = False              # «Время слов: точнее» — разбор w2v-bert, где он есть, главнее обычного

_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,6})?)\]")      # длина ограничена: число из 400 цифр роняло разбор


@dataclass
class Lyrics:
    lines: list[tuple[float | None, str]] = field(default_factory=list)
    synced: bool = False
    source: str = ""
    instrumental: bool = False
    chars: list | None = None   # время каждой буквы (сотые секунды) по строкам lines; [] — у строки нет
    tag: str = ""               # чем поставлено время: manual / ok / keep / shift / low (nota/align.py), words (nota/words.py)
    asking: bool = False        # время слов ещё спрашивают у сайта
    rough: bool = False         # «Точнее» включено, а эту песню w2v-bert ещё не слушал
    half: bool = False          # сайт дал время строк, но не букв, а обычный разбор эту песню ещё не слушал
    srv: bool = False           # время пришло готовым с общего сервера (nota/share.py)

    def unheard(self) -> bool:
        """Есть что искать в голосе."""
        return not self.tag or self.rough or self.half

    def index_at(self, pos: float) -> int:
        """Номер текущей строки синхронного текста."""
        idx = -1
        for i, (t, _) in enumerate(self.lines):
            if t is not None and t <= pos + 0.03:
                idx = i
            elif t is not None:
                break
        return idx


def parse(text: str) -> tuple[list[tuple[float | None, str]], bool]:
    lines, synced = [], False
    for raw in text[:400_000].replace("\r", "").split("\n")[:4000]:       # песен длиннее не бывает, а окно от таких встанет
        raw = raw[:1000]
        stamps = _TIME.findall(raw)
        body = _TIME.sub("", raw).strip()
        if stamps:
            synced = True
            for m, s in stamps:
                lines.append((int(m) * 60 + float(s.replace(":", ".")), body))
        elif re.match(r"^\[[a-z]+:.*\]$", raw.strip(), re.I):
            continue  # [ar: …], [ti: …] — служебное
        else:
            lines.append((None, raw.strip()))
    if synced:
        lines = sorted((l for l in lines if l[0] is not None), key=lambda l: l[0])
    else:
        # убрать пустые строки в начале/конце
        while lines and not lines[0][1]:
            lines.pop(0)
        while lines and not lines[-1][1]:
            lines.pop()
    return lines, synced


_INSTR = re.compile(r"instrumental|инструментал|інструментал", re.I)
_INSTR_LINE = re.compile(r"^\W*(instrumental|инструментал\w*|інструментал\w*)\W*$", re.I)


def is_instrumental_name(*names: str) -> bool:
    """«Песня (Instrumental)», альбом «… (Instrumental Version)» — у такой песни слов нет."""
    return any(n and _INSTR.search(n) for n in names)


def _instr_text(lines) -> bool:
    """Текст, где кроме слова «Instrumental» только пометки в скобках ([I Dance of the fay] …)."""
    body = [t for _, t in lines if t and t.strip()]
    return (any(_INSTR_LINE.match(t) for t in body)
            and all(_INSTR_LINE.match(t) or re.match(r"^[\[\(].*[\]\)]$", t.strip()) for t in body))


def _make(text: str, source: str) -> Lyrics | None:
    if not text or not text.strip():
        return None
    lines, synced = parse(text)
    if not lines:
        return None
    if _instr_text(lines):
        return Lyrics([], False, source, instrumental=True)
    return Lyrics(lines, synced, source)


def from_file(path: str) -> Lyrics | None:
    # .lrc рядом: «Песня.flac» → «Песня.lrc»
    lrc = os.path.splitext(path)[0] + ".lrc"
    if os.path.exists(lrc):
        try:
            return _make(Path(lrc).read_text(errors="replace"), "файл .lrc")
        except OSError:
            pass
    try:
        f = mutagen.File(path)
    except Exception:
        report.oops("текст в тегах")
        return None
    if f is None or f.tags is None:
        return None
    tags = f.tags
    try:
        keys = list(tags.keys())
    except Exception:
        return None
    # ID3: синхронный SYLT, обычный USLT
    for k in keys:
        if str(k).startswith("SYLT"):
            fr = tags[k]
            try:
                lines = [(ms / 1000, txt.strip()) for txt, ms in fr.text]
                if lines:
                    return Lyrics(lines, True, "теги")
            except Exception:
                pass
    for k in keys:
        if str(k).startswith("USLT"):
            ly = _make(str(tags[k].text), "теги")
            if ly:
                return ly
    for k in ("LYRICS", "lyrics", "UNSYNCEDLYRICS", "unsyncedlyrics", "SYNCEDLYRICS", "\xa9lyr"):
        if k in keys:
            v = tags[k]
            ly = _make(str(v[0] if isinstance(v, list) else v), "теги")
            if ly:
                return ly
    return None


def _cache_file(path: str) -> Path:
    return CACHE / (hashlib.sha1(path.encode()).hexdigest() + ".json")


def from_cache(path: str) -> tuple[bool, Lyrics | None]:
    """(есть ли запись в кэше, текст)."""
    f = _cache_file(path)
    try:
        d = json.loads(f.read_text())
        if d.get("miss"):
            return d.get("v") == MISS_V and time.time() - d.get("at", 0) < MISS_RETRY, None
        m = d.get("match") or {}
        if d.get("instrumental") or is_instrumental_name(m.get("track") or "", m.get("album") or ""):
            return True, Lyrics([], False, "lrclib", instrumental=True)
        return True, _make(d.get("synced") or d.get("plain") or "", "lrclib")
    except Exception:  # noqa: BLE001 — записи нет или она испорчена: спросить заново
        report.oops("текст из кэша")
        return False, None


net_error = False   # последняя попытка не дошла до lrclib (нет сети / долго отвечал)


MIN_GAP = 0.0        # пауза между запросами (массовый поиск ставит ~1 с, чтобы сайт не злился)
_gap_lock = threading.Lock()
_last_req = 0.0


def _get(url: str):
    """lrclib бывает медленным: ждём до 20 с и пробуем второй раз; на 429 «слишком часто» — ждём и повторяем."""
    global _last_req, MIN_GAP
    last = None
    tries = [12, 20]
    k = 0
    while k < len(tries):
        if MIN_GAP:
            with _gap_lock:
                wait = _last_req + MIN_GAP - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                _last_req = time.monotonic()
        try:
            return fetch_json(url, tries[k], {"User-Agent": UA})
        except urllib.error.HTTPError as e:
            if e.code == 429 and len(tries) < 8:
                ra = e.headers.get("Retry-After") if e.headers else None
                time.sleep(min(float(ra), 60) if ra and re.fullmatch(r"\d{1,6}(\.\d+)?", ra) else 20)
                if MIN_GAP:
                    MIN_GAP = min(MIN_GAP * 1.3, 4.0)
                tries.append(20)
                k += 1
                continue
            raise
        except Exception as e:  # таймаут, обрыв
            last = e
        k += 1
    raise last


def _clean_title(t: str) -> str:
    # «Песня (Remastered 2011)», «Песня [Bonus Track]» — без пометок ищется лучше
    t = re.sub(r"\s*[\(\[][^\)\]]*(remaster|bonus|live|demo|version|edit|mix|mono|stereo)[^\)\]]*[\)\]]", "", t, flags=re.I)
    return t.strip()


def _norm(t: str) -> str:
    t = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", t or "")           # без скобок: (feat. …), [Live]
    t = re.sub(r"\s+(feat\.?|ft\.?|при уч\.?)\s.*$", "", t, flags=re.I)
    return re.sub(r"[^\w]+", "", t.casefold().replace("ё", "е"))


def _search_loose(artist: str, title: str, duration: float):
    """Запасной поиск одной строкой «исполнитель название» — lrclib так находит больше
    (другое написание исполнителя, кириллица/латиница). Берём только с тем же названием и длиной."""
    want = _norm(title)
    if not want:
        return None
    a0 = re.split(r"\s*(?:,|&| feat\.? | ft\.? | x | и )\s*", artist or "", maxsplit=1)[0]
    for q in dict.fromkeys([f"{a0} {_clean_title(title)}".strip(), _clean_title(title)]):
        res = _get("https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q}))
        res = [r for r in res if (r.get("syncedLyrics") or r.get("plainLyrics"))
               and _norm(r.get("trackName", "")) == want
               and (not duration or abs((r.get("duration") or 0) - duration) < 6)]
        if q == _clean_title(title):   # без исполнителя — только если и исполнитель похож
            na = _norm(a0)
            res = [r for r in res if na and (na in _norm(r.get("artistName", "")) or _norm(r.get("artistName", "")) in na)]
        if res:
            res.sort(key=lambda r: (not r.get("syncedLyrics"), abs((r.get("duration") or 0) - (duration or 0))))
            return res[0]
    return None


_CREDIT = re.compile(r"^\s*(作词|作曲|编曲|制作人|混音|母带|录音|监制|lyrics by|composed by|produced by)\s*[:：]", re.I)


def _words(t: str) -> set:
    return {w for w in re.findall(r"\w+", (t or "").casefold()) if len(w) > 2}


def _alien(first: dict, res: list, title: str, duration: float) -> dict | None:
    """На lrclib под названием бывает текст другой песни. Признак: названия в тексте нет, а в другой записи
    с тем же названием и длиной оно звучит не раз, и слова там совсем другие. Тогда верна та, другая."""
    want = _norm(title)
    text = lambda r: r.get("plainLyrics") or _TIME.sub("", r.get("syncedLyrics") or "")
    if len(want) < 4 or not duration or not text(first) or want in _norm_text(text(first)):
        return None
    a = _words(text(first))
    ok = [r for r in res if _norm(r.get("trackName", "")) == want and abs((r.get("duration") or 0) - duration) < 4
          and _norm_text(text(r)).count(want) >= 2
          and len(a & _words(text(r))) < 0.3 * max(min(len(a), len(_words(text(r)))), 1)]
    ok.sort(key=lambda r: (not r.get("syncedLyrics"), abs((r.get("duration") or 0) - duration)))
    return ok[0] if ok else None


def _norm_text(t: str) -> str:
    return re.sub(r"[^\w]+", "", t.casefold().replace("ё", "е"))


def _foreign(artist: str, title: str, body: str) -> bool:
    """В NetEase под названием бывают слова другой песни. Сверяем с записями той же песни на lrclib любой длины:
    ни с одной не сошлось — чужие. Сверить не с чем — верим."""
    na, nt = _norm(artist), _norm(title)
    a, known = _words(body), []
    for r in _get("https://lrclib.net/api/search?" + urllib.parse.urlencode({"artist_name": artist, "track_name": _norm_title(title)})):
        b = _words(r.get("plainLyrics") or "")
        n = _norm(r.get("artistName", ""))
        if len(b) > 4 and n and (n in na or na in n) and _norm(r.get("trackName", "")) == nt:
            known.append(len(a & b) / max(min(len(a), len(b)), 1))
    return bool(known) and max(known) < 0.4


def _norm_title(t: str) -> str:
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", t or "").strip() or t


def _netease(artist: str, title: str, duration: float, plain: str | None):
    """music.163.com — запасная база. Берём, только если совпали название, исполнитель, длина (±4 с) и,
    когда текст уже есть, сами слова. Отвечает в том же виде, что lrclib."""
    def get(u):
        return fetch_json(u, 10, {"User-Agent": UA, "Referer": "https://music.163.com/"})
    na, nt = _norm(artist), _norm(title)
    if not na or not nt or not duration:
        return None
    res = get("https://music.163.com/api/search/get?" + urllib.parse.urlencode(
        {"s": f"{artist} {title}", "type": 1, "limit": 10}))
    for s in ((res.get("result") or {}).get("songs") or []):
        names = [_norm(a.get("name", "")) for a in s.get("artists", [])]
        if _norm(s.get("name", "")) != nt or abs(s.get("duration", 0) / 1000 - duration) > 4 \
                or not any(n and (n in na or na in n) for n in names):
            continue
        txt = ((get(f"https://music.163.com/api/song/lyric?id={s['id']}&lv=1&kv=1&tv=-1").get("lrc")) or {}).get("lyric") or ""
        txt = "\n".join(l for l in txt.split("\n") if not _CREDIT.match(_TIME.sub("", l)))
        lines, synced = parse(txt)
        body = [t for _, t in lines if t]
        if len(body) < 5 or not synced and plain or not plain and _foreign(artist, title, " ".join(body)):
            return None
        if not synced:
            return {"plainLyrics": "\n".join(body), "artistName": s["artists"][0]["name"], "trackName": s["name"],
                    "albumName": (s.get("album") or {}).get("name"), "duration": s["duration"] / 1000, "id": f"163:{s['id']}"}
        if plain:
            a, b = _words(plain), _words(" ".join(body))
            if not a or len(a & b) < 0.6 * max(len(a), len(b)):
                return None
        return {"syncedLyrics": txt, "plainLyrics": plain, "artistName": s["artists"][0]["name"], "trackName": s["name"],
                "albumName": (s.get("album") or {}).get("name"), "duration": s["duration"] / 1000, "id": f"163:{s['id']}"}
    return None


def fetch(path: str, artist: str, title: str, album: str, duration: float) -> Lyrics | None:
    """lrclib.net: сначала точный запрос по исполнителю/названию/длине, потом поиск."""
    global net_error
    CACHE.mkdir(parents=True, exist_ok=True)
    title = _clean_title(title)
    found = None
    net_error = False
    try:
        q = {"artist_name": artist, "track_name": title}
        if album:
            q["album_name"] = album
        if duration:
            q["duration"] = int(round(duration))
        try:
            found = _get("https://lrclib.net/api/get?" + urllib.parse.urlencode(q))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        # точный запрос часто отдаёт запись без времени, хотя рядом есть такая же со временем → ищем дальше
        first = found if found and (found.get("syncedLyrics") or found.get("plainLyrics") or found.get("instrumental")) else None
        named = bool(first) and _norm(title) in _norm_text(first.get("plainLyrics") or first.get("syncedLyrics") or "")
        if not first or not (first.get("instrumental") or first.get("syncedLyrics") and named):
            res = _get("https://lrclib.net/api/search?" + urllib.parse.urlencode(
                {"artist_name": artist, "track_name": title}))
            # ближайший по длине, синхронные — в приоритете
            res = [r for r in res if r.get("syncedLyrics") or r.get("plainLyrics")]
            if duration:
                res = [r for r in res if abs((r.get("duration") or 0) - duration) < 8] or []
            res.sort(key=lambda r: (not r.get("syncedLyrics"), abs((r.get("duration") or 0) - duration)))
            alien = _alien(first, res, title, duration) if first else None
            if alien:
                res = [alien]
            elif first and first.get("syncedLyrics"):
                res = []
            elif first:     # текст уже есть: берём другую запись, только если она со временем и слова те же
                a = _words(first["plainLyrics"])
                res = [r for r in res if r.get("syncedLyrics")
                       and len(a & _words(_TIME.sub("", r["syncedLyrics"]))) >= 0.6 * max(len(a), 1)]
            found = res[0] if res else first
        if not found:
            found = _search_loose(artist, title, duration)
    except Exception as e:  # noqa: BLE001
        net_error = repr(e)[:120] or True
        return None  # нет сети — попробуем ещё раз позже, кэш не трогаем
    f = _cache_file(path)
    if not found or not (found.get("syncedLyrics") or found.get("instrumental")):
        try:                                    # вторая база: только со временем строк и для того же текста
            found = _netease(artist, title, duration, (found or {}).get("plainLyrics")) or found
        except Exception:  # noqa: BLE001
            report.oops("NetEase")
    try:                                        # в кэш — только то, что разбирается, иначе ошибка осталась бы навсегда
        ly = _make(found.get("syncedLyrics") or found.get("plainLyrics") or "", "lrclib") if found else None
        no_voice = bool(found) and is_instrumental_name(found.get("trackName") or "", found.get("albumName") or "")
    except Exception as e:  # noqa: BLE001
        print("nota: слова не разобрались:", type(e).__name__, str(e)[:120])
        found = None
    if not found:
        f.write_text(json.dumps({"miss": True, "at": time.time(), "v": MISS_V}))
        return None
    d = {"synced": found.get("syncedLyrics"), "plain": found.get("plainLyrics"),
         "instrumental": bool(found.get("instrumental")), "at": time.time(),
         # с какой песни сайта взято — для проверки «не чужой ли текст»
         "match": {"artist": found.get("artistName"), "track": found.get("trackName"),
                   "album": found.get("albumName"), "dur": found.get("duration"), "id": found.get("id")}}
    f.write_text(json.dumps(d, ensure_ascii=False))
    if (d["instrumental"] and not (d["synced"] or d["plain"])) or no_voice:
        return Lyrics([], False, "lrclib", instrumental=True)
    return ly


def find_yt(uid: str, artist: str, title: str, album: str, duration: float, online=True) -> Lyrics | None:
    """YT Music со временем строк → lrclib → YT Music без времени."""
    if is_instrumental_name(title, album):
        return Lyrics([], False, "название", instrumental=True)
    cached, net = from_cache(uid)
    if cached or not online:
        return net
    from . import ytm
    text, timed, failed = "", False, False
    try:
        text, timed = ytm.lyrics(uid[3:]) or ("", False)
    except Exception:  # noqa: BLE001
        report.oops("текст YouTube")
        failed = True
    if not timed:
        net = fetch(uid, artist.split(", ")[0], title, album, duration)
        if net:
            return net
        if not text:
            return None if net_error else _by_name(uid, artist.split(", ")[0], title, duration, failed)
    return _keep(uid, text, timed, uid)


def _keep(path: str, text: str, timed: bool, whose: str) -> Lyrics | None:
    """Текст с YouTube — в кэш."""
    CACHE.mkdir(parents=True, exist_ok=True)
    _cache_file(path).write_text(json.dumps({"synced" if timed else "plain": text, "at": time.time(),
                                             "match": {"id": whose}}, ensure_ascii=False))
    return _make(text, "youtube")


def _by_name(path: str, artist: str, title: str, duration: float, failed=False) -> Lyrics | None:
    """В базах нет: та же песня в YouTube Music. Не ответил — «не нашлось» не запоминаем, спросим в другой раз."""
    from . import ytm
    try:
        got = ytm.lyrics_of(artist, _clean_title(title), duration, path[3:] if path.startswith("yt:") else "")
        if got and (ly := _keep(path, got[0], got[1], "yt:" + got[2])):
            return ly
    except Exception:  # noqa: BLE001
        report.oops("текст YouTube по названию")
        failed = True
    if failed:
        _cache_file(path).unlink(missing_ok=True)
    return None


def find(path: str, artist: str, title: str, album: str, duration: float, online=True) -> Lyrics | None:
    """Текст, как его показывать: своя разметка → проверенное по голосу время → как есть."""
    raw = find_yt if path.startswith("yt:") else find_raw
    ly = raw(path, artist, title, album, duration, online)
    got = with_align(path, ly)
    out = got if got and got.tag not in ("", "low") else with_words(path, ly, duration) or got
    if better and out and out.tag in ("", "low", "ok", "keep", "shift") and out.lines:
        from . import align
        out.rough = not align.load(path, *body(ly), better=True)
    elif out and out.tag == "words" and not any(out.chars or ()) and ly and ly.lines:      # букв сайт не дал — их найдёт голос
        from . import align
        own = body(ly)
        out.half = not align.load(path, *own)
        out.rough = better and not align.load(path, *own, better=True)
    return out


def with_words(path: str, ly: Lyrics | None, duration: float) -> Lyrics | None:
    """Время каждого слова с Better Lyrics (nota/words.py), если оно скачано и подходит к этой песне."""
    if ly and ly.instrumental:
        return None
    from . import manual, words
    texts, ref = body(ly) if ly and ly.lines else (None, None)
    got = words.load(path, texts, ref, duration)
    if not got:
        return None
    new = Lyrics(*got[:1], True, "words", chars=got[1], tag="words")
    own = body(new)[0]
    hand = manual.load(path, own)
    if hand:
        ch = [c for c, (_, s) in zip(got[1], got[0]) if s.strip()]
        return Lyrics(list(zip(hand, own)), True, "manual", chars=[c if c and abs(c[0] / 100 - t) < 1 else [] for c, t in zip(ch, hand)], tag="manual")
    return new


def find_raw(path: str, artist: str, title: str, album: str, duration: float, online=True) -> Lyrics | None:
    """Порядок: синхронный из файла → кэш/сеть (там чаще с временем строк) → обычный из тегов.
    path может быть «файл#номер» (песня из .cue) — тогда теги файла не смотрим, они про весь альбом.
    В названии или альбоме «Instrumental» — текста нет (lrclib часто даёт слова вокальной версии)."""
    if is_instrumental_name(title, album):
        return Lyrics([], False, "название", instrumental=True)
    local = None if "#" in path and not os.path.exists(path) else from_file(path)
    if local and local.synced:
        return local
    cached, net = from_cache(path)
    if not cached and online:
        net = fetch(path, artist, title, album, duration)
        if not net and not local and not net_error:
            net = _by_name(path, artist, title, duration)
    if net and (net.synced or net.instrumental or not local):
        return net
    return local or net or from_extra(path)


def from_extra(path: str) -> Lyrics | None:
    """В сети нет: слова от другой версии этой песни или услышанные моделью (nota/extra.py)."""
    from . import extra
    d = extra.load(path)
    if not d or d["kind"] == "none":
        return None
    if d["kind"] == "instr":
        return Lyrics([], False, "нет голоса", instrumental=True)
    return Lyrics([(None, x) for x in d["lines"]], False, d["kind"])


def body(ly: Lyrics) -> tuple[list[str], list[float] | None]:
    """Непустые строки и их время (или None) — в таком виде текст идёт в разбор и в ручную разметку."""
    rows = [(t, s.strip()) for t, s in ly.lines if s.strip()]
    return [s for _, s in rows], [t for t, _ in rows] if ly.synced else None


def with_align(path: str, ly: Lyrics | None) -> Lyrics | None:
    if not ly or ly.instrumental or not ly.lines:
        return ly
    from . import align, manual
    texts, ref = body(ly)
    d = align.load(path, texts, ref, better=True) if better else None
    if not d or d["verdict"] == "low":
        d = align.load(path, texts, ref)
    good = d if d and d["verdict"] != "low" else None
    hand = manual.load(path, texts)
    if hand:        # отмечено руками — главнее всего; буквы берём, где разбор рядом
        ch = [c if c and abs(c[0] / 100 - t) < 1 else [] for c, t in zip(good["chars"], hand)] if good else None
        return Lyrics(list(zip(hand, texts)), True, "manual", chars=ch, tag="manual")
    if not d:
        return with_auto(path, ly)          # ещё не разобрано — старое, примерное (Whisper), если есть
    if not good:
        if ly.source == "heard":
            return None                     # услышанное не нашлось в голосе — выдумка, не показываем
        ly.tag = "low"
        return ly
    lines, chars, k = [], [], 0
    keep_gaps = good["verdict"] in ("keep", "shift")     # пустые строки сайта = паузы, время то же + сдвиг
    for t, s in ly.lines:
        if s.strip():
            lines.append((good["times"][k], s.strip())); chars.append(good["chars"][k]); k += 1
        elif keep_gaps and ly.synced:
            lines.append((max(t + good["shift"], lines[-1][0] if lines else 0.0), "")); chars.append([])
    return Lyrics(lines, True, ly.source if ly.source in ("heard", "version") else "align", chars=chars, tag=good["verdict"], srv=bool(good.get("srv")))


def with_auto(path: str, ly: Lyrics | None) -> Lyrics | None:
    """Текст без времени + рассчитанное время строк (tools/lyrsync) → синхронный, source «auto»."""
    if not ly or ly.synced or ly.instrumental or not ly.lines:
        return ly
    try:
        from . import lyrsync
        got = lyrsync.load(path, [t for _, t in ly.lines])
    except Exception:
        report.oops("старая сверка текста")
        got = None
    return Lyrics(got, True, "auto") if got else ly
