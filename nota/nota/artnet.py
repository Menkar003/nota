"""Обложки из интернета для альбомов без своей: iTunes, потом Deezer (оба бесплатно, без ключа).

Сохраняются в ~/.cache/nota/art/<папка альбома>.jpg; «не нашлось» помним неделю.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .library import album_norm, artist_key
from .kind import NAME
from . import report

ART = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "art"
MISSES = ART / "misses.json"
UA = "nota (music player)"
RETRY = 7 * 24 * 3600


def cached_path(album_dir: str) -> Path:
    return ART / (hashlib.sha1(album_dir.encode()).hexdigest() + ".jpg")


def cached(album_dir: str) -> bytes | None:
    p = cached_path(album_dir)
    try:
        return p.read_bytes()
    except OSError:
        return None


def _misses() -> dict:
    try:
        return json.loads(MISSES.read_text())
    except Exception:
        report.oops("список ненайденных обложек")
        return {}


def recently_missed(album_dir: str) -> bool:
    return time.time() - _misses().get(album_dir, 0) < RETRY


def _get(url: str, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = r.read(20_000_001)
    if len(data) > 20_000_000:
        raise ValueError("ответ больше обещанного")
    return data if raw else json.loads(data.decode())


def _match(want_artist: str, want_album: str, artist: str, album: str) -> bool:
    a1, a2 = artist_key(want_artist), artist_key(artist)
    b1, b2 = album_norm(want_album), album_norm(album)
    artist_ok = a1 and a2 and (a1 in a2 or a2 in a1)
    album_ok = b1 and b2 and (b1 == b2 or (len(b1) > 3 and (b1 in b2 or b2 in b1)))
    return bool(artist_ok and album_ok)


def _clean(album: str, artist: str = "") -> str:
    """«Deftones - 1995 - Bored (PRO-CD-8037)» → «Bored»."""
    a = album
    if artist:
        a = re.sub(r"^\s*" + re.escape(artist) + r"\s*[-–—]\s*", "", a, flags=re.I)
    a = re.sub(r"^\s*\d{4}\s*[-–—]\s*", "", a)
    a = re.sub(r"\s*[\(\[\{][^\)\]\}]*[\)\]\}]?", "", a)
    a = re.sub(r"\s*\b(ep|single|promo)\b\s*$", "", a, flags=re.I)
    return a.strip(" .-") or album


def find_url(artist: str, album: str) -> str | None:
    name = _clean(album, artist)
    tries = [
        ("deezer", {"q": f'artist:"{artist}" album:"{name}"'}),
        ("deezer", {"q": f"{artist} {name}"}),
        ("itunes", {"term": f"{artist} {name}", "entity": "album", "limit": 10}),
    ]
    for src, q in tries:
        try:
            if src == "deezer":
                res = _get("https://api.deezer.com/search/album?" + urllib.parse.urlencode(q))
                for r in res.get("data", []):
                    if _match(artist, name, (r.get("artist") or {}).get("name", ""), r.get("title", "")) and r.get("cover_xl"):
                        return r["cover_xl"]
            else:
                res = _get("https://itunes.apple.com/search?" + urllib.parse.urlencode(q))
                for r in res.get("results", []):
                    if _match(artist, name, r.get("artistName", ""), r.get("collectionName", "")) and r.get("artworkUrl100"):
                        return r["artworkUrl100"].replace("100x100bb", "1000x1000bb")
        except Exception:
            report.oops("обложка: Deezer/iTunes")
            continue
    return _musicbrainz(artist, name)


def _musicbrainz(artist: str, name: str) -> str | None:
    """MusicBrainz + Cover Art Archive: там есть синглы, EP и промо-диски."""
    try:
        time.sleep(1.1)  # правило MusicBrainz: не чаще раза в секунду
        q = f'releasegroup:"{name}" AND artist:"{artist}"'
        res = _get("https://musicbrainz.org/ws/2/release-group/?" + urllib.parse.urlencode(
            {"query": q, "fmt": "json", "limit": 8}))
        for rg in res.get("release-groups", []):
            who = " ".join(c.get("name", "") for c in rg.get("artist-credit", []) if isinstance(c, dict))
            if not _match(artist, name, who, rg.get("title", "")):
                continue
            url = f"https://coverartarchive.org/release-group/{rg['id']}/front-1200"
            try:
                req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
                urllib.request.urlopen(req, timeout=10).close()
                return url
            except Exception:
                continue
    except Exception:
        report.oops("обложка: MusicBrainz")
    return None


def fetch(album_dir: str, artist: str, album: str) -> bytes | None:
    """Скачать обложку (если не пробовали недавно). None — нет сети или не нашлось."""
    data = cached(album_dir)
    if data or recently_missed(album_dir) or not artist or not album:
        return data
    ART.mkdir(parents=True, exist_ok=True)
    url = find_url(artist, album)
    if url:
        try:
            data = _get(url, raw=True)
            cached_path(album_dir).write_bytes(data)
            return data
        except Exception:
            report.oops("обложка: скачивание")
            return None  # сеть — попробуем в другой раз
    m = _misses()
    m[album_dir] = time.time()
    MISSES.write_text(json.dumps(m, ensure_ascii=False))
    return None
