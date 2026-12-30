"""Музыкальная библиотека: поиск файлов, теги, кэш, удаление повторов, обложки."""
from __future__ import annotations

import base64
import json
import math
import io
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path

import mutagen
from .i18n import T
from .kind import NAME
from . import report

AUDIO_EXT = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".aac", ".wma", ".ape", ".wv", ".alac", ".aiff", ".aif"}
FORMAT_RANK = {".flac": 5, ".wav": 5, ".ape": 5, ".wv": 5, ".aiff": 5, ".aif": 5, ".alac": 5,
               ".m4a": 3, ".opus": 3, ".ogg": 3, ".aac": 2, ".mp3": 2, ".wma": 1}
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "library.json"
CACHE_VERSION = 7


# Значки, которые навешиваются на букву (ударения, волны, рамки). По одному-два — обычное письмо, десятками — украшательство:
# столбик вылезает на соседние строки, и строка рисуется медленно. У арабского, иврита, тайского, тибетского законно бывает и три-четыре
_HANG = re.compile("([\u0300-\u036f\u0483-\u0489\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]{2})[\u0300-\u036f\u0483-\u0489\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]+")
_HANG_MORE = re.compile("([\u0591-\u05c7\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e8\u06ea-\u06ed\u0e31\u0e34-\u0e3a\u0e47-\u0e4e\u0f71-\u0f84]{4})[\u0591-\u05c7\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e8\u06ea-\u06ed\u0e31\u0e34-\u0e3a\u0e47-\u0e4e\u0f71-\u0f84]+")


def tame(x):
    """Лишние навешанные значки долой: в строке или во всех строках ответа YouTube / сохранённого файла."""
    if isinstance(x, str):
        return x if x.isascii() else _HANG_MORE.sub(r"\1", _HANG.sub(r"\1", x))
    if isinstance(x, dict):
        return {k: tame(v) for k, v in x.items()}
    if isinstance(x, list):
        return [tame(v) for v in x]
    return x


