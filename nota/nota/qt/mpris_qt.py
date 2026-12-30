"""MPRIS для окна: тот же nota/mpris.py, что у консольной nota.

dbus-fast работает на asyncio — ему свой поток со своим циклом. mpris.py ждёт «приложение»
с методами консольной nota; здесь прослойка: чтение — прямо из Player, команды — в главный поток Qt.
"""
from __future__ import annotations

import asyncio
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication

from .. import mpris as M
from ..kind import CMD

M.NAME = "org.mpris.MediaPlayer2." + CMD.replace("-", "_")


class _ToMain(QObject):
    call = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn, args: fn(*args))


class _MpvFacade:
    def __init__(self, player, to_main):
        self._p, self._m = player, to_main

    @property
    def props(self):
        return self._p.mpv.props

    def cmd(self, *args):
        self._m.call.emit(self._p.mpv.cmd, args)


class _App:
    """То, что mpris.py ожидает от консольной nota."""

    def __init__(self, player):
        self.p = player
        self.m = _ToMain()
        self.mpv = _MpvFacade(player, self.m)
        self.action_next = player.next
        self.action_prev = player.prev
        self.action_toggle_pause = player.togglePause
        self.action_quit = QGuiApplication.quit
        self.seek_to = player.seekTo
        self.open_paths = player.open_files

    def action_raise(self):
        w = getattr(self.p, "window", None)
        if w is not None:
            w.setWindowStates(w.windowStates() & ~Qt.WindowState.WindowMinimized)      # не show(): развёрнутое на весь экран таким и останется
            w.setVisible(True)
            w.raise_()
            w.requestActivate()

    @property
    def current(self):
        return None if self.p._ended else self.p.cur_idx()

    @property
    def tracks(self):
        return self.p.tracks

    @property
    def cfg(self):
        return self.p.cfg

    @property
    def repeat(self):
        return self.p.repeatMode

    @property
    def shuffled(self):
        return bool(self.p._base)

    def set_repeat(self, k):
        self.m.call.emit(self.p.setRepeat, (k,))

    def set_shuffle(self, on):
        self.m.call.emit(lambda: self.p.toggleShuffle() if on != self.shuffled else None, ())

    def rel_pos(self):
        return self.p.rel_pos()

    def call_later(self, fn, *args):
        self.m.call.emit(fn, args)

    def run_worker(self, *a, **k):
        pass   # команда уже отправлена через _MpvFacade.cmd


class MprisQt:
    def __init__(self, player):
        self.app = _App(player)
        self.m = M.Mpris(self.app)
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()
        player.trackChanged.connect(lambda: self._do(self.m.track_changed, player.cur_idx(), None)
                                    if player.cur_idx() is not None else None)
        player.coverData.connect(lambda idx, data: self._do(self.m.track_changed, idx, data))
        player.pausedChanged.connect(lambda: self._do(self.m.status_changed))
        player.seeked.connect(lambda: self._do(self.m.seeked))
        player.queueChanged.connect(lambda: self._do(self.m.modes_changed))
        player.lyricsChanged.connect(lambda: self._do(self.m.text_changed, player.cur_idx(), "\n".join(player._lines))
                                     if player.cur_idx() is not None else None)
        player.volumeChanged.connect(lambda: self._do(self.m.volume_changed))

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self.m.start())
        self.loop.run_forever()

    def _do(self, fn, *args):
        self.loop.call_soon_threadsafe(fn, *args)

    def stop(self):
        self._do(self.m.stop)
