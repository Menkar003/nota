"""Библиотека как в консольной nota: исполнители, альбомы, издания, коллекции.

Группировку не копируем: берём методы консольного приложения (Nota) как есть и вызываем их
на этом объекте. Им нужны только данные; то, что в конце трогает экран терминала, здесь заглушки.
"""
from __future__ import annotations

import hashlib
import io
import os
import re

from .. import library, ytm
from ..app import Nota
from ..albumgrid import THUMBS
from ..i18n import T

THUMB_PX = 320   # тот же размер и имя файла, что у консольной nota в kitty — кэш общий


class _Dummy:
    def __getattr__(self, name):
        return lambda *a, **k: None


class Index:
    library_ready = Nota.library_ready
    merge_typo_editions = Nota.merge_typo_editions
    _distinct_labels = Nota._distinct_labels

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tracks: list[library.Track] = []
        self.queue: list[int] = []
        self.current = None
        self.marked: set = set()
        self.pending_open: list = []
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

    # заглушки того, что консольная nota делает с экраном
    def set_status(self, *a):
        pass

    def fill_left(self):
        pass

    def fill_tracks(self, *a, **k):
        pass

    def open_paths(self, *a, **k):
        pass

    def action_toggle_grid(self):
        pass

    def query_one(self, *a, **k):
        return _Dummy()

    # ---------- загрузка (как load_library, но без потока Textual) ----------
    def load(self, progress=None):
        cfg = self.cfg
        tracks = library.load(cfg["roots"], cfg["skip"], progress)
        hide = {os.path.realpath(os.path.expanduser(h)) for h in cfg.get("hide", [])}
        if hide:
            tracks = [t for t in tracks if os.path.realpath(t.path) not in hide]
        kept, dupes = library.dedupe(tracks)
        kept_paths = {t.uid for t in kept}
        tracks.sort(key=library.sort_key)
        g = cfg.get("grid")
        cfg["grid"] = False
        try:
            self.library_ready(tracks, dupes, kept_paths)
        finally:
            cfg["grid"] = g
        self.dupes = dupes

    # ---------- песни с YouTube: лежат в tracks, но в саму библиотеку (kept, albums) не попадают ----------
    def is_yt(self, i) -> bool:
        return i is not None and 0 <= i < len(self.tracks) and isinstance(self.tracks[i], ytm.YtTrack)

    @property
    def adir(self):
        """Папка альбома песни. Разбор библиотеки (Nota) ставит сюда свою функцию — у песен с YouTube папки нет, для них отдельно."""
        own = self.__dict__.get("own_adir") or (lambda t: library.album_dir(t.path))
        return lambda t: "yt:" + (t.album_id or f"{t.group_artist}/{t.album or t.vid}") if isinstance(t, ytm.YtTrack) else own(t)

    @adir.setter
    def adir(self, f):
        self.__dict__["own_adir"] = f

    def album_of(self, i):
        return (self.tracks[i].group_artist, self.adir(self.tracks[i])) if self.is_yt(i) else Nota.album_of(self, i)

    def instr_mode(self, idx) -> str:
        return "auto" if self.is_yt(idx) else Nota.instr_mode(self, idx)

    def instr_backdrop(self, idx) -> str:
        return (self.cfg.get("scenes") or {}).get(self.tracks[idx].group_artist, "") if self.is_yt(idx) else Nota.instr_backdrop(self, idx)

    def cover_for_track(self, idx) -> bytes | None:
        if self.is_yt(idx):
            return ytm.picture(self.tracks[idx].cover or self.pics.get(self.album_of(idx), ""), 1200)
        return Nota.cover_for_track(self, idx)

    def cover_for_album(self, akey, online=None) -> bytes | None:
        if akey and str(akey[1]).startswith("yt:"):
            url = self.pics.get(akey, "")
            return ytm.picture(url, THUMB_PX) if url and online else None
        return Nota.cover_for_album(self, akey, online=online)

    def dump_yt(self, order) -> list[dict]:
        """Песни с YouTube из очереди и недавно игравшие — чтобы пережили перезапуск."""
        yt = [i for i in range(len(self.tracks)) if self.is_yt(i)]
        late = sorted((i for i in yt if self.tracks[i].played), key=lambda i: -self.tracks[i].played)[:30]
        return [self.tracks[i].dump() for i in dict.fromkeys(late + [i for i in order if self.is_yt(i)])]

    def add_files(self, tracks: list[library.Track]) -> list[int]:
        """Файлы не из библиотеки (открыты извне): дописать в конец, вернуть номера."""
        out = []
        for t in tracks:
            i = self.path_idx.get(t.uid) if hasattr(self, "path_idx") else None
            if i is None:
                self.tracks.append(t)
                i = len(self.tracks) - 1
                self.path_idx[t.uid] = i
            if self.is_yt(i) and t.cover:
                self.pics.setdefault(self.album_of(i), t.cover)
            out.append(i)
        return out

    # ---------- сетка ----------
    def grid(self, artist=None, collection=None, editions_of=None, cur_album=None) -> list[dict]:
        """Плитки: как fill_grid консольной nota. key — что открыть, akey — чья обложка."""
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
            idxs = self.albums[it["akey"]]
            first = min((self.tracks[i] for i in idxs), key=library.album_track_key)
            it["cdir"] = self.adir(first)
        return items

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
        try:
            img = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception:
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