@dataclass
class Track:
    path: str
    title: str
    artist: str
    album: str
    album_artist: str
    track_no: int
    disc_no: int
    year: str
    duration: float
    bitrate: int
    sample_rate: int
    ext: str
    start: float = 0.0   # для песен из .cue: где песня начинается в большом файле
    end: float = 0.0     # и где кончается (0 — до конца файла)
    genre: str = ""

    def __post_init__(self):
        self.title, self.artist, self.album, self.album_artist = tame(self.title), tame(self.artist), tame(self.album), tame(self.album_artist)

    @property
    def uid(self) -> str:
        """Уникальный ключ: у песен из одного большого файла путь общий."""
        return f"{self.path}#{self.track_no}" if (self.start or self.end) else self.path

    @property
    def group_artist(self) -> str:
        return self.album_artist or self.artist

    @property
    def fmt(self) -> str:
        e = self.ext.lstrip(".").upper()
        sr = T(" {0:g} кГц").format(self.sample_rate / 1000) if self.sample_rate else ""
        br = T(" {0} кбит/с").format(self.bitrate // 1000) if self.bitrate and self.ext in (".mp3", ".ogg", ".opus", ".m4a", ".aac") else ""
        return f"{e}{sr}{br}"


NUMBERS = {"track_no", "disc_no", "duration", "bitrate", "sample_rate", "start", "end", "played"}


def fits(k: str, v) -> bool:
    """Поле песни из сохранённого файла — того ли вида: число или строка."""
    if k in NUMBERS:
        return isinstance(v, (int, float)) and math.isfinite(v)
    return isinstance(v, str)


def fix_cp1251(s: str) -> str:
    """«Ìåøóããà» → «Мешугга»: теги в Windows-1251, прочитанные как латиница. По словам."""
    if not s:
        return s
    return re.sub(r"[^\s/,;&()\[\]]+", lambda m: _fix_word(m.group(0)), s)


def _fix_word(s: str) -> str:
    letters = [c for c in s if c.isalpha()]
    high = [c for c in letters if "\xc0" <= c <= "\xff"]
    if not letters or len(high) / len(letters) < 0.5:
        return s
    try:
        return s.encode("latin-1").decode("cp1251")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def _first(tags, key) -> str:
    try:
        v = tags.get(key)
    except Exception:
        return ""
    if not v:
        return ""
    return fix_cp1251(str(v[0]).strip() if isinstance(v, list) else str(v).strip())


def _genre(tags) -> str:
    try:
        v = tags.get("genre") or []
    except Exception:
        return ""
    if isinstance(v, str):
        v = [v]
    return fix_cp1251(", ".join(str(g).strip() for g in v if str(g).strip()))[:120]


# номер по каталогу в скобках: «Bored (PRO-CD-8037)», «Adrenaline (2-46054-A)»
_CATNO = re.compile(r"\s*[\(\[](?=[^\)\]]*\d)[A-Z0-9]+(?:-[A-Z0-9]+)+[\)\]]")


_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def clean_title(s: str) -> str:
    """«Эй, толстый..avi» → «Эй, толстый»: хвост от имени видео/аудиофайла в теге; номер по каталогу."""
    t = re.sub(r"\.+\s*(avi|mp4|mkv|webm|mov|flv|mp3|flac|m4a|wav|ogg|opus)\s*$", "", s, flags=re.I)
    return _CATNO.sub("", t).strip() or s


def _num(s: str) -> int:
    m = re.match(r"\s*(\d+)", s or "")
    return int(m.group(1)) if m else 0


def read_track(path: str, root: str | None = None) -> Track | None:
    p = Path(path)
    # исполнитель по папке: первая папка внутри корня библиотеки («Музыка/Meshuggah/…»)
    folder_artist = ""
    if root:
        rel = Path(path).relative_to(root).parts
        if len(rel) > 1:
            folder_artist = rel[0]
    try:
        f = mutagen.File(path, easy=True)
    except Exception:
        report.oops("теги файла")
        f = None
    tags = (f.tags if f is not None and f.tags is not None else {}) or {}
    info = getattr(f, "info", None)
    title = _first(tags, "title")
    name_artist = ""
    if not title:
        # «03 - Elite.flac» → «Elite»
        title = re.sub(r"^\(?\d{1,3}\)?[\s.\-_]*", "", p.stem).strip() or p.stem
        # «Meshuggah - Chaosphere» → исполнитель Meshuggah, название Chaosphere
        m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", title)
        if m:
            name_artist, title = m.group(1).strip(), m.group(2).strip()
            # целый альбом одним файлом («Meshuggah - Chaosphere.flac», 50 минут) — альбом = название
            if not _first(tags, "album") and float(getattr(info, "length", 0) or 0) > 20 * 60:
                tags = dict(tags) if isinstance(tags, dict) else {}
                tags["album"] = [title]
    album = _first(tags, "album") or p.parent.name
    artist = _first(tags, "artist")
    album_artist = _first(tags, "albumartist")
    if not artist and not album_artist:
        artist = name_artist or folder_artist or T("Неизвестный исполнитель")
    return Track(
        path=path, title=title, artist=artist, album=album, album_artist=album_artist,
        track_no=_num(_first(tags, "tracknumber")), disc_no=_num(_first(tags, "discnumber")),
        year=_first(tags, "date")[:4], duration=float(getattr(info, "length", 0) or 0),
        bitrate=int(getattr(info, "bitrate", 0) or 0), sample_rate=int(getattr(info, "sample_rate", 0) or 0),
        ext=p.suffix.lower(), genre=_genre(tags),
    )


def find_files(roots: list[str], skip: list[str], with_root=False) -> list:
    out = []
    for root in roots:
        root = os.path.realpath(os.path.expanduser(root))
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in skip]
            for fn in filenames:
                if os.path.splitext(fn)[1].lower() in AUDIO_EXT:
                    f = os.path.join(dirpath, fn)
                    out.append((f, root) if with_root else f)
    return out


def load(roots: list[str], skip: list[str], progress=None) -> list[Track]:
    """Читает библиотеку; неизменённые файлы берёт из кэша."""
    cache = {}
    try:
        data = json.loads(CACHE.read_text())
        if data.get("version") == CACHE_VERSION:
            cache = data["files"] if isinstance(data["files"], dict) else {}
    except Exception:
        report.oops("кэш библиотеки")
    files = find_files(roots, skip, with_root=True)
    tracks, new_cache = [], {}
    total = len(files)
    for i, (path, root) in enumerate(files):
        try:
            st = os.stat(path)
        except OSError:
            continue
        stamp = [st.st_mtime, st.st_size]
        c = cache.get(path)
        try:
            t = Track(**c["track"]) if c and c["stamp"] == stamp and all(fits(k, v) for k, v in c["track"].items()) else None
        except (TypeError, KeyError, AttributeError):       # запись испорчена
            t = None
        t = t or read_track(path, root)
        if t:
            t.title = clean_title(t.title)
            for f in ("title", "artist", "album", "album_artist"):   # управляющие символы из тегов — в терминал нельзя
                v = getattr(t, f)
                if v and _CTRL.search(v):
                    setattr(t, f, _CTRL.sub("", v))
            if progress and i % 25 == 0:
                progress(i, total)
        if t:
            tracks.append(t)
            new_cache[path] = {"stamp": stamp, "track": asdict(t)}
    tracks = expand_cue(tracks)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": CACHE_VERSION, "files": new_cache}, ensure_ascii=False))
    tmp.replace(CACHE)
    return tracks


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\((remaster|remastered|\d{4} remaster)[^)]*\)", "", s)
    return re.sub(r"[\W_]+", "", s)


