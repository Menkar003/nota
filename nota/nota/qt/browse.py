"""Библиотека в окне: исполнители, сетка альбомов, альбом, поиск. Мини-обложки грузятся в фоне."""
from __future__ import annotations

import bisect
import difflib
import hashlib
import io
import json
import os
import queue
import random
import re
import subprocess
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QCoreApplication, QObject, Property, Signal, Slot, Qt, QAbstractListModel, QModelIndex, QByteArray, QTimer, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from .. import library
from .. import account, ai, lyrics as lyr, update, ytm
from .noai import NoAi
from ..i18n import LANG, T
from .. import kind as KIND
from ..win import WIN
from .vpered import open_url
from .plays import Plays, ask_faces
from .. import report


def fmt_time(t: float) -> str:
    t = int(t or 0)
    return f"{t // 60}:{t % 60:02d}"


def album_info(tracks) -> str:
    """Жанр и качество альбома одной строкой: «IDM  ·  FLAC  ·  44.1 кГц», у mp3 — ещё средний битрейт."""
    def top(vals):
        c = Counter(v for v in vals if v)
        return c.most_common(1)[0][0] if c else ""
    exts = [e for e, _ in Counter(t.ext.lstrip(".").upper() for t in tracks if t.ext).most_common(2)]
    rate = top(t.sample_rate for t in tracks)
    lossy = [t.bitrate for t in tracks if t.bitrate and t.ext in (".mp3", ".ogg", ".opus", ".m4a", ".aac")]
    return "  ·  ".join(x for x in (
        top(t.genre.strip() for t in tracks), " + ".join(exts), T("{0:g} кГц").format(rate / 1000) if rate else "",
        T("{0} кбит/с").format(round(sum(lossy) / len(lossy) / 1000)) if lossy else "") if x)


def _plays(n: int) -> str:
    if LANG != "ru":
        return T("{0} прослушиваний").format(n)
    few = n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    return f"{n} прослушивани" + ("е" if n % 10 == 1 and n % 100 != 11 else "я" if few else "й")


