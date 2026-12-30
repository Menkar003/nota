"""Файлы на диске → исполнители, альбомы, издания, коллекции (Shelf — основа qt/index.py)."""
from __future__ import annotations

import os
import re

from . import library


class Shelf:
    def library_ready(self, tracks, dupes, kept_paths=None):
        """tracks — все файлы (для альбомов), kept_paths — без повторов (для списков и поиска)."""
        if kept_paths is None:
            kept_paths = {t.uid for t in tracks}
        old = self.tracks
        lib_paths = {t.uid for t in tracks}
        extras = [t for t in old if t.uid not in lib_paths]
        self.tracks, self.dupes = tracks + extras, dupes
        self.path_idx = {t.uid: i for i, t in enumerate(self.tracks)}
        self.by_file: dict[str, list[int]] = {}
        for i, t in enumerate(self.tracks):
            self.by_file.setdefault(t.path, []).append(i)
        remap = lambda i: self.path_idx[old[i].uid]
        self.queue = [remap(i) for i in self.queue]
        if self.current is not None:
            self.current = remap(self.current)
        self.marked = {remap(i) for i in self.marked}
        self.lib_ready = True
        self.by_artist, self.by_album = {}, {}
        self.albums, self.album_meta, self.group_of = {}, {}, {}
        self.editions: dict[tuple, list[tuple]] = {}
        self.kept = {i for i, t in enumerate(tracks) if t.uid in kept_paths}
        kept_tracks = [t for t in tracks if t.uid in kept_paths]
        # одинаковых по сути исполнителей сводим под самым частым написанием
        from collections import Counter
        spell: dict[str, Counter] = {}
        for t in tracks:
            spell.setdefault(library.artist_key(t.group_artist), Counter())[t.group_artist] += 1
        name = {k: c.most_common(1)[0][0] for k, c in spell.items()}
        # исполнители с одним треком (ремиксы, трибьюты, сплиты) — к «маме»
        mama = library.parent_groups(kept_tracks, self.cfg["roots"])
        self.adopted = len(mama)
        # саундтрек-коллекции (Minecraft: 30 композиторов, 80 альбомов) — одним «исполнителем»
        self.collections = library.collections(tracks, self.cfg["roots"], self.cfg.get("collections", []))
        coll_dirs = sorted(self.collections, key=len, reverse=True)
        self.coll_of = {}
        dir_groups: dict[str, Counter] = {}
        for i, t in enumerate(tracks):  # только библиотека, без открытых извне
            k = library.artist_key(t.group_artist)
            g = mama.get(k) or name[k]
            if coll_dirs:
                rp = os.path.realpath(t.path)
                for d in coll_dirs:
                    if rp.startswith(d + os.sep):
                        g = self.coll_of[i] = self.collections[d]
                        break
            self.group_of[i] = g
        # склейка: псевдонимы, совместные, опечатки (коллекции не трогаем)
        cnt = Counter(self.group_of[i] for i in range(len(tracks)) if i in self.kept)
        coll_names = set(self.collections.values())
        merge = library.merge_artists({g: n for g, n in cnt.items() if g not in coll_names},
                                      self.cfg.get("aliases", {}))
        # гости (дуэты, совместные синглы) в папке другого исполнителя — к нему
        guests = library.guest_artists(
            [(os.path.realpath(tracks[i].path), merge.get(self.group_of[i], self.group_of[i]))
             for i in sorted(self.kept) if self.group_of[i] not in coll_names],
            self.cfg["roots"], self.cfg.get("separate", []))
        for g in cnt:
            to = guests.get(merge.get(g, g))
            if to and g not in coll_names:
                merge[g] = to
        self.merged = len(merge)
        self.merge_map = merge
        # папка-«свалка» (песни из разных альбомов, напр. «проверка»): альбом = папка + название из тега
        dir_albums: dict[str, Counter] = {}
        for t in tracks:
            dir_albums.setdefault(library.album_dir(t.path), Counter())[library.album_norm(t.album or "")] += 1
        mixed = {d for d, c in dir_albums.items()
                 if len(c) >= 3 and c.most_common(1)[0][1] < 0.5 * sum(c.values())}

        def adir(t):
            d = library.album_dir(t.path)
            return os.path.join(d, "\u2063" + (library.album_norm(t.album or "") or "?")) if d in mixed else d
        self.adir = adir
        for i, t in enumerate(tracks):
            g = self.group_of[i] = merge.get(self.group_of[i], self.group_of[i])
            if i in self.kept:
                self.by_artist.setdefault(g, []).append(i)
            dir_groups.setdefault(adir(t), Counter())[g] += 1
        # альбом = папка (диски CD 1/CD 2 — вместе); все файлы, даже повторы.
        # Сплит или сборник с разными исполнителями — ОДИН альбом у главного исполнителя папки,
        # а у остальных он тоже виден (album_groups), но не отдельной копией.
        self.dir_owner = {d: c.most_common(1)[0][0] for d, c in dir_groups.items()}
        self.album_groups: dict[tuple, set] = {}
        for i, t in enumerate(tracks):
            d = adir(t)
            akey = (self.dir_owner[d], d)
            self.albums.setdefault(akey, []).append(i)
            self.album_groups.setdefault(akey, set()).add(self.group_of[i])
            if akey not in self.album_meta:
                self.album_meta[akey] = (library.clean_album_title(t.album), t.year)
        # совместный альбом виден у каждого участника, который есть в библиотеке (если он хотя бы на половине песен)
        by_key = {library.artist_key(a): a for a in self.by_artist if a not in coll_names}
        joint: dict[str, set] = {}
        for akey, idxs in self.albums.items():
            if akey[0] in coll_names:
                continue
            who: Counter = Counter()
            for i in idxs:
                n = tracks[i].group_artist
                if n not in joint:
                    ps = library.SPLIT_ARTISTS.split(n) if library.is_joint(n) else []
                    found = {library.find_artist(p, by_key) for p in ps}
                    joint[n] = {merge.get(a, a) for a in found if a}
                who.update(joint[n])
            self.album_groups[akey] |= {a for a, c in who.items() if c * 2 >= len(idxs)}
        # издания одного альбома: исполнитель + название без пометок
        for akey, (title, year) in self.album_meta.items():
            self.editions.setdefault((akey[0], library.album_norm(title)), []).append(akey)
        self.merge_typo_editions()
        # жанр исполнителя: если большинство его песен с тегом — электроника/группа, то и песни без тега
        kinds: dict[str, Counter] = {}
        for i, t in enumerate(tracks):
            kd = library.genre_kind(t.genre)
            if kd:
                kinds.setdefault(self.group_of[i], Counter())[kd] += 1
        self.artist_kind = {g: c.most_common(1)[0][0] for g, c in kinds.items()
                            if c.most_common(1)[0][1] >= 0.6 * sum(c.values())}
        scenes: dict[str, Counter] = {}
        for i, t in enumerate(tracks):
            if t.genre:
                scenes.setdefault(self.group_of[i], Counter())[library.scene_kind(t.genre)] += 1
        # фон исполнителя: самый частый «фоновый» жанр, если он хотя бы у трети песен с тегом
        # (Deftones: Nu Metal + «Rock» + без тегов → огонь на всех); сборники не трогаем
        self.artist_scene = {}
        for g, c in scenes.items():
            top = Counter({k: v for k, v in c.items() if k}).most_common(1)
            if top and top[0][1] >= sum(c.values()) / 3 and not re.match(r"(various|сборник|va$)", g, re.I):
                self.artist_scene[g] = top[0][0]
        for g, sc in (self.cfg.get("scenes") or {}).items():   # вручную в config.json: {"Исполнитель": "fire"}
            self.artist_scene[g] = sc
        for eds in self.editions.values():
            eds.sort(key=lambda k: (self.album_meta[k][1] or "9999", len(os.path.basename(k[1])), k[1]))

    def _distinct_labels(self, items):
        """Две плитки «оригинал» неотличимы — дописать формат (FLAC / MP3), а если и он один — папку."""
        from collections import Counter

        def fmt(k):
            c = Counter(os.path.splitext(self.tracks[i].path)[1].lstrip(".").upper() for i in self.albums[k])
            return c.most_common(1)[0][0] if c else ""
        cnt = Counter(it[2] for it in items)
        out = [(*it[:2], f"{it[2]} · {fmt(it[0])}" if cnt[it[2]] > 1 and fmt(it[0]) else it[2], *it[3:]) for it in items]
        cnt = Counter(it[2] for it in out)
        res = []
        for it in out:
            if cnt[it[2]] > 1:
                # чем путь отличается от остальных с той же подписью: первая несовпадающая папка (+ последняя)
                me = [p.lstrip("\u2063") for p in it[0][1].split(os.sep) if p]
                others = [[p.lstrip("\u2063") for p in o[0][1].split(os.sep) if p] for o in out
                          if o[2] == it[2] and o is not it]
                k = 0
                while k < len(me) - 1 and all(k < len(o) and o[k] == me[k] for o in others):
                    k += 1
                diff = me[k:]
                tail = diff[0] if len(diff) == 1 else f"{diff[0]}/…/{diff[-1]}" if len(diff) > 2 else "/".join(diff)
                base = it[2] if len(it[2]) + len(tail) < 68 else it[2][:max(68 - len(tail), 12)] + "…"
                it = (*it[:2], f"{base} · {tail}", *it[3:])
            res.append(it)
        return res

    def merge_typo_editions(self):
        """Один исполнитель, почти одинаковые названия (опечатка в 1–2 буквы) и тот же год → одна стопка."""
        import difflib
        by_artist: dict[str, list] = {}
        for g in self.editions:
            by_artist.setdefault(g[0], []).append(g)
        for groups in by_artist.values():
            groups.sort(key=lambda g: g[1])
            for i, g1 in enumerate(groups):
                if g1 not in self.editions:
                    continue
                for g2 in groups[i + 1:]:
                    if g2 not in self.editions or min(len(g1[1]), len(g2[1])) < 6:
                        continue
                    if abs(len(g1[1]) - len(g2[1])) > 2:
                        continue
                    y1 = {int(self.album_meta[k][1]) for k in self.editions[g1] if self.album_meta[k][1].isdigit()}
                    y2 = {int(self.album_meta[k][1]) for k in self.editions[g2] if self.album_meta[k][1].isdigit()}
                    near = not y1 or not y2 or min(abs(a - b) for a in y1 for b in y2) <= 1
                    r = difflib.SequenceMatcher(None, g1[1], g2[1]).ratio()
                    if near and (r >= 0.9 or (r >= 0.88 and y1 & y2)):
                        self.editions[g1] += self.editions.pop(g2)
            # одни и те же песни под разными названиями (переиздание, «Japanese Edition», «MMVI»)
            def songs(g):
                return {library._norm(self.tracks[i].title) for k in self.editions[g] for i in self.albums[k]}
            sets = {g: songs(g) for g in groups if g in self.editions}
            gl = [g for g in groups if g in self.editions and len(sets[g]) >= 3]
            for i, g1 in enumerate(gl):
                for g2 in gl[i + 1:]:
                    if g1 not in self.editions or g2 not in self.editions:
                        continue
                    a, b = sets[g1], sets[g2]
                    if len(a & b) / len(a | b) >= 0.8:
                        self.editions[g1] += self.editions.pop(g2)
                        sets[g1] = a | b

    def album_of(self, i):
        if i is None or i not in self.group_of:
            return None
        d = self.adir(self.tracks[i])
        return (self.dir_owner.get(d, self.group_of[i]), d)

    def cover_for_album(self, akey, online=None) -> bytes | None:
        """Обложка альбома: своя (файлы → скачанная → из сети), иначе — от другого издания."""
        idxs = sorted(self.albums.get(akey, ()), key=lambda i: library.album_track_key(self.tracks[i]))
        if not idxs:
            return None
        paths = list(dict.fromkeys(self.tracks[i].path for i in idxs))
        tr = self.tracks[idxs[0]]
        if online is None:
            online = self.cfg.get("covers_online", True)
        data = library.album_cover(paths, tr.album_artist or tr.artist, self.album_meta[akey][0], online=online,
                                   key=self.adir(tr))
        if data:
            return data
        title = self.album_meta[akey][0]
        for other in self.editions.get((akey[0], library.album_norm(title)), ()):
            if other != akey:
                oidx = self.albums[other]
                data = library.album_cover(list(dict.fromkeys(self.tracks[i].path for i in oidx)))
                if data:
                    return data
        return None

    def cover_for_track(self, idx) -> bytes | None:
        akey = self.album_of(idx)
        if akey in self.albums:
            return self.cover_for_album(akey)
        return library.cover_bytes(self.tracks[idx].path)

    def instr_mode(self, idx) -> str:
        """Что рисовать в zen: mc — нотные блоки, speakers — колонки, band — барабаны и грифы, auto — по звуку."""
        cn = self.coll_of.get(idx, "")
        if "minecraft" in cn.casefold() or "майн" in cn.casefold():
            return "mc"
        tr = self.tracks[idx]
        kd = library.genre_kind(tr.genre) or self.artist_kind.get(self.group_of.get(idx, ""), "")
        return kd or "auto"

    def instr_backdrop(self, idx) -> str:
        """Фон zen по жанру: fire (метал), winter (блэк, DSBM), ambient — или ничего."""
        tr = self.tracks[idx]
        g = self.group_of.get(idx, "")
        if g in (self.cfg.get("scenes") or {}):
            return self.cfg["scenes"][g]
        if tr.genre:   # свой жанр решает: у метал-группы бывают и спокойные песни
            return library.scene_kind(tr.genre)
        return self.artist_scene.get(g, "")   # без жанра — как у большинства песен исполнителя