def artist_key(a: str) -> str:
    """Один исполнитель, записанный по-разному: «ТІК»/«Тік», «Шепот Рун»/«Шёпот Рун;»."""
    a = re.sub(r"^\s*the\s+", "", a.casefold().replace("ё", "е"))  # «The Aphex Twin» = «Aphex Twin»
    return re.sub(r"[\W_]+", "", a)


# псевдонимы одного человека/группы (дополняются cfg "aliases": {"псевдоним": "основное имя"})
ALIASES = {"AFX": "Aphex Twin", "Polygon Window": "Aphex Twin", "Caustic Window": "Aphex Twin",
           "GAK": "Aphex Twin", "Bradley Strider": "Aphex Twin", "Power-Pill": "Aphex Twin"}
SPLIT_ARTISTS = re.compile(r"\s*(?:,|&|/|\+|\bwith\b|\bfeat\.?|\bft\.|\bvs\.?|\bи\b|\band\b|\bx\b)\s*", re.I)


def find_artist(part: str, by_key: dict[str, str]) -> str | None:
    """Участник совместной записи среди известных исполнителей; опечатка в теге не мешает («Osborne» = «Osbourne»)."""
    import difflib
    k = artist_key(part)
    if k in by_key or len(k) < 8:
        return by_key.get(k)
    best = max(((difflib.SequenceMatcher(None, k, x).ratio(), x) for x in by_key
                if len(x) >= 8 and abs(len(x) - len(k)) <= 2), default=(0, ""))
    return by_key[best[1]] if best[0] >= 0.88 else None


def is_joint(name: str) -> bool:
    """«А & Б», «А feat. Б», «А / Б» — запись нескольких исполнителей."""
    return len([p for p in SPLIT_ARTISTS.split(name) if artist_key(p)]) > 1


def guest_artists(rows: list[tuple[str, str]], roots: list[str], separate=()) -> dict[str, str]:
    """Гость → хозяин папки. rows: (путь, исполнитель).

    Хозяин — чьим именем названа папка («Ozzy Osbourne-Дискография») и чьих песен там больше половины.
    Гость — у кого ВСЕ песни лежат в этой папке, и это совместная запись («Ozzy & Kelly Osbourne»)
    или их совсем мало (до 5 % от хозяина: «Lita Ford»). Сольники и побочные группы покрупнее остаются отдельно.
    separate — кого не трогать (config.json: "separate": ["Имя"]).
    """
    from collections import Counter, defaultdict
    real = [os.path.realpath(os.path.expanduser(r)) for r in roots]
    folders, total = defaultdict(Counter), Counter()
    for path, name in rows:
        total[name] += 1
        for r in real:
            if path.startswith(r + os.sep):
                top = os.path.relpath(path, r).split(os.sep)
                if len(top) > 1:
                    folders[(r, top[0])][name] += 1
                break
    keep, out = {artist_key(x) for x in separate}, {}
    for (_, folder), c in folders.items():
        owner, n = c.most_common(1)[0]
        if n * 2 < sum(c.values()) or not artist_key(owner) or artist_key(owner) not in artist_key(folder):
            continue
        for name, m in c.items():
            if name != owner and m == total[name] and artist_key(name) not in keep and \
                    (is_joint(name) or m * 20 <= total[owner]):
                out[name] = owner
    return out


