"""Мост между QML и частями консольной nota (библиотека, тексты, обложки, разбор, фоны)."""
from __future__ import annotations

import bisect
import hashlib
import io
import json
import math
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

sys.setswitchinterval(0.001)      # фоновые потоки отдают Питон окну за 1 мс, а не за 5 — меньше рывков
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QObject, Property, QStandardPaths, Qt, Signal, Slot, QTimer
from PySide6.QtGui import QFontDatabase, QImage, QImageReader
from PySide6.QtQuick import QQuickImageProvider

from ..clip import Clip
from .. import ai, icons, library, lyrics as lyr, manual, musicinfo, words as wordtime, ytm
from .. import instruments as ins
from ..spectrum import RATE, Spectrum
from . import session
from .shared import Shared
from .mpv import Mpv
from .items import canvas_image
from .index import Index, make as make_index
from .. import kind as KIND
from ..kind import CONFIG as CONF_DIR, MODES, NAME
from .. import i18n
from ..i18n import T
from .. import earsetup, report

CONFIG = CONF_DIR / "config.json"
QT_CONFIG = CONFIG.with_name("qt.json")     # своё: чтобы не мешать консольной nota
MUSIC = QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or "~/Music"      # «Музыка» на языке системы
DEFAULTS = {"roots": [MUSIC, "~/Диск/Музыка"], "skip": ["voice_messages", "video_files", "round_video_messages"], "volume": 70, "qt_view": "spectrum",
            "lyrics_online": True, "covers_online": True}
SWAP_OWN = 0.5        # как часто обложка меняется переходом своего жанра (огонь у метала и т. д.)
VIEWS = ["scene", "spectrum", "viz", "wave", "off"]
WAVES = [T("лепестки"), T("пучок"), T("три линии")]
SCENE_NAMES = {"fire": T("огонь"), "winter": T("зимний лес"), "ambient": T("волны"), "mc": "Minecraft"}
VIEW_NAMES = {"scene": T("фон по жанру"), "spectrum": T("спектр"), "viz": T("визуализатор (V — следующий эффект)"),
              "wave": T("обложка и волна (V — другая)"), "off": T("ничего")}
PREFETCH = 2
TOCHNEE = Path(__file__).resolve().parents[2] / "tools" / "tochnee.sh"  # время слов точнее (w2v-bert), есть только с моделью
LYRSYNC = Path(__file__).resolve().parents[2] / "tools" / "align.sh"   # время строк для текста без таймингов
TAP_LAG = 0.12   # палец отстаёт от уха
LEAD = 0.35   # строка начинает въезжать раньше: анимация ~0,4 с кончается как раз к голосу


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


_strs = lambda v: [x for x in v if isinstance(x, str)] if isinstance(v, list) else None
# настройка → проверенное значение или None (тогда обычное): испорченный файл не должен мешать ноте открыться
CFG_CHECK = dict(volume=lambda v: min(130.0, max(0.0, float(v))) if _num(v) else None, qt_spin=lambda v: int(v) if isinstance(v, bool) or _num(v) else None,
                 qt_view=lambda v: v if isinstance(v, str) else None, look=lambda v: v if isinstance(v, dict) else None,
                 scenes_off=_strs, roots=_strs, skip=_strs, hide=_strs,
                 scenes=lambda v: {k: x for k, x in v.items() if isinstance(x, str)} if isinstance(v, dict) else None,
                 lyrics_offsets=lambda v: {k: x for k, x in v.items() if _num(x)} if isinstance(v, dict) else None)


def read_cfg(base: dict) -> dict:
    """Настройки из файлов поверх обычных; негодные значения пропускаются."""
    cfg = dict(base)
    for f in (CONFIG, QT_CONFIG):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError, RecursionError):
            continue
        for k, v in d.items() if isinstance(d, dict) else ():
            good = CFG_CHECK[k](v) if k in CFG_CHECK else v
            if good is None:
                print("nota: негодная настройка пропущена:", k, repr(v)[:60])
            else:
                cfg[k] = good
    return cfg


def cover_accent(img) -> str:
    """Главный «живой» цвет обложки: частый и не серый (как в консольной nota)."""
    import colorsys
    small = img.convert("RGB").resize((48, 48))
    pal = small.quantize(8).convert("RGB").getcolors(48 * 48) or []
    best, score = (0x2c, 0x8c, 0x98), -1
    for cnt, (r, g, b) in pal:
        hh, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        sc = cnt * (0.15 + sat) * (1 if 0.12 < l < 0.85 else 0.2)
        if sc > score:
            best, score = (r, g, b), sc
    hh, l, sat = colorsys.rgb_to_hls(*(c / 255 for c in best))
    r, g, b = colorsys.hls_to_rgb(hh, max(l, 0.5), min(sat * 1.2, 1))
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def mix(c1: str, c2: str, f: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(a, b))


