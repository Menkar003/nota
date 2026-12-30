"""Библиотека окна: Index — файлы с диска (и песни с YouTube рядом), YtIndex — только YouTube Music, история включённого.

self.tracks — всё, что видели за сеанс; self.kept — то, что в библиотеке.
"""
from __future__ import annotations

import functools
import hashlib
import io
import json
import os
import re
from pathlib import Path

from .. import library, ytm
from .. import kind as KIND
from ..kind import NAME
from ..shelf import Shelf
from ..i18n import T
from .. import report

THUMB_PX = 320
THUMBS = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / NAME / "covers"
FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / NAME / "library.json"


class Index(Shelf):
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tracks: list[library.Track] = []
        self.queue: list[int] = []
        self.current = None
        self.marked: set = set()
        self.kept: set = set()
        self.group_of: dict = {}
        self.coll_of: dict = {}
        self.by_artist: dict = {}
        self.albums: dict = {}
        self.album_meta: dict = {}
        self.editions: dict = {}
        self.collections: dict = {}
        self.album_groups: dict = {}
        self.dir_owner: dict = {}
        self.artist_kind: dict = {}
        self.artist_scene: dict = {}
        self.pics: dict = {}              # альбом с YouTube → адрес обложки
        self.path_idx: dict = {}          # uid → номер
        self.by_file: dict = {}
        self.dupes = 0
        self._new = None                  # прочитанная библиотека, ждёт adopt()

    # ---------- загрузка ----------
    def load(self, progress=None):
        cfg = self.cfg
        tracks = library.load(cfg["roots"], cfg["skip"], progress)
        hide = {os.path.realpath(os.path.expanduser(h)) for h in cfg.get("hide", [])}
        if hide:
            tracks = [t for t in tracks if os.path.realpath(t.path) not in hide]
        kept, dupes = library.dedupe(tracks)
        kept_paths = {t.uid for t in kept}
        tracks.sort(key=library.sort_key)
        new = Index(cfg)                  # в стороне: окно тем временем уже может играть песни с YouTube
        new.library_ready(tracks, dupes, kept_paths)
        new.grid()                        # папки обложек найти здесь, в стороне, а не при первом открытии «Библиотеки»
        self._new = new

    def adopt(self):
        """Прочитанное — в эту библиотеку, разом и из потока окна. Номера песен, что уже есть (с YouTube), остаются прежними."""
        new, self._new = self._new, None
        if new is None:
            return
        k, early = len(self.tracks), dict(self.path_idx)
        many = lambda d: {x: [i + k for i in v] for x, v in d.items()}
        self.tracks.extend(new.tracks)                     # тот же список: на него смотрит и плеер
        d = {x: v for x, v in new.__dict__.items() if x not in ("cfg", "tracks", "pics", "current", "queue", "marked", "_new")}
        d.update(path_idx={**{u: i + k for u, i in new.path_idx.items()}, **early}, kept={i + k for i in new.kept},
                 group_of={i + k: v for i, v in new.group_of.items()}, coll_of={i + k: v for i, v in new.coll_of.items()},
                 by_file=many(new.by_file), by_artist=many(new.by_artist), albums=many(new.albums), by_album=many(new.by_album))
        self.__dict__.update(d)

    SHARED = ("cfg", "tracks", "pics", "current", "queue", "marked", "path_idx", "own_adir", "_new", "_aside")

    def turn(self) -> bool:
        """Вид ноты сменили на ходу (kind.use): в этой же библиотеке — другой состав. Сами песни и их номера остаются, поэтому
        очередь и то, что играет, не замечают ничего. False — файлы ещё не читали, их надо прочитать (load в стороне) и принять (adopt)."""
        aside = self.__dict__.setdefault("_aside", {})
        aside[type(self)] = {k: v for k, v in self.__dict__.items() if k not in self.SHARED}
        to = Index if KIND.FILES else YtIndex
        was = aside.pop(to, None)
        self.__class__, self._new = to, None
        self.__dict__.update({k: v for k, v in Index(self.cfg).__dict__.items() if k not in self.SHARED})
        if to is YtIndex:
            if was is None:
                self.load()
            for i in sorted(was["kept"] if was else ()):      # альбом у песни мог за это время найтись — разложить заново
                self.keep(i)
            return True
        if was and was["kept"]:
            self.__dict__.update(was)
            return True
        return False

    # ---------- песни с YouTube: лежат в tracks, но в саму библиотеку (kept, albums) не попадают ----------
    def is_yt(self, i) -> bool:
        return i is not None and 0 <= i < len(self.tracks) and isinstance(self.tracks[i], ytm.YtTrack)

    @property
    def adir(self):
        """Папка альбома песни. Разбор библиотеки (Shelf) ставит сюда свою функцию — у песен с YouTube папки нет, для них отдельно."""
        own = self.__dict__.get("own_adir") or (lambda t: library.album_dir(t.path))
        return lambda t: "yt:" + (t.album_id or f"{t.group_artist}/{t.album or t.vid}") if isinstance(t, ytm.YtTrack) else own(t)

    @adir.setter
    def adir(self, f):
        self.__dict__["own_adir"] = f

    def retag(self, i, new):
        """Песне с YouTube нашёлся альбом. Лежит в библиотеке — переложить: ключ альбома стал другим."""
        t, old = self.tracks[i], self.album_of(i)
        was = i in self.kept
        t.album, t.album_id, t.year, t.artist_id = new.album, new.album_id, t.year or new.year, t.artist_id or new.artist_id
        if old in self.pics:
            self.pics.setdefault(self.album_of(i), self.pics[old])
        if not was:
            return
        self.kept.discard(i)
        self.by_artist[old[0]].remove(i)
        self.albums[old].remove(i)
        if not self.albums[old]:
            for d in (self.albums, self.album_groups, self.album_meta):
                d.pop(old, None)
            for keys in self.editions.values():
                if old in keys:
                    keys.remove(old)
        self.keep(i)

    def album_of(self, i):
        return (self.tracks[i].group_artist, self.adir(self.tracks[i])) if self.is_yt(i) else Shelf.album_of(self, i)

    def instr_mode(self, idx) -> str:
        return "auto" if self.is_yt(idx) else Shelf.instr_mode(self, idx)

    def instr_backdrop(self, idx) -> str:
        return (self.cfg.get("scenes") or {}).get(self.tracks[idx].group_artist, "") if self.is_yt(idx) else Shelf.instr_backdrop(self, idx)

    def cover_for_track(self, idx) -> bytes | None:
        if self.is_yt(idx):
            return ytm.picture(self.tracks[idx].cover or self.pics.get(self.album_of(idx), ""), 1200)
        return Shelf.cover_for_track(self, idx)

    def cover_for_album(self, akey, online=None) -> bytes | None:
        if akey and str(akey[1]).startswith("yt:"):
            url = self.pics.get(akey, "")
            return ytm.picture(url, THUMB_PX) if url and online else None
        return Shelf.cover_for_album(self, akey, online=online)

    def dump_yt(self, order) -> list[dict]:
        """Песни с YouTube из очереди и недавно игравшие — чтобы пережили перезапуск."""
        yt = [i for i in range(len(self.tracks)) if self.is_yt(i)]
        late = sorted((i for i in yt if self.tracks[i].played), key=lambda i: -self.tracks[i].played)[:30]
        return [self.tracks[i].dump() for i in dict.fromkeys(late + [i for i in order if self.is_yt(i)])]

    def add_files(self, tracks: list[library.Track]) -> list[int]:
        """Файлы не из библиотеки (открыты извне): дописать в конец, вернуть номера."""
        out = []
        for t in tracks:
            i = self.path_idx.get(t.uid) 
            if i is None:
                self.tracks.append(t)
                i = len(self.tracks) - 1
                self.path_idx[t.uid] = i
            if self.is_yt(i) and t.cover:
                self.pics.setdefault(self.album_of(i), t.cover)
            out.append(i)
        return out

    # ---------- сетка ----------
    @functools.cached_property
    def _cdirs(self) -> dict:
        return {}

    def grid(self, artist=None, collection=None, editions_of=None, cur_album=None) -> list[dict]:
        """Плитки: исполнитель, коллекция, издания или всё сразу. key — что открыть, akey — чья обложка."""
        items = []
        a = collection or artist
        coll_names = set(self.collections.values())
        if editions_of:
            raw = []
            for k in self.editions[editions_of]:
                title, year = self.album_meta[k]
                n = len(self.albums[k])
                raw.append((k, k, library.edition_label_for(k[1], title),
                            (f"{year} · " if year else "") + T("{0} тр.").format(n), k == cur_album))
            raw = self._distinct_labels(raw)
            items = [dict(key=r[0], akey=r[1], title=r[2], sub=r[3], playing=r[4], kind="album") for r in raw]
        else:
            groups = [g for g in self.editions if a is None or g[0] == a
                      or any(a in self.album_groups.get(k, ()) for k in self.editions[g])]
            if a is None and coll_names:
                for cn in sorted(coll_names):
                    cg = [g for g in groups if g[0] == cn]
                    if not cg:
                        continue
                    groups = [g for g in groups if g[0] != cn]
                    akeys = [k for g in cg for k in self.editions[g]]
                    low = cn.casefold()
                    k0 = min(akeys, key=lambda k: (low not in self.album_meta[k][0].casefold(),
                                                   self.album_meta[k][1] or "9999", self.album_meta[k][0]))
                    ntr = sum(len(self.albums[k]) for k in akeys)
                    items.append(dict(key=("col", cn), akey=k0, title=cn, sub=T("{0} альб. · {1} тр.").format(len(cg), ntr),
                                      playing=cur_album in akeys, kind="collection"))
            groups.sort(key=lambda g: (g[0].casefold(), self.album_meta[self.editions[g][0]][1] or "9999",
                                       self.album_meta[self.editions[g][0]][0].casefold()))
            if a is None and not KIND.FILES:             # вся история — недавнее первым
                groups.sort(key=lambda g: -max((self.tracks[i].played for k in self.editions[g] for i in self.albums[k]), default=0))
            for g in groups:
                eds = self.editions[g]
                k0 = eds[0]
                title, year = self.album_meta[k0]
                who = g[0] if a is None else ""
                if len(eds) == 1:
                    n = len(self.albums[k0])
                    sub = " · ".join(x for x in (year, who or T("{0} тр.").format(n)) if x)
                    items.append(dict(key=k0, akey=k0, title=title, sub=sub, playing=k0 == cur_album, kind="album"))
                else:
                    sub = " · ".join(x for x in (year, who, T("{0} изд.").format(len(eds))) if x)
                    items.append(dict(key=("ed", g), akey=k0, title=title, sub=sub, playing=cur_album in eds,
                                      kind="editions"))
        for it in items:
            it["cdir"] = self._cover_dir(it["akey"])
        return items

    def _cover_dir(self, akey) -> str:
        """Папка, откуда обложка альбома (где его первая песня). Запоминается: сравнить имена всех файлов — 40 мс на каждое открытие."""
        tracks = [self.tracks[i] for i in self.albums[akey]]
        paths = [t.path for t in tracks]
        got = self._cdirs.get(akey)
        if not got or got[0] != paths:
            got = self._cdirs[akey] = (paths, self.adir(min(tracks, key=library.album_track_key)))
        return got[1]

    def album_tracks(self, akey) -> list[int]:
        return sorted(self.albums[akey], key=lambda i: library.album_track_key(self.tracks[i]))

    def collection_tracks(self, cn) -> list[int]:
        out = []
        for it in self.grid(collection=cn):
            if it["kind"] == "album":
                out += self.album_tracks(it["key"])
            else:
                out += self.album_tracks(self.editions[it["key"][1]][0])
        return out

    def search(self, q: str, limit=400) -> list[int]:
        def plain(x):                              # «im» находит «I'm»
            return re.sub(r"['’‘ʼ`´]", "", x.casefold())
        words = plain(q).split()
        if not words:
            return []
        out = []
        for i in sorted(self.kept, key=lambda i: library.sort_key(self.tracks[i])):
            t = self.tracks[i]
            hay = plain(f"{t.title} {t.artist} {t.album_artist} {t.album} {self.group_of.get(i, '')}")
            if all(w in hay for w in words):
                out.append(i)
                if len(out) >= limit:
                    break
        return out

    # ---------- мини-обложки ----------
    def thumb_file(self, cdir: str):
        return THUMBS / (hashlib.sha1(cdir.encode()).hexdigest() + f"-v2-{THUMB_PX}.png")

    def thumb(self, akey, cdir: str, online=False) -> bytes | None:
        """PNG 320×320 из кэша или из обложки альбома (обрезка в квадрат) — и в кэш."""
        f = self.thumb_file(cdir)
        if f.exists():
            return f.read_bytes()
        data = self.cover_for_album(akey, online=online)
        if not data:
            return None
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
        try:
            img = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception:
            report.oops("картинка обложки (маленькая)")
            return None
        w, h = img.size
        s = min(w, h)
        img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        img = img.resize((THUMB_PX, THUMB_PX), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        try:
            THUMBS.mkdir(parents=True, exist_ok=True)
            f.write_bytes(buf.getvalue())
        except OSError:
            pass
        return buf.getvalue()


class YtIndex(Index):
    """Своей музыки нет: библиотека — то, что включали. Хранится в ~/.local/state/<имя>/library.json, пишет session.py."""
    def load(self, progress=None):
        try:
            rows = json.loads(FILE.read_text())["tracks"]
        except Exception:
            report.oops("список песен")
            return
        for d in rows if isinstance(rows, list) else ():
            t = ytm.load_track(d)
            if t:
                i = self.add_files([t])[0]
                if d.get("kept"):
                    self.keep(i)

    def adopt(self):
        pass

    def dump(self, order) -> dict:
        """Библиотека и всё, что стоит в очереди (чтобы очередь пережила перезапуск)."""
        return dict(tracks=[dict(self.tracks[i].dump(), kept=i in self.kept) for i in sorted(self.kept | set(order)) if self.is_yt(i)])

    def keep(self, i) -> bool:
        """В библиотеку. True — раньше там не было."""
        if i in self.kept:
            return False
        t, akey = self.tracks[i], self.album_of(i)
        g = akey[0]
        self.kept.add(i)
        self.group_of[i] = g
        self.by_artist.setdefault(g, []).append(i)
        self.albums.setdefault(akey, []).append(i)
        self.album_groups.setdefault(akey, set()).add(g)
        if akey not in self.album_meta:
            title = library.clean_album_title(t.album) or t.title
            self.album_meta[akey] = (title, t.year)
            self.editions.setdefault((g, library.album_norm(title)), []).append(akey)
        return True


def make(cfg: dict) -> Index:
    return (Index if KIND.FILES else YtIndex)(cfg)