def merge_artists(counts: dict[str, int], aliases: dict[str, str] | None = None) -> dict[str, str]:
    """Имя группы → куда его отнести (только для тех, кого надо склеить).

    1) псевдонимы (AFX → Aphex Twin);
    2) совместные («АукцЫон и Сойбельман», «Meshuggah / In Flames») — к самому крупному участнику,
       который есть отдельно и у которого песен больше;
    3) опечатки в названии («Solitude Aeternus» / «Solitude Aeturnus») — к варианту, где песен больше.
    """
    import difflib
    al = {artist_key(k): v for k, v in {**ALIASES, **(aliases or {})}.items()}
    by_key = {}
    for name, n in counts.items():
        k = artist_key(name)
        if k not in by_key or n > counts[by_key[k]]:
            by_key[k] = name
    out = {}
    for name, n in counts.items():
        k = artist_key(name)
        target = al.get(k)
        if target and artist_key(target) in by_key and by_key[artist_key(target)] != name:
            out[name] = by_key[artist_key(target)]
            continue
        parts = [p for p in SPLIT_ARTISTS.split(name) if artist_key(p)]
        if len(parts) > 1:
            known = [a for p in parts if (a := find_artist(p, by_key)) and a != name and counts[a] > n]
            if known:
                out[name] = max(known, key=counts.get)
                continue
    # опечатки: похожие длинные имена
    names = sorted((nm for nm in counts if nm not in out), key=lambda x: -counts[x])
    keys = {nm: artist_key(nm) for nm in names}
    for i, big in enumerate(names):
        if big in out:
            continue
        for small in names[i + 1:]:
            if small in out or min(len(keys[big]), len(keys[small])) < 8:
                continue
            if abs(len(keys[big]) - len(keys[small])) <= 2 and \
                    difflib.SequenceMatcher(None, keys[big], keys[small]).ratio() >= 0.88:
                out[small] = big
    # цепочки (A → B → C) — сразу к последнему
    for k in list(out):
        seen = {k}
        while out[k] in out and out[k] not in seen:
            seen.add(out[k])
            out[k] = out[out[k]]
    return out


def dedupe(tracks: list[Track]) -> tuple[list[Track], int]:
    """Один и тот же трек (исполнитель + название + длина ±2 с) оставляем в лучшем качестве."""
    best: dict[tuple, Track] = {}
    for t in tracks:
        key = (_norm(t.artist or t.album_artist), _norm(t.title), round(t.duration / 3))
        cur = best.get(key)
        score = (FORMAT_RANK.get(t.ext, 0), t.sample_rate, t.bitrate)
        if cur is None or score > (FORMAT_RANK.get(cur.ext, 0), cur.sample_rate, cur.bitrate):
            best[key] = t
    kept = list(best.values())
    return kept, len(tracks) - len(kept)


def sort_key(t: Track):
    return (t.group_artist.lower(), t.year, t.album.lower(), t.disc_no, t.track_no, t.title.lower())


COVER_NAMES = ("cover", "folder", "front", "album", "art")


def cover_bytes(path: str) -> bytes | None:
    """Обложка: сначала вшитая в файл, потом картинка в папке."""
    return embedded_cover(path) or folder_cover(path)


def embedded_cover(path: str) -> bytes | None:
    try:
        f = mutagen.File(path)
    except Exception:
        report.oops("обложка в файле")
        f = None
    if f is not None:
        pics = getattr(f, "pictures", None)
        if pics:
            front = [p for p in pics if getattr(p, "type", 0) == 3]
            return (front or pics)[0].data
        tags = f.tags
        if tags is not None:
            try:
                keys = list(tags.keys())
            except Exception:
                keys = []
            apic = [k for k in keys if str(k).startswith("APIC")]
            if apic:
                return tags[apic[0]].data
            if "covr" in keys and tags["covr"]:
                return bytes(tags["covr"][0])
            if "metadata_block_picture" in keys:
                from mutagen.flac import Picture
                try:
                    return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
                except Exception:
                    pass
    return None


COVER_DIRS = ("cover", "covers", "scans", "scan", "artwork", "art", "images", "booklet", "обложка", "обложки", "сканы")


