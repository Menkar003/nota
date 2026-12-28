"""Клип вместо обложки в zen. Видео скачивается целиком, без звука: звук — той же записи — играет сама нота, картинка под него подстраивается.

У обычной песни на YouTube вместо видео стоит обложка, поэтому для неё ищется отдельный клип, и в очереди на её место встаёт он
(у клипа своя длина и вступление — чужой звук с ним разъехался бы). Выключили клип — песня возвращается.
"""
from __future__ import annotations

import importlib.util
import threading

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from . import ytm
from .i18n import T


class Clip(QObject):
    changed = Signal()
    _found = Signal(int, object)
    _done = Signal(int, str)
    _part = Signal(int, int)

    def __init__(self, player):
        super().__init__(player)
        self.p = player
        self.no = 0
        self.state = ""             # "" / search / load / ready
        self.want = False           # клипы включены: у следующих песен показывать, если песня сама — видео
        self.full = False
        self.auto = False           # ищем сами, а не по нажатию — о неудаче молчать
        self.vid = self.file = ""
        self.pct = 0
        self.back: dict = {}        # номер клипа → номер песни, на место которой он встал
        self.works = importlib.util.find_spec("PySide6.QtMultimedia") is not None
        self._found.connect(self._on_found)
        self._done.connect(self._on_done)
        self._part.connect(self._on_part)
        player.trackChanged.connect(self._track)

    def _cur(self):
        i = self.p.cur_idx()
        t = self.p.tracks[i] if i is not None and i < len(self.p.tracks) else None
        return (i, t) if isinstance(t, ytm.YtTrack) else (i, None)

    can = Property(bool, lambda self: self.works and self._cur()[1] is not None, notify=changed)
    on = Property(bool, lambda self: self.state == "ready", notify=changed)
    busy = Property(bool, lambda self: self.state in ("search", "load"), notify=changed)
    isFull = Property(bool, lambda self: self.full and self.state == "ready", notify=changed)
    url = Property(QUrl, lambda self: QUrl.fromLocalFile(self.file) if self.file else QUrl(), notify=changed)
    label = Property(str, lambda self: {"search": T("Ищу клип…"), "load": T("Клип {0}%").format(self.pct)}.get(self.state, T("Клип")), notify=changed)

    def _reset(self):
        self.no += 1
        self.state = self.vid = self.file = ""
        self.pct = 0

    def _track(self):
        """Песня сменилась (сигнал приходит и без смены)."""
        t = self._cur()[1]
        if t is not None and t.vid == self.vid:
            return
        if self.vid or self.state:
            self._reset()
        if t is not None and self.want:
            self._seek_clip(True)
        self.changed.emit()

    def _seek_clip(self, auto):
        t = self._cur()[1]
        self.no += 1
        no, self.vid, self.state, self.auto = self.no, t.vid, "search", auto

        def go():
            try:
                got = ytm.clip_for(t, own=auto)
            except Exception as e:  # noqa: BLE001
                print("nota: клип:", type(e).__name__, str(e)[:200])
                got = None if auto else T("нет ответа — проверь сеть")
            self._found.emit(no, got)
        threading.Thread(target=go, daemon=True).start()

    @Slot()
    def turnOn(self):
        if self.state or not self.works or self._cur()[1] is None:
            return
        self.want = True
        self._seek_clip(False)
        self.changed.emit()

    @Slot()
    def turnOff(self):
        i = self._cur()[0]
        self.want = False
        if not self.state and i not in self.back:
            return
        self._reset()
        self.changed.emit()
        if i in self.back:
            self.p.swap(self.back.pop(i))

    @Slot()
    def toggleFull(self):
        self.full = not self.full
        self.changed.emit()

    def _on_found(self, no, got):
        if no != self.no:
            return
        i, t = self._cur()
        if t is None or not isinstance(got, ytm.YtTrack):
            self.state = ""
            if isinstance(got, str) or (got is None and not self.auto):
                self.p.showToast(got if isinstance(got, str) else T("клипа у этой песни не нашёл"))
                self.want = False
            self.changed.emit()
            return
        self.state, self.vid = "load", got.vid
        if got.vid != t.vid:
            n = self.p.index.add_files([got])[0]
            self.back[n] = self.back.get(i, i)
            self.p.swap(n)
        self.changed.emit()

        def go():
            try:
                f = ytm.get_video(got.vid, lambda: no == self.no, lambda x: self._part.emit(no, x))
            except ytm.Dropped:
                return
            except Exception as e:  # noqa: BLE001
                print("nota: клип:", got.vid, str(e)[:300])
                f = ""
            self._done.emit(no, f)
        threading.Thread(target=go, daemon=True).start()

    def _on_part(self, no, x):
        if no == self.no and x != self.pct:
            self.pct = x
            self.changed.emit()

    def _on_done(self, no, f):
        if no != self.no:
            return
        self.state, self.file = ("ready", f) if f else ("", "")
        if not f:
            self.p.showToast(T("клип не загрузился"))
        self.changed.emit()

    @Slot(str)
    def broken(self, why):
        """Видео не открылось."""
        print("nota: клип не показался:", why[:200])
        self._reset()
        self.want = False
        self.p.showToast(T("не вышло показать клип"))
        self.changed.emit()
