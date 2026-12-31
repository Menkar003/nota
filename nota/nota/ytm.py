"""YouTube Music: поиск, радио по песне, слова и загрузка звука. Без входа в аккаунт (этап 1).

Песня качается целиком в ~/.cache/nota-ytm/audio/<videoId>.audio (обычно ~1 с), дальше нота работает с ней как с файлом.
Сеть — только в фоновых потоках.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.request
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import library
from .library import fits, tame
from .loader import Dropped, Loader, robot
from .net import fetch
from .i18n import LANG, T, dec
from .kind import NAME
from . import report

HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / ("youtube" if NAME == "nota" else "")
AUDIO, ART = HOME / "audio", HOME / "art"
VIDEO = HOME / "video"
LIMIT = 2 * 1024 ** 3          # больше не храним: давно не игравшее удаляется само
VID = re.compile(r"[\w-]{11}")


@dataclass
class YtTrack(library.Track):
    vid: str = ""
    cover: str = ""            # адрес обложки (размер подставляем сами)
    album_id: str = ""
    artist_id: str = ""
    played: float = 0.0        # когда включали последний раз

    @property
    def uid(self) -> str:
        return "yt:" + self.vid

    def dump(self) -> dict:
        d = asdict(self)
        d.pop("path")
        return {k: v for k, v in d.items() if v}


def best_file(vid: str) -> Path:
    """Звук Premium (256 кбит/с)."""
    return AUDIO / (vid + ".hq.audio")


def audio_file(vid: str) -> Path:
    f = best_file(vid)
    return f if f.exists() else AUDIO / (vid + ".audio")


def sound_of(t) -> tuple[str, int]:
    """Что на самом деле в скачанном файле: (расширение, битрейт)."""
    f = audio_file(t.vid)
    try:
        with open(f, "rb") as h:
            ext = ".m4a" if h.read(12)[4:8] == b"ftyp" else ".opus"
        return ext, int(f.stat().st_size * 8 / t.duration) if t.duration > 20 else t.bitrate
    except OSError:
        return t.ext, t.bitrate


def load_track(d: dict) -> YtTrack | None:
    """Песня из library.json; незнакомые поля пропускаем."""
    if not isinstance(d, dict) or not VID.fullmatch(str(d.get("vid", ""))):
        return None
    names = {f.name for f in fields(YtTrack)}
    base = dict(title="", artist="", album="", album_artist="", track_no=0, disc_no=0, year="", duration=0.0,
                bitrate=0, sample_rate=0, ext=".opus")
    base.update({k: v for k, v in d.items() if k in names and fits(k, v)})
    return YtTrack(path=str(audio_file(d["vid"])), **{k: v for k, v in base.items() if k != "path"})


def _seconds(s) -> float:
    try:
        n = 0
        for x in str(s).split(":"):
            n = n * 60 + int(x)
        return float(n)
    except ValueError:
        return 0.0


NOT_NAME = re.compile(r"^Отмет\w+ .?Нравится|\d.*(просмотр|прослушив|отмет|перегляд|прослухов|вподоба|уподоба|\b(views|plays|likes)\b)", re.I)      # на русском YouTube приклеивает к исполнителю число лайков


def _track(d: dict) -> YtTrack | None:
    """Ответ YT Music → песня."""
    if not VID.fullmatch(d.get("videoId") or "") or d.get("isAvailable") is False:       # номер идёт в имя файла
        return None
    who = [a["name"] for a in d.get("artists") or [] if a.get("name") and (a.get("id") or not NOT_NAME.search(a["name"]))]
    wid = next((a.get("id") for a in d.get("artists") or [] if a.get("name")), None)
    album = d.get("album") or {}
    pics = d.get("thumbnails") or d.get("thumbnail") or []
    if isinstance(pics, dict):
        pics = pics.get("thumbnails") or []
    return load_track(dict(
        vid=d["videoId"], title=d.get("title") or "", artist=", ".join(who), album_artist=who[0] if who else "",
        album=album.get("name") or "", album_id=album.get("id") or "", artist_id=wid or "", year=str(d.get("year") or ""),
        duration=float(d.get("duration_seconds") or 0) or _seconds(d.get("duration") or d.get("length") or ""),
        cover=pics[-1]["url"] if pics else ""))


# ---------------- запросы ----------------
_local = threading.local()
_page, _page_lock = {}, threading.Lock()       # который вход → заглавная страница music.youtube.com
_auth: tuple = (0, None)       # (который вход, заголовки) — ставит account.py; None — гость


_who = ""                      # чей вход — чтобы списки разных аккаунтов не путались


def sign(headers: dict | None, who=""):
    global _auth, _who
    _who = who if headers else ""
    _auth = (_auth[0] + 1, headers)


def signed() -> bool:
    return _auth[1] is not None


# Google меняет ключи входа на ходу, пока браузер открыт: со старыми YouTube молча отвечает как гостю (чужая главная, нет плейлистов).
# Заметили — перечитать вход из браузера и повторить запрос. Номер входа тот же: это не смена аккаунта.
renewer = None                 # account.py: () → свежие заголовки или None
_renew_lock, _renew_at, _renewed = threading.Lock(), -1e9, 0


def _renew(old: tuple) -> bool:
    global _auth, _renew_at, _renewed
    with _renew_lock:
        if _auth is not old:
            return _auth[0] == old[0] and _auth[1] is not None       # другой поток уже обновил
        if renewer is None or time.monotonic() - _renew_at < 60:
            return False
        _renew_at = time.monotonic()
        try:
            head = renewer()
        except Exception as e:  # noqa: BLE001
            print("nota: youtube: вход устарел, обновить не вышло:", type(e).__name__)
            return False
        if _auth is not old or not head or head["cookie"] == old[1]["cookie"]:
            return False
        _auth, _renewed = (old[0], head), _renewed + 1
        print("nota: youtube: вход устарел — перечитал из браузера")
        return True


def _guest(answer) -> bool:
    """YouTube не узнал вошедшего."""
    for s in (answer.get("responseContext") or {}).get("serviceTrackingParams") or []:
        for p in s.get("params") or []:
            if p.get("key") == "logged_in":
                return p.get("value") == "0"
    return False


def _connect(auth: tuple, language: str):
    known = "en" if language == "uk" else language
    from ytmusicapi import YTMusic
    from ytmusicapi.exceptions import YTMusicServerError

    class Api(YTMusic):
        def _send_get_request(self, url, params=None, use_base_headers=False):
            """Номер посетителя лежит в заглавной странице, 170 КБ. ytmusicapi берёт её для каждого соединения (а оно у каждого потока своё) — хватит одного раза на вход."""
            if not use_base_headers:
                return super()._send_get_request(url, params)
            with _page_lock:
                if auth[0] not in _page:
                    got = super()._send_get_request(url, params, True)
                    if "VISITOR_DATA" not in got.text:
                        return got
                    for k in [k for k in _page if k != _NOBODY[0]]:
                        del _page[k]
                    _page[auth[0]] = got
                return _page[auth[0]]

        def _send_request(self, endpoint, body, additionalParams=""):
            try:
                got = super()._send_request(endpoint, body, additionalParams)
                if auth[1] is None or not _guest(got):
                    return tame(got)
            except YTMusicServerError as e:
                if auth[1] is None or "HTTP 401" not in str(e):
                    raise
                if not _renew(auth):
                    raise
                got = None
            else:
                if not _renew(auth):
                    return tame(got)
            return tame(_hl(YTMusic(dict(_auth[1]), language=known), language)._send_request(endpoint, body, additionalParams))
    return _hl(Api(dict(auth[1]) if auth[1] else None, language=known), language)


def _hl(api, language: str):
    """Украинского ytmusicapi не знает, а сам YouTube знает: просим его прямо в запросе."""
    api.context["context"]["client"]["hl"] = language
    return api


def _api(language="en"):
    """Своё соединение у каждого потока; сменился вход — новое."""
    auth = _auth
    box = getattr(_local, "api", None)
    if box is None or box[0] is not auth:
        box = _local.api = (auth, {})
    if language not in box[1]:
        box[1][language] = _connect(auth, language)
    return box[1][language]


_NOBODY = (-1, None)           # гость рядом со вошедшим


def _guest_api():
    """Соединение без входа. Тексты ytmusicapi просит от имени телефона, а вход у нас браузерный: вошедшему YouTube отвечает на это «400»."""
    if _auth[1] is None:
        return _api()
    if not hasattr(_local, "guest"):
        _local.guest = _connect(_NOBODY, "en")
    return _local.guest


def _plain(q: str) -> str:
    """YouTube на кавычки и скобки отвечает ошибкой 400."""
    return " ".join(re.sub(r"[\"<>{}\[\]\\\\|]", " ", q).split())


def search(q: str, limit=40) -> list[YtTrack]:
    if not (q := _plain(q)):
        return []
    out = [t for d in _api().search(q, filter="songs", limit=limit) if (t := _track(d))]
    return list({t.vid: t for t in out}.values())


def artists(q: str) -> list[dict]:
    """Исполнители по запросу: {id, title, pic}."""
    return [dict(kind="artist", id=x["browseId"], title=x.get("artist") or "", pic=_face(_pic(x), 320), sub=T("Исполнитель"), song=None)
            for x in (_api().search(_plain(q), filter="artists", limit=5) if _plain(q) else [])[:5] if x.get("browseId") and x.get("artist")]


RADIO_MOODS: dict = {}          # песня → [(«Редкие треки», плейлист, params)]: какие похожие можно попросить


def real_channel(id: str) -> str:
    """Канал исполнителя в YouTube Music бывает служебный («… — Topic»); → настоящий, как на YouTube."""
    return str(_api().get_artist(id).get("channelId") or "")


def _chips(answer, point) -> list[tuple]:
    """Кнопки-настроения из ответа: [(надпись, нужная часть ссылки)]."""
    out = []
    for c in (_dig(answer, "chipCloudRenderer") or {}).get("chips") or []:
        c = c.get("chipCloudChipRenderer") or {}
        name, end = _dig(c.get("text"), "text"), _dig(c.get("navigationEndpoint"), point) or {}
        if name and end.get("params"):
            out.append((name, end))
    return out


def radio(vid: str, mood="") -> list[YtTrack]:
    """Что YT Music поставил бы после этой песни. mood — надпись кнопки: «Популярное», «Редкие треки»…"""
    api = _api()                            # песни — на английском: по-русски YouTube пишет «Карлос Вивес»
    if not (mood and vid in RADIO_MOODS):
        def names():                        # а надписи кнопок — по-русски, тем временем
            try:
                r = _api(LANG)._send_request("next", dict(enablePersistentPlaylistPanel=True, isAudioOnly=True, tunerSettingValue="AUTOMIX_SETTING_NORMAL",
                                                          videoId=vid, playlistId="RDAMVM" + vid, params="wAEB"))
                while len(RADIO_MOODS) > 60:
                    RADIO_MOODS.pop(next(iter(RADIO_MOODS)))
                RADIO_MOODS[vid] = [(n, e.get("playlistId"), e["params"]) for n, e in _chips(r, "watchEndpoint")]
            except Exception as e:  # noqa: BLE001
                print("nota: виды похожих:", type(e).__name__, str(e)[:200])
        side = threading.Thread(target=names, daemon=True)
        side.start()
        rows = [] if mood else api.get_watch_playlist(videoId=vid, radio=True, limit=25)["tracks"]
        side.join(5)
    want = next((x for x in RADIO_MOODS.get(vid, ()) if x[0] == mood), None) if mood else None
    if want:
        from ytmusicapi.parsers.watch import parse_watch_playlist
        r = api._send_request("next", dict(enablePersistentPlaylistPanel=True, isAudioOnly=True, tunerSettingValue="AUTOMIX_SETTING_NORMAL",
                              videoId=vid, playlistId=want[1], params=want[2]))
        rows = parse_watch_playlist((_dig(r, "playlistPanelRenderer") or {}).get("contents") or [])
    elif mood:                              # у этой песни такой кнопки нет — обычные похожие
        return radio(vid)
    return [t for d in rows if (t := _track(d)) and t.vid != vid]


def _pic(d: dict) -> str:
    pics = d.get("thumbnails") or []
    return pics[-1]["url"] if pics else ""


def sized(url: str, px: int) -> str:
    """Адрес обложки нужного размера."""
    if "googleusercontent" in url or "ggpht" in url:
        return re.sub(r"=[wsh]\d+[^/]*$", "", url) + f"=w{px}-h{px}-l90-rj"
    return url


def _whose(vid: str) -> dict:
    """Песня из ответа «что играет»: там всегда есть исполнитель и обычно альбом."""
    got = _api().get_watch_playlist(videoId=vid, limit=1)["tracks"]
    return next((x for x in got if x.get("videoId") == vid), got[0] if got else {})


def album_for(vid: str) -> YtTrack | None:
    """Эта же песня, но с альбомом; у клипа альбома нет — None."""
    x = _track(_whose(vid))
    return x if x and x.vid == vid and x.album else None


def link_of(t: YtTrack, what: str) -> str:
    """id альбома (what = album) или исполнителя (artist) этой песни; нет — ""."""
    have = t.album_id if what == "album" else t.artist_id
    if have:
        return have
    x = _track(_whose(t.vid)) or t
    if what == "album":
        return x.album_id
    if x.artist_id:
        return x.artist_id
    name = x.album_artist or t.album_artist
    return next((a["browseId"] for a in _api().search(name, filter="artists", limit=5)
                 if str(a.get("artist", "")).casefold() == name.casefold() and a.get("browseId")), "") if name else ""


def parse_link(url: str) -> tuple[str, str] | None:
    """Ссылка YouTube → (song / album / playlist / artist, id). Не она — None."""
    from urllib.parse import parse_qs, urlsplit
    try:
        u = urlsplit(url.strip())
        host = (u.hostname or "").removeprefix("www.").removeprefix("m.")
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or host not in ("music.youtube.com", "youtube.com", "youtu.be"):
        return None
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    way = [x for x in u.path.split("/") if x]
    vid = way[0] if host == "youtu.be" and way else q.get("v", "") if way[:1] == ["watch"] else way[1] if len(way) > 1 and way[0] in ("shorts", "live") else ""
    if VID.fullmatch(vid):
        return "song", vid
    id = q.get("list", "") if way[:1] in (["playlist"], ["watch"]) else way[1] if len(way) > 1 and way[0] in ("browse", "channel") else ""
    if not re.fullmatch(r"[\w-]{2,80}", id):
        return None
    if id.startswith("RDAMVM") and VID.fullmatch(id[6:]):
        return "song", id[6:]
    if id.startswith("MPRE") or id.startswith("OLAK"):
        return "album", id
    if way[0] in ("playlist", "watch") or id.startswith("VL"):
        return "playlist", id.removeprefix("VL")
    return ("artist", id) if id.startswith("UC") else None


def by_link(kind: str, id: str):
    """Песня или настоящий id страницы. Спрашивает сеть."""
    if kind == "song":
        return _track(_whose(id))
    if id.startswith("OLAK"):                 # «поделиться альбомом» даёт номер плейлиста, а не альбома
        return _api().get_album_browse_id(id)
    return id


def _many(s) -> str:
    """21.1M → 21,1 млн"""
    m = re.match(r"([\d.,]+)\s*([KMB]?)", str(s or ""))
    return dec(m[1]) + {"": "", "K": T(" тыс."), "M": T(" млн"), "B": T(" млрд")}[m[2]] if m else ""


def _discs(xs, word) -> list[dict]:
    """Карточки альбомов или синглов исполнителя."""
    return [dict(kind="album", id=x["browseId"], title=x.get("title") or "", song=None, pic=sized(_pic(x), 320),
                 sub=" · ".join(v for v in (word, str(x.get("year") or "")) if v))
            for x in xs if str(x.get("browseId", "")).startswith("MPRE")]


def _artist_discs(id: str) -> dict:
    """«Все» на полке: все альбомы и синглы. pop и new — место в порядке YouTube по популярности и по дате."""
    api = _api()
    d = api.get_artist(id.removeprefix("discs:"))
    cards = []
    for key, word in (("albums", T("Альбом")), ("singles", T("Сингл"))):
        more = d.get(key) or {}
        got = {}
        if more.get("browseId") and more.get("params"):
            for order in ("Popularity", "Recency"):
                try:
                    got[order] = api.get_artist_albums(more["browseId"], more["params"], limit=None, order=order)
                except Exception as e:  # noqa: BLE001 — у короткого списка кнопки порядка может не быть
                    print("nota: порядок дисков:", order, str(e)[:200])
        base = got.get("Popularity") or got.get("Recency")
        if not base and more.get("browseId") and more.get("params"):
            base = api.get_artist_albums(more["browseId"], more["params"], limit=None)
        base = base or more.get("results") or []
        new = {x.get("browseId"): n for n, x in enumerate(got.get("Recency") or base)}
        years = {x.get("browseId"): str(x.get("year") or "") for x in base}
        cards += [dict(c, single=key == "singles", year=int(y) if (y := years[c["id"]]).isdigit() else 0, pop=n, new=new.get(c["id"], len(new)))
                  for n, c in enumerate(_discs(base, word))]
    albums = sum(not x["single"] for x in cards)
    count = [T("альбомов: {0}").format(albums)] if albums else []
    count += [T("синглов: {0}").format(len(cards) - albums)] if len(cards) > albums else []
    return dict(title=d.get("name") or "", sub="  ·  ".join(count), pic=_face(_pic(d), 544), tracks=[], all="", discs=cards,
                shelves=[dict(title=T("Альбомы и синглы"), songs=False, full=True, items=cards)] if cards else [])


def arrange(cards: list[dict], kind: str, sort: str) -> list[dict]:
    """kind: all / album / single; sort: pop / date / name."""
    rows = [x for x in cards if kind == "all" or x["single"] == (kind == "single")]
    if sort == "name":
        return sorted(rows, key=lambda x: x["title"].casefold())
    if sort == "date":                  # один вид — как у YouTube; вперемешку — по году (внутри года порядок тот же)
        both = len({x["single"] for x in rows}) > 1
        return sorted(rows, key=lambda x: (-x["year"] if both else 0, x["single"], x["new"]))
    return sorted(rows, key=lambda x: (x["single"], x["pop"]))


def _artist(id: str) -> dict:
    """Страница исполнителя: {title, sub, pic, tracks, all, shelves} — полки того же вида, что на главной."""
    api = _api()
    d = api.get_artist(id)
    name = d.get("name") or ""

    def rows(key):
        return ((d.get(key) or {}).get("results")) or []
    tracks = [t for x in rows("songs") if (t := _track(x))]
    albums = rows("albums")
    more = d.get("albums") or {}
    if more.get("browseId") and more.get("params"):          # на странице только первые десять
        try:
            albums = api.get_artist_albums(more["browseId"], more["params"], limit=100) or albums
        except Exception as e:  # noqa: BLE001
            print("nota: все альбомы:", str(e)[:200])

    def discs(xs, word):                          # more — куда ведёт «Все» на полке
        return [dict(x, more="discs:" + id) for x in _discs(xs, word)]
    shelves = [
        dict(title=T("Популярные песни"), songs=True, items=[
            dict(kind="song", id=t.vid, title=t.title, sub=t.artist, pic=sized(t.cover, 320), song=t.dump()) for t in tracks]),
        dict(title=T("Альбомы"), songs=False, items=discs(albums, T("Альбом"))),
        dict(title=T("Синглы"), songs=False, items=discs(rows("singles"), T("Сингл"))),
        dict(title=T("Похожие исполнители"), songs=False, items=[
            dict(kind="artist", id=x["browseId"], title=x.get("title") or "", song=None, pic=_face(_pic(x), 320), sub=T("Исполнитель"))
            for x in rows("related") if x.get("browseId")])]
    fans = _many(d.get("monthlyListeners"))
    return dict(title=name, sub=fans + T(" слушателей в месяц") if fans else T("Исполнитель"), pic=_face(_pic(d), 544), tracks=tracks,
                all=(d.get("songs") or {}).get("browseId") or "", shelves=[s for s in shelves if s["items"]])


def _face(url: str, px: int) -> str:
    """Фото исполнителя квадратом (p — вырезать вокруг лица)."""
    return re.sub(r"=[wsh]\d+[^/]*$", "", url) + f"=w{px}-h{px}-p-l90-rj" if "googleusercontent" in url or "ggpht" in url else url


HOME_MOODS: list = []           # кнопки над главной: [{title, params}]


def _home_raw(params="") -> list[dict]:
    global HOME_MOODS
    from ytmusicapi.continuations import get_continuations
    from ytmusicapi.navigation import SECTION_LIST, SINGLE_COLUMN_TAB, nav
    from ytmusicapi.parsers.browsing import parse_mixed_content
    send = _api(LANG)._send_request
    body = dict(browseId="FEmusic_home", **(dict(params=params) if params else {}))
    r = send("browse", body)
    if not params:
        HOME_MOODS = [dict(title=n, params=e["params"]) for n, e in _chips(r, "browseEndpoint")]
    out = parse_mixed_content(nav(r, SINGLE_COLUMN_TAB + SECTION_LIST))
    part = nav(r, [*SINGLE_COLUMN_TAB, "sectionListRenderer"])
    if "continuations" in part:
        out.extend(get_continuations(part, "sectionListContinuation", (12 if signed() else 9) - len(out),
                                     lambda more: send("browse", body, more), parse_mixed_content))
    return out


def home(params="") -> list[dict]:
    """Полки главной: [{title, songs, items: [{kind: song/album/playlist, id, title, sub, pic, song}]}]."""
    out = []
    for shelf in _home_raw(params):
        items = []
        for c in shelf.get("contents") or []:
            if not c:
                continue
            who = ", ".join(a["name"] for a in c.get("artists") or [] if a.get("name"))
            it = dict(title=c.get("title") or "", pic=_pic(c), song=None)
            if c.get("videoId"):
                t = _track(c)
                if not t:
                    continue
                it.update(kind="song", id=t.vid, sub=who, song=t.dump())
            elif str(c.get("browseId", "")).startswith("MPRE"):
                it.update(kind="album", id=c["browseId"], who=(c.get("artists") or [{}])[0].get("name") or "", who_id=(c.get("artists") or [{}])[0].get("id") or "", sub=" · ".join(x for x in (c.get("type") or T("Альбом"), who) if x))
            elif c.get("playlistId"):
                it.update(kind="playlist", id=c["playlistId"], sub=c.get("description") or T("Плейлист"))
            else:
                continue                                  # исполнители и подкасты — позже
            items.append(it)
        if items:
            out.append(dict(title=shelf["title"], songs=all(x["kind"] == "song" for x in items), items=items))
    lost = [x for s in out for x in s["items"] if x["kind"] == "song" and not x["sub"]][:8]     # имя без ссылки библиотека теряет

    def fill(x):
        try:
            t = _track(_whose(x["id"]))
        except Exception:  # noqa: BLE001
            report.oops("песня из ответа YouTube")
            return
        if t and t.vid == x["id"] and t.artist:
            x["sub"] = t.artist
            x["song"].update(artist=t.artist, album_artist=t.album_artist, artist_id=t.artist_id)
    jobs = [threading.Thread(target=fill, args=(x,), daemon=True) for x in lost]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join(5)
    return out


def playlists() -> list[dict]:
    """Плейлисты аккаунта, первой — «Понравившаяся музыка»."""
    rows = [dict(kind="playlist", id=d["playlistId"], title=d.get("title") or "", pic=sized(_pic(d), 320), song=None,
                 sub=str(d.get("description") or ""), owned=bool(d.get("owned", True))) for d in _api(LANG).get_library_playlists(limit=200)
            if d.get("playlistId") and d["playlistId"] != "SE"]            # SE — выпуски подкастов
    liked = next((r for r in rows if r["id"] == "LM"), None) or dict(kind="playlist", id="LM", title=T("Понравившаяся музыка"), pic="", song=None, sub="")
    return [liked] + [r for r in rows if r["id"] != "LM"]


def liked(vid: str):
    """True — нравится, "no" — не нравится, False — ничего не нажато."""
    return {"LIKE": True, "DISLIKE": "no"}.get(_whose(vid).get("likeStatus"), False)


def like(vid: str, on):
    """Меняет аккаунт: True — «Понравившаяся музыка», "no" — не нравится, False — снять."""
    from ytmusicapi.models.content.enums import LikeStatus
    _api().rate_song(vid, LikeStatus.DISLIKE if on == "no" else LikeStatus.LIKE if on else LikeStatus.INDIFFERENT)


def add_to(playlist: str, vid: str) -> bool:
    """Меняет аккаунт: песню в плейлист. False — не добавилась (обычно уже там)."""
    got = _api().add_playlist_items(playlist, [vid])
    return isinstance(got, dict) and "SUCCEEDED" in str(got.get("status", ""))


def create(title: str, vids=()) -> str:
    """Меняет аккаунт: новый плейлист (виден только хозяину). → его id."""
    vids = list(vids)
    title = re.sub(r"[<>]", "", title).strip() or T("Новый плейлист")
    id = _api().create_playlist(title, "", "PRIVATE", video_ids=vids[:100] or None)
    if not isinstance(id, str):
        raise RuntimeError(T("плейлист не создался"))
    for k in range(100, len(vids), 100):
        _api().add_playlist_items(id, vids[k:k + 100], duplicates=True)
    return id


def drop_from(playlist: str, vid: str, sid="") -> bool:
    """Меняет аккаунт: убрать песню из своего плейлиста. sid — её номер в нём; не знаем — найдём."""
    if not sid:
        for x in pages(playlist):
            if isinstance(x, dict):
                known = x["sid"]                 # пополняется с каждой сотней
            if sid := known.get(vid):
                break
        else:
            return False
    got = _api().remove_playlist_items(playlist, [dict(videoId=vid, setVideoId=sid)])
    return "SUCCEEDED" in str(got)


def library() -> dict:
    """Сохранённые альбомы и исполнители — страница того же вида, что у исполнителя."""
    api = _api(LANG)
    discs = [dict(kind="album", id=x["browseId"], title=x.get("title") or "", song=None, pic=sized(_pic(x), 320),
                  who=(x.get("artists") or [{}])[0].get("name") or "", who_id=(x.get("artists") or [{}])[0].get("id") or "",
                  sub=" · ".join(v for v in (", ".join(a["name"] for a in x.get("artists") or [] if a.get("name")), str(x.get("year") or "")) if v))
             for x in api.get_library_albums(limit=1000) if str(x.get("browseId", "")).startswith("MPRE")]
    who, seen = [], set()
    for ask in (api.get_library_subscriptions, api.get_library_artists):       # подписки и те, чьи песни сохранены
        try:
            got = ask(limit=1000)
        except Exception as e:  # noqa: BLE001
            print("nota: библиотека:", type(e).__name__, str(e)[:200])
            continue
        for x in got:
            if x.get("browseId") and x["browseId"] not in seen:
                seen.add(x["browseId"])
                who.append(dict(kind="artist", id=x["browseId"], title=x.get("artist") or "", song=None, pic=_face(_pic(x), 320), sub=T("Исполнитель")))
    shelves = [dict(title=T("Альбомы"), songs=False, full=True, items=discs), dict(title=T("Исполнители"), songs=False, full=True, items=who)]
    return dict(title=T("Библиотека"), sub=T("альбомов: {0}  ·  исполнителей: {1}").format(len(discs), len(who)), pic="", tracks=[], all="",
                shelves=[s for s in shelves if s["items"]])


def history() -> dict:
    """Что слушали в этом аккаунте где угодно, новое сверху; sects — «Сегодня», «Вчера»… у каждой песни."""
    got = [(t, x.get("played") or "") for x in _api(LANG).get_history() if (t := _track(x))]
    return dict(title=T("История"), sub=T("всё, что слушали в этом аккаунте"), pic="", tracks=[t for t, _ in got], sects=[s for _, s in got])


def played(vid: str) -> bool:
    """Меняет аккаунт: песня прослушана — в историю (от неё советы и итоги года)."""
    api = _api()
    return api.add_history_item(api.get_song(vid)).status_code in (200, 204)


def songs_of(kind: str, id: str) -> dict:
    """Альбом или плейлист целиком: {title, sub, pic, tracks}."""
    api = _api()
    if kind == "artist":
        return _artist(id)
    if kind == "discs":
        return _artist_discs(id)
    if kind == "found":                       # «Плейлисты» в поиске
        q = id.removeprefix("found:")
        rows = found_lists(q)
        return dict(title=q, sub=T("плейлистов: {0}").format(len(rows)), pic="", tracks=[], all="",
                    shelves=[dict(title=T("Плейлисты"), songs=False, full=True, items=rows)] if rows else [])
    if kind in ("library", "history"):
        return library() if kind == "library" else history()
    if kind == "album":
        d = api.get_album(id)
        who = ", ".join(a["name"] for a in d.get("artists") or [])
        rows = []
        for n, x in enumerate(d["tracks"], 1):
            x = dict(x, album=dict(name=d["title"], id=id), thumbnails=d.get("thumbnails"), year=d.get("year"))
            if t := _track(x):
                t.track_no, t.album_artist = int(x.get("trackNumber") or n), who.split(", ")[0]
                rows.append(t)
        first = (d.get("artists") or [{}])[0]             # его имя в шапке — ссылка; у сборника страницы нет
        return dict(title=d["title"], sub=" · ".join(x for x in (who, str(d.get("year") or "")) if x), pic=_pic(d), tracks=rows,
                    who=first.get("name") or "", who_id=first.get("id") or "")
    d = api.get_playlist(id, limit=None if signed() else 300)
    return dict(title=d["title"], sub=(d.get("author") or {}).get("name") or T("Плейлист"), pic=_pic(d),
                tracks=[t for x in d["tracks"] if (t := _track(x))])


def _dig(d, key):
    """Первое значение с таким ключом где угодно внутри ответа."""
    todo = [d]
    while todo:
        x = todo.pop(0)
        if isinstance(x, dict):
            if key in x:
                return x[key]
            todo += x.values()
        elif isinstance(x, list):
            todo += x
    return None


def pages(id: str):
    """Плейлист по частям: сначала {title, sub, pic, count, tracks} с первой сотней, потом следующие песни списками.

    YouTube отдаёт по сто за раз; «Понравившаяся» на 7600 песен — это 76 запросов, ждать их все нельзя."""
    from ytmusicapi.continuations import CONTINUATION_ITEMS, get_continuation_token
    from ytmusicapi.mixins.playlists import parse_playlist_items
    from ytmusicapi.navigation import nav
    api, got = _api(), []
    send = api._send_request

    def spy(*a, **k):
        got.append(send(*a, **k))
        return got[-1]
    api._send_request = spy
    try:
        d = api.get_playlist(id, limit=0)
    finally:
        del api._send_request
    sid: dict = {}                   # песня → её номер в плейлисте: без него не убрать

    def rows(xs):
        sid.update({x["videoId"]: x["setVideoId"] for x in xs if x.get("videoId") and x.get("setVideoId")})
        return [t for x in xs if (t := _track(x))]
    shelf = _dig(got[0], "musicPlaylistShelfRenderer") if got else None
    token = get_continuation_token(shelf["contents"]) if shelf and shelf.get("contents") else None
    if not shelf and d.get("trackCount") and len(d["tracks"]) < d["trackCount"]:
        d = api.get_playlist(id, limit=None)             # незнакомый вид ответа — по-старому, целиком
    count = d.get("trackCount")
    yield dict(title=d["title"], sub=(d.get("author") or {}).get("name") or T("Плейлист"), pic=_pic(d), count=count if isinstance(count, int) else 0,
               tracks=rows(d["tracks"]), more=bool(token), sid=sid)
    while token:
        for n in range(3):
            try:
                r = send("browse", {"continuation": token})
                break
            except Exception:  # noqa: BLE001
                if n == 2:
                    raise
                time.sleep(1 + n * 2)
        items = nav(r, CONTINUATION_ITEMS, True)
        if not items:
            return
        yield rows(parse_playlist_items(items))
        token = get_continuation_token(items)


LISTS = HOME / "lists"


def _list_file(id: str) -> Path:
    return LISTS / (hashlib.sha1(f"{_who}|{id}".encode()).hexdigest() + ".json")


def load_list(id: str) -> dict | None:
    """Плейлист, каким он был в прошлый раз, — открыть мгновенно."""
    try:
        d = tame(json.loads(_list_file(id).read_text()))
        d["tracks"] = [t for x in d["tracks"] if (t := load_track(x))]
        return d if d["tracks"] else None
    except Exception:  # noqa: BLE001
        report.oops("сохранённый плейлист")
        return None


def save_list(id: str, got: dict):
    try:
        LISTS.mkdir(parents=True, exist_ok=True)
        f = _list_file(id)
        tmp = f.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(dict(title=got["title"], sub=got["sub"], pic=got["pic"], count=got.get("count", 0), sid=got.get("sid") or {}, tracks=[t.dump() for t in got["tracks"]]), ensure_ascii=False))
        tmp.replace(f)
        for x in sorted(LISTS.glob("*.json"), key=lambda x: x.stat().st_mtime)[:-60]:
            x.unlink(missing_ok=True)
    except OSError:
        pass


def load_page(id: str) -> dict | None:
    """«Библиотека» и «История», какими были в прошлый раз, — открыть мгновенно."""
    try:
        d = tame(json.loads(_list_file("page:" + id).read_text()))
        d["tracks"] = [load_track(x) for x in d["tracks"]]
        return d if all(d["tracks"]) and (d["tracks"] or d.get("shelves")) else None
    except Exception:  # noqa: BLE001
        report.oops("сохранённая страница")
        return None


def save_page(id: str, got: dict):
    try:
        LISTS.mkdir(parents=True, exist_ok=True)
        f = _list_file("page:" + id)
        tmp = f.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(dict(got, tracks=[t.dump() for t in got["tracks"]]), ensure_ascii=False))
        tmp.replace(f)
    except OSError:
        pass


def forget_lists():
    """Вышли из аккаунта — его списков на диске не оставлять."""
    for x in LISTS.glob("*"):
        x.unlink(missing_ok=True)


def renewed(old: dict, first: dict) -> dict | None:
    """Хватает ли первой сотни, чтобы обновить запомненный список: ничего не менялось или добавили сверху. Иначе None — читать весь."""
    a, b = [t.vid for t in old["tracks"]], [t.vid for t in first["tracks"]]
    if not first["more"]:
        return first
    if not first["count"] or not old.get("count") or not b:
        return None
    n = first["count"] - old["count"]
    if 0 <= n < len(b) - 20 and b[n:] == a[:len(b) - n]:
        return dict(first, tracks=first["tracks"][:n] + old["tracks"], sid={**(old.get("sid") or {}), **(first.get("sid") or {})})
    return None


def lyrics(vid: str) -> tuple[str, bool] | None:
    """(текст, со временем ли строк): со временем — в виде LRC. Нет текста — None."""
    api = _guest_api()
    page = api.get_watch_playlist(videoId=vid, limit=1).get("lyrics")
    got = api.get_lyrics(page, timestamps=True) if page else None
    if not got or not got.get("lyrics"):
        return None
    if not got.get("hasTimestamps"):
        return str(got["lyrics"]), False
    rows = []
    for x in got["lyrics"]:
        t = x.start_time / 1000
        rows.append(f"[{int(t // 60):02d}:{t % 60:05.2f}]{'' if x.text.strip() == '♪' else x.text.strip()}")
    return "\n".join(rows), True


def lyrics_of(artist: str, title: str, duration: float, but="") -> tuple[str, bool, str] | None:
    """Текст песни по названию — для файлов с диска и клипов: (текст, со временем ли, номер песни). Название, исполнитель и длина (±5 с) должны совпасть."""
    from .lyrics import _norm, is_instrumental_name
    want, who = _norm(title), _norm(artist)
    if not want or not who or not duration or not (q := _plain(f"{artist} {title}")):
        return None
    left = 2
    for d in _guest_api().search(q, filter="songs", limit=10)[:10]:
        t = _track(d)
        if not t or t.vid == but or _norm(t.title) != want or abs(t.duration - duration) > 5 or is_instrumental_name(t.title, t.album):
            continue
        if not any(n and (n == who or min(len(n), len(who)) > 3 and (n in who or who in n)) for n in map(_norm, t.artist.split(", "))):
            continue
        if got := lyrics(t.vid):
            return *got, t.vid
        left -= 1
        if not left:
            break
    return None


def _no_bars(data: bytes) -> bytes:
    """Кадр ролика часто с чёрными полосами по краям — срезать."""
    import io
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        a = np.asarray(im).max(axis=2)
        rows, cols = np.flatnonzero(np.percentile(a, 97, axis=1) > 30), np.flatnonzero(np.percentile(a, 97, axis=0) > 30)
        if not len(rows) or not len(cols):
            return data
        box = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
        if box == (0, 0, *im.size) or (box[2] - box[0]) < im.width * 0.4 or (box[3] - box[1]) < im.height * 0.4:
            return data
        out = io.BytesIO()
        im.crop(box).save(out, "JPEG", quality=93)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        report.oops("поля обложки")
        return data


def picture(url: str, px: int) -> bytes | None:
    """Обложка нужного размера, скачанная лежит в кэше."""
    if not url.startswith("https://"):
        return None
    url = sized(url, px)
    film = re.match(r"https://i\d?\.ytimg\.com/vi/([\w-]{11})/", url)       # не обложка, а кадр ролика
    f = ART / hashlib.sha1((url + ("|film" if film else "")).encode()).hexdigest()
    try:
        return f.read_bytes()
    except OSError:
        pass
    data = b""
    if film:
        try:
            data = fetch(f"https://i.ytimg.com/vi/{film[1]}/hq720.jpg", 20_000_000)
        except OSError:
            pass                            # большого кадра у старых роликов нет
    if not data:
        data = fetch(url, 20_000_000)
    if film:
        data = _no_bars(data)
    _put(f, data)
    return data


def _put(f: Path, data: bytes):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"{f.name}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(f)


# ---------------- загрузка ----------------
for _k in ("no_proxy", "NO_PROXY"):        # звук и клип плееры берут у загрузчика с этого же компьютера, прокси тут ни при чём
    os.environ[_k] = ",".join(x for x in (os.environ.get(_k), "127.0.0.1") if x)
LOADER = Loader()              # yt-dlp живёт в отдельном процессе


_shut = [0.0, 0]               # до какого времени YouTube не пускает без аккаунта; сколько раз подряд отказал


def _no_login_ok() -> bool:
    """Можно ли идти к YouTube без аккаунта (так быстрее). Отказал — полчаса ходить только с ним, если он есть."""
    return time.monotonic() >= _shut[0] or not signed()


def _shut_out(e) -> bool:
    """Отказ «ты не робот?», а аккаунт есть — запомнить и сказать, что стоит попробовать с ним."""
    if not (robot(e) and signed()):
        return False
    if time.monotonic() >= _shut[0]:           # две песни разом — это один отказ
        _shut[1] = min(_shut[1] + 1, 4)
    wait = 1800 * 2 ** (_shut[1] - 1)          # каждая проверка — лишние секунды ожидания: отказывает подряд — проверять реже
    print(f"nota: YouTube не пускает без аккаунта, {wait // 60} мин беру песни через него")
    _shut[0] = time.monotonic() + wait
    return True


def explain(e: Exception) -> str:
    """Ошибка yt-dlp → слова для плашки."""
    s = str(e)
    if re.search(r"Failed to resolve|Name or service|Network is unreachable|Connection|timed out|Temporary failure", s, re.I):
        return T("нет сети")
    if re.search(r"not a bot|Sign in to confirm|429", s, re.I):
        return T("YouTube просит подтвердить, что ты не робот")
    if re.search(r"unavailable|private|removed|not available|copyright|age", s, re.I):
        return T("песня недоступна")
    if "403" in s:
        return T("YouTube не отдал звук — возможно, пора обновить yt-dlp")
    return T("не вышло загрузить")


class Fetcher(QObject):
    """Качает только то, что попросили последним: играющую песню и следующую. Играть можно, не дожидаясь конца."""
    began = Signal(str, dict)         # videoId, {"began": адрес, …} — уже можно играть
    ready = Signal(str, int)          # videoId, битрейт
    failed = Signal(str, str)         # videoId, почему

    def __init__(self, keep=True):
        super().__init__()
        self.cond = threading.Condition()
        self.wanted: list[str] = []
        self.busy: set = set()
        self.open: dict = {}          # качается сейчас: videoId → то же, что в began
        self.keep = keep              # хранить скачанное; нет — стирать, как только песня больше не нужна
        self.slow = False             # сеть медленная: второй раз ту же песню, но в Premium, не просить
        self.bad: dict = {}           # не вышло: videoId → когда
        self.poor: set = set()        # с входом спросили, а звука Premium у песни нет
        self.looked: dict = {}        # ссылки про запас через аккаунт: videoId → когда спросили
        self.gold = None              # есть ли у аккаунта Premium; None — ещё не ясно
        self.gold_for = -1            # для какого входа это выяснили
        QTimer.singleShot(1500, LOADER.start)
        QTimer.singleShot(9000, lambda: (forget_videos(), self._trim()))
        for _ in range(2):            # играющая не ждёт, пока докачается следующая
            threading.Thread(target=self._work, daemon=True).start()

    def look(self, vid: str, maybe=False):
        """Песню, похоже, сейчас нажмут. maybe — просто видна на экране: через аккаунт про такие не спрашивать, хватит тех, на которые навели."""
        if self.have(vid) or vid in self.busy:
            return
        self.looked = {v: t for v, t in self.looked.items() if time.monotonic() - t < 600}
        if _no_login_ok():
            LOADER.look(vid)
        elif not maybe and vid not in self.looked and len(self.looked) < 30:       # аккаунт человека — не частить: 30 ссылок за 10 минут
            self.looked[vid] = time.monotonic()
            LOADER.look(vid, _auth[1]["cookie"], f"{_auth[0]}.{_renewed}")

    def have(self, vid: str) -> bool:
        return audio_file(vid).exists()

    def want(self, vids: list[str], retry=False):
        """vids — по важности. retry — первую попробовать снова, даже если недавно не вышло."""
        with self.cond:
            self.wanted = list(dict.fromkeys(vids))
            if retry and vids:
                self.bad.pop(vids[0], None)
            self.cond.notify_all()

    def _rich(self) -> bool:
        """Просить ли звук Premium: вошёл в аккаунт, и он пока не оказался обычным."""
        if self.gold_for != _auth[0]:
            self.gold_for, self.gold = _auth[0], None
            self.poor.clear()
        return signed() and self.gold is not False

    def _next(self):
        now, rich = time.monotonic(), self._rich() and not self.slow
        first = self.wanted[:1]
        wait = first and first[0] in self.busy and not self.have(first[0])       # играющая ещё качается — остальные потом
        return next((v for v in ([] if wait else self.wanted) if v not in self.busy and now - self.bad.get(v, -1e9) > 300
                     and (not self.have(v) or (rich and v not in self.poor and not best_file(v).exists()))), None)

    def _work(self):
        while True:
            with self.cond:
                while (vid := self._next()) is None:
                    self.cond.wait(3)             # вход в аккаунт мог появиться сам по себе
                self.busy.add(vid)
            err, rate = "", 0
            rich = [False]

            def alive():
                # нажали ту, что ещё только ищется долгим способом, — бросить и взять быстрым
                return vid in self.wanted and not (rich[0] and _no_login_ok() and vid == self.wanted[0] and vid not in self.open and not self.have(vid))
            first = bool(self.wanted) and vid == self.wanted[0] and not self.have(vid)
            # ту, что ждут прямо сейчас, — самым быстрым способом (~1 с); звук Premium (4–5 с) докачается следом, и нота на него перейдёт
            head = _auth if self._rich() and vid not in self.poor and not first else None
            if not _no_login_ok() and not self.have(vid):
                head = _auth
            try:
                if head:
                    rich[0] = True
                    try:
                        rate = self._get(vid, head, alive)
                    except Dropped:
                        raise
                    except Exception as e:  # noqa: BLE001      # с входом не вышло — как раньше, без него
                        print("nota: звук Premium:", vid, str(e)[:120], "|", getattr(e, "said", ""))
                        self.poor.add(vid)
                        if not _no_login_ok():             # без него сейчас и подавно не пустят
                            raise
                rich[0] = False
                if not self.have(vid):
                    try:
                        rate = self._get(vid, None, alive)
                    except Dropped:
                        raise
                    except Exception as e:  # noqa: BLE001
                        if head or not _shut_out(e):
                            raise
                        rich[0] = True
                        rate = self._get(vid, _auth, alive)
            except Dropped:
                pass
            except Exception as e:  # noqa: BLE001
                err = explain(e)
                print("nota:", vid, str(e)[:300])
            with self.cond:
                self.busy.discard(vid)
                self.open.pop(vid, None)
                if err:
                    self.bad[vid] = time.monotonic()
                self.cond.notify_all()
            if err:
                self.failed.emit(vid, err)
            elif self.have(vid):
                self._trim()
                self.ready.emit(vid, rate)

    def _get(self, vid, head, alive) -> int:
        t = time.monotonic()

        def began(d):
            self.open[vid] = d
            d["at"] = time.monotonic()
            self.began.emit(vid, d)
        d = LOADER.get(vid, "rich" if head else "plain", AUDIO / (vid + ".audio"), alive, best=best_file(vid), have=self.have(vid),
                       cookie=head[1]["cookie"] if head else "", key=f"{head[0]}.{_renewed}" if head else 0, began=began, spare=not head and signed())
        if o := self.open.get(vid):
            self.slow = o["size"] / max(0.1, time.monotonic() - o["at"]) < 100_000
        if head and d["best"]:
            self.gold = True
        elif head:
            print("nota: звук Premium: есть только", " ".join(d["formats"]), "|", d["said"])
            self.poor.add(vid)
            if self.gold is None and len(self.poor) >= 3:
                self.gold = False              # три песни подряд без него — Premium нет, аккаунт больше не трогаем
        if head:
            print("nota: звук:", vid, "формат", d["format"], round(d["abr"]), "кбит/с", f"за {time.monotonic() - t:.1f} с")
        return int(d["abr"] * 1000)

    def _trim(self):
        files = []
        for f in AUDIO.glob("*.audio"):
            try:
                files.append((f.stat().st_atime, f.stat().st_size, f))
            except OSError:
                pass
        total = sum(s for _, s, _ in files)
        for _, s, f in sorted(files, key=lambda x: x[0]):
            if total <= (LIMIT if self.keep else 0):
                break
            if f.name[:11] not in self.wanted:
                try:
                    f.unlink(missing_ok=True)
                except OSError:                # Windows: файл ещё открыт
                    continue
                total -= s

    def setKeep(self, keep: bool):
        self.keep = keep
        self._trim()


def clip_for(t: YtTrack, own=False) -> YtTrack | None:
    """Клип песни: она сама, если это видео; иначе (own=False) — её пара или найденный по названию."""
    moving = ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_UGC", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC")
    d = _whose(t.vid)
    if d.get("videoId") == t.vid and d.get("videoType") in moving:
        return t
    if own:
        return None
    pair = d.get("counterpart") or {}
    if pair.get("videoType") in moving and (c := _track(pair)):
        return c

    def flat(x):
        return " ".join(re.findall(r"\w+", re.sub(r"[(\[].*?[)\]]", " ", x.casefold())))
    title, who = flat(t.title), flat(t.album_artist or t.artist)
    best = None
    for x in _api().search(_plain(f"{t.artist} {t.title}"), filter="videos", limit=20):
        name, by = flat(x.get("title") or ""), flat(" ".join(a.get("name") or "" for a in x.get("artists") or []))
        c = _track(x)
        if not c or x.get("videoType") not in moving or not title or f" {title} " not in f" {name} " or not (who and (who in by or who in name)):
            continue
        if t.duration and c.duration and abs(c.duration - t.duration) > 120:
            continue
        if re.search(r"live|концерт|cover|кавер|remix|караоке|karaoke", x.get("title") or "", re.I) and not re.search(r"live|remix", t.title, re.I):
            continue
        score = (x["videoType"] == moving[0], -abs(c.duration - t.duration))
        if best is None or score > best[0]:
            best = (score, c)
    return best[1] if best else None


VIEWS: dict = {}               # видео → «62 тыс. просмотров»


def clips(q: str, limit=20) -> list[YtTrack]:
    out = []
    for d in (_api().search(_plain(q), filter="videos", limit=limit) if _plain(q) else [])[:limit]:
        if t := _track(d):
            out.append(t)
            if m := re.match(r"([\d.,]+)\s*([KMB]?)", str(d.get("views") or "")):
                VIEWS[t.vid] = dec(m[1]) + {"K": T(" тыс."), "M": T(" млн"), "B": T(" млрд"), "": ""}[m[2]] + T(" просмотров")
    return out


def films_first(q: str) -> bool:
    """Общий поиск YT Music ставит на первое место видео — ищут мешап, мем, выступление."""
    rows = _api().search(_plain(q)) if _plain(q) else []
    return bool(rows) and rows[0].get("resultType") == "video"


def found_lists(q: str) -> list[dict]:
    """Плейлисты по запросу: сначала людей, потом самого YouTube Music."""
    out = {}
    for kind in ("community_playlists", "featured_playlists"):
        try:
            rows = _api(LANG).search(_plain(q), filter=kind, limit=30)
        except Exception as e:  # noqa: BLE001
            if out:                              # второй список не ответил — хватит первого
                print("nota: плейлисты:", str(e)[:200])
                break
            raise
        for x in rows:
            if id := (x.get("playlistId") or (x.get("browseId") or "").removeprefix("VL")):
                out.setdefault(id, dict(kind="playlist", id=id, title=x.get("title") or "", pic=sized(_pic(x), 320), song=None,
                                        sub=(x.get("author") or "").strip() or "YouTube Music"))
    return list(out.values())


def get_video(vid: str, alive, began, thrifty=False):
    """Картинка клипа (без звука, до 720p): адрес для плеера уходит в began. Живёт в памяти загрузчика, пока alive()."""
    if _no_login_ok():
        try:
            LOADER.get(vid, "picture", alive=alive, began=began, thrifty=thrifty, spare=signed())
            return
        except Dropped:
            raise
        except Exception as e:  # noqa: BLE001
            if not _shut_out(e):
                raise
    LOADER.get(vid, "picture", alive=alive, began=began, thrifty=thrifty, cookie=_auth[1]["cookie"], key=f"{_auth[0]}.{_renewed}")


def forget_videos():
    """Раньше клипы сохранялись — освободить место."""
    for f in VIDEO.glob("*.video"):
        try:
            f.unlink()
        except OSError:
            pass


def touch(vid: str):
    """Отметить, что песня игралась (по этому времени чистится кэш); время изменения не трогаем — на нём волна."""
    f = audio_file(vid)
    try:
        os.utime(f, (time.time(), f.stat().st_mtime))
    except OSError:
        pass