def _spent(sec: float) -> str:
    m = max(1, int(sec / 60 + 0.5))
    return T("{0} мин").format(m) if m < 60 else T("{0} ч").format(m // 60) if m % 60 == 0 else T("{0} ч {1} мин").format(m // 60, m % 60)


_LAT = dict(zip("абвгґдеёєжзиіїйклмнопрстуфхцчшщъыьэюя",
                ["a", "b", "v", "g", "g", "d", "e", "e", "e", "zh", "z", "i", "i", "i", "i", "k", "l", "m", "n", "o", "p",
                 "r", "s", "t", "u", "f", "h", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya"]))


def norm(s: str) -> str:
    """Для сравнения названий: без регистра, значков и диакритики."""
    s = "".join(c for c in unicodedata.normalize("NFKD", s.casefold().replace("ё", "е").replace("й", "и"))
                if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", re.sub(r"['’‘ʼ`´]", "", s)))      # I'm = im


def sound(s: str) -> str:
    """Как слышится, латиницей: «оззи озборн» и «Ozzy Osbourne» становятся почти одинаковыми."""
    s = "".join(_LAT.get(c, c) for c in norm(s))
    for a, b in (("ph", "f"), ("ck", "k"), ("ch", "h"), ("sh", "s"), ("th", "t"), ("ou", "o"), ("oo", "u"), ("ee", "i"),
                 ("x", "ks"), ("c", "k"), ("w", "v"), ("y", "i"), ("z", "s")):
        s = s.replace(a, b)
    s = re.sub(r"e\b", "", s)
    return re.sub(r"(.)\1+", r"\1", s)


def match(q: str, name: str, extra: str = "") -> int:
    """Насколько запрос похож на название: 100 — оно самое, 80 — начало, 60 — слова из него, 50 — вместе с исполнителем."""
    if not q or not name:
        return 0
    if q == name:
        return 100
    if len(q) < 3:
        return 0
    if name.startswith(q):
        return 80
    words, nw = q.split(), name.split()

    def hit(w, where):
        return any(x.startswith(w) for x in where)
    if all(hit(w, nw) for w in words):
        return 60
    if extra and any(len(w) > 2 and hit(w, nw) for w in words) and all(hit(w, nw + extra.split()) for w in words):
        return 50
    return 0


class LyricFind:
    """Поиск по словам песен. Тексты берёт с диска (кэш, теги, .lrc), в сеть не ходит."""
    CAP = 100

    def __init__(self):
        self.text: dict[int, tuple] = {}      # номер песни → (весь текст, начала строк, строки как есть)

    def add(self, i: int, lines):
        rows = [(n, r.strip()) for r in lines if (n := norm(r))]
        if not rows:
            self.text.pop(i, None)
            return
        starts, pos = [], 0
        for n, _ in rows:
            starts.append(pos)
            pos += len(n) + 1
        self.text[i] = (" " + " ".join(n for n, _ in rows) + " ", starts, [r for _, r in rows])

    hush = 0.0              # до этого времени молчать: только что включили песню

    def _hush(self):
        while time.monotonic() < self.hush:
            time.sleep(0.05)

    def load(self, tracks, idxs):
        """В фоновом потоке, с передышками — окно не должно дёргаться."""
        from_tags = []
        for n, i in enumerate(idxs):
            self._hush()
            t = tracks[i]
            if lyr.is_instrumental_name(t.title, t.album):
                continue
            try:
                res = lyr.from_cache(t.uid)[1] or lyr.from_extra(t.uid)
            except Exception:
                report.oops("поиск по словам: кэш")
                res = None
            if res is None:
                from_tags.append(i)
            elif res.lines:
                self.add(i, [x for _, x in res.lines])
            if n % 20 == 0:
                time.sleep(0.004)
        for i in from_tags:                    # в сети текста не было — может, он внутри файла
            self._hush()
            t = tracks[i]
            if "#" in t.uid and not os.path.exists(t.uid):
                continue
            try:
                res = lyr.from_file(t.path)
            except Exception:
                report.oops("поиск по словам: файл")
                res = None
            if res and res.lines:
                self.add(i, [x for _, x in res.lines])
            time.sleep(0.002)

    def find(self, q: str) -> list[tuple[int, str]]:
        """[(номер песни, строка с этими словами)]: сначала фраза подряд, иначе все слова в двух соседних строках."""
        q = norm(q)
        if len(q) < 4:
            return []
        items = list(self.text.items())
        out = []
        for i, (text, starts, rows) in items:
            p = text.find(" " + q)
            if p >= 0:
                k = bisect.bisect_right(starts, p) - 1
                end = bisect.bisect_right(starts, p + len(q) - 1) - 1
                out.append((i, " / ".join(rows[k:min(end, k + 2) + 1])))
        words = [" " + w for w in q.split()]
        if out or len(words) < 2:
            return out
        for i, (text, starts, rows) in items:
            if not all(w in text for w in words):
                continue
            for k in range(len(rows)):
                stop = starts[k + 2] if k + 2 < len(rows) else len(text)
                part = text[starts[k]:stop]
                if all(w in part for w in words):
                    out.append((i, " / ".join(rows[k:k + 2])))
                    break
        return out


class ListModel(QAbstractListModel):
    """Список словарей для QML: ключи словаря — роли."""
    countChanged = Signal()

    def __init__(self, roles: list[str]):
        super().__init__()
        self._roles = roles
        self._names = {Qt.UserRole + i: r.encode() for i, r in enumerate(roles)}
        self.items: list[dict] = []

    def roleNames(self):
        return {k: QByteArray(v) for k, v in self._names.items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role):
        if not index.isValid() or not 0 <= index.row() < len(self.items):
            return None
        return self.items[index.row()].get(self._roles[role - Qt.UserRole])

    def extend(self, items: list[dict]):
        """Дописать в конец, не трогая то, что на экране."""
        if items:
            n = len(self.items)
            self.beginInsertRows(QModelIndex(), n, n + len(items) - 1)
            self.items = self.items + items
            self.endInsertRows()
            self.countChanged.emit()

    def set(self, items: list[dict]):
        self.beginResetModel()
        self.items = items
        self.endResetModel()
        self.countChanged.emit()

    def drop(self, row: int):
        self.beginRemoveRows(QModelIndex(), row, row)
        self.items = self.items[:row] + self.items[row + 1:]
        self.endRemoveRows()
        self.countChanged.emit()

    def sync(self, items: list[dict]):
        """Очередь: сыграла верхняя — убрать её, пришли новые — дописать в конец; остальное — заново."""
        old = self.items
        for k in range(min(len(old), 4)):
            same = len(old) - k
            if same <= len(items) and old[k:] == items[:same]:
                if k:
                    self.beginRemoveRows(QModelIndex(), 0, k - 1)
                    self.items = old[k:]
                    self.endRemoveRows()
                    self.countChanged.emit()
                self.extend(items[same:])
                return
        self.set(items)

    def merge(self, items: list[dict]):
        """Главная обновилась сама: полки меняются на местах, страница не прыгает в начало (set сбрасывает прокрутку)."""
        def name(x):
            return x.get("title"), bool(x.get("own"))
        old, new = [name(x) for x in self.items], [name(x) for x in items]
        if new[1:] == old and items:                    # сверху появилась «Послушать ещё раз»
            self.beginInsertRows(QModelIndex(), 0, 0)
            self.items = items[:1] + self.items
            self.endInsertRows()
        elif old[1:] == new and old:
            self.drop(0)
        elif len(items) < len(self.items):
            self.beginRemoveRows(QModelIndex(), len(items), len(self.items) - 1)
            self.items = self.items[:len(items)]
            self.endRemoveRows()
        was = self.items
        n = len(was)
        self.items = items[:n]
        for k in range(n):
            if was[k] != items[k]:
                i = self.index(k)
                self.dataChanged.emit(i, i, list(self._names))
        self.extend(items[n:])
        self.countChanged.emit()

    def update(self, row: int, **kw):
        self.items[row].update(kw)
        i = self.index(row)
        self.dataChanged.emit(i, i, [Qt.UserRole + self._roles.index(k) for k in kw])

    count = Property(int, lambda self: len(self.items), notify=countChanged)


class ThumbProvider(QQuickImageProvider):
    """image://thumb/<id> — мини-обложка 320×320. Qt зовёт это в своих фоновых потоках
    (у Image стоит asynchronous), так что прокрутка не ждёт диска."""

    def __init__(self, browser: "Browser"):
        super().__init__(QQuickImageProvider.Image)
        self.b = browser

    def requestImage(self, id, size, requested):
        key = id.split("?")[0]
        blur = key.startswith("blur-")          # размытая — фон карточки в поиске
        key = key.removeprefix("blur-")
        ent = self.b.thumb_keys.get(key)
        img = QImage()
        if ent is None:
            return img
        try:
            data = self.b.index.thumb(ent[0], ent[1], online=False)
        except Exception:
            report.oops("маленькая обложка")
            data = None
        if data and blur:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
            from .backend import cover_backdrop
            pic = Image.open(io.BytesIO(data)).convert("RGB")
            return cover_backdrop(pic, "#%02x%02x%02x" % pic.resize((1, 1), Image.BOX).getpixel((0, 0)))
        if data:
            img.loadFromData(data)
            if 0 < requested.width() < 64:           # просят крошечную — на фон под мышью
                img = img.scaledToWidth(requested.width(), Qt.SmoothTransformation)
        else:
            self.b.want_net(key)
        return img


class Browser(QObject):
    viewChanged = Signal()
    cardChanged = Signal()
    hereChanged = Signal()
    queueInfoChanged = Signal()
    _netDone = Signal(str)
    _wordsReady = Signal()
    _found = Signal(str, object)
    homeChanged = Signal()
    _homeReady = Signal(int, object)
    _listsReady = Signal(int, object)
    _pageReady = Signal(int, object)
    _moreReady = Signal(str, object)          # id плейлиста и следующие песни; None — это всё
    _listReady = Signal(str, object)          # запомненный список устарел — вот новый
    refreshChanged = Signal()
    _linkReady = Signal(int, object, str)
    likeChanged = Signal()
    _likeKnown = Signal(int, str, object)      # который вход, песня, нравится ли (None — не вышло)
    _likeDone = Signal(int, str, object, object, bool)
    _moodReady = Signal(int, int, str, object)
    _made = Signal(int, str, int, object)
    _dropped = Signal(int, str, str, object)
    _linkGot = Signal(str, object)
    nameAsked = Signal(str)                    # окно спрашивает имя нового плейлиста
    _addDone = Signal(int, str, str, object)
    HOME_FILE = ytm.HOME / "home.json"

    def __init__(self, player):
        super().__init__()
        self.player = player
        self.index = player.index
        self.artists = ListModel(["name", "label", "n"])
        self.grid = ListModel(["title", "sub", "kind", "playing", "thumb", "hue", "who"])
        self.tracks = ListModel(["idx", "no", "title", "artist", "dur", "playing", "disc", "words", "sect", "pic", "album", "tail"])
        self.queue = ListModel(["title", "artist", "dur", "thumb", "part"])
        self._qnow: dict = {}
        self._qtotal = ""
        self.thumb_keys: dict[str, tuple] = {}
        self.rev: dict[str, int] = {}
        self.grid_items: list[dict] = []
        self.track_idxs: list[int] = []
        self.artist = None          # выбранный исполнитель (None — все)
        self.collection = None
        self.editions_of = None
        self.album = None           # открытый альбом (ключ)
        self.query = ""
        self._card: dict = {}       # лучшее совпадение в поиске
        self._card_key = None       # ("artist", имя) / ("collection", имя) / ("album", группа изданий)
        self._view = "grid"         # grid / album / search
        self._header = ""
        self._sub = ""
        self._albumThumb = ""
        self._info = ""
        self._artistRow = 0
        self._focusRow = 0           # на какую плитку встать после «назад»
        self._ret: list[int] = []
        self._loaded = False
        self.netq: queue.Queue = queue.Queue()
        self.net_sent: set = set()
        self._netDone.connect(self._on_net)
        threading.Thread(target=self._net, daemon=True).start()
        self._found.connect(self._on_found)
        self._homeReady.connect(self._on_home)
        self._pageReady.connect(self._on_page)
        self._moreReady.connect(self._on_more)
        self._listReady.connect(self._on_list)
        self._streams: set = set()              # плейлисты, которые ещё дочитываются
        self.account = account.Account(self)
        self.account.switched.connect(self._on_account)
        self.noai = NoAi(self)
        self._listsReady.connect(self._on_lists)
        self.lists = ListModel(["title", "sub", "id"])       # плейлисты аккаунта (слева)
        self._lists: list[dict] = []
        self._loginNo = 0                       # ответы, начатые до смены аккаунта, не нужны
        self._pageId = ""
        self.home = ListModel(["title", "songs", "items", "full"])
        self._spots: dict = {}
        self._askedList = None
        self.askedRows = ListModel(["q"])
        self._picFiles: dict = {}               # папка альбома → файл мини-обложки, его адрес и ключ
        self.artistPage = ListModel(["title", "songs", "items", "full"])       # полки страницы исполнителя
        self._hist: list[tuple] = []            # откуда пришли на страницу YouTube
        self._seen: dict = {}                   # недавно открытые страницы: «назад» — сразу
        self._artistAll = ""
        self._discKind: dict = {}               # страница всех дисков → что показано: all / album / single
        self._linkReady.connect(self._on_link)
        self._likes: dict = {}                  # videoId → нравится; только про нынешний аккаунт
        self._likeKnown.connect(self._on_like_known)
        self._likeDone.connect(self._on_like_done)
        self._addDone.connect(self._on_add_done)
        player.trackChanged.connect(self._ask_like)
        self._homeState = "loading"             # loading / ok / error
        self._plain: list = []                  # полки обычной главной, пока на экране настроение
        self._moods: list = []                  # кнопки над главной: [{title, params}]
        self._mood, self._moodBusy, self._moodNo = "", False, 0
        self._moodSeen: dict = {}
        self._moodReady.connect(self._on_mood)
        self._nameFor: list = []                # какие песни положить в новый плейлист
        self._made.connect(self._on_made)
        self._linkGot.connect(self._on_link_got)
        self._linkWait = ""                     # ссылку прислали, пока читалась библиотека
        self._dropped.connect(self._on_dropped)
        self._heard, self._heardGen = 0.0, None        # сколько секунд слушаем эту песню
        self._ear = QTimer(self, interval=5000)
        self._ear.timeout.connect(self._listen)
        self.plays = Plays(player, lambda i: self._tabs_find(i, False), self._ear.interval() / 1000, self)     # «Часто слушаю»
        self._ear.timeout.connect(self.plays.tick)
        self._ear.start()
        self._facesReady.connect(self._on_faces)
        self._facesBusy = False
        if QCoreApplication.instance():
            QCoreApplication.instance().aboutToQuit.connect(lambda: self.plays.save(wait=True))
        self._homeAt = 0.0
        self._homeFresh = False                 # главную обновляют кнопкой
        self._pageItem = None                   # что открыто с YouTube
        self._freshNo = -1                      # номер страницы, которую обновляют кнопкой
        self._pageOurs = False                  # открыт плейлист: его картинку красим под себя
        self._pageNo = 0                        # альбом или плейлист с главной: какой открыт последним
        self._fromHome = False                  # «назад» ведёт на главную
        self._was = "grid" if KIND.FILES else "home"
        self._orders: dict = {}                 # «играть» и «в очередь», ещё в пути: номер (меньше нуля) -> (что, страница, песня)
        self._orderNo = -10
        self._yt = not KIND.FILES                    # открыта вкладка YouTube Music (а не своя музыка)
        self._busy = False                      # ждём ответа YT Music
        self._ytWho: tuple = ("", [])           # (запрос, исполнители с YouTube)
        self._ytClips: tuple = ("", [])         # (запрос, номера клипов)
        self._ytCard: dict = {}                 # тот из них, что на карточке в поиске
        self._remote: tuple = ("", [])          # (запрос, номера песен)
        self._ask = QTimer(self, singleShot=True, interval=300)     # не слать запрос на каждую букву
        self._ask.timeout.connect(self._ask_net)
        self.words = LyricFind()
        self._wordsReady.connect(self._on_words)
        player._lyricsReady.connect(self._on_song_lyrics)
        player.libraryLoaded.connect(self._on_loaded)
        self._itself = False
        player.musicTurned.connect(self._on_turned)
        player.musicChanged.connect(self.tabsTurned)
        player.libraryChanged.connect(self._lib_changed)
        player.trackChanged.connect(self._mark_playing)
        player.queueChanged.connect(self._fill_queue)
        self._linksOn = False
        self.upd = update.Updater(player)
        if KIND.MODE == "both":
            QTimer.singleShot(0, self, self.goHome)       # файлы могут читаться долго, а главная готова сразу
        self._linksGot.connect(self._on_links)
        self.viewChanged.connect(self.hereChanged)
        self.viewChanged.connect(self.tabsChanged)          # другая страница — другой исполнитель

    noAi = Property(QObject, lambda self: self.noai, constant=True)

    # ---------- поиск на YT Music ----------
    itself = Property(bool, lambda self: self._itself, notify=viewChanged)      # страница сменилась не от щелчка: «Настройки» остаётся открытым
    pageOurs = Property(bool, lambda self: self._pageOurs, notify=viewChanged)
    busy = Property(bool, lambda self: self._busy, notify=viewChanged)

    def _ask_net(self):
        q = self.query

        def who():
            try:
                who = ytm.artists(q)
                ai.learn((x["id"], x["title"]) for x in who)
                self._ytWho = (q, [x for x in who if not ai.hidden(x["id"], x["title"])])
            except Exception as e:  # noqa: BLE001
                print("nota: исполнители:", str(e)[:200])

        def go():
            film: list = []

            def films():
                try:
                    film.extend(ytm.clips(q))
                    ai.learn_tracks(film)
                except Exception as e:  # noqa: BLE001
                    print("nota: клипы:", str(e)[:200])
            side = threading.Thread(target=who, daemon=True)
            side.start()
            side2 = threading.Thread(target=films, daemon=True)
            side2.start()

            def order():
                try:
                    self._filmsTop = (q, ytm.films_first(q))
                except Exception as e:  # noqa: BLE001
                    print("nota: порядок:", str(e)[:200])
            side3 = threading.Thread(target=order, daemon=True)
            side3.start()
            try:
                got = ytm.search(q)
                ai.learn_tracks(got)
            except Exception as e:  # noqa: BLE001
                print("nota: поиск:", str(e)[:200])
                got = None
            side.join(6)
            side2.join(3)
            side3.join(2)
            self._found.emit(q, (got, list(film)))
        threading.Thread(target=go, daemon=True).start()

    def _on_found(self, q, got):
        if q != self.query:
            return
        self._busy = False
        got, film = got
        found = len(got or [])
        got, film = got and ai.sift(got), ai.sift(film)
        if found and not got:
            self.player.showToast(T("нашлись только ИИ-треки — они спрятаны"))
        have = {t.vid for t in got or []}
        self._ytClips = (q, self.index.add_files([t for t in film if t.vid not in have]))
        if got is None:
            self.player.showToast(T("поиск не ответил — проверь сеть"))
        self._remote = (q, self.index.add_files(got or []))
        self.search(q)

    # ---------- главная ----------
    homeModel = Property(QObject, lambda self: self.home, constant=True)
    homeState = Property(str, lambda self: self._homeState, notify=homeChanged)

    accountObj = Property(QObject, lambda self: self.account, constant=True)
    askedModel = Property(QObject, lambda self: self.askedRows, constant=True)
    artistModel = Property(QObject, lambda self: self.artistPage, constant=True)
    listsModel = Property(QObject, lambda self: self.lists, constant=True)
    pageId = Property(str, lambda self: self._pageId if self._view in ("album", "artist") else "", notify=viewChanged)

    def _on_account(self):
        """Вошли, вышли или сменили аккаунт: главная и плейлисты — заново."""
        self._loginNo += 1
        inside = ytm.signed()
        self._homeFresh = False
        self.refreshChanged.emit()
        self._likes, self._seen = {}, {}
        self.player.hated.clear()
        self._mood, self._moodBusy, self._moodSeen = "", False, {}
        self._moodNo += 1
        self._ask_like()
        try:
            saved = json.loads(self.HOME_FILE.read_text()).get("who", "")
        except Exception:
            saved = None
        if saved != self._who():                # на экране главная другого человека
            self.HOME_FILE.unlink(missing_ok=True)
            self._homeAt, self._homeState = 0.0, "loading"
            self._show_home([])
        self._lists = []
        self.lists.set([])
        if self._view == "home" or not KIND.FILES and saved != self._who():       # вкладку ещё не открывали — в сеть незачем
            if time.time() - self._homeAt > 3600:
                self.loadHome()
        if inside:
            self._load_lists()

    # ---------- лайк и плейлисты: меняют аккаунт, поэтому только по нажатию ----------
    def _now_vid(self) -> str:
        i = self.player.cur_idx()
        return self.index.tracks[i].vid if self.index.is_yt(i) else ""

    # ---------- табы на Songsterr: только открыть страницу в браузере ----------
    tabsChanged = Signal()          # не viewChanged: он закрывает «Настройки», где стоит выключатель
    tabsOn = Property(bool, lambda self: bool(self.player.cfg.get("tabs", False)), notify=tabsChanged)
    tabsWho = Property(str, lambda self: self._tabs_who() if self.tabsOn else "", notify=tabsChanged)      # чья страница открыта

    @Slot(bool)
    def setTabs(self, on):
        self.player.cfg["tabs"] = on
        self.player._save({"tabs": on})
        self.tabsChanged.emit()

    def _tabs_who(self):
        if self._view == "artist":
            return "" if self._busy or self._pageId in ("library", "mine") or self._pageId.startswith("found:") else self._header
        if self._view == "album":               # альбом одного исполнителя; сборник и плейлист — без кнопки
            return self._one_who(self.track_idxs)
        return self.artist or "" if self._view == "grid" and not self.collection and not self.editions_of else ""

    def _one_who(self, idxs):
        """Исполнитель, если он у всех этих песен один; иначе пусто."""
        names = {self._tabs_find(i, False) for i in idxs}
        return names.pop() if len(names) == 1 else ""

    def _who_of(self, what, row):
        """Чьи табы искать у плитки, карточки или альбома на полке. Непонятно чьи — пусто."""
        if what.startswith("home:"):
            it = self._home_item(int(what[5:]), row)
            if not it:
                return ""
            if it["kind"] == "artist":
                return it["title"]
            if it["kind"] == "own":
                return self._one_who(self._own_tracks(it))
            if it["kind"] != "album":
                return ""
            return it.get("who") or (self._header if self._view == "artist" and self._pageId not in ("library", "mine") and not self._pageId.startswith("found:") else "")
        if what == "tile":
            return self._one_who(self._tile_tracks(row)) if 0 <= row < len(self.grid_items) else ""
        if what == "card" and self._card:
            return self._card["title"] if self._card["kind"] == "artist" else self._one_who(self._card_tracks(self._card_key))
        return ""

    def _tabs_find(self, song, whole=True):
        """Что искать: исполнитель и песня без пометок в скобках, гостей и «- Remastered 2011»."""
        t = self.index.tracks[song]
        who = t.album_artist if t.album_artist and t.artist.startswith(t.album_artist) else t.artist or t.album_artist
        cut = lambda s: re.sub(r"\s+(feat\.?|ft\.?)\s.*$", "", s, flags=re.I).strip()
        name = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", t.title)
        name = re.sub(r"\s[-–—]\s[^-–—]*\b(remaster(ed)?|live|version|mix|edit|demo)\b.*$", "", name, flags=re.I)
        return f"{cut(who)} {cut(name) or t.title}".strip() if whole else cut(who)

    @staticmethod
    def _tabs_url(what):
        """Адрес поиска. Songsterr стирает ВЕСЬ запрос, если в ссылке есть «?», «+», «ё», «і», японское (проверено 2026-12-30)."""
        q = what.translate(str.maketrans("ёЁ’‘ʼ“”–—", "еЕ'''\"\"--"))
        q = " ".join(re.sub(r"[^\w\s'&/!.,#%\":=-]|_", " ", q).split())      # остальные знаки не проверены или ломают
        if q and re.fullmatch(r"[ -~À-ÖØ-öø-ÿА-я]+", q):
            return "https://www.songsterr.com/?pattern=" + quote(q, safe="")
        return "https://duckduckgo.com/?q=" + quote("site:songsterr.com " + what, safe="")      # такие буквы сайт в ссылке не берёт — ищем его страницы через поисковик

    @Slot(str)
    def openTabs(self, what):
        what = " ".join(what.split())[:200]
        if not what:
            return
        url = QUrl(self._tabs_url(what), QUrl.ParsingMode.StrictMode)
        self.player.showToast(T("ищу табы в браузере: ") + what if open_url(url) else T("браузер не открылся"))

    # ---------- ссылки YouTube Music из других программ ----------
    linksChanged = Signal()
    _linksGot = Signal(bool, str)
    updObj = Property(QObject, lambda self: self.upd, constant=True)
    canLinks = Property(bool, lambda self: not WIN, constant=True)       # разводящий ссылок написан для Linux
    filesChanged = Signal()
    tabsTurned = Signal()                       # вкладки слева сейчас сменятся
    files = Property(bool, lambda self: KIND.FILES, notify=filesChanged)            # своя музыка включена
    linksOn = Property(bool, lambda self: self._linksOn, notify=linksChanged)

    @Slot()
    def askLinks(self):
        """Кто сейчас открывает ссылки — спросить систему (в стороне от окна)."""
        self._links("status")

    @Slot(bool)
    def setLinks(self, on):
        self._links("on" if on else "off")

    def _links(self, what):
        if WIN:
            return

        def go():
            err = ""
            try:
                from .. import links
                if what != "status":
                    links.switch(what)
                on = links.is_on()
                if what != "status" and on != (what == "on"):
                    err = T("система не дала сменить, кто открывает ссылки")
            except Exception as e:  # noqa: BLE001
                print("нота: ссылки:", type(e).__name__, str(e)[:200])
                on, err = self._linksOn, "" if what == "status" else T("не вышло сменить, кто открывает ссылки")
            self._linksGot.emit(on, err)
        threading.Thread(target=go, daemon=True).start()

    def _on_links(self, on, err):
        self._linksOn = on
        self.linksChanged.emit()
        if err:
            self.player.showToast(err)

    signed = Property(bool, lambda self: ytm.signed() and (not KIND.FILES and self.player.cur_idx() is None or bool(self._now_vid())), notify=likeChanged)       # сердечко: только у песен с YouTube
    liked = Property(bool, lambda self: bool(self._likes.get(self._now_vid()) is True), notify=likeChanged)
    disliked = Property(bool, lambda self: self._likes.get(self._now_vid()) == "no", notify=likeChanged)

    def _ask_like(self):
        """Сменилась песня: узнать, нравится ли она уже."""
        vid, no = self._now_vid(), self._loginNo
        self.likeChanged.emit()
        if not vid or not ytm.signed() or vid in self._likes or getattr(self, "_likeAsked", None) == (no, vid):
            return
        self._likeAsked = (no, vid)

        def go():
            try:
                got = ytm.liked(vid)
            except Exception as e:  # noqa: BLE001
                print("nota: лайк:", type(e).__name__)
                got = None
            self._likeKnown.emit(no, vid, got)
        self.player.afterSound(lambda: threading.Thread(target=go, daemon=True).start())

    def _on_like_known(self, no, vid, got):
        if no == self._loginNo and got is not None:
            self._likes.setdefault(vid, got)       # нажали раньше, чем пришёл ответ, — верно нажатое
            self.likeChanged.emit()

    @Slot()
    def toggleLike(self):
        vid = self._now_vid()
        if vid:
            self._like(vid, self._likes.get(vid) is not True)

    @Slot()
    def toggleDislike(self):
        """Не нравится: сказать YouTube и сразу включить следующую."""
        vid = self._now_vid()
        if vid:
            self._like(vid, False if self._likes.get(vid) == "no" else "no")

    def _like(self, vid, on):
        if not ytm.signed():
            self.player.showToast(T("сначала войди в YouTube Music"))
            return
        was = self._likes.get(vid)
        self._likes[vid] = on                      # сердечко сразу, не вышло — вернётся
        self.likeChanged.emit()
        p = self.player
        if on == "no":
            p.hated.add(vid)
            rows = p.upcoming()
            if any(p.tracks[i].uid == vid for i, _ in rows):
                p._set_upcoming([r for r in rows if p.tracks[r[0]].uid != vid])
            if vid == self._now_vid() and p.opos + 1 < len(p.order):
                p.next()
        else:
            p.hated.discard(vid)
        no = self._loginNo

        def go():
            try:
                ytm.like(vid, on)
                ok = True
            except Exception as e:  # noqa: BLE001
                print("nota: лайк:", type(e).__name__, str(e)[:200])
                ok = False
            self._likeDone.emit(no, vid, on, was, ok)
        threading.Thread(target=go, daemon=True).start()

    def _on_like_done(self, no, vid, on, was, ok):
        if no != self._loginNo:
            return
        if ok:
            self._seen.pop("LM", None)
            self.player.showToast(T("не нравится — такого будет меньше") if on == "no" else T("добавлено в понравившиеся") if on
                                  else T("отметка снята") if was == "no" else T("убрано из понравившихся"))
        else:
            self._likes[vid] = was
            if was != "no":
                self.player.hated.discard(vid)
            self.likeChanged.emit()
            self.player.showToast(T("YouTube не принял лайк — проверь сеть"))

    @Slot(result="QVariantList")
    def ownLists(self):
        """Куда можно добавить песню: [[название, действие]]."""
        return [[T("+  Новый плейлист…"), "to:new"]] + [[x["title"], "to:" + x["id"]] for x in self._lists if x["id"] != "LM" and x.get("owned", True)]

    def _add_to(self, vid, id):
        name = next((x["title"] for x in self._lists if x["id"] == id), "")
        no = self._loginNo

        def go():
            try:
                ok = ytm.add_to(id, vid)
            except Exception as e:  # noqa: BLE001
                print("nota: в плейлист:", type(e).__name__, str(e)[:200])
                ok = None
            self._addDone.emit(no, id, name, ok)
        threading.Thread(target=go, daemon=True).start()

    def _on_add_done(self, no, id, name, ok):
        if no != self._loginNo:
            return
        if ok:
            self._seen.pop(id, None)
        self.player.showToast(T("добавлено в «{0}»").format(name) if ok else T("не добавилось — проверь сеть") if ok is None else T("не добавилось: похоже, уже есть в «{0}»").format(name))

    # новый плейлист и «убрать из плейлиста»
    def _ask_name(self, vids):
        if not ytm.signed():
            self.player.showToast(T("сначала войди в YouTube Music"))
            return
        self._nameFor = vids
        self.nameAsked.emit(T("Новый плейлист") if len(vids) < 2 else T("Сохранить очередь: {0} песен").format(len(vids)))

    @Slot()
    def newList(self):
        self._ask_name([])

    @Slot()
    def saveQueue(self):
        """Всю очередь — в новый плейлист (песни с диска туда не положить)."""
        p = self.player
        vids = list(dict.fromkeys(t.vid for t in (p.tracks[i] for i in p.order) if isinstance(t, ytm.YtTrack)))[:5000]
        if vids:
            self._ask_name(vids)
        else:
            p.showToast(T("в очереди нет песен с YouTube"))

    @Slot(str)
    def makeList(self, name):
        name, vids, no = name.strip(), self._nameFor, self._loginNo
        if not name:
            return

        def go():
            try:
                id = ytm.create(name, vids)
            except Exception as e:  # noqa: BLE001
                print("nota: новый плейлист:", type(e).__name__, str(e)[:200])
                id = None
            self._made.emit(no, name, len(vids), id)
        threading.Thread(target=go, daemon=True).start()
        self.player.showToast(T("создаю «{0}»…").format(name))

    def _on_made(self, no, name, n, id):
        if no != self._loginNo:
            return
        self.player.showToast(T("не вышло создать «{0}» — проверь сеть").format(name) if not id else T("создан «{0}»").format(name) + (T(", песен: {0}").format(n) if n else ""))
        if id:
            self._load_lists()

    def _own_page(self) -> bool:
        """Открыт свой плейлист, который можно менять."""
        it = self._pageItem
        return bool(self._view == "album" and self._pageId and it and it["kind"] == "playlist" and it["id"] != "LM"
                    and any(x["id"] == it["id"] and x.get("owned", True) for x in self._lists))

    def _unlist(self, vid):
        id, no = self._pageId, self._loginNo
        sid = ((self._seen.get(id) or {}).get("sid") or {}).get(vid, "")

        def go():
            try:
                ok = ytm.drop_from(id, vid, sid)
            except Exception as e:  # noqa: BLE001
                print("nota: из плейлиста:", type(e).__name__, str(e)[:200])
                ok = None
            self._dropped.emit(no, id, vid, ok)
        threading.Thread(target=go, daemon=True).start()

    def _on_dropped(self, no, id, vid, ok):
        if no != self._loginNo:
            return
        self.player.showToast(T("убрано из плейлиста") if ok else T("не убралось — проверь сеть") if ok is None else T("YouTube не дал убрать эту песню"))
        got = self._seen.get(id)
        if not ok or not got:
            return
        got["tracks"] = [t for t in got["tracks"] if t.vid != vid]
        got["count"] = max(0, (got.get("count") or 0) - 1)
        if not got.get("partial"):
            threading.Thread(target=ytm.save_list, args=(id, dict(got, tracks=list(got["tracks"]))), daemon=True).start()
        if self._view == "album" and self._pageId == id:
            self._show_tracks(self.index.add_files(got["tracks"]), got["title"], self._page_sub(got), self._albumThumb)

    # история аккаунта: песня засчитана, если её слушали полминуты (короткую — половину)
    keepHistory = Property(bool, lambda self: bool(self.player.cfg.get("yt_history", True)), notify=viewChanged)

    @Slot()
    def toggleKeepHistory(self):
        on = not self.keepHistory
        self.player.cfg["yt_history"] = on
        self.player._save({"yt_history": on})
        self.viewChanged.emit()
        self.player.showToast(T("песни из ноты попадают в историю") if on else T("песни из ноты в историю не попадают"))

    def _listen(self):
        p = self.player
        if p.gen != self._heardGen:
            self._heardGen, self._heard = p.gen, 0.0
        if p._paused or p._ended or p._waiting or self._heard is None:
            return
        self._heard += self._ear.interval() / 1000
        vid = self._now_vid()
        if self._heard < min(30, (p._duration or 60) / 2) or not vid or not ytm.signed() or not self.keepHistory:
            return
        self._heard = None                       # эту уже отметили

        def go():
            try:
                ok = ytm.played(vid)
            except Exception as e:  # noqa: BLE001
                ok = f"{type(e).__name__} {str(e)[:160]}"
            if ok is not True:
                print("nota: в историю не записалось:", ok)
        threading.Thread(target=go, daemon=True).start()

    @Slot()
    def openLibrary(self):
        self._hist = [("home",)]
        self._open_page(dict(kind="library", id="library", title=T("Библиотека"), sub="", pic="", song=None))

    @Slot()
    def openHistory(self):
        self._hist = [("home",)]
        self._open_page(dict(kind="history", id="history", title=T("История"), sub="", pic="", song=None))

    # ---------- «Часто слушаю»: счёт ведёт plays.py, страница собирается без сети ----------
    _facesReady = Signal(object)

    @Slot()
    def openMine(self):
        self._hist = [("home",)]
        self._open_page(dict(kind="mine", id="mine", title=T("Часто слушаю"), sub="", pic="", song=None))

    def _find(self, uid):
        """Песня с диска → её номер; файла нет или своя музыка выключена — None."""
        return getattr(self.index, "path_idx", {}).get(uid) if KIND.FILES else None

    def _mine_page(self) -> dict:
        songs, whos = [], {}
        for uid, n, sec in self.plays.top():
            d = self.plays.songs[uid]
            own = not uid.startswith("yt:")
            i = self._find(uid) if own else None
            if own and i is None:
                continue
            if n:
                songs.append((n, sec, uid, d, i))
            if d["who"]:
                w = whos.setdefault(d["who"].casefold(), dict(who=d["who"], sec=0.0, best=(-1, "", None), id=""))
                w["sec"] += sec
                w["best"] = max(w["best"], (sec, uid, i), key=lambda x: x[0])
                w["id"] = w["id"] or str(d.get("artist_id") or "")
        pic = lambda uid, i, px: self._song_thumb(i, True) if i is not None else ytm.sized(self.plays.songs[uid].get("cover") or "", px)
        songs = [dict(kind="song", id=uid, title=d["title"], sub=" · ".join(filter(None, (d.get("artist"), _plays(n)))), pic=pic(uid, i, 120),
                      song=d, uid=uid, by=d.get("artist") or "", plays=n)
                 for n, sec, uid, d, i in sorted(songs, key=lambda x: (-x[0], -x[1]))[:5]]
        people = []
        for w in sorted(whos.values(), key=lambda w: -w["sec"])[:10]:
            if w["sec"] < 60:
                continue
            _, uid, i = w["best"]
            face = self.plays.face(w["who"])
            people.append(dict(kind="artist", id="" if i is not None else w["id"] or face.get("id", ""), title=w["who"], sub=_spent(w["sec"]),
                               pic=face.get("pic") or pic(uid, i, 320), song=None, uid=uid, round=True))
        shelves = [dict(title=t, songs=s, full=False, items=x) for t, s, x in
                   ((T("На повторе"), True, songs), (T("Исполнители, которых ты слушаешь чаще всего"), False, people)) if x]
        return dict(title=T("Часто слушаю"), sub=T("за последние 30 дней") if shelves else T("пока пусто: послушай несколько песен, и они появятся здесь"),
                    pic="", tracks=[], shelves=shelves, all="")

    def _mine_again(self):
        """Страница на экране, а сведения новые: подменить тихо."""
        if self._pageId == "mine" and self._view == "artist":
            self._quiet = True
            try:
                self._on_page(self._pageNo, (self._mine_page(), False))
            finally:
                self._quiet = False

    def _ask_faces(self, page):
        if self._facesBusy or KIND.MODE == "files":
            return
        ask = self.plays.unknown([it["title"] for x in page["shelves"] if not x["songs"] for it in x["items"]])
        if ask:
            self._facesBusy = True
            threading.Thread(target=lambda: self._facesReady.emit(ask_faces(ask)), daemon=True).start()

    def _on_faces(self, got):
        self._facesBusy = False
        if got:
            self.plays.keep_faces(got)
            self._mine_again()

    def _card_song(self, it):
        """Номер песни с карточки: своя — в библиотеке, с YouTube — добавить."""
        if it.get("uid") and not it["uid"].startswith("yt:"):
            return self._find(it["uid"])
        t = ytm.load_track(it["song"])
        return self.index.add_files([t])[0] if t else None

    def _visit_who(self, it):
        """Исполнитель, чьей страницы на YouTube не знаем: свой — в «Моей музыке», иначе спросить по песне."""
        i = self._card_song(dict(uid=it["uid"], song=self.plays.songs.get(it["uid"]) or {}))
        if i is None:
            return
        if self.index.is_yt(i):
            self._follow(i, "artist")
            return
        here = self._pageItem
        self.showArtist(i)
        if self._view == "grid":
            self._hist, self._fromLib = [("home",), ("page", here)], "collection" if self.collection else "artist"

    def _who_tracks(self, it) -> list[int]:
        i = self._find(it["uid"])
        if i is not None:                       # свой: всё, что есть на диске
            near = next((x for x in self.index.by_artist.values() if i in x), [i])       # в стопке бывают и другие имена (Minecraft)
            return [k for k in near if self._tabs_find(k, False).casefold() == it["title"].casefold()] or [i]
        heard = [u for u, x in self.plays.songs.items() if x["who"].casefold() == it["title"].casefold()]
        return [k for u in heard if (k := self._card_song(dict(uid=u, song=self.plays.songs[u]))) is not None]

    def _load_lists(self):
        no = self._loginNo

        def go():
            try:
                got = ytm.playlists()
            except Exception as e:  # noqa: BLE001
                print("nota: плейлисты:", type(e).__name__, str(e)[:200])
                got = None
            self._listsReady.emit(no, got)
        threading.Thread(target=go, daemon=True).start()

    def _who(self) -> str:
        """Метка «чья главная» (не имя: файл лежит в кэше)."""
        a = self.account
        return hashlib.sha1(f"{a._browser}/{a._name}/{a._handle}".encode()).hexdigest()[:12] if ytm.signed() else ""

    def _on_lists(self, no, got):
        if no != self._loginNo:
            return
        if got is None:
            self.player.showToast(T("плейлисты не загрузились — проверь сеть"))
            return
        self._lists = got
        self.lists.set(got)

    @Slot(int)
    def openList(self, row):
        if 0 <= row < len(self._lists):
            self._hist = [("home",)]
            self._open_page(self._lists[row])

    def _again(self) -> dict | None:
        """Полка «Послушать ещё раз» — песни с YouTube, которые включали здесь."""
        ix = self.index
        got = sorted((i for i in (range(len(ix.tracks)) if KIND.FILES else ix.kept) if ix.is_yt(i) and ix.tracks[i].played and not (ai.on and ai.why(ix.tracks[i]) == "mine")), key=lambda i: -ix.tracks[i].played)[:20]
        rows = [dict(kind="song", id=t.vid, title=t.title, sub=t.artist, pic=ytm.sized(t.cover, 320), song=t.dump())
                for t in (ix.tracks[i] for i in got)]
        return dict(title=T("Послушать ещё раз"), songs=False, items=rows, own=True) if rows else None

    homeMoods = Property("QVariantList", lambda self: [x["title"] for x in self._moods], notify=homeChanged)
    homeMood = Property(str, lambda self: self._mood, notify=homeChanged)
    moodBusy = Property(bool, lambda self: self._moodBusy, notify=homeChanged)

    @Slot(str)
    def setHomeMood(self, name):
        """«Грусть», «В дороге»… — главная под настроение. Ещё раз — обычная."""
        self._moodNo += 1
        self._mood = "" if name == self._mood else name
        self._moodBusy = False
        if not self._mood:
            self._show_home(self._plain)
        elif self._mood in self._moodSeen:
            self._show_home(self._moodSeen[self._mood])
        else:
            self._load_mood()
        self.homeChanged.emit()

    def _load_mood(self):
        no, login, name = self._moodNo, self._loginNo, self._mood
        params = next((x["params"] for x in self._moods if x["title"] == name), "")
        self._moodBusy = True

        def go():
            try:
                got = ytm.home(params)
                ai.learn_shelves(got)
                for shelf in got:
                    for x in shelf["items"]:
                        x["pic"] = ytm.sized(x["pic"], 320)
            except Exception as e:  # noqa: BLE001
                print("nota: настроение:", str(e)[:200])
                got = None
            self._moodReady.emit(no, login, name, got)
        threading.Thread(target=go, daemon=True).start()

    def _on_mood(self, no, login, name, got):
        if login != self._loginNo:
            return
        if got:
            self._moodSeen[name] = got
        if no != self._moodNo:
            return
        self._moodBusy = False
        if got:
            self._show_home(got)
        else:
            self._mood = ""
            self._show_home(self._plain)
            self.player.showToast(T("не загрузилось — проверь сеть"))
        self.homeChanged.emit()

    def _show_home(self, shelves, keep=False):
        """keep — обновилось само, пока человек листает: остаться на том же месте."""
        put = self.home.merge if keep else self.home.set
        if self._mood:                          # «Послушать ещё раз» — только на обычной главной
            put(ai.sift_shelves([x for x in shelves if not x.get("own")]))
            return
        self._plain = [x for x in shelves if not x.get("own")]
        shelves = ai.sift_shelves(shelves)
        first = None if any(x["title"] in ("Послушать ещё раз", "Послушайте ещё раз", "Listen again", "Послухати ще раз", "Слухати знову", "Прослухати ще раз") and not x.get("own") for x in shelves) else self._again()
        put(([first] if first else []) + shelves)

    def _home_again(self):
        """Те же полки ещё раз: сменилось «Послушать ещё раз» или кого не показывать."""
        self._show_home(self._moodSeen.get(self._mood) or [x for x in self.home.items if not x.get("own")] if self._mood else self._plain, keep=True)

    def _home_top(self):
        """Открыть «Главную» сверху, не строя карточки заново: полки те же, меняется разве что «Послушать ещё раз»."""
        self._home_again()
        self.toTop.emit(False)

    @Slot()
    def goHome(self):
        self.query = ""
        self._pageNo += 1
        self.artist = self.collection = self.editions_of = self.album = None
        self._ret, self._fromHome = [], False
        self._hist = []
        self._view, self._header, self._sub, self._yt = "home", "YouTube Music" if KIND.FILES else T("Главная"), "", True
        if not self.home.items:
            try:
                d = library.tame(json.loads(self.HOME_FILE.read_text()))
                if d.get("lang", "ru") != LANG:
                    raise ValueError("главная на другом языке")
                self._homeAt = d["at"]
                self._moods = d.get("moods") or []
                self._show_home(d["shelves"])
                self._homeState = "ok"
                self.homeChanged.emit()          # иначе «Загружаю главную…» так и висит
            except Exception:
                self._show_home([])
        else:
            self._home_top()
        self.viewChanged.emit()
        if time.time() - self._homeAt > 3600 and self.account._state != "busy":     # входим — дождаться, чья главная
            self.loadHome()

    @Slot()
    def loadHome(self):
        if self._homeState == "error":
            self._homeState = "loading"
        self.homeChanged.emit()
        no, who = self._loginNo, self._who()

        def go():
            try:
                got, moods = ytm.home(), ytm.HOME_MOODS
                ai.learn_shelves(got)
                for shelf in got:
                    for x in shelf["items"]:
                        x["pic"] = ytm.sized(x["pic"], 320)
                self.HOME_FILE.parent.mkdir(parents=True, exist_ok=True)
                if no == self._loginNo:          # пока грузили, аккаунт не сменился
                    self.HOME_FILE.write_text(json.dumps(dict(at=time.time(), lang=LANG, who=who, moods=moods, shelves=got), ensure_ascii=False))
            except Exception as e:  # noqa: BLE001
                print("nota: главная:", str(e)[:200])
                got = None
            self._homeReady.emit(no, got)
        threading.Thread(target=go, daemon=True).start()

    canRefresh = Property(bool, lambda self: self._view == "home" or (self._view in ("album", "artist") and self._pageId not in ("", "mine")), notify=viewChanged)
    refreshing = Property(bool, lambda self: self._homeFresh if self._view == "home" else self._freshNo == self._pageNo, notify=refreshChanged)

    @Slot()
    def refresh(self):
        """Кнопка «Обновить»: главная с плейлистами слева или открытый список песен. Старое на экране, пока не пришло новое."""
        if not self.canRefresh or self.refreshing or (self._view == "home" and self.account._state == "busy"):
            return
        if self._view == "home":
            self._homeFresh = True
            self.loadHome()
            if ytm.signed():
                self._load_lists()
        elif self._busy:
            return
        elif self._pageId in self._streams:
            self.player.showToast(T("список ещё дочитывается"))
            return
        else:
            self._pageNo += 1
            self._freshNo = self._pageNo
            self._ask_page(self._pageNo, self._pageItem, False)
        self.refreshChanged.emit()

    def _on_home(self, no, got):
        if no != self._loginNo:
            return
        asked = self._homeFresh             # сам нажал «Обновить» — показать с начала
        if self._homeFresh:
            self._homeFresh = False
            self.refreshChanged.emit()
            self.player.showToast(T("главная обновлена") if got else T("не обновилось — проверь сеть"))
        have = any(not x.get("own") for x in self.home.items)
        self._homeState = "ok" if got or have else "error"
        if got:
            self._homeAt = time.time()
            self._moods = ytm.HOME_MOODS or self._moods
            self._moodSeen = {}
            self._plain = got
            if self._mood:                     # на экране настроение — обновить и его
                self._moodNo += 1
                self._load_mood()
            else:
                self._show_home(got, keep=not asked)
        self.homeChanged.emit()

    def _home_item(self, shelf, row):
        try:
            return (self.artistPage if self._view == "artist" else self.home).items[shelf]["items"][row]
        except (IndexError, KeyError):
            return None

    @Slot(int, int)
    def openHome(self, shelf, row):
        """Клик по карточке: песня — играет (за ней похожие), альбом и плейлист — открываются."""
        it = self._home_item(shelf, row)
        if not it:
            return
        if it["kind"] == "song":
            self.playHome(shelf, row)
            return
        self._visit(it)

    # ---------- все альбомы и синглы исполнителя ----------
    discsChanged = Signal()
    discsKind = Property(str, lambda self: self._discKind.get(self._pageId, "all"), notify=discsChanged)
    discsSort = Property(str, lambda self: s if (s := self.player.cfg.get("discs_sort")) in ("date", "name") else "pop", notify=discsChanged)
    discsBoth = Property(bool, lambda self: len({x["single"] for x in (self._seen.get(self._pageId) or {}).get("discs") or []}) > 1, notify=viewChanged)

    @Slot(int)
    def openDiscs(self, shelf):
        it = self._home_item(shelf, 0)
        if not it or not it.get("more"):
            return
        self._discKind.pop(it["more"], None)
        self._visit(dict(kind="discs", id=it["more"], title=self._header, sub="", pic=self._albumThumb, song=None))

    def _disc_shelf(self, cards):
        kind = self.discsKind
        title = {"album": T("Альбомы"), "single": T("Синглы")}.get(kind, T("Альбомы и синглы"))
        return [dict(title=title, songs=False, full=True, items=ytm.arrange(cards, kind, self.discsSort))]

    def _discs_again(self):
        """Фильтр или порядок: переложить то, что уже загружено."""
        cards = (self._seen.get(self._pageId) or {}).get("discs")
        if cards and self._view == "artist" and self.artistPage.items:
            row = self._disc_shelf(cards)[0]
            self.artistPage.update(0, title=row["title"], items=row["items"])
        self.discsChanged.emit()

    @Slot(str)
    def setDiscsKind(self, kind):
        if kind != self.discsKind:
            self._discKind[self._pageId] = kind
            self._discs_again()

    @Slot(str)
    def setDiscsSort(self, sort):
        if sort != self.discsSort:
            self.player.cfg["discs_sort"] = sort
            self.player._save({"discs_sort": sort})
            self._discs_again()

    def _visit(self, it):
        """Открыть страницу YouTube, запомнив, откуда ушли."""
        self.leaving.emit()
        if it["kind"] == "own":
            self._visit_own(it)
            return
        if it["kind"] == "artist" and not it["id"] and it.get("uid"):
            self._visit_who(it)
            return
        if self._view in ("album", "artist") and self._pageId:
            if self._pageId == it["id"]:
                return
            here = ("page", self._pageItem)
        elif self._view == "search":
            here = ("search", self.query, self._yt)
        elif self._view == "album":
            here = ("own", self.album, self._albumThumb)
        elif self._view == "grid":
            here = ("grid", self.artist, self.collection, self.editions_of)
        else:
            here = ("home",)
        if here[0] not in ("page", "search"):
            self._hist = []
        self._hist = self._hist[-30:] + [here]
        self._open_page(it)

    def _return(self):
        here = self._hist.pop() if self._hist else ("home",)
        if here[0] == "page":
            self._open_page(here[1], self._seen.get(here[1]["id"]))
            y = self._spots.get(here[1]["id"], 0.0)
            if y and self._view == "artist":
                self.spot.emit(y)
        elif here[0] == "search":
            self._view = "home" if here[2] else "grid"
            self._yt, self._fromHome = here[2], False
            self.album = None
            self._pageNo += 1
            self.search(here[1])
        elif here[0] == "own" and here[1] in self.index.albums:
            self._pageNo += 1
            self._open_album(here[1], here[2])
        elif here[0] == "grid":
            self._pageNo += 1
            self._fromHome, self.album = False, None
            self.artist, self.collection, self.editions_of = here[1:]
            self._ret = [0, 0]
            self._fill_grid()
        else:
            self.goHome()

    _quietNo = -1                               # страница уже на экране, свежая придёт сама
    _quiet = False
    quietShift = Property(int, lambda self: self._shift, constant=True)     # на сколько строк съехал список: сверху новые песни
    _shift = 0
    leaving = Signal()
    spot = Signal(float)

    @Slot(float)
    def keepSpot(self, y):
        self._spots[self._pageId] = y
    quiet = Property(bool, lambda self: self._quiet, constant=True)       # подменяется незаметно: без проявления и прыжка наверх

    def _shelves(self, shelves):
        """В «Библиотеку» — и свои альбомы с диска, первой полкой."""
        if self._pageId != "library" or not self._loaded or not KIND.FILES:
            return shelves if self._pageId in ("library", "mine") else ai.sift_shelves(shelves, "artist")
        self._own = {}
        items = []
        for x in self.index.grid():
            id = hashlib.sha1(repr(x["key"]).encode()).hexdigest()[:16]
            self._own[id] = x
            items.append(dict(kind="own", id=id, title=x["title"], sub=x["sub"], pic=self._pic(x), song=None))
        return ([dict(title=T("На компьютере"), songs=False, full=False, items=items)] if items else []) + shelves

    toTop = Signal(bool)                        # страница открыта ещё раз и не перестроена — показать её с начала; True — «страница», False — «Главная»
    _shownPage = ""                             # чьи полки сейчас в artistPage
    _own: dict = {}
    _fromLib = ""                               # из «Библиотеки» открыли свою стопку или коллекцию: «назад» — туда же

    def _own_tracks(self, it) -> list[int]:
        x = self._own[it["id"]]
        k = x["key"]
        return self.index.collection_tracks(k[1]) if x["kind"] == "collection" else self.index.album_tracks(self.index.editions[k[1]][0] if x["kind"] == "editions" else k)

    def _visit_own(self, it):
        x = self._own[it["id"]]
        self._hist = self._hist[-30:] + [("page", self._pageItem)]
        self._pageNo += 1
        self.query, self._ret, self._pageId, self._busy = "", [0], "", False
        self.artist = self.collection = self.editions_of = self.album = None
        if x["kind"] == "album":
            self._open_album(x["key"], it["pic"])
            self._fromHome = True
            return
        self._fromHome = self._yt = False
        self._fromLib = x["kind"]
        if x["kind"] == "collection":
            self.collection = x["key"][1]
        else:
            self.editions_of = x["key"][1]
        self._fill_grid()

    def _open_page(self, it, ready=None):
        self._pageNo += 1
        self._fromHome = True
        self._pageId, self._pageItem = it["id"], it
        self.query = ""
        self.artist = self.collection = self.editions_of = self.album = None
        self._ret = []
        self._pageOurs, self._yt = it["kind"] == "playlist", True
        self._view, self._busy = "artist" if it["kind"] in ("artist", "discs", "library", "found", "mine") else "album", True
        self._info = "" if self._view == "artist" else "YouTube Music  ·  OPUS"
        self._artistAll = ""
        again = not ready and it["kind"] in ("library", "history")        # что было в прошлый раз — сразу, свежее подменит тихо
        if again:
            ready = self._seen.get(it["id"]) or ytm.load_page(it["id"])
        if it["kind"] == "mine":                # всегда свежая
            ready = self._mine_page()
        if not ready:
            self._shownPage = ""
            self.artistPage.set(self._shelves([]))
        if ready:
            self._on_page(self._pageNo, (ready, False))
            if again:
                self._quietNo = self._pageNo
                self._ask_page(self._pageNo, it, False)
        else:
            self._show_tracks([], it["title"], T("загружаю…"), it["pic"])
            self._ask_page(self._pageNo, it, False)
        if it["kind"] == "mine":
            self._ask_faces(ready)
        self.refreshChanged.emit()

    @Slot(int, int)
    def playHome(self, shelf, row):
        it = self._home_item(shelf, row)
        if not it:
            return
        if it["kind"] == "song" and it.get("uid"):      # «На повторе»: с этой и дальше по списку
            idxs = [self._card_song(x) for x in self.artistPage.items[shelf]["items"]]
            if idxs[row] is not None:
                self.player.play_list([i for i in idxs if i is not None], sum(i is not None for i in idxs[:row]))
        elif it["kind"] == "song":
            t = ytm.load_track(it["song"])
            if t:
                self.player.play_radio(self.index.add_files([t])[0])
        else:
            self._play_page(it, "play")

    @Slot(int, int)
    def hoverHome(self, shelf, row):
        """Мышь на карточке (-1 — ушла): песню приготовить."""
        it = self._home_item(shelf, row) if row >= 0 else None
        self.player.hover_vid(it["song"].get("vid", "") if it and it["kind"] == "song" else "")

    @Slot("QVariantList")
    def nearHome(self, seen):
        """Песни, что сейчас на экране: [[полка, с какой, сколько], …] — ссылки взять заранее."""
        its = [self._home_item(int(s), int(a) + k) for s, a, n in seen for k in range(int(n))]
        self.player.ahead([it["song"].get("vid", "") for it in its if it and it["kind"] == "song"])

    @Slot(int, int)
    def shuffleHome(self, shelf, row):
        """Альбом или плейлист с карточки — вперемешку."""
        it = self._home_item(shelf, row)
        if it and it["kind"] != "song":
            self._play_page(it, "shuffle")

    def _play_page(self, it, how):
        """Загрузить альбом или плейлист и сразу играть / перемешать / поставить в очередь."""
        if it["kind"] == "own":
            self._send(self._own_tracks(it), how)
            return
        if it["kind"] == "artist" and not it["id"] and it.get("uid"):
            if idxs := self._who_tracks(it):
                self._send(idxs, how)
            return
        self._orderNo -= 1                          # свой номер: уйти на другую страницу можно, не дожидаясь списка
        no = self._orderNo
        if how in ("play", "shuffle"):              # играть — только последнее нажатое
            self._orders = {n: o for n, o in self._orders.items() if o[0] not in ("play", "shuffle")}
            # список ещё в пути, а нажатие уже должно быть видно
            QTimer.singleShot(150, self, lambda: no in self._orders and
                              self.player.showToast(T("перемешиваю…") if how == "shuffle" else T("загружаю…")))
        self._orders[no] = (how, self._pageNo, self.player.gen)
        self._ask_page(no, it, how)

    def _on_order(self, no, got):
        """Пришёл список, который просили сыграть или добавить в очередь."""
        how, page, gen = self._orders.pop(no, ("", 0, 0))
        if not how or (how in ("play", "shuffle") and page != self._pageNo and gen != self.player.gen):
            return                              # ушли и включили другое — не перебивать
        if not got or not got["tracks"]:
            self.player.showToast(T("здесь нет песен, которые можно сыграть") if got else T("не открылось — проверь сеть"))
            return
        if got.get("partial"):
            self._seen[got["id"]] = got         # остальные песни допишутся в очередь
        self._send(self.index.add_files(got["tracks"]), how)

    def _own_list(self, id) -> bool:
        """Плейлист человека (свой или сохранённый) — в нём не прячем ничего. Списки ещё не пришли — считаем, что его."""
        return id == "LM" or ytm.signed() and not self._lists or any(x["id"] == id for x in self._lists)

    def _no_ai(self, id, got) -> dict:
        """Подборка без ИИ-треков; в файл она пишется целиком. Из фонового потока."""
        if not ai.on or self._own_list(id):
            return got
        ai.learn_tracks(got["tracks"])
        return dict(got, tracks=ai.sift(got["tracks"]))

    def aiTurned(self, more):
        """Сменилось, кого прятать. more — спрятать ещё, иначе — вернуть."""
        p, ix = self.player, self.index
        here = self._pageId if self._view in ("album", "artist") else ""
        self._seen = {k: v for k, v in self._seen.items() if k == here}      # другие подборки — заново
        if more:
            rows = p.upcoming()
            keep = [r for r in rows if r[1] or r[0] not in p.auto or not ai.hide(ix.tracks[r[0]])]
            if len(keep) < len(rows):
                p._set_upcoming(keep)
            ci = p.cur_idx()
            if ci is not None and ix.is_yt(ci) and ci in p.auto and ai.hide(ix.tracks[ci]) and p.opos + 1 < len(p.order):
                p.next()
        if self.home.items:
            self._home_again()
        if self._view == "search" and self._remote[0] == self.query:
            if more:
                self._remote = (self.query, [i for i in self._remote[1] if not ai.hide(ix.tracks[i])])
                self._ytClips = (self._ytClips[0], [i for i in self._ytClips[1] if not ai.hide(ix.tracks[i])])
                self._ytWho = (self._ytWho[0], [x for x in self._ytWho[1] if not ai.hidden(x["id"], x["title"])])
                self.search(self.query)
            else:
                self._ask_net()
        elif self._view == "artist" and here not in ("library", "mine") and self.artistPage.items:
            if got := self._seen.get(here):
                self.artistPage.merge(self._disc_shelf(got["discs"]) if "discs" in got else self._shelves(got["shelves"]))
        elif self._view == "album" and self._pageOurs and here and not self._own_list(here):
            got = self._seen.get(here)
            if more and got:
                left = ai.sift(got["tracks"])
                if len(left) < len(got["tracks"]):
                    got["tracks"] = left
                    self._show_tracks(ix.add_files(left), got["title"], self._page_sub(got), self._albumThumb)
            elif got and not got.get("partial"):
                self.refresh()

    def _stream(self, no, it, play, fresh):
        """Плейлист: запомненный — сразу, новый — по сотне, пока не кончится. В фоновом потоке."""
        id, login = it["id"], ytm._auth[0]
        old = ytm.load_list(id)
        if old and not fresh:
            self._pageReady.emit(no, (self._no_ai(id, old), play))
        try:
            src = ytm.pages(id)
            got = next(src)
            if old and (new := ytm.renewed(old, got)):
                got, src = new, ()
            if not old:                       # впервые: первую сотню показать, остальное дописывать
                self._streams.add(id)
                shown = dict(got, id=id, tracks=list(got["tracks"]))
                shown["partial"] = got.get("more", False)
                self._pageReady.emit(no, (self._no_ai(id, shown), play))
            for rows in src:
                if ytm._auth[0] != login:
                    return                    # сменили аккаунт
                got["tracks"] += rows
                if not old:
                    self._moreReady.emit(id, self._no_ai(id, dict(tracks=rows))["tracks"])
        except Exception as e:  # noqa: BLE001
            print("nota: плейлист:", str(e)[:200])
            if fresh or not (old or id in self._streams):
                self._pageReady.emit(no, (None, play))
            elif not old:
                self._moreReady.emit(id, None)
            return
        finally:
            self._streams.discard(id)
        if ytm._auth[0] != login:
            return
        ytm.save_list(id, got)
        if fresh:
            self._pageReady.emit(no, (self._no_ai(id, got), play))
        elif not old:
            self._moreReady.emit(id, None)
        elif [t.vid for t in old["tracks"]] != [t.vid for t in got["tracks"]]:
            self._listReady.emit(id, self._no_ai(id, got))

    def _page_sub(self, got):
        n, mins = len(got["tracks"]), int(sum(t.duration for t in got["tracks"]) // 60)
        if got.get("partial"):
            return f"{got['sub']} · {n}" + (T(" из {0}").format(got['count']) if got.get("count") else "") + T(" тр. · загружаю остальные…")
        return T("{0} · {1} тр. · ").format(got['sub'], n) + (T("{0} ч").format(mins // 60) if mins >= 600 else T("{0} мин").format(mins))

    def _on_more(self, id, rows):
        """Пришла следующая сотня."""
        got = self._seen.get(id)
        if got is None or not got.get("partial"):
            return
        here = self._view == "album" and self._pageId == id
        if rows is not None:
            new = self.index.add_files(rows)
            got["tracks"] += rows
            if here:
                n = len(self.track_idxs)
                self.track_idxs = self.track_idxs + new
                self.tracks.extend([self._track_row(i, n + k, False) for k, i in enumerate(new)])
        else:
            got["partial"] = False
            self.player.fill([self.index.path_idx[t.uid] for t in got["tracks"]])
        if here:
            self._sub = self._page_sub(got)
            self.viewChanged.emit()

    def _on_list(self, id, got):
        self._seen[id] = got
        if self._view == "album" and self._pageId == id:
            self._show_tracks(self.index.add_files(got["tracks"]), got["title"], self._page_sub(got), ytm.sized(got["pic"], 544) or self._albumThumb)

    def _ask_page(self, no, it, play):
        if it["kind"] == "playlist":
            threading.Thread(target=self._stream, args=(no, it, play, self._freshNo == no), daemon=True).start()
            return

        def go():
            login = ytm._auth[0]
            try:
                got = ytm.songs_of(it["kind"], it["id"])
                if it["kind"] in ("library", "history") and ytm._auth[0] == login and (got["tracks"] or got.get("shelves")):
                    ytm.save_page(it["id"], got)
            except Exception as e:  # noqa: BLE001
                print("nota: альбом:", str(e)[:200])
                got = None
            self._pageReady.emit(no, (got, play))
        threading.Thread(target=go, daemon=True).start()

    def _on_page(self, no, res):
        got = res[0]
        if no < 0:
            self._on_order(no, got)
            return
        if no != self._pageNo:
            return                              # уже ушли отсюда
        if self._quietNo == no and self._freshNo != no:
            self._quietNo = -1
            old = self._seen.get(self._pageId) or {}
            same = lambda x: ([t.vid for t in x.get("tracks") or []], x.get("sects"), x.get("shelves"))
            if not got or not (got["tracks"] or got.get("shelves")) or same(got) == same(old):
                return
            self._quiet = True
            try:
                self._on_page(no, res)
            finally:
                self._quiet = False
            return
        self._busy = False
        fresh = self._freshNo == no
        if fresh:
            self._freshNo = -1
            self.refreshChanged.emit()
            if not got or not (got["tracks"] or got.get("shelves")):
                self.player.showToast(T("не обновилось — проверь сеть"))
                return
        it_empty = self._pageId in ("library", "history")
        if not got or not (got["tracks"] or got.get("shelves") or self._pageId == "mine"):
            self.player.showToast(T("не открылось — проверь сеть") if not got else T("здесь пока пусто") if it_empty else T("здесь нет песен, которые можно сыграть"))
            self._show_tracks([], self._header, T("не открылось"), self._albumThumb)
            return
        self._seen.pop(self._pageId, None)
        self._seen[self._pageId] = got
        while len(self._seen) > 20:
            self._seen.pop(next(iter(self._seen)))
        if "shelves" in got:
            self._artistAll = got["all"]
            rows = self._disc_shelf(got["discs"]) if "discs" in got else self._shelves(got["shelves"])
            # та же страница (тихо подменилась или открыли ещё раз): полки на месте, меняются только карточки
            if (self._quiet or self._shownPage == self._pageId) and [x["title"] for x in rows] == [x["title"] for x in self.artistPage.items]:
                for k, x in enumerate(rows):
                    if x["items"] != self.artistPage.items[k]["items"]:
                        self.artistPage.update(k, items=x["items"])
                if not self._quiet:
                    self.toTop.emit(True)
            else:
                self.artistPage.set(rows)
            self._shownPage = self._pageId
            self._show_tracks([], got["title"], got["sub"], got["pic"])
            if fresh:
                self.player.showToast(T("обновлено"))
            return
        idxs = self.index.add_files(got["tracks"])
        if fresh:
            was, now = set(self.track_idxs), set(idxs)
            add, gone = len(now - was), len(was - now)
            self.player.showToast(T("обновлено: ") + (", ".join(filter(None, (add and T("новых {0}").format(add), gone and T("убрано {0}").format(gone)))) or T("ничего нового")))
            if idxs == list(self.track_idxs):
                return                          # то же самое — список не дёргать
        old = self.track_idxs
        self._shift = idxs.index(old[0]) if self._quiet and old and old[0] in idxs else 0
        self._show_tracks(idxs, got["title"], self._page_sub(got),
                          ytm.sized(got["pic"], 544) or self._albumThumb, sects=got.get("sects"))

    # ---------- загрузка ----------
    yt = Property(bool, lambda self: self._yt, notify=viewChanged)

    def _lib_changed(self):
        """Сыграла песня с YouTube — она встаёт в «Послушать ещё раз», а без своей музыки — и в историю."""
        if not KIND.FILES:
            self._artist_rows()
            if self._view == "grid":
                self._fill_grid(self._focusRow)
            return
        if self._view == "home":
            self._home_again()

    def _on_loaded(self):
        self._itself = True
        try:
            self._show_loaded()
        finally:
            self._itself = False

    def _show_loaded(self):
        ix = self.index
        self._artist_rows()
        self._loaded = True
        if self._linkWait:
            url, self._linkWait = self._linkWait, ""
            QTimer.singleShot(0, self, lambda: self.openLink(url))
        if not KIND.FILES:
            self.goHome()
        elif not self._yt:
            self._view = "grid"
            self._fill_grid()
        else:                                   # пока читали файлы, открыли YouTube Music — там и остаться
            self._lib_changed()
            self._mine_again()                  # свои песни только теперь нашлись
            self.viewChanged.emit()
        self._read_words()

    def _on_turned(self, ready):
        self._itself = True
        try:
            self._show_turned(ready)
        finally:
            self._itself = False

    def _show_turned(self, ready):
        """Вид ноты сменили на ходу. Страница с YouTube остаётся, со своей музыкой (или историей) — на главную: той библиотеки уже нет."""
        self._loaded = ready
        self.words = LyricFind()                # слова — только у песен нынешней библиотеки
        self.grid_items = []
        self.grid.set([])
        self._own, self._fromLib, self._ret, self._hist = {}, "", [], []
        self._seen.pop("mine", None)
        self._seen.pop("library", None)         # там первой полкой — своя музыка
        self._was = "home"
        stay = self._view != "home" and self._yt and self._view not in ("grid", "search") and not self.album and self._pageId not in ("library", "mine")
        self.artist = self.collection = self.editions_of = None
        self._artist_rows()
        if stay:
            self._fromHome = True
            self.viewChanged.emit()
        elif self._view == "home":              # та же главная — без проявления заново
            self._header = "YouTube Music" if KIND.FILES else T("Главная")
            self._home_again()
            self.viewChanged.emit()
        else:
            self.goHome()
        self.filesChanged.emit()
        if ready:
            self._read_words()

    def _read_words(self):
        ix = self.index

        def go(words=self.words, tracks=list(ix.tracks), idxs=sorted(ix.kept)):
            words.load(tracks, idxs)
            self._wordsReady.emit()
        threading.Thread(target=go, daemon=True).start()

    def _artist_rows(self):
        ix = self.index
        rows = [dict(name="", label=T("Все исполнители"), n=len(ix.kept))]
        for a in sorted(ix.by_artist, key=str.casefold):
            rows.append(dict(name=a, label=a, n=len(ix.by_artist[a])))
        if rows != self.artists.items:            # не перестраивать колонку на каждой песне
            self.artists.set(rows)
        self._artistRow = next((r for r, it in enumerate(rows) if it["name"] == (self.artist or "")), 0)

    def _on_words(self):
        """Тексты дочитаны: если уже ищут — дополнить найденное."""
        if self._view == "search" and self.query:
            self.search(self.query)

    def _on_song_lyrics(self, gen, res):
        """У играющей песни нашёлся текст (скачан только что) — теперь ищется и он."""
        i = self.player.cur_idx()
        if gen == self.player.gen and i is not None and i in self.index.kept and res and res.lines:
            self.words.add(i, [x for _, x in res.lines])

    # ---------- мини-обложки ----------
    def _thumb_url(self, it) -> str:
        k = hashlib.sha1(it["cdir"].encode()).hexdigest()[:20]
        self.thumb_keys[k] = (it["akey"], it["cdir"])
        return f"image://thumb/{k}?{self.rev.get(k, 0)}"

    def _pic(self, it) -> str:
        """Для плиток и строк: готовая мини-обложка — прямо файлом. Его читает сам Qt, без Python,
        и быстрая прокрутка не спотыкается; image://thumb — только если файла ещё нет."""
        d = it["cdir"]
        got = self._picFiles.get(d)
        if not got:                                  # имена файлов запомнить: альбомов сотни, а «Библиотека» спрашивает все
            f = self.index.thumb_file(d)
            got = self._picFiles[d] = (str(f), f.as_uri(), hashlib.sha1(d.encode()).hexdigest()[:20])
        self.thumb_keys[got[2]] = (it["akey"], d)
        return got[1] if os.path.exists(got[0]) else self._thumb_url(it)

    @Slot(result="QVariantList")
    def samples(self):
        """Несколько обложек для примера в «Настройках»: что на экране, иначе с главной YouTube."""
        out = [dict(pic=self._pic(it), title=it["title"]) for it in self.grid_items[:6]]
        for shelf in self.home.items:
            out += [dict(pic=x["pic"], title=x["title"]) for x in shelf["items"] if x.get("pic")][:max(0, 6 - len(out))]
        return out

    def want_net(self, key):
        """Обложки нет на диске — поискать в сети (одна очередь, не мешает остальным)."""
        if not self.player.cfg.get("covers_online", True) or key in self.net_sent:
            return
        self.net_sent.add(key)
        self.netq.put(key)

    def _net(self):
        while True:
            key = self.netq.get()
            ent = self.thumb_keys.get(key)
            try:
                if ent and self.index.thumb(ent[0], ent[1], online=True):
                    self._netDone.emit(key)
            except Exception:
                report.oops("обложка из сети")

    def _on_net(self, key):
        self.rev[key] = self.rev.get(key, 0) + 1
        for row, it in enumerate(self.grid.items):
            if it["thumb"].startswith(f"image://thumb/{key}?"):
                self.grid.update(row, thumb=f"image://thumb/{key}?{self.rev[key]}")
        if any(f"/{key}?" in it["thumb"] for it in self.queue.items + [self._qnow] if it):
            for row, it in enumerate(self.queue.items):
                if f"/{key}?" in it["thumb"]:
                    self.queue.update(row, thumb=f"image://thumb/{key}?{self.rev[key]}")
            if self._qnow and f"/{key}?" in self._qnow["thumb"]:
                self._qnow = dict(self._qnow, thumb=f"image://thumb/{key}?{self.rev[key]}")
                self.queueInfoChanged.emit()
        if self._albumThumb.startswith(f"image://thumb/{key}?"):
            self._albumThumb = f"image://thumb/{key}?{self.rev[key]}"
            self.viewChanged.emit()
        if self._card_key and f"/{key}?" in " ".join([self._card["thumb"]] + [x["thumb"] for x in self._card["songs"]]):
            self._set_card(self._card_key)

    # ---------- очередь ----------
    QUEUE_ROWS = 300          # показать столько; дальше листать незачем (вся библиотека вперемешку — 7000)

    def _qrow(self, i):
        t = self.index.tracks[i]
        return dict(title=t.title or "?", artist=t.artist or t.album_artist, dur=fmt_time(t.duration),
                    thumb=self._song_thumb(i, True))

    def _fill_queue(self):
        p, ix = self.player, self.index
        ci = p.cur_idx()
        rows = p.upcoming()
        rest = [i for i, m in rows if not m and i not in p.auto]
        albums = {ix.album_of(i) for i in rest[:self.QUEUE_ROWS]}
        a = albums.pop() if len(albums) == 1 else None
        part = T("Дальше из «{0}»").format(library.clean_album_title(ix.album_meta[a][0])) if a in ix.album_meta else T("Дальше")
        self._qnow = self._qrow(ci) if ci is not None else {}
        n, m = len(rows), int(sum(ix.tracks[i].duration for i, _ in rows) // 60)
        word = T("песен") if n % 10 in (0, 5, 6, 7, 8, 9) or n % 100 in range(11, 15) else T("песня") if n % 10 == 1 else T("песни")
        if LANG == "en":
            word = T("песня") if n == 1 else T("песни")
        self._qtotal = T("ещё {0} {1} · ").format(n, word) + (T("{0} ч {1} мин").format(m // 60, m % 60) if m >= 60 else T("{0} мин").format(m)) if n else ""
        self.queue.sync([dict(self._qrow(i), part=T("Добавлено тобой") if mine else T("Похожие") if i in p.auto else part) for i, mine in rows[:self.QUEUE_ROWS]])
        self.queueInfoChanged.emit()

    queueModel = Property(QObject, lambda self: self.queue, constant=True)
    queueNow = Property("QVariantMap", lambda self: self._qnow, notify=queueInfoChanged)
    queueTotal = Property(str, lambda self: self._qtotal, notify=queueInfoChanged)

    def _tile_tracks(self, row) -> list[int]:
        it = self.grid_items[row]
        if it["kind"] == "collection":
            return self.index.collection_tracks(it["key"][1])
        if it["kind"] == "editions":
            return self.index.album_tracks(self.index.editions[it["key"][1]][0])
        return self.index.album_tracks(it["key"])

    @Slot(str, int, str)
    def act(self, what, row, how):
        """Меню правой кнопки и значки у песни. what: tile / track / card / queue / now / home:полка;
        how: play / next / end / shuffle / radio / album / artist / link / drop."""
        it = self._home_item(int(what[5:]), row) if what.startswith("home:") else None
        if how in ("tabs", "tabs:who"):
            song = self._song_at(what, row)
            self.openTabs(self._tabs_find(song, how == "tabs") if song is not None else self._who_of(what, row))
            return
        if it and it["kind"] != "song":
            if how == "open":
                self._visit(it)
            elif how == "ai":
                self.noai.mark(it["id"], it["title"])
            elif how == "noai":
                self.noai.back(it["id"])
            elif how == "artist":
                if it.get("who_id"):
                    self._visit(dict(kind="artist", id=it["who_id"], title=it.get("who") or "", sub="", pic="", song=None))
            elif how == "link":
                self._copy("https://music.youtube.com/" + {"album": "browse/", "artist": "channel/"}.get(it["kind"], "playlist?list=") + it["id"])
            else:
                self._play_page(it, how)
            return
        if how == "drop" and what == "queue":
            self.player.queueRemove(row)
            return
        if how == "artist" and what == "tile":
            self._open_who(self._tile_tracks(row))
            return
        if how == "artist" and what == "card":
            self._open_who(self._card_tracks(self._card_key) if self._card_key else [])
            return
        if how == "artist" and it and it.get("uid"):       # «Часто слушаю»: чтобы «назад» вернуло сюда
            self._visit_who(it)
            return
        song = self._song_at(what, row)
        if how == "file":
            self.reveal(row if what == "track" else -1)
            return
        if song is not None and how in ("album", "artist"):
            if self.index.is_yt(song):
                self._follow(song, how)
            elif how == "album":
                self.showCurrent(song)
            else:
                self.showArtist(song)
            return
        if song is not None and how in ("like", "unlike", "hate"):
            self._like(self.index.tracks[song].vid, "no" if how == "hate" else how == "like")
            return
        if song is not None and how in ("ai", "noai"):
            self.noai.song(self.index.tracks[song], how)
            return
        if song is not None and how == "to:new":
            self._ask_name([self.index.tracks[song].vid])
            return
        if song is not None and how == "unlist":
            self._unlist(self.index.tracks[song].vid)
            return
        if song is not None and how.startswith("to:"):
            self._add_to(self.index.tracks[song].vid, how[3:])
            return
        if song is not None and how == "link":
            self._copy("https://music.youtube.com/watch?v=" + self.index.tracks[song].vid)
            return
        if what == "queue" and how == "play":
            self.player.queuePlay(row)
            return
        if what in ("queue", "now") or it:
            if song is None:
                return
            if it and it.get("uid") and how == "play":
                self.playHome(int(what[5:]), row)
                return
            if how in ("radio", "play"):
                self.player.play_radio(song, on_air=how == "radio")
            else:
                self._send([song], how)
            return
        if what == "track":
            if not 0 <= row < len(self.track_idxs):
                return
            if how == "play":
                self.playTrack(row)
                return
            if how == "radio":
                self.player.play_radio(self.track_idxs[row], on_air=True)
                return
            idxs = [self.track_idxs[row]]
        elif what == "tile":
            if not 0 <= row < len(self.grid_items):
                return
            idxs = self._tile_tracks(row)
        else:
            if self._card_key and self._card_key[0] == "yt":
                self._play_page(self._ytCard, how)
                return
            idxs = self._card_tracks(self._card_key) if self._card_key else []
        if not idxs:
            return
        self._send(idxs, how)

    def _send(self, idxs, how):
        if how == "play":
            self.player.play_list(idxs, 0)
        elif how == "shuffle":
            self.player.play_list(idxs, random.randrange(len(idxs)), shuffle=True, repeat=True)
        else:
            self.player.enqueue(idxs, first=how == "next")

    def _song_at(self, what, row):
        """Номер песни, по которой нажали; не песня — None."""
        if what == "track":
            return self.track_idxs[row] if 0 <= row < len(self.track_idxs) else None
        if what == "queue":
            rows = self.player.upcoming()
            return rows[row][0] if 0 <= row < len(rows) else None
        if what == "now":
            return self.player.cur_idx()
        if what.startswith("home:"):
            it = self._home_item(int(what[5:]), row)
            return self._card_song(it) if it and it["kind"] == "song" else None
        return None

    @Slot(str, int, result="QVariantList")
    def menuOf(self, what, row):
        """Пункты меню правой кнопки: [[надпись, действие]]."""
        got = self._menu_of(what, row)
        if got and self.tabsOn:
            if self._song_at(what, row) is not None:
                got = got + [[T("Табы песни  ↗"), "tabs"], [T("Табы исполнителя  ↗"), "tabs:who"]]
            elif self._who_of(what, row):
                got = got + [[T("Табы исполнителя  ↗"), "tabs:who"]]
        return got

    def _menu_of(self, what, row):
        put = [[T("Играть следующей"), "next"], [T("В конец очереди"), "end"]]
        song = self._song_at(what, row)
        if song is not None and not self.index.is_yt(song):        # своя, с диска
            go = [[T("Открыть альбом"), "album"], [T("Страница исполнителя"), "artist"]] + ([[T("Показать файл"), "file"]] if what != "queue" and not what.startswith("home:") else [])
            if what == "now":
                return go
            return [[T("Играть"), "play"], put[0]] + (go + [[T("Убрать из очереди"), "drop"]] if what == "queue" else [put[1]] + go)
        if song is not None:
            go = [[T("Открыть альбом"), "album"], [T("Страница исполнителя"), "artist"], [T("Скопировать ссылку"), "link"]]
            mix = [[T("Включить микс"), "radio"]]
            if ytm.signed():
                on = self._likes.get(self.index.tracks[song].vid)
                mine = [[T("Убрать из понравившихся"), "unlike"] if on is True else [T("Нравится"), "like"]]
                mine += [[T("Снять «не нравится»"), "unlike"] if on == "no" else [T("Не нравится"), "hate"]]
                if what == "track" and self._own_page():
                    mine += [[T("Убрать из этого плейлиста"), "unlist"]]
                go = mine + self.noai.menu(self.index.tracks[song]) + ([[T("Добавить в плейлист  ›"), "lists"]] if self.ownLists() else []) + go
            else:
                go = self.noai.menu(self.index.tracks[song]) + go
            if what == "now":
                return mix + go
            if what == "queue":
                return [[T("Играть"), "play"]] + mix + [put[0]] + go + [[T("Убрать из очереди"), "drop"]]
            return ([] if what.startswith("home:") else [[T("Играть"), "play"]]) + mix + put + go
        many = [[T("Играть"), "play"], [T("Перемешать"), "shuffle"], [T("Играть следующим"), "next"], [T("В конец очереди"), "end"]]
        if what.startswith("home:"):
            it = self._home_item(int(what[5:]), row)
            if not it:
                return []
            return [[T("Открыть"), "open"]] + (many[:1] if it["kind"] == "artist" else many) + self.noai.menu_who(it) + ([] if it["kind"] == "own" or not it["id"] else [[T("Скопировать ссылку"), "link"]])
        return many if what in ("tile", "card") else []

    def _copy(self, url):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(url)
        self.player.showToast(T("ссылка скопирована"))

    @Slot(str, result=bool)
    def openLink(self, url, tries=0):
        """Ссылка YouTube Music (из Telegram или вставили в поиск): песня — играть, альбом, плейлист, исполнитель — открыть."""
        got = ytm.parse_link(url)
        if not got:
            return False
        kind, id = got
        if not self._loaded:
            self._linkWait = url
            return True
        if kind != "song" and self.account._state == "busy" and tries < 20:      # ещё входим: свой закрытый плейлист иначе не откроется
            QTimer.singleShot(400, self, lambda: self.openLink(url, tries + 1))
            return True
        self.player.showToast(T("открываю ссылку…"))

        def go():
            try:
                res = ytm.by_link(kind, id)
            except Exception as e:  # noqa: BLE001
                print("nota: ссылка:", type(e).__name__, str(e)[:200])
                res = None
            self._linkGot.emit(kind, res)
        threading.Thread(target=go, daemon=True).start()
        return True

    def _on_link_got(self, kind, res):
        if not res:
            self.player.showToast(T("ссылка не открылась: такого нет или нет сети"))
        elif kind == "song":
            self.player.play_radio(self.index.add_files([res])[0])
            self.player.setPage("zen")
        else:
            self.player.setPage("library")
            self._visit(dict(kind=kind, id=res, title=T("Открываю…"), sub="", pic="", song=None))

    def _follow(self, i, what):
        """К альбому или исполнителю песни. Чего нет в данных песни — спросить у YouTube."""
        t = self.index.tracks[i]
        self._followNo = getattr(self, "_followNo", 0) + 1
        no = self._followNo
        it = dict(kind=what, id="", song=None, sub="", title=t.album if what == "album" else t.album_artist or t.artist,
                  pic=ytm.sized(t.cover, 320) if what == "album" else "")
        have = t.album_id if what == "album" else t.artist_id
        if have:
            self._visit(dict(it, id=have))
            return

        def go():
            err = ""
            try:
                it["id"] = ytm.link_of(t, what)
            except Exception as e:  # noqa: BLE001
                print("nota: ссылка:", str(e)[:200])
                err = T("не открылось — проверь сеть")
            self._linkReady.emit(no, it, err)
        threading.Thread(target=go, daemon=True).start()

    def _on_link(self, no, it, err):
        if no != self._followNo:
            return
        if it["id"]:
            self._visit(it)
        else:
            self.player.showToast(err or (T("у этой песни нет альбома") if it["kind"] == "album" else T("у исполнителя нет своей страницы")))

    # ---------- карточка в поиске ----------
    def _find_card(self, q: str, fuzzy: bool):
        """Исполнитель, коллекция или альбом, который ищут. fuzzy — на слух: кириллицей или с опечаткой."""
        ix = self.index
        colls = set(ix.collections.values())
        cands = [(("artist", a), a, "", 5) for a in ix.by_artist if a not in colls]
        cands += [(("collection", c), c, "", 3) for c in colls if any(g[0] == c for g in ix.editions)]
        cands += [(("album", g), library.clean_album_title(ix.album_meta[eds[0]][0]), g[0], 0)
                  for g, eds in ix.editions.items()]
        best, top = None, (0, 0)
        nq, sq = norm(q), sound(q)
        if fuzzy and len(sq) < 4:
            return None
        for key, name, extra, plus in cands:
            if fuzzy:
                sn = sound(name)
                sc = max(difflib.SequenceMatcher(None, sq, x).ratio() for x in [sn] + sn.split() if x) * 100 if sn else 0
                sc = sc if sc >= 78 else 0
            else:
                sc = match(nq, norm(name), norm(extra))
            if sc and (sc + plus, -len(name)) > top:
                best, top = key, (sc + plus, -len(name))
        return best

    def _yt_best(self):
        """Исполнитель с YouTube, которого ищут, — для карточки над найденным."""
        if self._remote[0] != self.query or self._ytWho[0] != self.query:
            return None
        nq, sq = norm(self.query), sound(self.query)
        for it in self._ytWho[1]:
            sn = sound(it["title"])
            if match(nq, norm(it["title"]), "") or (len(sq) > 3 and sn and difflib.SequenceMatcher(None, sq, sn).ratio() >= 0.78):
                self._ytCard = it
                return ("yt", it["id"]) if self._card_tracks(("yt", it["id"])) else None
        return None

    def _card_tracks(self, key) -> list[int]:
        kind, k = key
        if kind == "yt":                        # его песни из найденного
            name = norm(self._ytCard["title"])
            return [i for i in self._remote[1] if self.index.tracks[i].artist_id == k or name in norm(self.index.tracks[i].artist)]
        if kind == "collection":
            return self.index.collection_tracks(k)
        if kind == "album":
            return self.index.album_tracks(self.index.editions[k][0])
        out = []
        for it in self.index.grid(k):
            out += self.index.album_tracks(self.index.editions[it["key"][1]][0] if it["kind"] == "editions" else it["key"])
        return out or sorted(self.index.by_artist[k])

    def _song_thumb(self, i, file=False) -> str:
        return (self._pic if file else self._thumb_url)(dict(akey=self.index.album_of(i), cdir=self.index.adir(self.index.tracks[i])))

    def _set_card(self, key):
        self._card_key, self._card = key, {}
        idxs = self._card_tracks(key) if key else []
        if idxs:
            ix, (kind, k) = self.index, key
            songs = []
            if kind == "yt":
                first_of = {}
                for i in idxs:
                    first_of.setdefault(ix.album_of(i), i)
                pick = list(first_of.values())[:3]
                pick += [i for i in idxs if i not in pick][:3 - len(pick)]
                songs = [dict(idx=i, title=ix.tracks[i].title or "?", thumb=self._song_thumb(i),
                              sub=" · ".join(x for x in (ix.tracks[i].album, fmt_time(ix.tracks[i].duration)) if x)) for i in pick]
                th = self._song_thumb(pick[0])
                self._card = dict(kind="artist", title=self._ytCard["title"], sub=T("Исполнитель  ·  YouTube Music"), thumb=self._ytCard["pic"] or th,
                                  blur=th.replace("image://thumb/", "image://thumb/blur-"), songs=songs)
                self.cardChanged.emit()
                return
            if kind == "album":
                eds = ix.editions[k]
                title, year = ix.album_meta[eds[0]]
                sub = [T("Альбом"), k[0], year, T("{0} изд.").format(len(eds)) if len(eds) > 1 else T("{0} тр.").format(len(idxs))]
                first = idxs[0]
            else:
                title = k
                first_of = {}                      # по песне из трёх разных альбомов (у одного исполнителя — всегда те же)
                rnd = random.Random(k)
                for i in rnd.sample(idxs, len(idxs)):
                    first_of.setdefault(ix.album_of(i), i)
                pick = list(first_of.values())[:3]
                pick += [i for i in idxs if i not in pick][:3 - len(pick)]
                for i in pick:
                    t = ix.tracks[i]
                    songs.append(dict(idx=i, title=t.title or "?", thumb=self._song_thumb(i),
                                      sub=" · ".join(x for x in (library.clean_album_title(t.album), fmt_time(t.duration)) if x)))
                n = len(first_of)
                sub = [T("Исполнитель") if kind == "artist" else T("Коллекция"), T("альбомов: {0}").format(n), T("треков: {0}").format(len(idxs))]
                first = pick[0]
            th = self._song_thumb(first)
            self._card = dict(kind=kind, title=title, sub=" · ".join(x for x in sub if x), thumb=th,
                              blur=th.replace("image://thumb/", "image://thumb/blur-"), songs=songs, who=k[0] if kind == "album" and self._who_page(k[0]) else "")
        self.cardChanged.emit()

    card = Property("QVariantMap", lambda self: self._card, notify=cardChanged)

    @Slot(bool)
    def playCard(self, shuffle):
        self._keep_query()
        if self._card_key and self._card_key[0] == "yt":
            self._play_page(self._ytCard, "shuffle" if shuffle else "play")
            return
        idxs = self._card_tracks(self._card_key) if self._card_key else []
        if idxs:
            if shuffle:
                self.player.play_list(idxs, random.randrange(len(idxs)), shuffle=True, repeat=True)
            else:
                self.player.play_list(idxs, 0)

    @Slot(int)
    def playCardSong(self, n):
        """Песня с карточки, дальше — остальное этого исполнителя."""
        self._keep_query()
        idxs = self._card_tracks(self._card_key)
        i = self._card["songs"][n]["idx"]
        self.player.play_list(idxs, idxs.index(i))

    @Slot()
    def openCard(self):
        self._keep_query()
        if not self._card_key:
            return
        kind, k = self._card_key
        if kind == "yt":
            self._visit(self._ytCard)
            return
        if kind == "artist":
            row = next((r for r, it in enumerate(self.artists.items) if it["name"] == k), None)
            if row is not None:
                self.selectArtist(row)
            return
        self.selectArtist(0)
        self._ret = [0]
        if kind == "collection":
            self.collection = k
            self._fill_grid()
        elif len(self.index.editions[k]) > 1:
            self.editions_of = k
            self._fill_grid()
        else:
            self._open_album(self.index.editions[k][0], self._card["thumb"])

    # ---------- сетка ----------
    def _cur_album(self):
        i = self.player.cur_idx()
        return self.index.album_of(i) if i is not None else None

    def _tile_who(self, it) -> str:
        """Имя в подписи плитки, если это ссылка на исполнителя."""
        who = it["akey"][0]
        return who if self.artist is None and self.collection is None and self.editions_of is None and it["kind"] != "collection" \
            and who in it["sub"].split(" · ") and self._who_page(who) else ""

    def _fill_grid(self, focus=0):
        self._focusRow = focus
        cur = self._cur_album()
        self.grid_items = self.index.grid(self.artist, self.collection, self.editions_of, cur)
        rows = []
        for it in self.grid_items:
            h = int(hashlib.sha1(it["title"].encode()).hexdigest()[:4], 16) % 360
            rows.append(dict(title=it["title"], sub=it["sub"], kind=it["kind"], playing=it["playing"],
                             thumb=self._pic(it), hue=h / 360, who=self._tile_who(it)))
        self.grid.set(rows)
        self._view = "grid"
        if self.editions_of:
            self._header = self.index.album_meta[self.index.editions[self.editions_of][0]][0]
            self._sub = T("{0} · издания: {1}").format(self.editions_of[0], len(rows))
        elif self.collection:
            self._header, self._sub = self.collection, T("коллекция · альбомов: {0}").format(len(rows))
        elif self.artist:
            n = len(self.index.by_artist.get(self.artist, ()))
            self._header, self._sub = self.artist, T("альбомов: {0} · треков: {1}").format(len(rows), n)
        else:
            self._header, self._sub = (T("Все альбомы"), T("{0} · треков: {1}").format(len(rows), len(self.index.kept))) if KIND.FILES else \
                (T("История"), T("что ты включал, новое сверху  ·  треков: {0}").format(len(self.index.kept)))
        self.viewChanged.emit()

    def _mark_playing(self):
        self.words.hush = time.monotonic() + 0.7
        cur = self._cur_album()
        eds = self.index.editions
        for row, it in enumerate(self.grid_items):
            k = it["key"]
            if it["kind"] == "album":
                p = k == cur
            elif it["kind"] == "editions":
                p = cur in eds.get(k[1], ())
            else:
                p = cur is not None and self.index.group_of.get(self.player.cur_idx()) == k[1]
            if p != self.grid.items[row]["playing"]:
                self.grid.update(row, playing=p)
        ci = self.player.cur_idx()
        for row, it in enumerate(self.tracks.items):
            p = it["idx"] == ci
            if p != it["playing"]:
                self.tracks.update(row, playing=p)
        self.hereChanged.emit()

    def _row_pics(self) -> bool:
        """Мини-обложки у песен: в поиске, «Истории» и плейлистах. В альбоме она одна на всех — не повторять."""
        return self._view == "search" or (self._view == "album" and self._fromHome and (self._pageOurs or self._pageId == "history"))

    rowPics = Property(bool, lambda self: self._row_pics(), notify=viewChanged)

    def _row_pic(self, i) -> str:
        t = self.index.tracks[i]
        if isinstance(t, ytm.YtTrack) and t.cover:      # своя у каждой: у видео альбома нет, и по альбому вышла бы одна на всех
            return ytm.sized(t.cover, 120)
        a = self.index.album_of(i)
        if a not in self._rowPicOf:
            self._rowPicOf[a] = self._song_thumb(i, True)
        return self._rowPicOf[a]

    _rowPicOf: dict = {}

    def _track_row(self, i, n, discs, who=None, words="", sect=""):
        t = self.index.tracks[i]
        return dict(idx=i, no=t.track_no or n + 1, title=t.title or "?", artist=who or t.artist or t.album_artist, dur=fmt_time(t.duration),
                    playing=i == self.player.cur_idx(), disc=t.disc_no if discs else 0, words=words, sect=sect,
                    pic=self._row_pic(i) if self._row_pics() else "")

    # ---------- поиск на YouTube: всё, треки, видео, плейлисты ----------
    _foundFor = ("", "")                        # (запрос, что показывать)
    _filmsTop = ("", False)                     # (запрос, YouTube ставит первым видео)

    def _yt_on(self) -> bool:
        return self._yt

    def _found_kind(self) -> str:
        return self._foundFor[1] if self._foundFor[0] == self.query else ""

    def _films_first(self, songs) -> bool:
        """Ищут мешап или мем, а песен таких нет — видео первыми. Нашлась сама песня — она важнее своего клипа."""
        if self._filmsTop != (self.query, True) or not self._ytClips[1]:
            return False
        want = norm(self.query).split()
        return not any(all(w in norm(f"{t.title} {t.artist}") for w in want) for t in (self.index.tracks[i] for i in songs[:5]))

    foundKind = Property(str, lambda self: self._found_kind(), notify=viewChanged)
    foundKinds = Property(list, lambda self: [T("Всё"), T("Треки"), T("Видео"), T("Плейлисты")] if self._view == "search" and self._yt_on() else [], notify=viewChanged)

    @Slot(int)
    def setFoundKind(self, k):
        if k == 3:
            self._keep_query()
            self._visit(dict(kind="found", id="found:" + self.query, title=self.query, sub="", pic="", song=None))
            return
        self._foundFor = (self.query, ("", "songs", "videos")[k])
        self.search(self.query)

    def _show_tracks(self, idxs, header, sub, thumb="", words=None, sects=None):
        yt = self._view == "search" and self._ytClips[0] == self.query and self._yt_on()
        films = set(self._ytClips[1]) if yt else set()
        first = False
        if yt:                                 # видео — своей полкой: после песен или, если ищут явно видео, перед ними
            clips = self._ytClips[1]
            idxs = [i for i in idxs if i not in films]
            k = next((n for n, i in enumerate(idxs) if words and i in words), len(idxs))
            first = self._found_kind() == "" and self._films_first(idxs[:k])
            if self._found_kind() == "songs":
                films = set()
            elif self._found_kind() == "videos":
                idxs, words = list(clips), None
            else:
                idxs = clips[:10] + idxs if first else idxs[:k] + clips[:6] + idxs[k:]
            if not self._busy:
                sub = T("найдено: {0}").format(len(idxs))
        self.track_idxs = idxs
        self._rowPicOf, pics = {}, self._row_pics()
        ci = self.player.cur_idx()
        discs = {self.index.tracks[i].disc_no for i in idxs}
        rows = []
        for n, i in enumerate(idxs):
            t = self.index.tracks[i]
            who = t.artist or t.album_artist
            album = tail = ""
            if self._view == "search":            # имя и альбом — две разные ссылки, год и просмотры — просто текст
                album = library.clean_album_title(t.album) or ""
                tail = " · ".join(str(x) for x in (t.year, ytm.VIEWS.get(t.vid, "") if i in films else "") if x)
            rows.append(dict(idx=i, pic=self._row_pic(i) if pics else "", no=t.track_no or n + 1, title=t.title or "?", artist=who, album=album, tail=tail,
                             dur=fmt_time(t.duration),
                             playing=i == ci, disc=t.disc_no if len(discs) > 1 else 0,
                             words=(words or {}).get(i, ""), sect=sects[n] if sects else T("В словах песни") if words and i in words else T("Видео") if i in films else T("Песни") if first else ""))
        self.tracks.set(rows)
        self._header, self._sub, self._albumThumb = header, sub, thumb
        self.viewChanged.emit()

    # ---------- для QML ----------
    view = Property(str, lambda self: self._view, notify=viewChanged)
    header = Property(str, lambda self: self._header, notify=viewChanged)
    sub = Property(str, lambda self: self._sub, notify=viewChanged)

    def _sub_who(self) -> str:
        """Имя в начале подписи альбома, если по нему можно открыть страницу исполнителя."""
        if self._view != "album":
            return ""
        if self._pageId:
            who = self._page_who()[0]
        else:
            who = self.album[0] if self.album and self._who_page(self.album[0]) else ""
        return who if who and self._sub.startswith(who) else ""

    def _page_who(self) -> tuple[str, str]:
        """(имя, id) исполнителя открытого альбома YouTube; у плейлиста и сборника — пусто."""
        got = self._seen.get(self._pageId) or {}
        if got.get("who") and got.get("who_id"):
            return got["who"], got["who_id"]
        t = next(iter(got.get("tracks") or []), None)          # страница сохранена до того, как имя стало ссылкой
        if t and "who" not in got and (self._pageItem or {}).get("kind") == "album" and t.album_artist and t.artist_id and t.artist.startswith(t.album_artist):
            return t.album_artist, t.artist_id
        return "", ""

    def _who_page(self, name) -> bool:
        """Есть ли у своей музыки такая страница: исполнитель или коллекция."""
        return name in self.index.by_artist or name in self.index.collections.values()

    subWho = Property(str, _sub_who, notify=viewChanged)

    @Slot()
    def openSubWho(self):
        """Нажали на имя в шапке альбома."""
        who = self._sub_who()
        if who and self._pageId:
            self._visit(dict(kind="artist", id=self._page_who()[1], title=who, sub="", pic="", song=None))
        elif who:
            self._open_who(self.index.album_tracks(self.album))

    def _open_who(self, idxs):
        if idxs and self.index.is_yt(idxs[0]):
            self._follow(idxs[0], "artist")
        elif idxs:
            self.showArtist(idxs[0])
    here = Property(bool, lambda self: any(it["playing"] for it in self.tracks.items), notify=hereChanged)      # играет песня с открытой страницы
    albumThumb = Property(str, lambda self: self._albumThumb, notify=viewChanged)
    info = Property(str, lambda self: self._info, notify=viewChanged)
    artistRow = Property(int, lambda self: self._artistRow, notify=viewChanged)
    focusRow = Property(int, lambda self: self._focusRow, notify=viewChanged)
    canBack = Property(bool, lambda self: self._view not in ("grid", "home") or bool(self.editions_of or self.collection),
                       notify=viewChanged)
    loaded = Property(bool, lambda self: self._loaded, notify=viewChanged)
    artistsModel = Property(QObject, lambda self: self.artists, constant=True)
    gridModel = Property(QObject, lambda self: self.grid, constant=True)
    tracksModel = Property(QObject, lambda self: self.tracks, constant=True)

    @Slot(int)
    def selectArtist(self, row):
        if not 0 <= row < len(self.artists.items):
            return
        self._yt = not KIND.FILES
        self._artistRow = row
        self.artist = self.artists.items[row]["name"] or None
        self.collection = self.editions_of = self.album = None
        self.query = ""
        self._ret = []
        self._fromHome, self._fromLib = False, ""
        self._pageNo += 1
        self._fill_grid()

    @Slot(int)
    def openTile(self, row):
        if not 0 <= row < len(self.grid_items):
            return
        self._ret.append(row)
        it = self.grid_items[row]
        if it["kind"] == "collection":
            self.collection = it["key"][1]
            self._fill_grid()
        elif it["kind"] == "editions":
            self.editions_of = it["key"][1]
            self._fill_grid()
        else:
            self._open_album(it["key"], self.grid.items[row]["thumb"])

    def _open_album(self, akey, thumb):
        self.album, self._pageId = akey, ""
        self._fromHome = self._pageOurs = False
        self._yt = not KIND.FILES
        title, year = self.index.album_meta[akey]
        idxs = self.index.album_tracks(akey)
        dur = sum(self.index.tracks[i].duration for i in idxs)
        self._view = "album"
        self._info = album_info([self.index.tracks[i] for i in idxs])
        self._show_tracks(idxs, title, " · ".join(x for x in (akey[0], year, T("{0} тр.").format(len(idxs)),
                                                              T("{0} мин").format(int(dur // 60))) if x), thumb)

    @Slot(int)
    def playTile(self, row):
        """▶ на плитке: играть альбом (стопку — первое издание, коллекцию — всю) сразу."""
        self.player.play_list(self._tile_tracks(row), 0)

    @Slot(int)
    def playTrack(self, row):
        self._keep_query()
        if not 0 <= row < len(self.track_idxs):          # Enter, пока список пуст
            return
        if self._view == "search" and self._yt:       # из поиска YouTube — песня и похожие за ней
            if self.track_idxs[row] in self._ytClips[1]:
                self.player.clip.want = True               # из «Клипов» — сразу с видео
            self.player.play_radio(self.track_idxs[row])
            return
        self.player.play_list(self.track_idxs, row)

    @Slot(int)
    def hover(self, row):
        self.player.hover(self.track_idxs[row] if 0 <= row < len(self.track_idxs) else -1)

    @Slot(int)
    def reveal(self, row):
        """O: показать файл в «Файлах» — песню под мышкой, иначе ту, что играет."""
        p = self.player
        if self._view in ("album", "search") and 0 <= row < len(self.track_idxs):
            i = self.track_idxs[row]
        elif p.order and 0 <= p.opos < len(p.order):
            i = p.order[p.opos]
        else:
            p.showToast(T("наведи на песню или включи её — покажу файл"))
            return
        if self.index.is_yt(i):
            p.showToast(T("эта песня с YouTube — файла в библиотеке нет"))
            return
        path = os.path.abspath(p.tracks[i].path)      # у песен из .cue — сам файл альбома
        if not os.path.exists(path):
            p.showToast(T("файла уже нет: ") + os.path.basename(path))
            return

        def go():       # отдельно: зависший D-Bus не должен вешать плеер
            if WIN:
                subprocess.Popen(f'explorer /select,"{path}"')
                return
            uri = Path(path).as_uri().replace("'", "%27")
            try:
                ok = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                                     "--object-path", "/org/freedesktop/FileManager1",
                                     "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                                    capture_output=True, timeout=5).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            if not ok:
                try:
                    subprocess.Popen(["xdg-open", os.path.dirname(path)], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                except OSError:
                    pass
        threading.Thread(target=go, daemon=True).start()
        p.showToast(T("показываю в «Файлах»: ") + os.path.basename(path))

    def _play_artist(self, how):
        if self._busy or not self._pageItem or self._pageItem["kind"] == "discs":
            return
        self._play_page(dict(kind="playlist", id=self._artistAll.removeprefix("VL")) if self._artistAll else self._pageItem, how)

    @Slot()
    def playAll(self):
        """▶ в шапке: что открыто — то и играть (альбом, исполнителя, найденное)."""
        if self._view == "artist":
            self._play_artist("play")
            return
        if self._view in ("album", "search"):
            self.player.play_list(self.track_idxs, 0)
            return
        idxs = []
        for r in range(len(self.grid_items)):
            it = self.grid_items[r]
            if it["kind"] == "collection":
                idxs += self.index.collection_tracks(it["key"][1])
            elif it["kind"] == "editions":
                idxs += self.index.album_tracks(self.index.editions[it["key"][1]][0])
            else:
                idxs += self.index.album_tracks(it["key"])
        self.player.play_list(idxs, 0)

    @Slot()
    def shuffleSoon(self):
        """Навели на «Перемешать»."""
        if self._view in ("album", "search"):
            self.player.shuffle_soon(self.track_idxs)

    @Slot()
    def shuffle(self):
        """Перемешать: всё открытое; в общей сетке — всю библиотеку без повторов."""
        if self._view == "artist":
            self._play_artist("shuffle")
            return
        if self._view in ("album", "search"):
            idxs = list(self.track_idxs)
        elif self.artist or self.collection or self.editions_of:
            idxs = []
            for it in self.grid_items:
                k = it["key"]
                if it["kind"] == "collection":
                    idxs += self.index.collection_tracks(k[1])
                elif it["kind"] == "editions":
                    idxs += self.index.album_tracks(self.index.editions[k[1]][0])
                else:
                    idxs += self.index.album_tracks(k)
        else:
            self.shuffleAll()
            return
        if idxs:
            self.player.play_list(idxs, random.randrange(len(idxs)), shuffle=True, repeat=True)

    @Slot()
    def shuffleAll(self):
        """Вся библиотека вперемешку: исполнители (и коллекции) разнесены ровно, без полос из одного и того же."""
        groups: dict = {}
        for i in self.index.kept:
            groups.setdefault(self.index.group_of.get(i) or self.index.tracks[i].artist, []).append(i)
        spots = []
        for g in groups.values():
            random.shuffle(g)
            off = random.random()
            spots += [((k + off + random.uniform(-0.3, 0.3)) / len(g) % 1.0, i) for k, i in enumerate(g)]
        if not spots:
            return
        spots.sort()
        k = random.randrange(len(spots))
        order = [i for _, i in spots[k:] + spots[:k]]
        self.player.play_list(order, 0, repeat=True, keep=False)
        self.player.showToast(T("вся библиотека вперемешку — {0}").format(len(order)))

    # ---------- что искали раньше ----------
    HIST_KEEP, HIST_SHOW = 40, 8

    def _hist_file(self):
        from .backend import QT_CONFIG
        return QT_CONFIG.with_name("search.json")

    def _askedAll(self) -> list[str]:
        if self._askedList is None:
            try:
                self._askedList = [x for x in json.loads(self._hist_file().read_text()) if isinstance(x, str)][:self.HIST_KEEP]
            except (OSError, ValueError, TypeError):
                self._askedList = []
        return self._askedList

    def _asked_save(self, rows):
        self._askedList = rows[:self.HIST_KEEP]
        f = self._hist_file()
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.touch(mode=0o600)
            tmp.write_text(json.dumps(self._askedList, ensure_ascii=False))
            tmp.replace(f)
        except OSError as e:
            print("nota: история поиска:", e)

    @Slot(str)
    def keepSearch(self, q):
        """Запомнить запрос: нажали Enter, ушли к найденному или включили его. Недописанное не копим."""
        q = " ".join(q.split())
        if len(q) >= 2 and len(q) <= 100 and "://" not in q and self._askedAll()[:1] != [q]:
            self._asked_save([q] + [x for x in self._askedAll() if x.casefold() != q.casefold()])

    def _keep_query(self):
        if self._view == "search":
            self.keepSearch(self.query)

    @Slot(str)
    def showAsked(self, typed):
        """Список под поиском: пусто — последние, начали писать — подходящие."""
        t = " ".join(typed.split()).casefold()
        rows = [dict(q=x) for x in self._askedAll() if t in x.casefold() and x.casefold() != t][:self.HIST_SHOW]
        if rows != self.askedRows.items:
            self.askedRows.set(rows)

    @Slot(int)
    def dropAsked(self, row):
        if 0 <= row < len(self.askedRows.items):
            q = self.askedRows.items[row]["q"]
            self._asked_save([x for x in self._askedAll() if x != q])
            self.askedRows.drop(row)

    @Slot()
    def clearAsked(self):
        self._asked_save([])
        self.askedRows.set([])

    @Slot(str)
    def search(self, q):
        self.query = q.strip()
        if not self.query:
            if self._view == "search":
                self._back_from_search()
            return
        if self._yt and KIND.FILES:
            self._search_yt()
            return
        if not KIND.FILES and self._remote[0] != self.query and not self._remote_asked(self.query):
            self._busy = True
            self._ask.start()
        idxs = self.index.search(self.query)
        if not KIND.FILES and self._remote[0] == self.query:       # сначала ответ YT Music, потом своё, чего там нет
            idxs = self._remote[1] + [i for i in idxs if i not in set(self._remote[1])]
        card = self._find_card(self.query, False)
        heard = ""
        have, words = set(idxs), {}
        seen = {(norm(self.index.tracks[i].artist), sound(self.index.tracks[i].title)) for i in idxs}
        for i, row in sorted(self.words.find(self.query), key=lambda x: library.sort_key(self.index.tracks[x[0]])):
            t = self.index.tracks[i]
            k = (norm(t.artist), sound(t.title))
            if i in have or k in seen:             # та же песня с другого издания — один раз
                continue
            seen.add(k)
            words[i] = row
            if len(words) >= LyricFind.CAP:
                break
        if not idxs and not card and not words:                  # ничего нет — попробовать на слух
            card = self._find_card(self.query, True)
            if card:
                idxs = self._card_tracks(card)[:400]
                heard = T("похоже на это  ·  ")
        if self._view != "search":
            self._was = self._view             # откуда искали — туда и вернуться
        self._view = "search"
        self._set_card(card if KIND.FILES else self._yt_best() or card)
        sub = T("ищу в YouTube Music…") if self._busy and not KIND.FILES else heard + T("найдено: {0}").format(len(idxs)) + (T(" (первые 400)") if len(idxs) >= 400 else "")
        if words:
            sub += T("  ·  в словах песен: {0}").format(len(words)) + ("+" if len(words) >= LyricFind.CAP else "")
        self._show_tracks(idxs + list(words), T("Поиск: {0}").format(self.query), sub, words=words)

    def _search_yt(self):
        if self._remote[0] != self.query and not self._remote_asked(self.query):
            self._busy = True
            self._ask.start()
        idxs = self._remote[1] if self._remote[0] == self.query else []
        if self._view != "search":
            self._was = self._view
        self._view = "search"
        self._set_card(self._yt_best())
        self._show_tracks(idxs, T("Поиск: {0}").format(self.query), T("ищу в YouTube Music…") if self._busy else T("найдено: {0}").format(len(idxs)))

    def _remote_asked(self, q) -> bool:
        """Этот запрос уже ждёт ответа (поиск перерисовывают и по другим поводам)."""
        if getattr(self, "_asked", None) == q and self._busy:
            return True
        self._asked = q
        return False

    def _back_from_search(self):
        self._busy = False
        self.query = ""
        if self._yt if KIND.FILES else not self.album and (self._fromHome or self._was == "home"):
            self.goHome()
        elif self.album:
            th = self._albumThumb
            self._open_album(self.album, th)
        else:
            self._fill_grid(self._focusRow)

    @Slot(result=bool)
    def back(self):
        if self._view == "search":
            self._back_from_search()
            return True
        if self._view == "artist" or (self._view == "album" and self._fromHome):
            self._return()
            return True
        ret = self._ret.pop() if self._ret else 0
        if self._view == "album":
            self.album = None
            self._fill_grid(ret)
            return True
        if self._fromLib == "artist" and self.artist and not self.collection and not self.editions_of:      # пришли из «Часто слушаю»
            self._fromLib = ""
            self._return()
            return True
        if self._fromLib not in ("", "artist") and (self.collection or self.editions_of) and not (self._fromLib == "collection" and self.editions_of):
            self._fromLib = ""
            self._return()
            return True
        if self.editions_of:
            self.editions_of = None
            self._fill_grid(ret)
            return True
        if self.collection:
            self.collection = None
            self._fill_grid(ret)
            return True
        return False

    @Slot()
    def showArtist(self, i=None):
        """Страница исполнителя песни, которая играет (у песни из коллекции — страница коллекции)."""
        i = self.player.cur_idx() if i is None else i
        if i is None:
            return
        if KIND.FILES and self.index.is_yt(i):
            self._follow(i, "artist")
            return
        by = self.index.by_artist
        name = next((a for a, idxs in by.items() if i in idxs), None)
        if name is None:                     # повтор (та же песня с сингла) в списках не числится, а исполнитель есть
            tr = self.index.tracks[i]
            low = {a.casefold(): a for a in by}
            name = next((low[x.casefold()] for x in (self.index.group_of.get(i), tr.album_artist, tr.artist)
                         if x and x.casefold() in low), None)
        if name is not None:
            row = next((r for r, it in enumerate(self.artists.items) if it["name"] == name), None)
            if row is not None:
                self.selectArtist(row)
                return
        coll = self.index.group_of.get(i)
        if coll and any(it["kind"] == "collection" and it["key"][1] == coll for it in self.index.grid(None, None, None, None)):
            self.selectArtist(0)
            self._ret = [0]
            self.collection = coll
            self._fill_grid()
            return
        self.player.showToast(T("этого исполнителя нет в библиотеке"))

    @Slot()
    def showCurrent(self, i=None):
        """К альбому, который играет."""
        i = self.player.cur_idx() if i is None else i
        if KIND.FILES and self.index.is_yt(i):
            self._follow(i, "album")
            return
        ak = self.index.album_of(i)
        if ak is None or ak not in self.index.albums:
            return
        self.query = ""
        self.editions_of = self.collection = None
        self._ret = []
        it = dict(akey=ak, cdir=self.index.adir(self.index.tracks[self.index.albums[ak][0]]))
        self._open_album(ak, self._thumb_url(it))
