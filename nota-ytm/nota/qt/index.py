"""Библиотека nota-ytm: песни, которые включали, по исполнителям и альбомам.

self.tracks — всё, что видели за сеанс (найденное, радио); self.kept — то, что в библиотеке.
Хранится в ~/.local/state/nota-ytm/library.json, пишет session.py.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from pathlib import Path

from .. import library, ytm
from ..i18n import T

THUMBS = ytm.HOME / "covers"
FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "nota-ytm" / "library.json"
THUMB_PX = 320


class Index:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tracks: list = []
        self.current = None
        self.path_idx: dict = {}          # uid → номер
        self.kept: set = set()
        self.group_of: dict = {}
        self.coll_of: dict = {}
        self.by_artist: dict = {}
        self.albums: dict = {}
        self.album_meta: dict = {}
        self.editions: dict = {}
        self.collections: dict = {}
        self.album_groups: dict = {}
        self.pics: dict = {}              # альбом → адрес обложки
        self.dupes = 0

    # ---------- состав ----------
    @staticmethod
    def adir(t) -> str:
        """Чем альбом отличается от других: номер на YT Music, иначе исполнитель и название."""
        return "yt:" + (t.album_id or f"{t.group_artist}/{t.album or t.vid}")

    def album_of(self, i):
        if i is None or not 0 <= i < len(self.tracks):
            return None
        t = self.tracks[i]
        return (t.group_artist, self.adir(t))

    def load(self, progress=None):
        try:
            rows = json.loads(FILE.read_text())["tracks"]
        except Exception:
            return
        for d in rows:
            t = ytm.load_track(d)
            if t:
                i = self.add_files([t])[0]
                if d.get("kept"):
                    self.keep(i)

    def dump(self, order) -> dict:
        """Библиотека и всё, что стоит в очереди (чтобы очередь пережила перезапуск)."""
        return dict(tracks=[dict(self.tracks[i].dump(), kept=i in self.kept) for i in sorted(self.kept | set(order))])

    def add_files(self, tracks) -> list[int]:
        out = []
        for t in tracks:
            i = self.path_idx.get(t.uid)
            if i is None:
                self.tracks.append(t)
                i = self.path_idx[t.uid] = len(self.tracks) - 1
            if t.cover:
                self.pics.setdefault(self.album_of(i), t.cover)
            out.append(i)
        return out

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

    def instr_mode(self, idx) -> str:
        return "auto"

    def instr_backdrop(self, idx) -> str:      # жанра YT Music не сообщает
        return (self.cfg.get("scenes") or {}).get(self.tracks[idx].group_artist, "")

    # ---------- обложки ----------
    def cover_for_track(self, idx) -> bytes | None:
        t = self.tracks[idx]
        return ytm.picture(t.cover or self.pics.get(self.album_of(idx), ""), 1200)

    def cover_for_album(self, akey, online=None) -> bytes | None:
        url = self.pics.get(akey, "")
        return ytm.picture(url, THUMB_PX) if url and online else None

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
            if a is None:             # вся история — недавнее первым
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
