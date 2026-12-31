"""ИИ-исполнители: кого не показывать в волне, поиске и подборках YouTube Music.

Откуда знаем: открытый список Soul Over AI (ai_artists.json) и то, что человек отметил сам («Это ИИ»). Сверяем канал, а не имя: у живых бывают тёзки.
У исполнителя в YouTube Music канал часто служебный, не тот, что в списке. Поэтому совпало имя — спрашиваем YouTube, чей это канал (learn),
и запоминаем ответ. Не узнали — не прячем: лучше пропустить ИИ, чем спрятать живого музыканта.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from .kind import NAME

DATA = Path(__file__).with_name("ai_artists.json")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / NAME / "ai_real.json"
ID = re.compile(r"[\w-]{11,64}")          # канал исполнителя или, если канала нет, номер песни
KEEP = 2000                               # больше отметок не храним
ASK = 8                                   # за раз спрашиваем YouTube не больше стольких

on = True
mine: dict = {}                           # отметил сам: канал → имя
fine: dict = {}                           # сказал «не ИИ»: канал → имя
met: dict = {}                            # кого спрятали с запуска: канал → имя
_real: dict = {}                          # служебный канал → настоящий
_channels: dict = {}
_names: set = set()
_lock = threading.Lock()
_loaded = False


def _names_of(d) -> dict:
    """Настройки могли испортить: берём только похожее на правду."""
    return {k: str(v)[:200] for k, v in list(d.items())[-KEEP:] if isinstance(k, str) and ID.fullmatch(k) and isinstance(v, str)} if isinstance(d, dict) else {}


def _read(f) -> dict:
    try:
        d = json.loads(f.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _load():
    global _loaded
    with _lock:
        if _loaded:
            return
        _channels.update(_names_of_all(_read(DATA).get("channels")))
        _names.update(x.casefold() for x in _channels.values())
        _real.update({k: v for k, v in _names_of(_read(CACHE)).items() if ID.fullmatch(v)})
        _loaded = True


def _names_of_all(d) -> dict:
    return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}


def setup(cfg: dict):
    global on
    on = cfg.get("ai_hide", True) is not False
    for d, key in ((mine, "ai_mine"), (fine, "ai_fine")):
        d.clear()
        d.update(_names_of(cfg.get(key)))
    met.clear()


def _keys(id: str) -> tuple:
    _load()
    return (id, _real[id]) if id in _real and _real[id] != id else (id,)


def known(id: str) -> str:
    """Почему это ИИ: mine — отметил человек, list — есть в списке, пусто — не ИИ или не знаем."""
    if not id:
        return ""
    keys = _keys(id)
    if any(k in mine for k in keys):
        return "mine"
    if any(k in fine for k in keys):
        return ""
    return "list" if any(k in _channels for k in keys) else ""


def _of(t) -> str:
    """Под каким номером прячем эту песню: канал исполнителя, а без него — сама песня."""
    return t.artist_id or t.vid


def why(t) -> str:
    return known(t.artist_id) or known(t.vid)


def hidden(id: str, name="") -> bool:
    if not on or not known(id):
        return False
    met[id] = name or met.get(id) or mine.get(id) or _channels.get(id) or "?"
    return True


def hide(t) -> bool:
    """Не показывать ли песню."""
    return on and (hidden(t.artist_id, t.album_artist or t.artist) or hidden(t.vid, t.album_artist or t.artist))


def sift(tracks: list) -> list:
    return [t for t in tracks if not hide(t)]


def mark(id: str, name: str):
    """«Это ИИ»."""
    for k in _keys(id):
        fine.pop(k, None)
    mine[id] = name[:200] or "?"


def clear(id: str, name=""):
    """«Это не ИИ»: снять свою отметку, а того, кто в списке, больше не прятать."""
    keys = _keys(id)
    name = name or mine.get(id) or met.get(id) or "?"
    same = [k for k in mine if set(_keys(k)) & set(keys)]
    for k in same:
        mine.pop(k)
    for k in [k for k in met if set(_keys(k)) & set(keys)]:
        met.pop(k)
    if known(id):
        fine[id] = name


def learn(pairs):
    """[(канал, имя)] — у кого имя как в списке, а канал незнакомый, узнать настоящий. Ходит в сеть: только из фонового потока."""
    if not on:
        return
    _load()
    todo = {}
    for id, name in pairs:
        if id and id not in _real and id not in _channels and (name or "").casefold() in _names:
            todo.setdefault(id, name)
    if not todo:
        return
    from . import ytm
    got: dict = {}

    def ask(id):
        try:
            got[id] = ytm.real_channel(id) or id
        except Exception as e:  # noqa: BLE001
            print("nota: канал исполнителя:", type(e).__name__, str(e)[:160])
    jobs = [threading.Thread(target=ask, args=(id,), daemon=True) for id in list(todo)[:ASK]]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join(4)
    new = {k: v for k, v in list(got.items()) if ID.fullmatch(v)}
    if not new:
        return
    with _lock:
        _real.update(new)
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(dict(list(_real.items())[-KEEP:])))
            tmp.replace(CACHE)
        except OSError:
            pass


def learn_tracks(tracks):
    learn((t.artist_id, t.album_artist or t.artist) for t in tracks)


def _card(x: dict) -> tuple:
    """Карточка с главной → (канал, имя, номер песни)."""
    if x.get("kind") == "song":
        s = x.get("song") or {}
        return s.get("artist_id") or "", s.get("album_artist") or s.get("artist") or "", s.get("vid") or ""
    if x.get("kind") == "album":
        return x.get("who_id") or "", x.get("who") or "", ""
    return (x.get("id") or "", x.get("title") or "", "") if x.get("kind") == "artist" else ("", "", "")


def learn_shelves(shelves):
    learn(_card(x)[:2] for s in shelves for x in s["items"])


def sift_shelves(shelves: list, only="") -> list:
    """Полки без ИИ-карточек; опустевшие убрать. only — только карточки такого вида."""
    if not on:
        return shelves
    out = []
    for s in shelves:
        if s.get("own"):
            out.append(s)
            continue
        keep = []
        for x in s["items"]:
            id, name, vid = _card(x)
            if (only and x.get("kind") != only) or not (hidden(id, name) or hidden(vid, name)):
                keep.append(x)
        if len(keep) == len(s["items"]):
            out.append(s)
        elif keep:
            out.append(dict(s, items=keep))
    return out
