"""Медиакнопки Windows: клавиши ▶ ⏭ ⏮, плашка громкости и экран блокировки (SystemMediaTransportControls).

Кнопки выдаёт пустой MediaPlayer: сам он ничего не играет. Вызовы WinRT идут в своём потоке, чтобы окно их не ждало;
нажатия приходят в чужом потоке и передаются в главный сигналом. Не вышло — нота работает без кнопок.
"""
from __future__ import annotations

import queue
import threading
from datetime import timedelta

from PySide6.QtCore import QObject, QTimer, Signal


class Smtc(QObject):
    _pressed = Signal(int)
    _asked = Signal(float)

    def __init__(self, player):
        super().__init__()
        self.p, self.q = player, queue.Queue()
        self._pressed.connect(self._press)
        self._asked.connect(player.seekTo)
        player.trackChanged.connect(lambda: self._track(None))
        player.coverData.connect(lambda i, data: self._track(data))
        player.pausedChanged.connect(self._state)
        player.seeked.connect(self._state)
        self.timer = QTimer(self, interval=5000)         # место в песне: Windows просит напоминать раз в несколько секунд
        self.timer.timeout.connect(self._state)
        self.timer.start()
        threading.Thread(target=self._run, daemon=True).start()
        self._track(None)

    _art = None          # (песня, её обложка)

    # ---------- главный поток ----------
    def _press(self, b):
        p = self.p
        if b in (0, 1, 2):                               # ▶, пауза, стоп
            if (b == 0) == bool(p.mpv.props.get("pause") or p._ended):
                p.togglePause()
        elif b == 6:
            p.next()
        elif b == 7:
            p.prev()

    def _track(self, cover):
        i = None if self.p._ended else self.p.cur_idx()
        if i is None:
            return
        t = self.p.tracks[i]
        if cover:
            self._art = (t.uid, cover)
        elif self._art and self._art[0] == t.uid:        # о той же песне сказано заново (узнали альбом) — обложка остаётся
            cover = self._art[1]
        self.q.put(("track", t.title, t.artist or t.album_artist, t.album, cover))
        self._state()

    def _state(self):
        i = self.p.cur_idx()
        if i is None:
            return
        on = not (self.p.mpv.props.get("pause") or self.p._ended)
        self.q.put(("state", on, max(0.0, self.p.rel_pos()), self.p.tracks[i].duration or 0))

    def stop(self):
        self.timer.stop()
        self.q.put(None)

    # ---------- свой поток ----------
    def _run(self):
        try:
            from winrt.windows.media import MediaPlaybackType
            from winrt.windows.media.playback import MediaPlayer
            mp = MediaPlayer()
            mp.command_manager.is_enabled = False        # иначе кнопками распоряжается сам MediaPlayer
            c = mp.system_media_transport_controls
            c.is_enabled = c.is_play_enabled = c.is_pause_enabled = c.is_next_enabled = c.is_previous_enabled = True
            c.add_button_pressed(lambda s, a: self._pressed.emit(int(a.button)))
            c.add_playback_position_change_requested(lambda s, a: self._asked.emit(a.requested_playback_position.total_seconds()))
            c.display_updater.type = MediaPlaybackType.MUSIC
        except Exception as e:  # noqa: BLE001
            print("нота: медиакнопки:", type(e).__name__, str(e)[:200])
            self.q = queue.Queue(1)                      # складывать больше некуда — и не надо
            self._track = self._state = lambda *a: None
            return
        print("нота: медиакнопки есть")
        while (job := self.q.get()) is not None:
            try:
                getattr(self, "_do_" + job[0])(c, *job[1:])
            except Exception as e:  # noqa: BLE001
                print("нота: медиакнопки:", type(e).__name__, str(e)[:200])
        mp.close()

    def _do_track(self, c, title, artist, album, cover):
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream, RandomAccessStreamReference
        u = c.display_updater
        m = u.music_properties
        m.title, m.artist, m.album_title = title or "", artist or "", album or ""
        if cover:
            s = InMemoryRandomAccessStream()
            w = DataWriter(s.get_output_stream_at(0))
            w.write_bytes(cover)
            w.store_async().get()
            w.detach_stream()
            u.thumbnail = RandomAccessStreamReference.create_from_stream(s)
        u.update()

    def _do_state(self, c, on, pos, length):
        from winrt.windows.media import MediaPlaybackStatus, SystemMediaTransportControlsTimelineProperties
        c.playback_status = MediaPlaybackStatus.PLAYING if on else MediaPlaybackStatus.PAUSED
        t = SystemMediaTransportControlsTimelineProperties()
        t.start_time = t.min_seek_time = timedelta(0)
        t.end_time = t.max_seek_time = timedelta(seconds=length)
        t.position = timedelta(seconds=min(pos, length) if length else pos)
        c.update_timeline_properties(t)