def cover_backdrop(img, accent: str) -> QImage:
    """Размытая обложка для фона окна. Считается один раз на песню (в потоке), видеокарту не грузит."""
    from PIL import Image, ImageEnhance, ImageFilter
    Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
    img = img.convert("RGB")
    w, h = img.size
    ch = min(h, w * 10 // 16)
    img = img.crop((0, (h - ch) // 2, w, (h - ch) // 2 + ch)).resize((64, 40), Image.LANCZOS)
    img = ImageEnhance.Color(img.filter(ImageFilter.GaussianBlur(8))).enhance(1.25)
    a = np.asarray(img, dtype=np.float32)
    tint = np.array([int(accent[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32) / 5.5
    a = a * 0.5 + tint * 0.5
    luma = float((a @ np.array([0.3, 0.59, 0.11], dtype=np.float32)).mean())
    a *= min(1.0, 72 / max(luma, 1))          # светлая обложка: белый текст должен читаться
    big = np.stack([np.asarray(Image.fromarray(a[:, :, k]).resize((960, 600), Image.BICUBIC)) for k in range(3)], axis=2)
    big = big * np.linspace(0.8, 0.46, 600, dtype=np.float32)[:, None, None]
    big += np.random.default_rng(1).uniform(-0.9, 0.9, (600, 960, 1))    # без полос на плавных переходах
    out = np.ascontiguousarray(np.clip(big + 0.5, 0, 255).astype(np.uint8))
    return QImage(out.data, 960, 600, 960 * 3, QImage.Format_RGB888).copy()


WAVE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "wave"
WAVE_N = 400
COVER_DIR = WAVE_DIR.with_name("cover-1600")      # ужатые большие обложки


def wave_peaks(pcm, whole=0) -> list[float]:
    """Громкость песни, WAVE_N кусочков 0..1. whole — сколько в песне отсчётов, если звук пришёл не весь."""
    m = max(whole, len(pcm)) // WAVE_N
    if m < 10:
        return []
    rms = np.array([np.sqrt(np.mean(pcm[i * m:(i + 1) * m].astype(np.float32) ** 2)) if len(pcm) >= (i + 1) * m else 0 for i in range(WAVE_N)])
    top = float(rms.max())
    return [round(float(x), 3) for x in (rms / top) ** 1.3] if top > 0 else []


class CoverProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.Image)
        self.imgs = {}               # последние обложки: старая нужна, пока идёт переход
        self.back = QImage()

    def put(self, key, img):
        self.imgs.pop(key, None)
        self.imgs[key] = img
        while len(self.imgs) > 3:
            self.imgs.pop(next(iter(self.imgs)))

    def requestImage(self, id, size, requested):
        if id.startswith("back"):
            return self.back
        img, w = self.imgs.get(id, QImage()), requested.width()
        # маленькую ужать тут, а не отдавать видеокарте 1600 точек: было рвано и долго
        return img.scaledToWidth(w, Qt.SmoothTransformation) if 0 < w < img.width() * 0.6 else img


def prop(typ, name, notify):
    """Свойство только для чтения, значение в self._<name>."""
    return Property(typ, lambda self: getattr(self, "_" + name), notify=notify)


# свой вид: accent, bg, sung — "#rrggbb" или "" (от обложки); corner — во сколько раз круглее углы; back — яркость размытой обложки;
# side — темнота левой колонки; tile — ширина плитки; strip — wave / line; font, words — шрифт ноты и слов; wsize — размер слов; align — left / center
# skin — new («живой»: фон плывёт, пластинка из конверта) / old (прежний); media — vinyl / cd: что крутится в новом
# cor_* — своё скругление части (обложки, кнопки, карточки и строки, окно и окошки); -1 — как общая (corner)
LOOK = dict(cor_cover=-1.0, cor_btn=-1.0, cor_card=-1.0, cor_win=-1.0, accent="", bg="", sung="", corner=1.0, back=1.0, side=0.22, tile=210.0, strip="wave", font="Noto Sans", words="Inter", wsize=1.0, align="left", glow="bright", skin="new", media="vinyl", disc="out")
LOOK_PARTS = ("cor_cover", "cor_btn", "cor_card", "cor_win")
LOOK_RANGE = dict(corner=(0, 2), cor_cover=(0, 2), cor_btn=(0, 2), cor_card=(0, 2), cor_win=(0, 2), back=(0, 1), side=(0, 0.7), tile=(140, 380), wsize=(0.6, 1.5))
LOOK_FONTS = ["Noto Sans", "Inter", "Montserrat", "Nunito", "Comfortaa", "PT Serif", "Playfair Display", "Commissioner", "Oswald", "Unbounded", "Caveat", "JetBrains Mono"]


def look_fonts() -> list[str]:
    """Из списка — только те, что стоят на этом компе (два обычных — всегда)."""
    have = {f.split(" [")[0] for f in QFontDatabase.families()}
    return [f for f in LOOK_FONTS if f in have or f in (LOOK["font"], LOOK["words"])]


def look_value(key, v):
    """Проверенное значение настройки вида или None."""
    if key in ("accent", "bg", "sung"):
        return v if isinstance(v, str) and (v == "" or re.fullmatch("#[0-9a-f]{6}", v)) else None
    if key in LOOK_RANGE:
        lo, hi = LOOK_RANGE[key]
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        if ok and key in LOOK_PARTS and v == -1:
            return -1.0
        return round(min(hi, max(lo, float(v))), 3) if ok else None
    if key in ("font", "words"):
        return v if v in look_fonts() else None
    return v if (key, v) in (("strip", "wave"), ("strip", "line"), ("align", "left"), ("align", "center"), ("glow", "off"), ("glow", "soft"), ("glow", "bright"), ("skin", "new"), ("skin", "old"), ("media", "vinyl"), ("media", "cd"), ("disc", "out"), ("disc", "in")) else None


class Player(QObject):
    trackChanged = Signal()
    lookChanged = Signal()
    _radioReady = Signal(int, object)
    libraryChanged = Signal()             # сыграла песня с YouTube
    coverChanged = Signal()
    lyricsChanged = Signal()
    lyrModeChanged = Signal()
    earChanged = Signal()
    _earMoved = Signal()
    lineChanged = Signal()
    tick = Signal()
    infoChanged = Signal()
    viewChanged = Signal()
    statusChanged = Signal()

    # сигналы из фоновых потоков (Qt сам доставит их в главный)
    _coverReady = Signal(int, object)
    _lyricsReady = Signal(int, object)
    _albumKnown = Signal(str, object)
    _toastLater = Signal(int, str)
    queueChanged = Signal()
    _libraryReady = Signal(object)
    libraryLoaded = Signal()
    musicChanged = Signal()
    musicTurning = Signal()              # вид ноты сейчас сменится
    musicTurned = Signal(bool)           # сменился; True — и библиотека уже готова
    _turnRead = Signal(int, object)
    coverData = Signal(int, object)
    seeked = Signal()
    volumeChanged = Signal()
    pausedChanged = Signal()
    _filesReady = Signal(object, str)
    pageChanged = Signal()
    _instrDone = Signal(str)
    waveChanged = Signal()
    _waveReady = Signal(int, object)

    def __init__(self, files: list[str], cover_provider: CoverProvider, resume: dict | None = None):
        super().__init__()
        self.cfg = read_cfg(DEFAULTS)
        self.covers = cover_provider
        self.tracks: list[library.Track] = []
        self.order: list[int] = []
        self.mine: list[bool] = []    # для каждого места в order: добавлено руками (играет раньше остатка альбома)
        self.opos = -1
        self._resume, self._resumeExtra = resume, []      # прошлый сеанс (session.py)
        self._waiting = None          # (videoId, секунда): песня с YouTube ещё качается
        self._fails = 0               # сколько песен подряд не загрузилось
        self.radio = False            # очередь дополняется сама похожими песнями
        self._radioFor = ""           # для какой песни похожие уже попросили
        self._listed: list = []       # список, который включили, в его порядке
        self._base: list = []         # порядок до перемешивания; пусто — не перемешано
        self.auto: set = set()        # песни, которые добавило автовоспроизведение
        self.yt_played = 0
        self._startAt = self._loadAt = 0.0
        self._live = ""               # адрес, с которого играет ещё не докачанная песня
        self._seen = 0.0              # докуда доиграли: место, с которого продолжить после обрыва
        self._torn = ("", -9.0)       # (videoId, секунда) прошлого обрыва
        self._pressed = None          # когда нажали: в журнал пишется, через сколько пошёл звук
        self.gen = 0
        self.repeat_all = self.repeat_one = False
        self._repKeep = False         # «повторять всё» включили кнопкой — и для следующего списка
        self._moods, self._mood = [], ""      # каких похожих можно попросить и каких попросили
        self.hated: set = set()       # «не нравится» — в похожие не ставить
        self.index = make_index(self.cfg)
        self._lucky = None             # песня, с которой начнётся «перемешать» (shuffle_soon)
        self._icon = self.cfg.get("icon") if self.cfg.get("icon") in icons.KINDS else "classic"
        self._iconPics, self._iconLock, self._iconAsked = {}, threading.Lock(), self._icon == "classic"
        self._iconsReady.connect(self._on_icons)
        self._remapLater = QTimer(self, singleShot=True, interval=7000)
        self._remapLater.timeout.connect(self._remap)
        if self._icon != "classic":            # тему могли сменить, а установщик — вернуть ярлык
            QTimer.singleShot(1500, self, lambda: self._icons_go(self._icon))
        self.tracks = self.index.tracks
        self._page = "library"
        self._loaded = self._libRead = False
        self._pending: list = []

        self._title = self._artist = self._album = self._meta = ""
        self._coverUrl = ""
        self._backUrl = ""           # размытая обложка — фон библиотеки
        self._wave: list[float] = []  # волна песни для полосы перемотки
        self._accent = "#2c8c98"
        self._bg = "#0c0c12"
        self._own = (self._accent, self._bg, "")      # цвет, фон и картинка от обложки
        saved = self.cfg.get("look")                   # свой вид, см. LOOK
        saved = saved if isinstance(saved, dict) else {}
        if saved.get("square") and "corner" not in saved:      # из прежней версии
            saved = dict(saved, corner=0)
        self._look = dict(LOOK)
        for k, v in saved.items():
            if (v := look_value(k, v)) is not None:
                self._look[k] = v
        self._lookTimer = QTimer(self, singleShot=True, interval=500)      # ползунок тянут — на диск один раз
        self._lookTimer.timeout.connect(lambda: self._save({"look": self._look}))
        self._lines: list[str] = []
        self._synced = False
        self._lyrState = "none"   # loading / none / instrumental / ok
        self._line = -1
        self._sung = 0
        self._position = self._duration = 0.0
        self._paused = True
        self._ended = False          # список/альбом доигран до конца
        self._endText = ""
        self._volume = float(self.cfg.get("volume", 70))
        self._bpm = 0.0
        self._phase = 0.0
        self._keyName = ""
        self._upNext = ""
        self._upNextLevel = 0.0
        self._view = self.cfg.get("qt_view", "scene") if self.cfg.get("qt_view") in VIEWS else "scene"
        self._waveKind, self._waveRnd = self._new_wave(-1)     # волна: вид и характер, у каждой песни свои
        self._wavePrev = (self._waveKind, self._waveRnd)
        self._hasScene = False
        # выключенные фоны по жанру (F): fire / winter / ambient / mc
        self._scenesOff = [k for k in (self.cfg.get("scenes_off") or []) if k in SCENE_NAMES]
        self._sceneKind = ""
        try:                                                      # «обложка и волна», R по кругу: 0 стоит, 1 коробка, 2 диск
            self._spinMode = int(self.cfg.get("qt_spin", 0)) % 3  # раньше тут было да/нет
        except (TypeError, ValueError):
            self._spinMode = 0
        self._discZen = bool(self.cfg.get("qt_disc_zen", False))  # обычный zen: диск вместо обложки (тоже R)
        lyr.better = self.canBetter and self.cfg.get("words_better") is True
        self._letters = bool(self.cfg.get("lyr_letters", True))   # подсветка: буквы (True) или вся строка (K)
        self._tap = False              # разметка руками (T): пробел на начале каждой строки
        self._tapTimes = []
        self._syncProc = None          # tools/align.sh для текущей песни
        self._syncTried = set()        # за сеанс: не пробовать одну песню по кругу
        self._earProc = None           # nota/ear.py: разбор на процессоре, при смене песни досчитывает до конца
        self._earLock = threading.Lock()
        self._ear = earsetup.Setup(self._earMoved.emit)
        self._shared = Shared(self)
        self._earMoved.connect(self._ear_moved)
        self._sceneOn = True
        self._status = T("загружаю…")
        self._toast = ""
        self.lyrics = None
        self.vocals = None

        self.mpv = Mpv(self._volume)
        self.mpv.event.connect(self._mpv_event)
        self.spec = Spectrum()
        self.scene = ins.Scene()
        self.analyzer = ins.Analyzer()
        self.fetch = ytm.Fetcher(self.cfg.get("yt_keep", True) is not False)
        self._clip = Clip(self)
        self.fetch.began.connect(self._on_began)
        self.fetch.ready.connect(self._on_audio)
        self.fetch.failed.connect(self._on_audio_fail)
        self._radioReady.connect(self._on_radio)
        self._slow = QTimer(self, singleShot=True, interval=900)      # быстрая загрузка — без надписи
        self._slow.timeout.connect(lambda: self.showToast(T("загружаю…")) if self._waiting or (self._live and self._pressed) or self.mpv.props.get("paused-for-cache") else None)
        self._hoverT = QTimer(self, singleShot=True, interval=80)      # задержались мышью на песне — взять ссылку заранее
        self._hoverT.timeout.connect(self._hovered)
        self._hoverI, self._hoverLast = "", 0.0
        self._aheadT = QTimer(self, singleShot=True, interval=900)      # песни на экране — ссылки по одной, не спеша
        self._aheadT.timeout.connect(self._ahead_one)
        self._aheadQ, self._aheadWas = [], {}
        self.analyzer.on_done = lambda uid: self._instrDone.emit(uid)
        self.scene_item = None
        self.spec_item = None
        self._coverMem, self._coverLock = {}, threading.Lock()      # последние готовые обложки
        self.soft_item = None        # волна сквозь обложку в zen
        self._last_soft = 0.0
        self._last_soft_spec = 0.0
        # визуализатор (шейдеры): 16 полос спектра, бас/середина/верха, своё время (бежит быстрее под громкую музыку)
        self._vizBands = [0.0] * 16
        self._vizSm = np.zeros(16)
        self._vizBass = self._vizMid = self._vizTreb = 0.0
        self._vizTime = 0.0
        self._vizSum = [0.0, 0.0, 0.0]   # накопленные бас/середина/верх за всё время эффекта
        # визуализатор = основа (свой эффект или обложка) + иногда фильтр поверх (эффект из коллекции)
        self._vizBase, self._vizFilt = 0, -1
        self._vizPrev = (0, -1)
        self._vizOff = {str(x) for x in self.cfg.get("viz_off") or []}      # эффекты, которые не показывать: имена файлов
        if self.VIZ_BASE[0]["file"] in self._vizOff: self._vizBase = self._viz_pick(self.VIZ_BASE, 0)
        self._vizFull = bool(self.cfg.get("qt_viz_full", False))   # только визуализатор: обложка и текст спрятаны
        self._vizLast = time.monotonic()

        self._coverReady.connect(self._on_cover)
        self._waveReady.connect(self._on_wave)
        self._toastLater.connect(lambda gen, s: self.showToast(s) if gen == self.gen else None)
        self._lyricsReady.connect(self._on_lyrics)
        self._albumKnown.connect(self._on_album)
        self._noAlbum: set = set()    # спрашивали: альбома нет (клип, чьё-то видео)
        self._libraryReady.connect(self._on_library)
        self._instrDone.connect(self._on_instr)
        self._filesReady.connect(self._on_files)
        self._turnRead.connect(self._on_turn_read)
        self._turnNo, self._turnWant = 0, ""

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._frame)
        self.timer.start()
        self._last_scene = 0.0

        threading.Thread(target=self._load, args=(files,), daemon=True).start()

    # ---------------- очередь ----------------
    def _read_paths(self, files) -> list:
        """Файлы и папки → песни (папки целиком, .cue раскрываются)."""
        if not KIND.FILES:
            return []
        paths = []
        for f in files:
            f = os.path.abspath(os.path.expanduser(f))
            if os.path.isdir(f):
                paths += [(p, f) for p in sorted(library.find_files([f], self.cfg["skip"]), key=library.natural)]
            elif os.path.splitext(f)[1].lower() in library.AUDIO_EXT:
                paths.append((f, os.path.dirname(f)))
        out = [t for p, r in paths if (t := library.read_track(p, r))]
        for t in out:
            t.title = library.clean_title(t.title)
        return library.expand_cue(out)

    def _load(self, files):
        self.index.load()
        if self._resume and not files:          # в очереди были файлы не из библиотеки — прочитать их снова
            lost = {u for u in self._resume["order"] if u not in (self.index._new or self.index).path_idx and not u.startswith("yt:")}
            paths = {u if os.path.exists(u) else u.rpartition("#")[0] for u in lost}
            self._resumeExtra = [t for t in self._read_paths(sorted(x for x in paths if x and os.path.exists(x))) if t.uid in lost]
        self._libraryReady.emit(self._read_paths(files) if files else [])

    def open_files(self, paths, mode="play"):
        """Открыть файлы (из «Файлов», второго запуска, MPRIS OpenUri): play — играть, queue — в очередь."""
        threading.Thread(target=lambda: self._filesReady.emit(self._read_paths(paths), mode), daemon=True).start()

    def _on_files(self, tracks, mode):
        if not tracks:
            return
        if not self._loaded:
            self._pending.append((tracks, mode))
            return
        idxs = self.index.add_files(tracks)
        if mode == "queue" and self.order:
            self.enqueue(idxs)
        else:
            self.play_list(idxs, 0)
            self.setPage("zen")

    def _restore(self):
        """Прошлая очередь, песня и секунда — на паузе, само не заиграет."""
        self.index.add_files(self._resumeExtra)
        got = session.fit(self._resume, self.index.path_idx.get)
        if got:
            self.order, self.mine, opos, pos = got
            self.repeat_all, self.repeat_one = bool(self._resume.get("repeat")), bool(self._resume.get("one"))
            self.radio = bool(self._resume.get("radio")) and self.autoplay
            self.auto = {i for u in self._resume.get("auto") or [] if (i := self.index.path_idx.get(u)) is not None}
            self.play_at(opos, at=pos, paused=os.environ.pop("NOTA_PLAY", "0") != "1")

    def place(self) -> float:
        """Секунда для сеанса; пока mpv не открыл песню — та, с которой её просили начать."""
        if self._ended:
            return 0.0
        return self.rel_pos() if self.mpv.props.get("time-pos") is not None and time.monotonic() - self._loadAt > 1 else self._startAt

    def _on_library(self, extra):
        self.index.adopt()
        self.tracks = self.index.tracks
        self._loaded = True
        self.index.add_files(session.read_yt())
        self.libraryLoaded.emit()
        if self._resume and not extra and not self.order and not any(m == "play" for _, m in self._pending):
            self._restore()
        for tracks, mode in self._pending:
            self._on_files(tracks, mode)
        self._pending = []
        if extra:
            self.play_list(self.index.add_files(extra), 0)
            self.setPage("zen")
        self._libRead = True
        if self._turnWant:
            want, self._turnWant = self._turnWant, ""
            self._turn(want)
            self.musicChanged.emit()
        self._set("status", T("{0} треков, {1} исполнителей").format(len(self.index.kept), len(self.index.by_artist)))

    def play_list(self, idxs: list[int], start: int = 0, shuffle=False, repeat=False, keep=True):
        """Играть эти песни (номера в index.tracks), начиная со start."""
        if not idxs:
            return
        idxs = list(idxs)
        self._base = list(idxs) if shuffle else []
        self._listed = list(idxs)
        if shuffle:
            if self._lucky in idxs:                 # её уже начали грузить, пока мышь вели к кнопке
                start = idxs.index(self._lucky)
            self._lucky = None
            first = idxs.pop(start)
            random.shuffle(idxs)
            idxs.insert(0, first)
            start = 0
        keep = [i for i, m in self.upcoming() if m] if keep else []     # добавленное руками не теряется, когда включают другой альбом
        self.order = idxs[:start + 1] + keep + idxs[start + 1:]
        self.mine = [False] * (start + 1) + [True] * len(keep) + [False] * (len(idxs) - start - 1)
        self.repeat_all = repeat or self._repKeep
        self.radio, self._radioFor = self.autoplay, ""        # альбом кончится — дальше похожие, как в YT Music
        self.auto = set()
        self.play_at(start)
        gen = self.gen
        QTimer.singleShot(50, self, lambda: gen == self.gen != self._moodGen and self._set_moods([], ""))      # похожие могли прийти раньше

    def shuffle_soon(self, idxs):
        """Навели на «Перемешать»: выбрать первую песню и начать её грузить — нажмут, а она уже тут."""
        idxs = [i for i in idxs if self.index.is_yt(i)]
        if not idxs or self._waiting or self._lucky in idxs:
            return
        self._lucky = random.choice(idxs)
        self.fetch.want(list(dict.fromkeys([*self.fetch.wanted[:2], self.tracks[self._lucky].vid])))

    def upcoming(self) -> list[tuple[int, bool]]:
        """Что играет дальше: (номер песни, добавлена ли руками)."""
        return list(zip(self.order[self.opos + 1:], self.mine[self.opos + 1:])) if self.opos >= 0 else []

    def _set_upcoming(self, rows):
        self.order[self.opos + 1:] = [i for i, _ in rows]
        self.mine[self.opos + 1:] = [m for _, m in rows]
        self._plan()
        self.queueChanged.emit()

    def enqueue(self, idxs: list[int], first=False):
        """first — играть сразу после этой песни; иначе — после всего, что уже добавлено руками."""
        idxs = list(idxs)
        if not idxs:
            return
        if self.opos < 0 or not self.order:
            self.play_list(idxs, 0)
            return
        rows = self.upcoming()
        at = 0 if first else max((k + 1 for k, (_, m) in enumerate(rows) if m), default=0)
        rows[at:at] = [(i, True) for i in idxs]
        self._set_upcoming(rows)
        name = self.tracks[idxs[0]].title if len(idxs) == 1 else T("песен: {0}").format(len(idxs))
        self.showToast((T("следующей — ") if first else T("в очередь — ")) + name)
        if self._ended:                        # всё уже доиграло — сразу и включить
            self.play_at(self.opos + 1)

    @Slot(int)
    def queuePlay(self, n):
        """Клик по n-й песне очереди. Перепрыгнули через добавленные руками — они сыграют после неё."""
        rows = self.upcoming()
        if not 0 <= n < len(rows):
            return
        if not rows[n][1]:
            skipped = [r for r in rows[:n] if r[1]]
            rows = [r for r in rows[:n] if not r[1]] + [rows[n]] + skipped + rows[n + 1:]
            n -= len(skipped)
            self.order[self.opos + 1:] = [i for i, _ in rows]
            self.mine[self.opos + 1:] = [m for _, m in rows]
        self.play_at(self.opos + 1 + n)

    @Slot(int)
    def queueRemove(self, n):
        rows = self.upcoming()
        if 0 <= n < len(rows):
            del rows[n]
            self._set_upcoming(rows)

    @Slot(int, int)
    def queueMove(self, a, b):
        """Песню с места a поставить перед местом b (b = длина — в самый конец)."""
        rows = self.upcoming()
        if not (0 <= a < len(rows) and 0 <= b <= len(rows)) or b in (a, a + 1):
            return
        r = rows.pop(a)
        b -= b > a
        near = rows[b - 1] if b > 0 else rows[0]
        rows.insert(b, (r[0], near[1]))        # куда положили, той части и принадлежит
        self._set_upcoming(rows)

    shuffled = Property(bool, lambda self: bool(self._base), notify=queueChanged)

    def fill(self, whole: list[int]):
        """Плейлист дочитался, а играть его начали с первой сотни — остальное в очередь."""
        n = len(self._listed)
        if self.opos < 0 or n < 50 or n >= len(whole) or whole[:n] != self._listed:
            return
        more, self._listed = whole[n:], list(whole)
        rows = self.upcoming()
        mine, auto = [r for r in rows if r[1]], [r for r in rows if not r[1] and r[0] in self.auto]
        own = [i for i, m in rows if not m and i not in self.auto] + more
        if self._base:
            self._base += more
            random.shuffle(own)
        self._set_upcoming(mine + [(i, False) for i in own] + auto)

    @Slot()
    def toggleShuffle(self):
        """Перемешать то, что играет (альбом, плейлист), не прерывая песню; ещё раз — вернуть порядок. Добавленное руками остаётся первым."""
        if self.opos < 0 or not self.order:
            return
        cur, rows = self.order[self.opos], self.upcoming()
        mine = [i for i, m in rows if m]
        if self._base:
            have, own = set(self.order), set(mine)
            base = [i for i in self._base if i in have and i not in own]
            k = base.index(cur) if cur in base else -1
            head, tail = base[:k + 1] if k >= 0 else [cur], base[k + 1:]
            self._base = []
        else:
            base = [i for i, m in zip(self.order, self.mine) if not m and i not in self.auto]
            if len([i for i in base if i != cur]) < 2:          # радио: своих песен нет — мешать похожие
                base = [i for i, m in zip(self.order, self.mine) if not m]
            head, tail = [cur], [i for i in base if i != cur]
            if len(tail) < 2:
                self.showToast(T("перемешивать пока нечего"))
                return
            random.shuffle(tail)
            self._base = base
        known = {*head, *mine, *tail}
        rest = [i for i, m in rows if not m and i not in known]             # похожие — в самом конце
        self.order = head + mine + tail + rest
        self.mine = [False] * len(head) + [True] * len(mine) + [False] * (len(tail) + len(rest))
        self.opos = len(head) - 1
        self._radioFor = ""
        self._plan()
        self.queueChanged.emit()
        self.showToast(T("перемешано") if self._base else T("по порядку"))

    @Slot()
    def queueClear(self):
        self.repeat_all = self._repKeep = self.radio = False         # очистил — значит, хватит: похожие снова не подсыпать
        self._set_upcoming([])

    def _plan(self):
        """Разбор (Demucs) для этой и ближайших песен; с YouTube — загрузить эту и следующую."""
        if self.opos < 0:
            return
        near = [self.order[self.opos]]
        if self.opos + 1 < len(self.order) or self.repeat_all:
            near.append(self.order[(self.opos + 1) % len(self.order)])
        self.fetch.want([self.tracks[i].vid for i in near if self.index.is_yt(i)])
        far = [self.order[self.opos + k] for k in (1, 2, 3) if self.opos + k < len(self.order)]
        gen = self.gen                                   # листают «дальше, дальше» — ссылки уже есть (загрузчик одну дважды не берёт)
        self.afterSound(lambda: gen == self.gen and [self.fetch.look(self.tracks[i].vid) for i in far if self.index.is_yt(i)])
        self._more()
        nxt = [self.tracks[self.order[(self.opos + k) % len(self.order)]] for k in range(1, PREFETCH + 1)
               if self.opos + k < len(self.order) or self.repeat_all]
        self.analyzer.plan([t for t in [self.tracks[self.order[self.opos]]] + nxt if not isinstance(t, ytm.YtTrack)])

    def cur_idx(self):
        return self.order[self.opos] if self.order and self.opos >= 0 else None

    def play_at(self, opos: int, at: float = 0.0, paused: bool = False):
        if not self.order:
            return
        self._set("ended", False)
        # каждый трек — своя волна в «обложка и волна»
        self._wavePrev = (self._waveKind, self._waveRnd)
        self._waveKind, self._waveRnd = self._new_wave(self._waveKind)
        # каждый трек — свой эффект визуализатора (не тот же, что был)
        self._viz_random()
        self.opos = opos % len(self.order)
        idx = self.order[self.opos]
        tr = self.tracks[idx]
        self.index.current = idx
        self.gen += 1
        gen = self.gen
        if tr.duration and at > tr.duration - 2:
            at = 0.0
        self._startAt, self._loadAt = at, time.monotonic()
        yt = isinstance(tr, ytm.YtTrack)
        self._waiting, self._live = None, ""
        self._pressed = time.monotonic() if yt and not paused else None
        self._seen = at
        if yt and self.fetch.have(tr.vid):
            self._start_audio(tr, at)
        elif yt and tr.vid in self.fetch.open:         # уже качается про запас
            self.fetch.want([tr.vid], retry=True)
            self._start_audio(tr, at, self.fetch.open.get(tr.vid))
        elif yt:
            self._waiting = (tr.vid, at)
            self.fetch.want([tr.vid], retry=True)
            self.mpv.cmd("stop")
            self.spec.clear()
            self._wave = []
            self.waveChanged.emit()
            self._slow.start()
        elif tr.start or tr.end or at:
            self.mpv.load(tr.path, tr.start + at, tr.end)
        else:
            self.mpv.load(tr.path)
        self.mpv.set("pause", paused)
        if not yt:
            self._wave_soon(gen, tr)

        self._title = tr.title or os.path.basename(tr.path)
        self._artist = tr.artist or tr.album_artist
        self._album = library.clean_album_title(tr.album)
        self._meta = " · ".join(x for x in (tr.year, tr.fmt) if x)
        self._duration = tr.duration   # у песен из .cue это уже длина самой песни

        self.lyrics, self.vocals = None, None
        self._tapEnd()
        self._lines, self._line, self._sung, self._synced = [], -1, 0, False
        self._lyrState = "loading"

        def show():                    # звук уже включён — надписи следующим кадром, вместе это рывок
            if gen == self.gen:
                self.trackChanged.emit()
                self.lyricsChanged.emit()
                self.lineChanged.emit()
        QTimer.singleShot(9, self, show)

        def dress():                   # фон и инструменты — следующим кадром
            if gen != self.gen:
                return
            data = self.analyzer.cached(tr)
            try:
                mode, backdrop = self.index.instr_mode(idx), self.index.instr_backdrop(idx)
            except Exception:
                report.oops("вид инструментов")
                mode, backdrop = "band", ""
            self.scene.set(data, "mc" if mode == "mc" else "band", backdrop)
            self.scene.fx = {}
            self._set_instr(data)
            self._sceneKind = self._kind()
            self._sceneOn = self._sceneKind not in self._scenesOff
            self._set("hasScene", self._scene_on())
            self.viewChanged.emit()
        QTimer.singleShot(45, self, dress)
        self._plan()
        QTimer.singleShot(70, self, lambda: gen == self.gen and self.queueChanged.emit())     # не в том же кадре, что нажатие

        online_l = self.cfg.get("lyrics_online", True)
        near = [self.order[(self.opos + k) % len(self.order)] for k in (1, 2, -1)]
        with self._coverLock:
            ready = self._coverMem.get(self._cover_key(idx))
        if ready:
            QTimer.singleShot(27, self, lambda: self._on_cover(gen, ready))            # готова — сменить почти сразу

        def rest():                    # чуть позже нажатия: иначе потоки отбирают время у первого кадра — видно рывок
            if gen == self.gen:
                cover = lambda *a: gen == self.gen and threading.Thread(target=self._fetch_cover, args=(gen, *a), daemon=True).start()
                if not ready:
                    (self.afterSound if self.fetch.slow else lambda do: do())(lambda: cover(idx))
                self.afterSound(lambda: cover(None, near))
                self.afterSound(lambda: gen == self.gen and threading.Thread(target=self._fetch_lyrics, args=(gen, tr, online_l), daemon=True).start())
                if yt and not tr.album and tr.vid not in self._noAlbum:
                    self.afterSound(lambda: gen == self.gen and threading.Thread(target=self._ask_album, args=(tr.vid,), daemon=True).start())
        QTimer.singleShot(60, rest)

    def _ask_album(self, vid):
        """На главной YouTube альбом песни не пишет — спросить отдельно."""
        try:
            self._albumKnown.emit(vid, ytm.album_for(vid))
        except Exception as e:  # noqa: BLE001
            print("nota: альбом песни:", type(e).__name__, str(e)[:120])

    def _on_album(self, vid, new):
        i = self.index.path_idx.get("yt:" + vid)
        if not new:
            self._noAlbum.add(vid)
        elif i is not None and not self.tracks[i].album:
            self.index.retag(i, new)
            if i == self.cur_idx():
                tr = self.tracks[i]
                self._album = library.clean_album_title(tr.album)
                self._meta = " · ".join(x for x in (tr.year, tr.fmt) if x)
                self.trackChanged.emit()

    # ---------------- волна песни ----------------
    # ---------------- загрузка ----------------
    keepChanged = Signal()
    keepSongs = Property(bool, lambda self: self.fetch.keep, notify=keepChanged)

    @Slot(bool)
    def setKeepSongs(self, on):
        """Хранить песни с YouTube на диске. Нет — стирать всё, кроме играющей и следующей."""
        self.cfg["yt_keep"] = on
        self._save({"yt_keep": on})
        self.fetch.setKeep(on)
        self.keepChanged.emit()

    @Slot(int)
    def hover(self, i):
        """Мышь на песне (-1 — ушла)."""
        self.hover_vid(self.tracks[i].vid if 0 <= i < len(self.tracks) and self.index.is_yt(i) else "")

    def hover_vid(self, vid):
        self._hoverI = vid
        if vid:
            self._hoverT.start()

    def _hovered(self):
        vid, now = self._hoverI, time.monotonic()
        if vid and (self.cur_idx() is None or vid != getattr(self.tracks[self.cur_idx()], "vid", "")):
            if now - self._hoverLast < 0.35:           # водят по списку — не спрашивать про каждую
                self._hoverT.start()
                return
            self._hoverLast = now
            self.fetch.look(vid)

    def ahead(self, vids):
        """Песни на экране: ссылки про запас. Немного — YouTube не любит, когда спрашивают лавиной."""
        self._aheadQ = [v for v in dict.fromkeys(vids) if v][:8]
        if self._aheadQ:
            self._aheadT.start()

    def _ahead_one(self):
        now = time.monotonic()
        self._aheadWas = {v: t for v, t in self._aheadWas.items() if now - t < 1500}
        while self._aheadQ and (self._aheadQ[0] in self._aheadWas or self.fetch.have(self._aheadQ[0])):
            self._aheadQ.pop(0)
        if not self._aheadQ or self.fetch.slow or sum(now - t < 600 for t in self._aheadWas.values()) >= 30:
            return
        if self._pressed is None and not self._waiting:            # нажатую песню не задерживать
            vid = self._aheadQ.pop(0)
            self._aheadWas[vid] = now
            self.fetch.look(vid, maybe=True)
        self._aheadT.start()

    def _on_began(self, vid, d):
        """Песню ещё качают, а играть уже можно."""
        if self._waiting and self._waiting[0] == vid:
            at, self._waiting = self._waiting[1], None
            tr = self.tracks[self.cur_idx()]
            self._start_audio(tr, at, d)
            self._meta = " · ".join(x for x in (tr.year, tr.fmt) if x)
            self.trackChanged.emit()
        elif self._live and vid == self.tracks[self.cur_idx()].vid and d["began"] != self._live and not self.fetch.have(vid):
            # новая ссылка дала другой файл (а если песня уже скачана — это едет звук Premium, см. _better)
            self._start_audio(self.tracks[self.cur_idx()], self.rel_pos(), d)

    def _go_on(self) -> bool:
        """Недокачанная песня оборвалась — взять снова и дальше с того же места."""
        tr = self.tracks[self.cur_idx()]
        if not self._live or not tr.duration or self._seen > tr.duration - 5 or (self._torn[0] == tr.vid and self._seen < self._torn[1] + 1):
            return False
        print(f"nota: обрыв: {tr.vid} на {self._seen:.0f} с")
        self._torn = (tr.vid, self._seen)
        if self.fetch.have(tr.vid):
            self._start_audio(tr, self._seen)
        else:
            self._live, self._waiting = "", (tr.vid, self._seen)
            self.fetch.want([tr.vid], retry=True)
            self._slow.start()
        return True

    def _sounds(self):
        """Звук пошёл."""
        if self._pressed is not None:
            took, d = time.monotonic() - self._pressed, self.fetch.open.get(self.tracks[self.cur_idx()].vid)
            print(f"nota: нажал → звук {took:.1f} с" + (f", из них ссылка {d['took']:.1f} с" if self._live and d else "") + ("" if self._live else ", песня была готова"))
            self._pressed = None
        if self._toast == T("загружаю…"):
            self.showToast("")

    def _start_audio(self, tr, at, live=None):
        """live — ответ загрузчика о песне, которая ещё качается."""
        self._live = live["began"] if live else ""
        if live:
            tr.path = str(ytm.best_file(tr.vid) if live["best"] else ytm.AUDIO / (tr.vid + ".audio"))        # таким файл станет
            tr.ext, tr.bitrate = ".m4a" if live["format"][:3] in ("140", "141") else ".opus", int(live["abr"] * 1000) or tr.bitrate
            self._slow.start()
        else:
            tr.path = str(ytm.audio_file(tr.vid))          # мог появиться файл получше
            tr.ext, tr.bitrate = ytm.sound_of(tr)
        src = self._live or tr.path
        self.mpv.load(src, at)
        self._loadAt = time.monotonic()
        self._fails = 0
        ytm.touch(tr.vid)
        self._wave_soon(self.gen, tr)
        tr.played = time.time()
        self.yt_played += 1
        i = self.cur_idx()
        QTimer.singleShot(110, self, lambda: (KIND.FILES or self.index.keep(i)) and self.libraryChanged.emit())

    def _on_audio(self, vid, rate):
        i = self.index.path_idx.get("yt:" + vid)
        if i is not None and rate and i != self.cur_idx():
            self.tracks[i].bitrate = rate
        if not self._waiting and i is not None and i == self.cur_idx():
            self._better()
        if not self._waiting or self._waiting[0] != vid:
            return
        at, self._waiting = self._waiting[1], None
        tr = self.tracks[self.cur_idx()]
        tr.bitrate = rate or tr.bitrate
        self._start_audio(tr, at)
        self._meta = " · ".join(x for x in (tr.year, tr.fmt) if x)
        self.trackChanged.emit()
        if self._toast == T("загружаю…"):
            self.showToast("")

    def _better(self, to=None) -> bool:
        """Играющая докачалась в звуке Premium — перейти на него. Только когда не слышно — на паузе или при перемотке (to):
        посреди песни это дырка в 10–40 мс, через несколько секунд после нажатия (30.12)."""
        i = self.cur_idx()
        tr = self.tracks[i] if i is not None else None
        if not isinstance(tr, ytm.YtTrack) or self._waiting or self._ended or not (self._paused or to is not None):
            return False
        f, at = str(ytm.best_file(tr.vid)), self.rel_pos() if to is None else to
        if f == tr.path or not os.path.exists(f) or (tr.duration and at > tr.duration - 15):
            return False
        tr.path = f
        tr.ext, tr.bitrate = ytm.sound_of(tr)
        self._live = ""
        self.mpv.load(f, at)
        self._loadAt = time.monotonic()
        self._meta = " · ".join(x for x in (tr.year, tr.fmt) if x)
        self.trackChanged.emit()
        return True

    def _on_audio_fail(self, vid, why):
        """Играющая не загрузилась: сказать почему и взять следующую; нет сети или три подряд — остановиться."""
        if not self._waiting or self._waiting[0] != vid:
            return
        name = self.tracks[self.cur_idx()].title
        self._fails += 1
        if why == T("нет сети") or self._fails >= 3 or not (self.opos + 1 < len(self.order) or self.repeat_all):
            self.mpv.set("pause", True)
            self.showToast(T("{0}: {1}. ▶ — попробовать снова").format(name, why))
            return
        self.showToast(T("{0}: {1} — играю следующую").format(name, why))
        self.play_at(self.opos + 1, paused=self._paused)

    # ---------------- радио ----------------
    def play_radio(self, i: int, on_air=False):
        """Песня, а за ней — похожие, как в YT Music. on_air: если она уже играет — не начинать сначала, сменить только очередь."""
        if on_air and i == self.cur_idx() and not self._ended:
            keep = [x for x, m in self.upcoming() if m and x != i]
            self._base, self._listed = [], [i]
            self.order, self.mine, self.opos = [i] + keep, [False] + [True] * len(keep), 0
            self.repeat_all, self.auto = self._repKeep, set()
            self.radio, self._radioFor = True, ""
            self._set_moods([], "")
            self.mpv.set("pause", False)
            self.queueChanged.emit()
            self._more(now=True)
            self._plan()
            return
        self.play_list([i], 0)
        self.radio = True
        QTimer.singleShot(90, self, self._more)

    def afterSound(self, do, till=0.0):
        """Слова, лайк, похожие — сотни килобайт ответов: на медленной сети пусть сначала зазвучит сама песня. Дольше 6 с не ждать."""
        till = till or time.monotonic() + 6
        if self._pressed is not None and time.monotonic() < till:
            QTimer.singleShot(60, self, lambda: self.afterSound(do, till))
        else:
            do()

    autoplay = Property(bool, lambda self: bool(self.cfg.get("autoplay", True)), notify=viewChanged)
    autoCan = Property(bool, lambda self: 0 <= self.opos < len(self.order) and isinstance(self.tracks[self.cur_idx()], ytm.YtTrack), notify=trackChanged)

    @Slot()
    def toggleAutoplay(self):
        """Выключили — похожие из очереди убрать; включили — сразу попросить."""
        on = not self.autoplay
        self.cfg["autoplay"] = on
        self._save({"autoplay": on})
        self.radio, self._radioFor = on, ""
        self.viewChanged.emit()
        if self.opos >= 0:
            self._set_upcoming(self.upcoming() if on else [(i, m) for i, m in self.upcoming() if m or i not in self.auto])

    repeatMode = Property(int, lambda self: 2 if self.repeat_one else 1 if self.repeat_all else 0, notify=queueChanged)

    @Slot()
    def cycleRepeat(self):
        """Кнопка повтора: выключен → весь список → одна песня → выключен."""
        self.setRepeat((self.repeatMode + 1) % 3)

    def setRepeat(self, k: int):
        """0 — выключен, 1 — весь список, 2 — одна песня (так его ставят и снаружи: панель рабочего стола, playerctl)."""
        if k == self.repeatMode:
            return
        self.repeat_one, self.repeat_all = k == 2, k == 1
        self._repKeep = k == 1
        self._radioFor = ""
        if self.opos >= 0:
            self._plan()                       # выключили — снова подбирать похожие
        self.queueChanged.emit()
        self.showToast((T("повтор выключен"), T("повторять всё по кругу"), T("повторять эту песню"))[k])

    moodsChanged = Signal()
    moods = Property("QVariantList", lambda self: self._moods, notify=moodsChanged)
    mood = Property(str, lambda self: self._mood, notify=moodsChanged)

    _moodGen = -1                              # для какой песни настроения уже пришли

    def _set_moods(self, names, mood):
        if (names, mood) != (self._moods, self._mood):
            self._moods, self._mood = names, mood
            self.moodsChanged.emit()

    @Slot(str)
    def setMood(self, name):
        """«Редкие треки», «Популярное»… — похожие, что уже стоят в очереди, заменить такими. Ещё раз — обычные."""
        if self.opos < 0 or not self.autoplay:
            return
        self._set_moods(self._moods, "" if name == self._mood else name)
        self._mine_only()
        self.radio, self._radioFor = True, ""
        self._more(now=True)

    def _mine_only(self):
        """Убрать из очереди всё, что подобрано само."""
        self.radio = False                     # _set_upcoming иначе сам попросит похожих
        self._set_upcoming([(i, m) for i, m in self.upcoming() if m or i not in self.auto])

    def _more(self, now=False):
        if not self.radio or self.repeat_all or (len(self.order) - self.opos > 5 and not now):
            return
        tr = self.tracks[self.order[-1]]
        if not self.index.is_yt(self.order[-1]):
            return
        if self._radioFor == tr.vid:
            return
        self._radioFor = tr.vid
        n, mood = self.order[0], self._mood

        def go():
            try:
                got = ytm.radio(tr.vid, mood) if mood else ytm.radio(tr.vid)
                ai.learn_tracks(got)
            except Exception as e:  # noqa: BLE001
                print("nota: радио:", str(e)[:200])
                got = None
            if mood == self._mood:             # пока ждали, попросили других
                self._radioReady.emit(n, got)
        self.afterSound(lambda: self.order and self.order[0] == n and threading.Thread(target=go, daemon=True).start())

    def _on_radio(self, first, got):
        if not self.radio or not self.order or self.order[0] != first:
            return                             # уже включили другое
        if got is None:                        # не вышло — попросить снова со следующей песней
            self._radioFor = ""
            return
        names = [x[0] for x in ytm.RADIO_MOODS.get(self._radioFor, [])][:14]
        if names:
            self._moodGen = self.gen
            self._set_moods(names, self._mood if self._mood in names else "")
        key = lambda t: (t.group_artist.casefold(), re.sub(r"[(\[].*", "", t.title.casefold()).strip())
        seen = {key(self.tracks[i]) for i in self.order}
        fresh = []
        for t in got:
            if key(t) not in seen and t.vid not in self.hated and not ai.hide(t):
                seen.add(key(t))
                fresh.append(t)
        if fresh:
            new = self.index.add_files(fresh)
            self.auto.update(new)
            self._set_upcoming(self.upcoming() + [(i, False) for i in new])
            if self._ended:                    # альбом успел доиграть раньше, чем пришли похожие
                self.play_at(self.opos + 1)
        elif got and not ai.sift(got):
            self.showToast(T("похожие — сплошь ИИ, не ставлю"))

    def _wave_soon(self, gen, tr):
        """Через пару кадров после нажатия: всё сразу не влезало в один кадр — был рывок."""
        self.spec.clear()
        QTimer.singleShot(60, self, lambda: gen == self.gen and self._load_wave(gen, tr))

    def _load_wave(self, gen, tr):
        """Звук для спектра всё равно раскодируется — из него же и волна; потом она берётся из кэша."""
        try:
            stamp = os.stat(tr.path).st_mtime_ns
        except OSError:
            stamp = 0

        def wave_of(stamp):
            return WAVE_DIR / (hashlib.sha1(f"{tr.uid}|{stamp}|{tr.start:.2f}|{tr.end:.2f}".encode()).hexdigest() + ".json")
        f = wave_of(stamp)
        try:
            wave = json.loads(f.read_text())
        except Exception:
            report.oops("волна из кэша")
            wave = []
        self._wave = wave
        self.waveChanged.emit()

        live, whole = self._live, int(tr.duration * RATE)

        def part(pcm):
            if peaks := wave_peaks(pcm, whole):
                self._waveReady.emit(gen, peaks)

        def done(pcm):
            nonlocal f
            cut = live and len(pcm) < whole * 0.97
            peaks = wave_peaks(pcm, whole if cut else 0)
            if not peaks:
                return
            if live and not cut:                       # волна хранится под временем готового файла
                for _ in range(20):
                    try:
                        f = wave_of(os.stat(tr.path).st_mtime_ns)
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    cut = True
            if cut:
                self._waveReady.emit(gen, peaks)
                return
            try:
                WAVE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = f.with_suffix(f".{gen}.tmp")
                tmp.write_text(json.dumps(peaks))
                tmp.replace(f)
            except OSError:
                pass
            self._waveReady.emit(gen, peaks)
        if live:
            self.spec.load(live + "?p", 0, 0, done, part)
        else:
            self.spec.load(tr.path, tr.start, tr.end, None if wave else done)

    def _on_wave(self, gen, peaks):
        if gen == self.gen:
            self._wave = peaks
            self.waveChanged.emit()

    # ---------------- обложка ----------------
    COVER_PX = 1600

    def _cover_key(self, idx):
        """Ключ готовой обложки: альбом + когда менялись файл песни и папка."""
        tr = self.tracks[idx]
        if isinstance(tr, ytm.YtTrack):
            return hashlib.sha1((tr.cover or tr.uid).encode()).hexdigest()
        stamp = []
        for f in (tr.path, os.path.dirname(tr.path)):
            try:
                stamp.append(os.stat(f).st_mtime_ns)
            except OSError:
                stamp.append(0)
        return hashlib.sha1(f"{self.index.album_of(idx)}|{tr.path}|{stamp}".encode()).hexdigest()

    def _make_cover(self, idx):
        """(байты, цвет, фон, картинка) — всё в фоновом потоке: бывают обложки 7300×7300 на 130 МБ.
        Такие один раз ужимаются до COVER_PX и лежат в кэше."""
        key = self._cover_key(idx)
        with self._coverLock:
            if key in self._coverMem:
                self._coverMem[key] = got = self._coverMem.pop(key)       # свежая — в конец
                return got
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 30_000_000        # картинка-бомба: крошечный файл на гигабайты памяти
        data = accent = back = None
        img = QImage()
        small = COVER_DIR / (key + ".jpg")
        try:
            data = small.read_bytes() if small.exists() else self.index.cover_for_track(idx)
        except Exception:
            report.oops("обложка песни")
        if data:
            try:
                pic = Image.open(io.BytesIO(data))
                if max(pic.size) > self.COVER_PX or len(data) > 4_000_000:
                    pic.draft("RGB", (self.COVER_PX, self.COVER_PX))
                    pic.load()
                    pic.thumbnail((self.COVER_PX, self.COVER_PX), Image.LANCZOS, reducing_gap=2.0)
                    if pic.mode != "RGB":
                        rgba = pic.convert("RGBA")
                        pic = Image.new("RGB", pic.size, (12, 12, 18))
                        pic.paste(rgba, mask=rgba.getchannel("A"))
                    buf = io.BytesIO()
                    pic.save(buf, "JPEG", quality=93, subsampling=0)
                    data = buf.getvalue()
                    try:
                        COVER_DIR.mkdir(parents=True, exist_ok=True)
                        tmp = small.with_suffix(f".{threading.get_ident()}.tmp")
                        tmp.write_bytes(data)
                        tmp.replace(small)
                    except OSError:
                        pass
                accent = cover_accent(pic)
                back = cover_backdrop(pic, accent)
            except Exception:
                report.oops("картинка обложки")
                if accent is None:
                    data = None
        if data:
            img.loadFromData(data)
            img = img.convertToFormat(QImage.Format_RGB32 if not img.hasAlphaChannel() else QImage.Format_ARGB32_Premultiplied)
        got = (data, accent, back, img)
        if data:
            with self._coverLock:
                self._coverMem[key] = got
                while len(self._coverMem) > 6:
                    self._coverMem.pop(next(iter(self._coverMem)))
        return got

    def _fetch_cover(self, gen, idx, near=()):
        if idx is not None:
            try:
                got = self._make_cover(idx)
            except Exception:
                report.oops("обложка для показа")
                got = (None, None, None, QImage())
            self._coverReady.emit(gen, got)
        for i in near:                    # следующая и прошлая — заранее, чтобы менялись сразу
            if gen != self.gen:
                return
            try:
                self._make_cover(i)
            except Exception:
                report.oops("обложка соседней песни")

    def _on_cover(self, gen, res):
        if gen != self.gen:
            return
        data, accent, back, img = res
        key = hashlib.sha1(data).hexdigest()[:20] if data and not img.isNull() else ""      # та же картинка — тот же адрес, без перехода
        if key:
            self.covers.put(key, img)
        self._coverUrl = "image://cover/" + key if key else ""
        self.covers.back = back or QImage()
        self._backUrl = "image://cover/back" + hashlib.sha1(data).hexdigest()[:16] if back else ""   # та же обложка — тот же фон
        accent = accent or "#5a6a8a"
        self._own = (accent, mix("#0c0c12", accent, 0.16), self._backUrl)
        self._dress()
        if self.cur_idx() is not None:
            self.coverData.emit(self.cur_idx(), data)

    def _dress(self):
        """Цвета окна: свои, если выбраны, иначе от обложки."""
        a, b, back = self._own
        self._accent = self._look["accent"] or a
        self._bg = self._look["bg"] or (mix("#0c0c12", self._accent, 0.16) if self._look["accent"] else b)
        self._backUrl = "" if self._look["bg"] else back
        self.scene.accent = self._accent
        self.coverChanged.emit()

    ownAccent = Property(bool, lambda self: bool(self._look["accent"]), notify=coverChanged)
    ownBg = Property(bool, lambda self: bool(self._look["bg"]), notify=coverChanged)
    round = Property(float, lambda self: self._look["corner"], notify=lookChanged)      # на неё умножены все скругления
    def _part(self, key):
        v = self._look[key]
        return self._look["corner"] if v < 0 else v

    roundCover = Property(float, lambda self: self._part("cor_cover"), notify=lookChanged)      # то же по частям
    roundBtn = Property(float, lambda self: self._part("cor_btn"), notify=lookChanged)
    roundCard = Property(float, lambda self: self._part("cor_card"), notify=lookChanged)
    roundWin = Property(float, lambda self: self._part("cor_win"), notify=lookChanged)
    look = Property("QVariantMap", lambda self: dict(self._look), notify=lookChanged)
    fresh = Property(bool, lambda self: self._look["skin"] == "new", notify=lookChanged)          # новый вид
    vinyl = Property(bool, lambda self: self._look["skin"] == "new" and self._look["media"] == "vinyl", notify=lookChanged)
    discOut = Property(bool, lambda self: self._look["disc"] == "out", notify=lookChanged)         # пластинка выглядывает из обложки в zen
    fonts = Property("QStringList", lambda self: look_fonts(), constant=True)

    def _plain(self):
        """Обычный шрифт вида: у нового свой, если он стоит на этом компе."""
        return "Commissioner" if self._look["skin"] == "new" and "Commissioner" in self.fonts else LOOK["font"]

    plain = Property(str, _plain, notify=lookChanged)
    face = Property(str, lambda self: self._plain() if self._look["font"] == LOOK["font"] else self._look["font"], notify=lookChanged)

    clip = Property(QObject, lambda self: self._clip, constant=True)

    def swap(self, idx):
        """Играющую заменить другой записью той же песни (клип ↔ песня) с того же места."""
        at, n = self.place(), self.tracks[idx].duration
        self.order[self.opos] = idx
        self._radioFor = ""               # похожие, если их ещё не дождались, попросить заново
        self.play_at(self.opos, at=0.0 if n and at > n - 5 else at, paused=self._paused)

    @Slot("QVariantMap")
    def setLooks(self, new):
        """Сразу несколько настроек вида; чужое и испорченное пропускается."""
        new = dict(new)
        if look_value("corner", new.get("corner")) is not None:      # общая меняет всё: части — снова «как общая», если не заданы тут же
            new = {**dict.fromkeys(LOOK_PARTS, -1), **new}
        got = {k: v for k, x in new.items() if (v := look_value(k, x)) is not None and v != self._look[k]}
        if not got:
            return
        self._look.update(got)
        self._lookTimer.start()
        self.lookChanged.emit()
        if "accent" in got or "bg" in got:
            self._dress()

    @Slot(str, "QVariant")
    def setLook(self, key, val):
        self.setLooks({key: val})

    @Slot()
    def resetLook(self):
        """Как из коробки, но новый вид остаётся новым, старый — старым: это другой выключатель."""
        self.setLooks(dict(LOOK, skin=self._look["skin"], media=self._look["media"], disc=self._look["disc"]))

    # ---------------- текст ----------------
    def _fetch_lyrics(self, gen, tr, online):
        try:
            res = lyr.find(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration, online)
        except Exception:
            report.oops("текст песни")
            res = None
        ask = online and not (res and (res.instrumental or res.tag not in ("", "low")))      # точного времени букв ещё нет
        if ask and res:
            res.asking = True
        self._lyricsReady.emit(gen, res)
        if not ask:
            return
        try:                       # текст уже на экране, время слов догоняет
            new = wordtime.fetch(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration)
            got = lyr.find(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration, False) if new else None
        except Exception as e:  # noqa: BLE001
            print("нота: время слов:", type(e).__name__, str(e)[:120])
            got = None
        if res:
            res.asking = False
        if got or res:
            self._lyricsReady.emit(gen, got if got and got.tag in ("words", "manual") else res)

    def _on_lyrics(self, gen, res):
        if gen != self.gen:
            return
        if res is not None and res is self.lyrics:      # время слов не нашлось: текст прежний, можно разбирать голос
            if not self._tap and res.lines and not res.instrumental and res.unheard() and (not res.synced or res.source == "auto" or self._page == "zen"):
                self._auto_sync(gen)
            return
        if self._tap:
            return                 # идёт разметка руками — текст под рукой не менять
        self.lyrics = res
        if res is None:
            self._lyrState, self._lines = "none", []
        elif res.instrumental or not res.lines:
            self._lyrState, self._lines = "instrumental", []
        else:
            self._lyrState = "ok"
            self._synced = res.synced
            self._lines = [t or "♪" for _, t in res.lines]
            if res.source == "heard":
                self.showToast(T("слова на слух — могут быть ошибки"))
            if res.unheard() and not res.asking and (not res.synced or res.source == "auto" or self._page == "zen"):
                self._auto_sync(gen)
        self._line = -1
        self.lyricsChanged.emit()

    def _auto_sync(self, gen):
        """Текст ещё не сверен с голосом → готовое время с сервера (если разрешили), потом в фоне tools/align.sh, и текст перечитывается."""
        if self.opos >= 0 and self._shared.first(gen):
            return
        if not self.cfg.get("auto_sync", True) or self.opos < 0:
            return
        if not LYRSYNC.exists():
            self._ear_sync(gen)
            return
        tr = self.tracks[self.order[self.opos]]
        key = tr.uid, lyr.better
        yt = isinstance(tr, ytm.YtTrack)
        if key in self._syncTried or yt and tr.duration > 1200:       # часовые записи с YouTube не слушаем: долго и много памяти
            return
        self._syncTried.add(key)
        had, tagged = self.lyrics.synced, bool(self.lyrics.tag) and not self.lyrics.half
        song = ["yt", json.dumps(tr.dump(), ensure_ascii=False)] if yt else [tr.uid]
        steps = [TOCHNEE, *song] if self.lyrics.rough else None, None if tagged else [LYRSYNC, *song] if yt else [LYRSYNC, "files", *song]
        self._stop_sync()
        if not had:
            self._toast = T("текст без времени строк — ищу его в голосе (~30 с)…")
            self.statusChanged.emit()

        def step(cmd):
            try:
                with tempfile.TemporaryFile() as err:
                    proc = subprocess.Popen([str(x) for x in cmd], stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
                    self._syncProc = proc
                    code = proc.wait(timeout=900)
                    if code == 3:                    # открыта игра: в другой раз
                        self._syncTried.discard(key)
                    elif code > 0:                   # меньше нуля — сами остановили: песню сменили
                        err.seek(max(0, err.seek(0, 2) - 600))
                        print("nota: разбор голоса:", Path(cmd[0]).name, tr.uid, "код", code, err.read().decode("utf-8", "replace").strip()[-400:])
                    if code == 0:
                        self._shared.made(tr)
            except Exception as e:  # noqa: BLE001
                print("nota: разбор голоса:", type(e).__name__, str(e)[:200])
                return None
            finally:
                if self._syncProc is not None and self._syncProc.poll() is not None:
                    self._syncProc = None
            if gen != self.gen or key[1] != lyr.better:      # песню сменили или «Точнее» переключили
                return None
            try:
                return lyr.find(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration, False)
            except Exception:
                report.oops("текст после разбора голоса")
                return None

        def work():
            res, till = None, time.time() + 300
            while yt and not self.fetch.have(tr.vid) and gen == self.gen and key[1] == lyr.better and time.time() < till:
                time.sleep(1)                    # песня ещё качается: слушать надо готовый файл, второй раз её не просим
            if yt and not self.fetch.have(tr.vid):
                self._syncTried.discard(key)
                return
            for cmd in filter(None, steps):      # точнее не вышло — обычный разбор, как без него
                res = step(cmd)
                if gen != self.gen or key[1] != lyr.better or (res is not None and res.tag and not res.half):
                    break
            if gen != self.gen and res is None:  # песню сменили посреди разбора — вернутся к ней, попробуем снова
                self._syncTried.discard(key)
            if res is not None and res.tag and key in self._syncTried:      # игра открыта — нового нет, иначе звали бы по кругу
                self._lyricsReady.emit(gen, res)
                if res.tag == "low" and not res.synced:
                    self._toastLater.emit(gen, T("голос не разобрать — текст без подсветки (T — отметить строки самому)"))
                elif res.tag == "shift":
                    self._toastLater.emit(gen, T("время текста было сдвинуто — поправил по голосу"))
        threading.Thread(target=work, daemon=True).start()

    # ---------------- ИИ на процессоре (ear.py): у всех, кто его скачал ----------------
    def _ear_sync(self, gen):
        tr, ly = self.tracks[self.order[self.opos]], self.lyrics
        key = tr.uid, False
        if not earsetup.ready() or key in self._syncTried or (ly.tag and not ly.half) or tr.duration > 1200:
            return
        self._syncTried.add(key)
        if not ly.synced:
            self._toast = T("текст без времени строк — ищу его в голосе (1–3 минуты)…")
            self.statusChanged.emit()
        threading.Thread(target=self._ear_work, args=(gen, tr, key), daemon=True).start()

    def _ear_work(self, gen, tr, key):
        yt, who = isinstance(tr, ytm.YtTrack), (tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration)
        till = time.time() + 300
        while yt and not self.fetch.have(tr.vid) and gen == self.gen and time.time() < till:
            time.sleep(1)                        # песня ещё качается
        with self._earLock:                      # по одной: две сразу съели бы всю память
            if gen != self.gen or yt and not self.fetch.have(tr.vid) or not earsetup.ready():      # пока ждали очереди, песню сменили
                self._syncTried.discard(key)
                return
            try:
                raw = (lyr.find_yt if yt else lyr.find_raw)(*who, online=False)
                texts, ref = lyr.body(raw) if raw and raw.lines and not raw.instrumental else ([], None)
                if len(texts) < 3:
                    return
                job = {"uid": tr.uid, "path": str(ytm.audio_file(tr.vid) if yt else tr.path), "start": tr.start or 0.0, "end": tr.end or 0.0,
                       "texts": texts, "ref": ref}
                with tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as task:
                    task.write(json.dumps(job).encode())
                    task.seek(0)
                    self._earProc = p = subprocess.Popen(earsetup.command(), env=earsetup.env(HF_HUB_OFFLINE="1"), stdin=task, stdout=subprocess.DEVNULL,
                                                         stderr=err, start_new_session=True)
                    try:
                        code = p.wait(timeout=1800)
                    except subprocess.TimeoutExpired:
                        earsetup.kill(p)
                        code = p.wait()
                    if code == 3:                # открыта игра или мало памяти: в другой раз
                        self._syncTried.discard(key)
                        return
                    if code:
                        err.seek(max(0, err.seek(0, 2) - 600))
                        print("nota: разбор голоса:", tr.uid, "код", code, err.read().decode("utf-8", "replace").strip()[-400:])
                        return
                self._shared.made(tr)
                res = lyr.find(*who, False) if gen == self.gen else None
            except Exception:  # noqa: BLE001
                report.oops("разбор голоса")
                return
            finally:
                self._earProc = None
        if res is not None and res.tag:
            self._lyricsReady.emit(gen, res)
            if res.tag == "low" and not res.synced:
                self._toastLater.emit(gen, T("голос не разобрать — текст без подсветки (T — отметить строки самому)"))
            elif res.tag == "shift":
                self._toastLater.emit(gen, T("время текста было сдвинуто — поправил по голосу"))

    def _ear_moved(self):
        self.earChanged.emit()
        if self._ear.state == "" and earsetup.ready():       # только что поставили
            self.showToast(T("ИИ готов: время слов найдётся само, когда откроешь песню в zen"))
            if self._page == "zen" and self.lyrics and self.lyrics.lines and self.lyrics.unheard() and not self.lyrics.asking:
                self._auto_sync(self.gen)

    def ownAi(self) -> bool:
        """Время слов ищет сам этот компьютер."""
        return LYRSYNC.exists() or earsetup.ready()

    shared = Property(QObject, lambda self: self._shared, constant=True)
    canEar = Property(bool, lambda self: not LYRSYNC.exists() and earsetup.possible(), constant=True)
    earReady = Property(bool, lambda self: earsetup.ready(), notify=earChanged)
    earState = Property(str, lambda self: self._ear.state, notify=earChanged)       # "", work, error
    earPercent = Property(int, lambda self: self._ear.percent, notify=earChanged)
    earError = Property(str, lambda self: self._ear.error, notify=earChanged)

    @Slot()
    def earInstall(self):
        self._ear.start()

    @Slot()
    def earCancel(self):
        self._ear.cancel()

    @Slot()
    def earRemove(self):
        earsetup.kill(self._earProc)
        self._ear.remove()

    def _stop_sync(self):
        p = self._syncProc
        if p is not None and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except Exception:
                pass
        self._syncProc = None

    # ---------------- разбор (Demucs) ----------------
    def _set_instr(self, data):
        info = musicinfo.describe(data)
        self.vocals = musicinfo.vocals_env(data)
        self._bpm = info.get("bpm", 0.0)
        self._phase = info.get("phase", 0.0)
        self._keyName = info.get("key", "")
        self.infoChanged.emit()

    def _on_instr(self, uid):
        if not self.order or self.opos < 0:
            return
        tr = self.tracks[self.order[self.opos]]
        if tr.uid == uid:
            data = self.analyzer.cached(tr)
            self.scene.set(data)
            self._set_instr(data)

    # ---------------- mpv ----------------
    def _mpv_event(self, msg):
        ev = msg.get("event")
        if ev == "playback-restart":
            self._sounds()
        elif ev == "end-file" and msg.get("reason") in ("eof", "error"):
            if self._live and self._go_on():
                return
            if self.repeat_one and self.order and msg.get("reason") == "eof":
                self.play_at(self.opos)
            elif self.opos + 1 < len(self.order) or self.repeat_all:
                self.play_at(self.opos + 1)
            else:
                self._finish()
        elif ev == "property-change":
            n = msg["name"]
            if n == "time-pos":
                if msg.get("data") is not None:
                    self._seen = float(msg["data"])
            elif n == "paused-for-cache":
                if msg.get("data"):
                    self._slow.start()
                elif self._toast == T("загружаю…"):
                    self.showToast("")
            elif n == "pause":
                self._set("paused", bool(msg.get("data")))
                self.pausedChanged.emit()
                if self._paused:
                    self._better()
            elif n == "volume" and msg.get("data") is not None:
                self._volume = float(msg["data"])
                self.volumeChanged.emit()
            elif n == "duration" and msg.get("data") and not self._duration and not self._waiting:
                self._duration = float(msg["data"])
                if self.index.is_yt(self.cur_idx()):          # на главной YouTube длины не пишут
                    self.tracks[self.cur_idx()].duration = self._duration
                    self.trackChanged.emit()

    def _finish(self):
        """Доиграли последнюю песню: пауза, полоса полная, надпись «Альбом закончился»; ▶ — сначала."""
        albums = {(self.tracks[i].album, self.tracks[i].album_artist or self.tracks[i].artist) for i in self.order}
        self._endText = T("Альбом закончился") if len(albums) == 1 and len(self.order) > 1 else \
            (T("Песня закончилась") if len(self.order) == 1 else T("Список закончился"))
        self.mpv.set("pause", True)
        self._paused = True
        self._set("ended", True)
        self.pausedChanged.emit()

    _ends = (None, None, {})

    def _line_end(self, i) -> tuple[float, float]:
        """(когда загорается последнее слово строки, когда её сменяет следующая).

        Следующая въезжает на LEAD раньше голоса — и съедала последнее слово: оно не успевало загореться.
        Ждём его 0,25 с, но не дольше чем до самого голоса; слово, которое поют встык, загорается чуть раньше."""
        ly = self.lyrics
        if self._ends[0] is not ly or self._ends[1] is not self.vocals:
            self._ends = (ly, self.vocals, {})
        got = self._ends[2].get(i)
        if got:
            return got
        t0, text = ly.lines[i]
        t1 = next((t for t, _ in ly.lines[i + 1:] if t is not None), None)
        if t0 is None or t1 is None or not text:
            got = (1e9, 0.0)
        else:
            row = ly.chars[i] if ly.chars else None
            if row:
                a = len(text.rstrip()) - len(text.split()[-1])
                lit = row[min(a, len(row) - 1)] / 100 - 0.04
            else:
                lit = next((t1 - k / 20 for k in range(40, 0, -1) if t1 - k / 20 > t0 and musicinfo.karaoke(text, self.vocals, t0, t1, t1 - k / 20) >= 1), t1)
            lit = max(t0, min(lit, t1 - 0.3))
            got = (lit, max(t1 - LEAD, lit + 0.25))
        self._ends[2][i] = got
        return got

    def rel_pos(self) -> float:
        """Позиция внутри песни (у песен из .cue mpv считает от начала большого файла)."""
        if not self.order or self.opos < 0:
            return 0.0
        tr = self.tracks[self.order[self.opos]]
        return max(self.mpv.position() - tr.start, 0.0)

    # ---------------- кадр ----------------
    _calmKey, _calmAt, _calmLast = None, 0.0, 0.0
    window = None                  # главное окно: не видно — не рисовать

    def _calm(self) -> bool:
        """Можно ли пропустить этот кадр. Каждый кадр нужен только в zen; в библиотеке движется одна полоска — хватит 20 раз
        в секунду, на паузе — 4, а когда окна не видно — 2."""
        now = time.monotonic()
        hidden = self.window is not None and not self.window.isExposed()
        if self._page == "zen" and not hidden:
            return False
        key = (self._page, self.opos, self._view, self._duration, self._ended, self._paused and self.rel_pos())
        if key != self._calmKey:
            self._calmKey, self._calmAt = key, now
            self._calmLast = now
            return False
        if hidden:
            gap = 0.5
        elif self._paused and now - self._calmAt >= 1.5:      # раньше — спектр ещё опадает
            gap = 0.25
        else:
            gap = 0.028 if self._look["skin"] == "new" else 0.045      # в новом виде крутится пластинка
        if now - self._calmLast < gap:
            return True
        self._calmLast = now
        return False

    def _frame(self):
        if self.opos < 0:
            return
        if self._calm():
            return
        if self._ended:
            self._position = self._duration
            self._upNext, self._upNextLevel = "", 0.0
            if self.spec_item is not None:
                self.spec_item.set_levels(self.spec.update(0, 48, False)[:0])
            if self.soft_item is not None:
                self.soft_item.feed(self.spec.levels, 0.016)
            self.tick.emit()
            return
        pos = self.rel_pos()
        tr = self.tracks[self.order[self.opos]]
        playing = not self._paused
        self._position = pos
        # строка текста и караоке
        if self.lyrics and self._synced and not self._tap:
            off = self._offset()
            lpos = pos + off
            i = self.lyrics.index_at(lpos + LEAD)
            while i > 0 and self._letters and lpos < self._line_end(i - 1)[1]:
                i -= 1                     # последнее слово прошлой строки ещё не загорелось
            if i != self._line:
                self._line = i
                self._sung = 0
                self.lineChanged.emit()
            if 0 <= i < len(self.lyrics.lines):
                t0 = self.lyrics.lines[i][0]
                t1 = next((t for t, _ in self.lyrics.lines[i + 1:] if t is not None), self._duration or t0 + 8)
                text = self.lyrics.lines[i][1]
                row = self.lyrics.chars[i] if self.lyrics.chars else None
                if not self._letters:
                    sung = len(text)
                elif row:              # настоящее время каждой буквы
                    sung = min(bisect.bisect_right(row, lpos * 100 + 4), len(text))
                else:
                    k = musicinfo.karaoke(text, self.vocals, t0, t1, lpos)
                    sung = len(text) if k >= 1 else int(k * len(text))
                if self._letters and sung < len(text) and lpos >= self._line_end(i)[0]:
                    sung = len(text)
                if sung != self._sung:
                    self._sung = sung
                    self.lineChanged.emit()
        # «дальше ▸ …» за 12 с до конца
        dur = self._duration
        up, lvl = "", 0.0
        if dur and dur - pos <= 12 and not self.repeat_one and (self.opos + 1 < len(self.order) or self.repeat_all):
            nx = self.tracks[self.order[(self.opos + 1) % len(self.order)]]
            up, lvl = f"{nx.title} — {nx.artist or nx.album_artist}", min((12 - (dur - pos)) / 1.5, 1.0)
        self._upNext, self._upNextLevel = up, lvl
        # визуализатор: спектр полосами + своё время
        if self._view == "viz":
            lv = self.spec.update(pos + tr.start, 48, playing)
            now = time.monotonic()
            dt, self._vizLast = min(now - self._vizLast, 0.1), now
            if len(lv) == 48:
                # плавно (~0,3 с), без скачков каждый кадр, и чуть слабее — юзер: «дёрганые, бешеные»
                k = 1.0 - math.exp(-dt / 0.3)
                tb = lv.reshape(16, 3).mean(axis=1) * 0.8
                self._vizSm = self._vizSm + (tb - self._vizSm) * k
                self._vizBands = [float(x) for x in self._vizSm]
                tgt = (float(lv[:6].mean()) * 0.8, float(lv[12:30].mean()) * 0.8, float(lv[30:].mean()) * 0.8)
                self._vizBass += (tgt[0] - self._vizBass) * k
                self._vizMid += (tgt[1] - self._vizMid) * k
                self._vizTreb += (tgt[2] - self._vizTreb) * k
            dv = dt * ((0.2 + 0.7 * self._vizBass) if playing else 0.06)   # спокойнее (юзер: «бешеное»)
            self._vizTime += dv
            for n, x in enumerate((self._vizBass, self._vizMid, self._vizTreb)):
                self._vizSum[n] += x * dv
        # спектр (и громкость для огня без разбора)
        spec_on = self._view == "spectrum" or (self._view == "scene" and not self._hasScene) or \
            (self.scene.backdrop == "fire" and self._sceneOn)
        if spec_on:
            lv = self.spec.update(pos + tr.start, 48, playing)
            self.scene.fx["ext_loud"] = float(lv.mean()) if len(lv) else 0.0
            self.scene.fx["ext_bass"] = float(lv[:6].mean()) if len(lv) else 0.0
            if self.spec_item is not None:
                self.spec_item.set_levels(lv if (self._view == "spectrum" or not self._hasScene) and self._view not in ("off", "viz", "wave")
                                          else lv[:0])
        # волна сквозь обложку (zen): спектр ~30 раз в секунду, движение — каждый кадр; только когда видна
        now = time.monotonic()
        if self.soft_item is not None and self.soft_item.isVisible():
            if not (spec_on or self._view == "viz") and now - self._last_soft_spec >= 1 / 32:
                self._last_soft_spec = now
                self.spec.update(pos + tr.start, 48, playing)
            self.soft_item.feed(self.spec.levels if playing else self.spec.levels[:0], min(now - self._last_soft, 0.1))
        self._last_soft = now
        if (not spec_on or self._view in ("viz", "wave")) and self.spec_item is not None and len(self.spec_item.levels):
            self.spec_item.set_levels(self.spec.levels[:0])   # спектр выключен — убрать столбики, а не оставить застывшими
        # фон по жанру: ~30 кадров в секунду (рисует Python)
        now = time.monotonic()
        if self.scene_item is not None and now - self._last_scene >= 1 / 30:
            self._last_scene = now
            if not self.scene_item.isVisible():
                pass                       # zen не на экране — фон не считать
            elif self._view == "scene" and self._hasScene:
                w = max(int(self.scene_item.width() / 8), 40)
                h = max(int(self.scene_item.height() / 16), 12)
                cv = ins.render(self.scene, pos, playing, w, h, self._bg)
                self.scene_item.set_frame(canvas_image(cv) if cv is not None else None, self.scene.mode == "mc")
            else:
                self.scene_item.set_frame(None, False)
        self.tick.emit()

    def _set(self, name, value):
        if getattr(self, "_" + name) != value:
            setattr(self, "_" + name, value)
            {"status": self.statusChanged, "paused": self.tick, "hasScene": self.viewChanged,
             "ended": self.tick}[name].emit()

    # ---------------- для QML ----------------
    title = prop(str, "title", trackChanged)
    artist = prop(str, "artist", trackChanged)
    album = prop(str, "album", trackChanged)
    meta = prop(str, "meta", trackChanged)
    duration = prop(float, "duration", trackChanged)
    coverUrl = prop(str, "coverUrl", coverChanged)
    backUrl = prop(str, "backUrl", coverChanged)
    wave = prop(list, "wave", waveChanged)
    accent = prop(str, "accent", coverChanged)
    bg = prop(str, "bg", coverChanged)
    lines = prop(list, "lines", lyricsChanged)
    synced = prop(bool, "synced", lyricsChanged)
    timeTaken = Property(bool, lambda self: bool(self.lyrics and self.lyrics.srv), notify=lyricsChanged)      # время слов — готовое с сервера
    lyrState = prop(str, "lyrState", lyricsChanged)
    letters = prop(bool, "letters", lyrModeChanged)
    canBetter = Property(bool, lambda self: all(x.exists() for x in (TOCHNEE, TOCHNEE.parents[1] / ".qwen/bin/python", Path.home() / ".cache/w2v-lyrics/model.safetensors")), constant=True)
    better = Property(bool, lambda self: lyr.better, notify=lyrModeChanged)
    tap = prop(bool, "tap", lyrModeChanged)
    line = prop(int, "line", lineChanged)
    sung = prop(int, "sung", lineChanged)
    position = prop(float, "position", tick)
    paused = prop(bool, "paused", tick)
    vizBands = prop(list, "vizBands", tick)
    vizBass = prop(float, "vizBass", tick)
    vizMid = prop(float, "vizMid", tick)
    vizTreb = prop(float, "vizTreb", tick)
    vizTime = prop(float, "vizTime", tick)
    # средняя громкость за всё время: скорость в шейдере = время × средняя, растёт ровно (с текущей громкостью картинка дрожала)
    vizAvg = Property(list, lambda self: [x / max(self._vizTime, 1e-3) for x in self._vizSum], notify=tick)
    # основа: файл шейдера, или "" — тогда основа = обложка; фильтр: файл или ""
    vizFile = Property(str, lambda self: "" if self._vizBase < 0 else "shaders/" + self.VIZ_BASE[self._vizBase]["file"],
                       notify=viewChanged)
    vizFilter = Property(str, lambda self: "" if self._vizFilt < 0 else "shaders/" + self.VIZ_FILT[self._vizFilt]["file"],
                         notify=viewChanged)
    vizFull = prop(bool, "vizFull", viewChanged)
    ended = prop(bool, "ended", tick)
    endText = prop(str, "endText", tick)
    volume = prop(float, "volume", tick)
    upNext = prop(str, "upNext", tick)
    upNextLevel = prop(float, "upNextLevel", tick)
    bpm = prop(float, "bpm", infoChanged)
    phase = prop(float, "phase", infoChanged)
    keyName = prop(str, "keyName", infoChanged)
    view = prop(str, "view", viewChanged)
    spin = Property(bool, lambda self: self._spinMode == 1, notify=viewChanged)      # крутится коробка
    disc = Property(bool, lambda self: self._spinMode == 2, notify=viewChanged)      # вместо обложки — диск
    discZen = prop(bool, "discZen", viewChanged)                                    # то же в обычном zen
    waveKind = prop(int, "waveKind", viewChanged)
    waveRnd = prop(list, "waveRnd", viewChanged)
    hasScene = prop(bool, "hasScene", viewChanged)
    sceneKind = prop(str, "sceneKind", viewChanged)      # фон этой песни: fire/winter/ambient/mc или ""
    sceneOn = prop(bool, "sceneOn", viewChanged)
    sceneName = Property(str, lambda self: SCENE_NAMES.get(self._sceneKind, ""), notify=viewChanged)
    status = prop(str, "status", statusChanged)
    page = prop(str, "page", pageChanged)

    @Slot(str)
    def setPage(self, p):
        if p == "zen" and self.cur_idx() is None:
            return
        if p != self._page:
            self._page = p
            self.pageChanged.emit()
            if p == "zen" and self.lyrics and self.lyrics.lines and self.lyrics.unheard() and not self.lyrics.asking:
                self._auto_sync(self.gen)      # буквы и проверка времени — для песни, которую смотрят

    @Slot()
    def togglePage(self):
        self.setPage("library" if self._page == "zen" else "zen")
    toast = prop(str, "toast", statusChanged)

    @Slot()
    def togglePause(self):
        if self._ended:   # конец альбома: ▶ — заново с первой песни
            self.play_at(0)
            return
        if self._waiting and self._paused and self._fails:      # не загрузилось — ▶ пробует снова
            self.play_at(self.opos, at=self._waiting[1])
            return
        self.mpv.cmd("cycle", "pause")

    @Slot()
    def next(self):
        self.play_at(self.opos + 1)

    @Slot()
    def prev(self):
        if self.rel_pos() > 3:
            self.seekTo(0)
        else:
            self.play_at(self.opos - 1)

    @Slot(float)
    def seek(self, d):
        self.seekTo(self.rel_pos() + d)

    @Slot(float)
    def seekTo(self, t):
        if self.opos < 0:
            return
        tr = self.tracks[self.order[self.opos]]
        t = min(max(t, 0), max(self._duration - 0.5, 0))
        if not self._better(t):
            self.mpv.cmd("seek", t + tr.start, "absolute")
        QTimer.singleShot(150, self.seeked.emit)

    @Slot(int)
    def seekLine(self, i):
        """Клик по строке текста — перемотать на её начало."""
        if self.opos < 0 or not (self.lyrics and self._synced):
            return
        if not 0 <= i < len(self.lyrics.lines):
            return
        t0 = self.lyrics.lines[i][0]
        if t0 is None:
            return
        self.seekTo(t0 - self._offset())

    @Slot(float)
    def setVolume(self, v):
        v = min(max(v, 0), 130)
        self._volume = v
        self.mpv.set("volume", v)
        self.tick.emit()

    def _offset(self) -> float:
        tr = self.tracks[self.order[self.opos]]
        return float((self.cfg.get("lyrics_offsets") or {}).get(self._off_key(tr.uid), 0.0))

    def _off_key(self, uid) -> str:
        """Время исправлено по голосу или руками — прежний ручной сдвиг [ ] к нему уже не относится."""
        tag = self.lyrics.tag if self.lyrics else ""
        return uid + {"ok": "|a", "shift": "|a", "words": "|w", "manual": "|m"}.get(tag, "")

    # ---------------- буквы / строка, разметка руками ----------------
    @Slot()
    def toggleLetters(self):
        self._letters = not self._letters
        self._sung = -1
        self._save({"lyr_letters": self._letters})
        self.lyrModeChanged.emit()
        self.showToast(T("подсветка: буквы") if self._letters else T("подсветка: строка целиком"))

    @Slot(bool)
    def setBetter(self, on):
        """«Время слов» в «Настройках»: как обычно / точнее (w2v-bert по самой песне)."""
        if on == lyr.better or (on and not self.canBetter):
            return
        lyr.better = on
        self._save({"words_better": on})
        self.lyrModeChanged.emit()
        ly = self.lyrics
        if ly and ly.lines and not ly.asking and not self._tap and self.cur_idx() is not None:
            self._stop_sync()
            self._syncTried.discard((self.tracks[self.order[self.opos]].uid, on))      # прерванное переключением — заново
            self._reload_lyrics()

    @Slot()
    def tapStart(self):
        """T: песня с начала, пробел (или ↓) — на начале каждой строки."""
        if self._tap or self.opos < 0:
            return
        if not self.lyrics or not self.lyrics.lines:
            self.showToast(T("у этой песни нет текста — отмечать нечего"))
            return
        self._stop_sync()
        texts, _ = lyr.body(self.lyrics)
        self._tap, self._tapTimes, self._ended = True, [], False
        self._lines, self._synced, self._line, self._sung = texts, True, -1, 0
        self.lyricsChanged.emit()
        self.lineChanged.emit()
        self.lyrModeChanged.emit()
        self.seekTo(0)
        self.mpv.set("pause", False)

    @Slot()
    def tapHit(self):
        if not self._tap:
            return
        t = max(self.rel_pos() - TAP_LAG, 0.0)
        if self._tapTimes and t < self._tapTimes[-1] + 0.05:
            return
        self._tapTimes.append(t)
        self._line = len(self._tapTimes) - 1
        self._sung = len(self._lines[self._line])
        self.lineChanged.emit()
        if len(self._tapTimes) == len(self._lines):
            tr = self.tracks[self.order[self.opos]]
            manual.save(tr.uid, self._lines, self._tapTimes)
            self._tapEnd()
            self._reload_lyrics()
            self.showToast(T("готово, твоя разметка сохранена"))

    @Slot()
    def tapUndo(self):
        """Backspace: убрать последнюю отметку и отмотать чуть раньше неё."""
        if not self._tap:
            return
        t = self._tapTimes.pop() if self._tapTimes else 0.0
        self._line = len(self._tapTimes) - 1
        self._sung = len(self._lines[self._line]) if self._line >= 0 else 0
        self.lineChanged.emit()
        self.seekTo(max(t - 3, 0))

    @Slot()
    def tapCancel(self):
        if self._tap:
            self._tapEnd()
            self._reload_lyrics()
            self.showToast(T("разметка отменена, ничего не изменилось"))

    @Slot()
    def tapForget(self):
        """Shift+T: убрать свою разметку этой песни."""
        if self.opos < 0 or self._tap:
            return
        if manual.remove(self.tracks[self.order[self.opos]].uid):
            self._reload_lyrics()
            self.showToast(T("твоя разметка убрана"))
        else:
            self.showToast(T("своей разметки у этой песни нет"))

    def _tapEnd(self):
        if self._tap:
            self._tap, self._tapTimes = False, []
            self.lyrModeChanged.emit()

    def _reload_lyrics(self):
        tr = self.tracks[self.order[self.opos]]
        threading.Thread(target=self._fetch_lyrics, args=(self.gen, tr, False), daemon=True).start()

    @Slot(float)
    def shiftLyrics(self, d):
        """] — текст раньше, [ — позже, по 0,25 с; запоминается для этой песни."""
        if self.opos < 0:
            return
        uid = self._off_key(self.tracks[self.order[self.opos]].uid)
        offs = dict(self.cfg.get("lyrics_offsets") or {})
        v = round(offs.get(uid, 0.0) + d, 2)
        if abs(v) < 0.01:
            offs.pop(uid, None)
        else:
            offs[uid] = v
        self.cfg["lyrics_offsets"] = offs
        self._save({"lyrics_offsets": offs})
        self._toast = (T("текст раньше на {0:g} с").format(v) if v > 0 else T("текст позже на {0:g} с").format(-v)) if v else T("текст без сдвига")
        self.statusChanged.emit()

    def _kind(self) -> str:
        if not ins.has_backdrop(self.scene):
            return ""
        return "mc" if self.scene.mode == "mc" else self.scene.backdrop

    def _scene_on(self) -> bool:
        return ins.has_backdrop(self.scene) and self._sceneOn

    reportReady = Signal(str)
    _reported = ""

    @Slot(str, str)
    def report(self, words, kind="problem"):
        """Собрать репорт: файл в «Загрузки», сразу в буфер обмена и показать в «Файлах»."""
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QGuiApplication
        from .. import report
        try:
            files = report.save(self, words, kind, self._shot)
        except OSError as e:
            self.showToast(T("не вышло записать файл: {0}").format(e.strerror))
            return
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(str(f)) for f in files])
        m.setData("x-special/gnome-copied-files", "\n".join(["copy", *(f.as_uri() for f in files)]).encode())
        QGuiApplication.clipboard().setMimeData(m)
        self._reported = files[0].name
        self.reportReady.emit(str(files[0]))
        self.showToast(T("файл и снимок уже в буфере — вставь их в чат (Ctrl+V)") if self._shot else T("файл готов и уже в буфере — вставь его в чат (Ctrl+V)"))
        self.shotDrop()

    # снимок к репорту: живёт в памяти, на диск попадает только по кнопке «Собрать»
    shotChanged = Signal()
    _shot = _grab = None
    _shotPic = ""
    shotPic = Property(str, lambda self: self._shotPic, notify=shotChanged)

    def _set_shot(self, img) -> bool:
        from PySide6.QtCore import QBuffer, QIODevice, Qt
        if img is None or img.isNull():
            return False
        big = max(img.width(), img.height())
        self._shot = img.scaled(2560, 2560, Qt.KeepAspectRatio, Qt.SmoothTransformation) if big > 2560 else img
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        self._shot.scaled(320, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(b, "PNG")
        self._shotPic = "data:image/png;base64," + bytes(b.data().toBase64()).decode()
        self.shotChanged.emit()
        return True

    @Slot(QObject)
    def shotReady(self, win):
        """Окно ноты, пока «Сообщить» его ещё не закрыло; приложится, только если нажать «Снимок ноты»."""
        self.shotDrop()
        self._grab = win.grabWindow()

    @Slot()
    def shotOwn(self):
        self._set_shot(self._grab)

    @Slot(result=bool)
    def shotPaste(self):
        """Ctrl+V: картинка или файл картинки из буфера. False — там текст, вставлять как обычно."""
        from PySide6.QtGui import QGuiApplication
        m = QGuiApplication.clipboard().mimeData()
        if m is None:
            return False
        if m.hasUrls():
            return self._shot_file(m.urls())
        return m.hasImage() and not m.hasText() and self._set_shot(QGuiApplication.clipboard().image())

    def _shot_file(self, urls) -> bool:
        from PySide6.QtGui import QImageReader
        for u in urls:
            if u.isLocalFile():
                r = QImageReader(u.toLocalFile())
                r.setAutoTransform(True)
                if self._set_shot(r.read()):
                    return True
        return False

    @Slot("QVariantList")
    def shotFiles(self, urls):
        from PySide6.QtCore import QUrl
        if not self._shot_file([QUrl(u) for u in urls]):
            self.showToast(T("это не картинка"))

    @Slot()
    def shotDrop(self):
        self._shot, self._shotPic = None, ""
        self.shotChanged.emit()

    @Slot()
    def shotEnd(self):
        self._grab = None
        self.shotDrop()

    lang = Property(str, lambda self: i18n.LANG, constant=True)

    @Slot(str)
    def setLang(self, lang):
        """Язык ноты: надписи читаются при запуске, поэтому нота открывается заново — на той же песне и секунде."""
        if lang not in i18n.NAMES or lang == i18n.LANG:
            return
        self._save({"lang": lang})
        self._reopen()

    # ---------- значок в доке ----------
    iconsChanged = Signal()
    _iconsReady = Signal(object, object)
    icon = Property(str, lambda self: self._icon, notify=iconsChanged)
    iconPics = Property("QVariantMap", lambda self: self._iconPics, notify=iconsChanged)

    @Slot()
    def loadIcons(self):
        self._icons_go(None)

    @Slot(str)
    def setIcon(self, kind):
        if kind in icons.KINDS:
            self._icon = kind
            self._save({"icon": kind})
            self.iconsChanged.emit()
            self._icons_go(kind)

    def _icons_go(self, kind):
        def go():           # отдельно: систему о цвете и теме спрашиваем через D-Bus
            with self._iconLock:
                pics, ok = {}, None
                try:
                    pics = {k: str(icons.picture(k)) for k in icons.KINDS}
                    if kind is not None and kind == self._icon:
                        ok = icons.apply(kind)
                except Exception as e:  # noqa: BLE001 — без значка нота играет как обычно
                    print("nota: значок:", e)
                    ok = False if kind is not None else None
            self._iconsReady.emit(pics, ok)
        threading.Thread(target=go, daemon=True).start()

    def _on_icons(self, pics, ok):
        if pics:
            from PySide6.QtCore import QUrl
            self._iconPics = {k: QUrl.fromLocalFile(f).toString() for k, f in pics.items()}
            from PySide6.QtGui import QGuiApplication, QIcon
            QGuiApplication.setWindowIcon(QIcon(pics[self._icon]))
        if ok is False and self._iconAsked and os.name != "nt":
            self.showToast(T("значок не поменялся: не нашёл ярлык ноты"))
        elif ok and self._iconAsked and "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
            self._remapLater.start()             # GNOME перечитывает ярлыки через 5 секунд; выбрали ещё раз — ждать заново
        self._iconAsked = True
        self.iconsChanged.emit()

    def _remap(self):
        """GNOME держит открытое окно за старым значком, пока его не покажут заново: спрятать и тут же показать. Музыка не прерывается."""
        from PySide6.QtGui import QGuiApplication
        for w in QGuiApplication.topLevelWindows():
            if w.isVisible() and w.title():
                how = w.windowStates()
                app, quits = QGuiApplication.instance(), QGuiApplication.quitOnLastWindowClosed()
                app.setQuitOnLastWindowClosed(False)
                w.hide()
                QTimer.singleShot(60, w, lambda w=w, how=how: (w.setWindowStates(how), w.setVisible(True), app.setQuitOnLastWindowClosed(quits)))

    music = Property(str, lambda self: self._turnWant or KIND.MODE, notify=musicChanged)          # yt / both / files, см. kind.py

    @Slot(str)
    def setMusic(self, mode):
        """Только YouTube Music, он и своя музыка или наоборот. На ходу: песня играет дальше, очередь та же."""
        if mode not in MODES or mode == self.music:
            return
        self._save({"music": mode})
        self._turnWant = "" if self._libRead else mode
        if self._libRead:                       # иначе библиотека ещё читается при запуске — сменится сразу после (_on_library)
            self._turn(mode)
        self.musicChanged.emit()

    def _turn(self, mode):
        if mode == KIND.MODE:
            return
        if (mode != "yt") == KIND.FILES:        # своя музыка есть и там и там, меняется только порядок вкладок
            KIND.use(mode)
            return
        self.musicTurning.emit()
        KIND.use(mode)
        self._turnNo += 1
        self._loaded = self.index.turn()
        self.musicTurned.emit(self._loaded)
        if self._loaded:
            return

        def go(no=self._turnNo, cfg=self.cfg):
            side = Index(cfg)
            side.load()
            self._turnRead.emit(no, side._new)
        threading.Thread(target=go, daemon=True).start()

    def _on_turn_read(self, no, new):
        if no != self._turnNo:                  # пока читали, вернули «только YouTube Music»
            return
        self.index._new = new
        self.index.adopt()
        self._loaded = True
        self.libraryLoaded.emit()
        for tracks, mode in self._pending:
            self._on_files(tracks, mode)
        self._pending = []

    def _reopen(self):
        i18n.again = True
        os.environ["NOTA_PLAY"] = "0" if self._paused else "1"
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.quit()

    @Slot()
    def toggleScene(self):
        """F — фон этой песни (огонь, зимний лес, волны, Minecraft) вкл/выкл; запоминается для всех песен с таким фоном."""
        k = self._sceneKind
        if not k:
            self._toast = T("у этой песни нет фона по жанру")
            self.statusChanged.emit()
            return
        self._sceneOn = not self._sceneOn
        off = [x for x in self._scenesOff if x != k] + ([] if self._sceneOn else [k])
        self._scenesOff = off
        self._hasScene = self._scene_on()
        name = SCENE_NAMES[k]
        self._toast = T("{0}: включён").format(name) if self._sceneOn else T("{0}: выключен").format(name)
        self.viewChanged.emit()
        self.statusChanged.emit()
        self._save({"scenes_off": off})

    # эффекты визуализатора: nota/qt/shaders/manifest.json (свои + переведённые из lostjared/shaders, MIT)
    VIZ = json.loads((Path(__file__).with_name("shaders") / "manifest.json").read_text())
    VIZ_BASE = [v for v in VIZ if v["kind"] == "own"]
    VIZ_FILT = [v for v in VIZ if v["kind"] == "lj" and not v.get("strobe")]       # strobe — мигает цветом на весь фон

    def _viz_random(self):
        """Новая случайная комбинация: основа (свой эффект) + в ~1/3 случаев фильтр поверх."""
        self._vizPrev = (self._vizBase, self._vizFilt)
        # обложка как основа убрана: на светлых/минималистичных обложках выходил белый экран
        base = self._viz_pick(self.VIZ_BASE, self._vizBase)
        filt = self._viz_pick(self.VIZ_FILT, -1) if random.random() < 0.33 else -1
        self._vizBase, self._vizFilt = base, filt

    def _viz_pick(self, kind, now) -> int:
        """Случайный из разрешённых, не тот же; остался один — он и есть, не осталось — -1."""
        may = [i for i, v in enumerate(kind) if v["file"] not in self._vizOff]
        return random.choice([i for i in may if i != now] or may or [-1])

    vizOffChanged = Signal()
    vizEffects = Property("QVariantList", lambda self: [
        {"file": v["file"], "name": self._viz_t(v["name"].removeprefix("узор: ")), "over": v["kind"] == "lj", "off": v["file"] in self._vizOff,
         "pic": "shaders/mini/" + v["file"].rsplit("/", 1)[-1].split(".")[0] + ".jpg"} for v in self.VIZ_BASE + self.VIZ_FILT], notify=vizOffChanged)

    def _viz_set_off(self, off):
        self._vizOff = off
        def fix(b, f):      # выключенное уходит с экрана сразу, и Shift+V его не вернёт
            if b >= 0 and self.VIZ_BASE[b]["file"] in off: b = self._viz_pick(self.VIZ_BASE, b)
            return b, -1 if f >= 0 and self.VIZ_FILT[f]["file"] in off else f
        self._vizBase, self._vizFilt = fix(self._vizBase, self._vizFilt)
        self._vizPrev = fix(*self._vizPrev)
        self.vizOffChanged.emit()
        self.viewChanged.emit()
        self._save({"viz_off": sorted(off)})

    @Slot(str)
    def vizToggle(self, file):
        """Больше не показывать эффект / вернуть. Последнюю основу не выключить: показывать стало бы нечего."""
        off = self._vizOff ^ {file}
        if all(v["file"] in off for v in self.VIZ_BASE):
            return self.showToast(T("хоть один эффект должен остаться"))
        self._viz_set_off(off)

    @Slot(bool)
    def vizAllOn(self, over):
        self._viz_set_off(self._vizOff - {v["file"] for v in (self.VIZ_FILT if over else self.VIZ_BASE)})

    @Slot()
    def vizBan(self):
        """Кнопка в zen. Поверх лежит узор — убираем его (он и виден), основа остаётся; нет узора — саму основу."""
        if self._vizBase < 0: return
        v = self.VIZ_FILT[self._vizFilt] if self._vizFilt >= 0 else self.VIZ_BASE[self._vizBase]
        self.vizToggle(v["file"])
        if v["file"] in self._vizOff: self.showToast(T("больше не покажу: {0} (вернуть — в «Настройках»)").format(self._viz_t(v["name"])))

    def viz_name(self) -> str:
        b = T("обложка") if self._vizBase < 0 else self.VIZ_BASE[self._vizBase]["name"]
        return self._viz_t(b) + (" + " + self._viz_t(self.VIZ_FILT[self._vizFilt]["name"]) if self._vizFilt >= 0 else "")

    @staticmethod
    def _viz_t(name):
        """«узор: frac mir» — переводится только то, что до двоеточия."""
        a, colon, b = name.partition(": ")
        return T(a) + colon + b

    @Slot(int)
    def vizStep(self, d):
        """V — новая случайная комбинация, Shift+V — предыдущая."""
        if d < 0:
            self._vizBase, self._vizFilt, self._vizPrev = *self._vizPrev, (self._vizBase, self._vizFilt)
        else:
            self._viz_random()
        self._toast = self.viz_name()
        self.viewChanged.emit()
        self.statusChanged.emit()

    @Slot()
    def toggleVizFull(self):
        self._vizFull = not self._vizFull
        self._toast = T("только визуализатор (Tab — вернуть обложку и текст)") if self._vizFull else T("обложка и текст")
        self.viewChanged.emit()
        self.statusChanged.emit()
        self._save({"qt_viz_full": self._vizFull})

    @Slot(str)
    def showToast(self, text):
        self._toast = text
        self.statusChanged.emit()

    @staticmethod
    def _new_wave(old):
        """Случайная волна не того вида, что была: (вид, [частота холмов, разброс цвета, сдвиг, направление])."""
        k = random.choice([i for i in range(len(WAVES)) if i != old])
        return k, [random.uniform(0.7, 1.5), random.choice((-1, 1)) * random.uniform(0.5, 1.7),
                   random.uniform(0, 100), random.choice((-1.0, 1.0))]

    def _set_wave(self, k, rnd):
        self._wavePrev = (self._waveKind, self._waveRnd)
        self._waveKind, self._waveRnd = k, rnd
        self.viewChanged.emit()

    @Slot()
    def toggleSpin(self):
        """R по кругу: обложка стоит → крутится коробка → диск."""
        self.setSpin((self._spinMode + 1) % 3)
        self.showToast((T("обложка"), T("коробка"), T("диск"))[self._spinMode])

    @Slot(bool)
    def setDiscZen(self, on):
        """Обычный zen: диск или обложка."""
        self._discZen = on
        self.viewChanged.emit()
        self._save({"qt_disc_zen": on})

    @Slot(int)
    def setSpin(self, k):
        self._spinMode = k % 3
        self.viewChanged.emit()
        self._save({"qt_spin": self._spinMode})

    _swapLast = -1

    @Slot(result=int)
    def swapKind(self):
        """Чем сменить обложку: случайно из десяти, но «свой» переход жанра выпадает в половине случаев.
        Чужой два раза подряд не повторяется."""
        own = self._genre_swap()
        if own >= 0 and random.random() < SWAP_OWN:
            k = own
        else:
            k = random.choice([x for x in range(10) if x not in (own, self._swapLast)])
        self._swapLast = k
        return k

    def _genre_swap(self) -> int:
        """Переход жанра: 5 огонь, 6 лёд, 7 кровь, 8 помехи, 9 кубики; −1 — своего нет (0–4 — волны)."""
        i = self.cur_idx()
        if i is None:
            return -1
        g = (self.tracks[i].genre or "").lower()
        kind = self.index.instr_backdrop(i)
        try:
            if self.index.instr_mode(i) == "mc":
                return 9
        except Exception:
            report.oops("жанр для перехода")
        if kind == "winter" or re.search(r"black metal|dsbm|depressive", g):
            return 6
        if re.search(r"death|grind|brutal|slam", g):
            return 7
        if kind == "fire" or re.search(r"metal|thrash|sludge|doom|hard rock|djent", g):
            return 5
        if re.search(r"idm|techno|electro|breakcore|breakbeat|drum ?(n|and|&) ?bass|acid|glitch|industrial", g):
            return 8
        return -1

    @Slot(result=str)
    def rearCover(self):
        """Скан задней обложки из папки альбома (back.jpg, …-back.png, Scans/Back.jpg) — оборот крутящейся обложки."""
        i = self.cur_idx()
        if i is None:
            return ""
        if self.index.is_yt(i):
            return ""
        d = Path(self.tracks[i].path).parent
        try:
            dirs = [d] + [x for x in d.iterdir() if x.is_dir() and re.search(r"scan|cover|art|booklet", x.name, re.I)]
            for x in dirs:
                for f in sorted(x.iterdir()):
                    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and \
                            re.search(r"(^|[^a-z])(back|rear)([^a-z]|$)", f.stem, re.I) and \
                            not re.search(r"booklet|inlay|inside|tray", f.stem, re.I):
                        z = QImageReader(str(f)).size()
                        if z.height() > 0 and 0.7 < z.width() / z.height() < 2.3:      # узкая полоска или лента страниц — не оборот
                            return f.as_uri()
        except OSError:
            pass
        return ""

    @Slot(result="QVariantMap")
    def rearInfo(self):
        """Оборот обложки, когда скана нет: альбом и его песни."""
        i = self.cur_idx()
        if i is None:
            return {}
        tr = self.tracks[i]
        idxs = [k for k in (self.index.albums.get(self.index.album_of(i)) or [i]) if k < len(self.tracks)]
        if i not in idxs:
            idxs = [i]
        at = idxs.index(i)
        if len(idxs) > 40:                       # огромные сборники — кусок вокруг текущей
            a = min(max(at - 20, 0), len(idxs) - 40)
            shown = idxs[a:a + 40]
        else:
            shown = idxs
        mmss = lambda d: f"{int(d) // 60}:{int(d) % 60:02d}"
        total = int(sum(self.tracks[k].duration for k in idxs)) // 60
        nos = [(self.tracks[k].disc_no, self.tracks[k].track_no) for k in idxs]
        good = len(set(nos)) == len(nos) and all(n for _, n in nos)          # номера в тегах кривые — считаем сами
        songs = [dict(no=str(self.tracks[k].track_no if good else idxs.index(k) + 1), title=self.tracks[k].title,
                      time=mmss(self.tracks[k].duration), cur=k == i) for k in shown]
        foot = " · ".join(x for x in (str(tr.year or "")[:4], T("{0} тр.").format(len(idxs)), T("{0} мин").format(total)) if x)
        return dict(album=tr.album or tr.title, artist=tr.group_artist, songs=songs, foot=foot)

    @Slot(int)
    def setWave(self, k):
        """Кнопки сверху: этот вид, характер — новый случайный."""
        self._set_wave(k % len(WAVES), self._new_wave(-1)[1])

    @Slot(int)
    def waveStep(self, d):
        """V — новая случайная волна, Shift+V — прошлая. Визуализатор не трогает."""
        self._set_wave(*(self._wavePrev if d < 0 else self._new_wave(self._waveKind)))
        self.showToast(T("волна: ") + WAVES[self._waveKind])

    @Slot()
    def cycleView(self):
        now = "spectrum" if self._view == "scene" and not self._hasScene else self._view       # фона по жанру нет — показан спектр
        self.setView(VIEWS[(VIEWS.index(now) + 1) % len(VIEWS)])
        self._toast = VIEW_NAMES[self._view]
        self.statusChanged.emit()

    @Slot(str)
    def setView(self, view):
        if view not in VIEWS:
            return
        self._view = view
        self.viewChanged.emit()
        self._save({"qt_view": self._view})

    def _save(self, upd: dict):
        try:
            d = json.loads(QT_CONFIG.read_text())
        except Exception:
            report.oops("настройки")
            d = {}
        d = d if isinstance(d, dict) else {}
        d.update(upd)
        QT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        QT_CONFIG.write_text(json.dumps(d, ensure_ascii=False, indent=2))

    def close(self):
        ytm.LOADER.close()
        from PySide6.QtGui import QGuiApplication
        try:                               # репорт ещё в буфере: убрать, иначе Qt удалит его уже после Python — падение
            if self._reported and any(u.fileName() == self._reported for u in QGuiApplication.clipboard().mimeData().urls()):
                QGuiApplication.clipboard().clear()
        except Exception:  # noqa: BLE001
            report.oops("буфер обмена после репорта")
        self._stop_sync()
        self._ear.close()
        self._shared.close()
        earsetup.kill(self._earProc)
        self._save({"volume": int(self._volume + 0.5), "look": self._look})
        self.timer.stop()
        self.mpv.stop()
        if not self.fetch.keep:
            self.fetch.wanted = []
            self.fetch.setKeep(False)
        self.analyzer.close(kill=True)