def folder_cover(path: str) -> bytes | None:
    """Картинка рядом: в папке трека, в папке альбома (над CD 1/CD 2) и их подпапках Cover/Scans/…"""
    dirs = [Path(path).parent]
    ad = Path(album_dir(path))
    if ad not in dirs:
        dirs.append(ad)
    main = list(dirs)  # папка трека и папка альбома, без подпапок со сканами
    for d in list(dirs):
        try:
            dirs += [s for s in d.iterdir() if s.is_dir() and s.name.casefold() in COVER_DIRS]
        except OSError:
            pass
    imgs = []
    for d in dirs:
        try:
            imgs += [p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
        except OSError:
            pass
    if not imgs:
        return None
    # сначала «front/cover/folder», потом самая большая; «back/cd/inlay» — в конец

    def rank(p):
        n = p.stem.lower().strip()
        return (not any(k in n for k in COVER_NAMES),
                any(k in n for k in ("back", "cd", "disc", "inlay", "tray", "inside", "booklet", "matrix", "digipak")),
                p.parent not in main,                      # сканы из подпапки — после картинки рядом с альбомом
                n not in ("cover", "folder", "front", "albumart", "обложка"),
                -p.stat().st_size)
    imgs.sort(key=rank)
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
    # обложки отдельно нет, одни сканы буклета: лицо альбома — правая половина первого разворота
    if rank(imgs[0])[0] and rank(imgs[0])[1]:
        for p in sorted((p for p in imgs if "booklet" in p.stem.lower()), key=lambda p: natural(str(p)))[:1]:
            try:
                im = Image.open(p)
                w, h = im.size
                if not 1.7 < w / h < 2.3:
                    return p.read_bytes()
                im = im.convert("RGB").crop((w - h if w > h * 2 else w // 2, 0, w, h))
                im.thumbnail((1600, 1600))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=92)
                return buf.getvalue()
            except Exception:
                report.oops("картинка в папке")
    for p in imgs[:8]:
        try:
            data = p.read_bytes()
            Image.open(io.BytesIO(data))  # только заголовок: битые/не-картинки пропускаем
            return data
        except Exception:
            report.oops("картинка в папке")
            continue
    return None


def album_cover(paths: list[str], artist: str = "", album: str = "", online: bool = False, key: str = "") -> bytes | None:
    """Обложка альбома: вшитая в первые треки → картинки в папках → скачанная раньше → (online) из сети."""
    for p in paths[:6]:
        data = embedded_cover(p)
        if data:
            return data
    mixed = os.path.basename(key).startswith("\u2063")  # кусок папки-«свалки»: картинки в папке — чужие
    if paths and not mixed:
        data = folder_cover(paths[0])
        if data:
            return data
    from . import artnet
    ad = key or (album_dir(paths[0]) if paths else "")
    data = artnet.cached(ad)
    if data or not online:
        return data
    return artnet.fetch(ad, artist, album)


def parent_groups(tracks: list[Track], roots: list[str], max_tracks: int = 1) -> dict[str, str]:
    """Исполнители с 1 треком → «мама»: ключ исполнителя → имя группы, к которой его отнести.

    1) совместный трек («C418 & Protostar», «Meshuggah, In Flames») — к самому крупному
       из участников, который есть в библиотеке;
    2) иначе — к главному исполнителю папки, где лежит файл («Aphex Twin/26 Mixes For Cash/…»).
    """
    from collections import Counter, defaultdict
    spell = defaultdict(Counter)
    for t in tracks:
        spell[artist_key(t.group_artist)][t.group_artist] += 1
    name = {k: c.most_common(1)[0][0] for k, c in spell.items()}
    count = {k: sum(c.values()) for k, c in spell.items()}

    real_roots = [os.path.realpath(os.path.expanduser(r)) for r in roots]

    def top(path):
        for r in real_roots:
            if path.startswith(r + os.sep):
                parts = os.path.relpath(path, r).split(os.sep)
                return (r, parts[0]) if len(parts) > 1 else None
        return None

    folder_artists = defaultdict(Counter)
    for t in tracks:
        f = top(t.path)
        if f:
            folder_artists[f][artist_key(t.group_artist)] += 1

    result = {}
    for t in tracks:
        k = artist_key(t.group_artist)
        if count[k] > max_tracks or k in result:
            continue
        # 1) участники совместного трека
        parts = [artist_key(p) for p in re.split(r"\s*(?:,|&|/|\bwith\b|\bfeat\.?|\bft\.|\bvs\.?|\bи\b)\s*", t.group_artist, flags=re.I)]
        known = [p for p in parts if p and p != k and count.get(p, 0) > max_tracks]
        if known:
            result[k] = name[max(known, key=count.get)]
            continue
        # 2) главный исполнитель папки
        f = top(t.path)
        if f:
            for cand, n in folder_artists[f].most_common():
                if cand != k and count[cand] > max_tracks:
                    result[k] = name[cand]
                    break
    return result


DISC_DIR = re.compile(r"^(cd|dvd|disc|disk|диск|lp|side|сторона|bonus\s*cd)(\s*[-_.]?\s*\d+)?(\s*[-–—:([].*)?$", re.I)


def album_dir(path: str) -> str:
    """Папка альбома: «…/Альбом/CD 2/файл» → «…/Альбом» (диски одного альбома вместе)."""
    d = os.path.dirname(path)
    if DISC_DIR.match(os.path.basename(d)):
        return os.path.dirname(d)
    return d


def natural(s: str):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", s)]


def album_track_key(t: "Track"):
    """Порядок внутри альбома: диск (по тегу или папке CD 1/CD 2), номер, имя файла."""
    return (t.disc_no, natural(os.path.dirname(t.path)), t.track_no, natural(os.path.basename(t.path)))


_EDITION_WORDS = r"\b(remaster(ed)?|deluxe|edition|reissue|limited|digipack|digipak|expanded|anniversary|bonus|version|japan(ese)?|special|re|ep|lp|cd|album|digital|vinyl)\b"


_DISC_MARK = re.compile(r"\s*(?:[:\-–—/]\s*|[\[\(]\s*)?\b(?:cd|lp|disc|disk|диск)\s*\d+\b.*$", re.I)


_ARTIST_YEAR = re.compile(r"^[^-–—]{1,60}\s[-–—]\s(?:19|20)\d\d\s[-–—]\s+")


def clean_album_title(title: str) -> str:
    """Убирает пометку диска: «Nightfall [CD 1]» → «Nightfall», «X [Edition] : CD 2 Rough Mixes» → «X [Edition]»,
    и приставку «Исполнитель - 2003 - » из названий промо-дисков."""
    t = _DISC_MARK.sub("", title).strip()
    t = _ARTIST_YEAR.sub("", t).strip()
    t = _CATNO.sub("", t).strip()
    t = re.sub(r"^(?:19|20)\d\d\s[-–—]\s+", "", t).strip()   # «1995 - 7 Words»
    return t or title


_LAT2CYR = str.maketrans("aceopxykmthb", "асеорхукмтнв")


def album_norm(title: str) -> str:
    """Название альбома без пометок изданий: «Nightfall [30th Anniversary Edition]» → «nightfall»."""
    a = clean_album_title(title).casefold()
    if re.search(r"[а-яё]", a):  # «Конвейер Cнов» с латинской C — то же, что «Конвейер Снов»
        a = a.translate(_LAT2CYR)
    a = re.sub(r"^\s*(?:19|20)\d\d\s*[-–—]\s*", "", a)  # «1995 - 7 Words»
    a = re.sub(r"[\(\[\{][^\)\]\}]*[\)\]\}]", "", a)
    # «Immutable - The Indelible Edition», «X: Deluxe Version» — хвост после тире про издание
    a = re.sub(r"\s[-–—:]\s[^-–—:]*\b(edition|remaster(ed)?|deluxe|version|reissue|издание)\b.*$", "", a)
    a = re.sub(_EDITION_WORDS, "", a)
    return re.sub(r"[\W_]+", "", a) or re.sub(r"[\W_]+", "", title.casefold())


_CATEGORY = re.compile(r"edition|vinyl|\blp\b|remaster|reissue|box|compilation|live|demo|bootleg|single|\bep\b|издани|винил|сборник", re.I)


def edition_label_for(album_path: str, title: str) -> str:
    """Подпись издания по папке альбома и, если она молчит, по папке-разделу над ней («03 - Vinyl LP»)."""
    if os.path.basename(album_path).startswith("\u2063"):   # кусок папки-«свалки» (см. app: mixed)
        return T("из папки «{0}»").format(os.path.basename(os.path.dirname(album_path)))
    label = edition_label(os.path.basename(album_path), title)
    cat = re.sub(r"^\s*\d+\s*[-.]\s*", "", os.path.basename(os.path.dirname(album_path)))
    if _CATEGORY.search(cat) and cat.casefold() not in label.casefold():
        label = cat if label == T("оригинал") else f"{label} · {cat}"
    return label


def edition_label(folder: str, title: str) -> str:
    """Чем издание отличается: «1987 [2017] - Nightfall [30th Anniversary Edition]» → «2017 · 30th Anniversary Edition»."""
    s = folder
    m = re.match(r"^\s*\(?(\d{4})\)?\s*", s)
    if m:
        s = s[m.end():]
    reissue = ""
    m = re.match(r"^[\[\(](\d{4})[\]\)]\s*", s)
    if m:
        reissue, s = m.group(1), s[m.end():]
    base = re.sub(r"\s*[\(\[\{][^\)\]\}]*[\)\]\}]", "", title).strip() or title
    s = re.sub(re.escape(base), "", s, count=1, flags=re.I)
    s = re.sub(r"^[\s\-–—.]+|[\s\-–—.]+$", "", s)
    s = re.sub(r"[\[\]\(\)]", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -–—,")
    parts = [p for p in (reissue, s) if p]
    return " · ".join(parts) or T("оригинал")


# ---------- .cue: альбом одним файлом → отдельные песни ----------

def _read_text(path: str) -> str:
    b = Path(path).read_bytes()
    for enc in ("utf-8-sig",):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    # старая кодировка: латиница или Windows-1251 — разбираемся по словам
    return "\n".join(fix_cp1251(line) for line in b.decode("latin-1").splitlines())


def _unq(v: str) -> str:
    v = v.strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] == '"' else v


def parse_cue(path: str) -> dict:
    """{'performer','title','date','files': {имя_файла: [(номер, название, исполнитель, начало_с)]}}"""
    info = {"performer": "", "title": "", "date": "", "files": {}}
    cur_file, cur = None, None
    for raw in _read_text(path).splitlines():
        line = raw.strip()
        if not line:
            continue
        key, _, rest = line.partition(" ")
        key = key.upper()
        if key == "FILE":
            m = re.match(r'^(".*"|\S+)', rest)
            cur_file = _unq(m.group(1)) if m else rest
            info["files"].setdefault(cur_file, [])
            cur = None
        elif key == "TRACK":
            num = _num(rest)
            cur = {"no": num, "title": "", "performer": "", "start": None}
            if cur_file is not None:
                info["files"][cur_file].append(cur)
        elif key == "TITLE":
            (cur if cur is not None else info)["title"] = _unq(rest)
        elif key == "PERFORMER":
            (cur if cur is not None else info)["performer"] = _unq(rest)
        elif key == "REM" and rest.upper().startswith("DATE"):
            info["date"] = _unq(rest[4:].strip())[:4]
        elif key == "INDEX" and cur is not None:
            idx, _, stamp = rest.strip().partition(" ")
            if int(idx or 0) == 1:
                mm, ss, ff = (stamp.strip().split(":") + ["0", "0"])[:3]
                cur["start"] = int(mm) * 60 + int(ss) + int(ff) / 75
    return info


def expand_cue(tracks: list[Track]) -> list[Track]:
    """Длинный файл, для которого рядом есть .cue с несколькими песнями, → эти песни."""
    out = []
    cue_cache: dict[str, list] = {}
    for t in tracks:
        if t.duration < 10 * 60:
            out.append(t)
            continue
        d = os.path.dirname(t.path)
        if d not in cue_cache:
            cues = []
            try:
                for fn in os.listdir(d):
                    if fn.lower().endswith(".cue"):
                        try:
                            cues.append(parse_cue(os.path.join(d, fn)))
                        except Exception:
                            report.oops("файл .cue")
            except OSError:
                pass
            cue_cache[d] = cues
        base = os.path.basename(t.path)
        stem = os.path.splitext(base)[0].casefold()
        songs, info = None, None
        for c in cue_cache[d]:
            for fname, lst in c["files"].items():
                # в .cue часто записано «.wav» или другое расширение — сравниваем без него
                if os.path.splitext(os.path.basename(fname))[0].casefold() == stem and len(lst) >= 2:
                    songs, info = lst, c
                    break
            if songs:
                break
        if not songs or any(s["start"] is None for s in songs):
            out.append(t)
            continue
        for i, sng in enumerate(songs):
            start = sng["start"]
            end = songs[i + 1]["start"] if i + 1 < len(songs) else 0.0
            dur = (end or t.duration) - start
            out.append(Track(
                path=t.path, title=sng["title"] or T("Трек {0}").format(sng['no']),
                artist=sng["performer"] or info["performer"] or t.artist,
                album=info["title"] or t.album, album_artist=info["performer"] or t.album_artist,
                track_no=sng["no"] or i + 1, disc_no=t.disc_no, year=info["date"] or t.year,
                duration=dur, bitrate=t.bitrate, sample_rate=t.sample_rate, ext=t.ext,
                start=start, end=end, genre=t.genre,
            ))
    return out


# ---------- коллекции и жанры ----------
COLLECTION_WORDS = re.compile(r"soundtrack|collection|\bost\b|саундтрек|коллекц", re.I)


def collection_name(folder: str) -> str:
    """«Minecraft Soundtrack Collection [FLAC]» → «Minecraft»."""
    s = re.sub(r"[\[(][^\])]*[\])]", " ", folder)
    s = re.sub(r"\b(complete|full|original|game|soundtracks?|collection|ost|flac|mp3)\b", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -–—_.")
    return s or folder


def collections(tracks: list[Track], roots: list[str], extra: list[str] = ()) -> dict[str, str]:
    """Папки-сборники (саундтрек игры: много композиторов, много альбомов) → одно имя.

    Папка первого уровня внутри корня считается коллекцией, если в названии есть
    Soundtrack/Collection/OST (или она указана в cfg collections) и в ней ≥3 исполнителей.
    Возвращает {путь папки: имя коллекции}.
    """
    real_roots = [os.path.realpath(os.path.expanduser(r)) for r in roots]
    artists: dict[str, set] = {}
    for t in tracks:
        for r in real_roots:
            if t.path.startswith(r + os.sep):
                parts = os.path.relpath(t.path, r).split(os.sep)
                if len(parts) > 2:
                    artists.setdefault(os.path.join(r, parts[0]), set()).add(artist_key(t.group_artist))
                break
    extra_l = {e.casefold() for e in extra}
    out = {}
    for d, arts in artists.items():
        base = os.path.basename(d)
        if base.casefold() in extra_l or (COLLECTION_WORDS.search(base) and len(arts) >= 3):
            out[d] = collection_name(base)
    return out


ELECTRONIC = re.compile(r"electr|электр|\bidm\b|techno|техно|house|trance|транс|dubstep|drum ?(&|n|and|'n'?) ?bass|"
                        r"\bdnb\b|breakbeat|breakcore|\bacid\b|downtempo|synth|синт|\bedm\b|ambient|эмбиент|chiptune|"
                        r"phonk|фонк|hip.?hop|хип.?хоп|\brap\b|\bрэп\b|trip.?hop|lo.?fi|vaporwave|electro|garage|"
                        r"hardstyle|dance|чиптюн", re.I)
BAND = re.compile(r"metal|метал|rock|рок|punk|панк|(metal|death|hard|grind|emo|math)-?core|grunge|гранж|folk|фолк|blues|блюз|jazz|джаз|"
                  r"acoustic|country|classical|класси", re.I)


def genre_kind(genre: str) -> str:
    """«speakers» — электроника/бит, «band» — живые инструменты, «» — непонятно."""
    if not genre:
        return ""
    # главный жанр обычно первым: «Black Metal, Ambient» — группа, «IDM/…/Neo-Classical» — электроника
    b, e = BAND.search(genre), ELECTRONIC.search(genre)
    if b and e:
        return "band" if b.start() < e.start() else "speakers"
    return "band" if b else "speakers" if e else ""


# сцена-фон в zen по жанру: огонь (метал), зимний лес (блэк/DSBM), волны (эмбиент)
WINTER = re.compile(r"black|блэк|блек|dsbm|depressive|депресс|pagan|heathen|языч", re.I)
FIRE = re.compile(r"metal|метал|doom|дум|sludge|stoner|thrash|death|deathcore|metalcore|djent|grind|"
                  r"hardcore|nu.?metal", re.I)
AMBIENT = re.compile(r"ambient|эмбиент|new age|drone|дрон|chillout|relax", re.I)


def scene_kind(genre: str) -> str:
    """Первый подходящий жанр решает: «Black Metal, Ambient» — лес, «IDM, Ambient» — нет фона."""
    if not genre:
        return ""
    found = []
    for kind, rx in (("winter", WINTER), ("fire", FIRE), ("ambient", AMBIENT)):
        m = rx.search(genre)
        if m:
            found.append((m.start(), kind))
    e = ELECTRONIC.search(genre)
    if e:
        found.append((e.start() + 0.5, ""))  # электроника раньше эмбиента → колонки, без фона
    if not found:
        return ""
    found.sort()
    pos, kind = found[0]
    if kind == "fire":  # «Black Metal» — слово black стоит раньше metal, но проверим и одинаковую позицию
        w = WINTER.search(genre)
        if w and w.start() <= pos + 8:
            return "winter"
    return kind
