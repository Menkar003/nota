"""MPRIS: nota виден GNOME — шторка, медиаклавиши ⏯ ⏭, расширения вроде Medialine (название, обложка, кнопки)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from dbus_fast import Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method, signal
from . import kind
from . import report

ART = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / kind.NAME / "mpris-art"
NAME = "org.mpris.MediaPlayer2.nota"
PATH = "/org/mpris/MediaPlayer2"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"


class Root(ServiceInterface):
    def __init__(self, app):
        super().__init__("org.mpris.MediaPlayer2")
        self.app = app

    @method()
    def Raise(self):
        self.app.call_later(self.app.action_raise)

    @method()
    def Quit(self):
        self.app.call_later(self.app.action_quit)

    @dbus_property(access=PropertyAccess.READ)
    def CanQuit(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanRaise(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def HasTrackList(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Identity(self) -> "s":
        return "nota"

    @dbus_property(access=PropertyAccess.READ)
    def DesktopEntry(self) -> "s":
        return kind.CMD  # значок и имя берутся из ярлыка

    @dbus_property(access=PropertyAccess.READ)
    def SupportedUriSchemes(self) -> "as":
        return ["file"]

    @dbus_property(access=PropertyAccess.READ)
    def SupportedMimeTypes(self) -> "as":
        return ["audio/mpeg", "audio/flac", "audio/ogg"]


LOOP = ("None", "Playlist", "Track")


class Player(ServiceInterface):
    def __init__(self, app):
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.app = app
        self.meta: dict = {"mpris:trackid": Variant("o", NO_TRACK)}

    # --- команды из GNOME ---
    @method()
    def Next(self):
        self.app.call_later(self.app.action_next)

    @method()
    def Previous(self):
        self.app.call_later(self.app.action_prev)

    @method()
    def Pause(self):
        if self.app.current is not None and not self.app.mpv.props.get("pause"):
            self.app.call_later(self.app.action_toggle_pause)

    @method()
    def PlayPause(self):
        self.app.call_later(self.app.action_toggle_pause)

    @method()
    def Play(self):
        if self.app.current is None or self.app.mpv.props.get("pause"):
            self.app.call_later(self.app.action_toggle_pause)

    @method()
    def Stop(self):
        self.Pause()

    @method()
    def Seek(self, offset: "x"):
        self.app.call_later(self.app.seek_to, self.app.rel_pos() + offset / 1e6)

    @method()
    def SetPosition(self, track_id: "o", position: "x"):
        self.app.call_later(self.app.seek_to, position / 1e6)

    @method()
    def OpenUri(self, uri: "s"):
        if uri.startswith("file://"):
            from urllib.parse import unquote
            self.app.call_later(self.app.open_paths, [unquote(uri[7:])])

    @signal()
    def Seeked(self) -> "x":
        return int(self.app.rel_pos() * 1e6)

    # --- состояние ---
    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        if self.app.current is None:
            return "Stopped"
        return "Paused" if self.app.mpv.props.get("pause") else "Playing"

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":
        return self.meta

    @dbus_property()
    def Volume(self) -> "d":
        return float(self.app.mpv.props.get("volume") or self.app.cfg["volume"]) / 100

    @Volume.setter
    def Volume(self, v: "d"):
        self.app.run_worker(self.app.mpv.cmd("set_property", "volume", max(0.0, min(v, 1.5)) * 100))

    # повтор и «перемешать» — их кнопки есть у Medialine, у плеера в панели KDE и у playerctl
    @dbus_property()
    def LoopStatus(self) -> "s":
        return LOOP[self.app.repeat]

    @LoopStatus.setter
    def LoopStatus(self, v: "s"):
        if v in LOOP:
            self.app.set_repeat(LOOP.index(v))

    @dbus_property()
    def Shuffle(self) -> "b":
        return self.app.shuffled

    @Shuffle.setter
    def Shuffle(self, v: "b"):
        self.app.set_shuffle(v)

    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> "x":
        return int(self.app.rel_pos() * 1e6)

    @dbus_property(access=PropertyAccess.READ)
    def Rate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def MinimumRate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def MaximumRate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def CanGoNext(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanGoPrevious(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPlay(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPause(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanSeek(self) -> "b":
        return self.app.current is not None

    @dbus_property(access=PropertyAccess.READ)
    def CanControl(self) -> "b":
        return True


class Mpris:
    def __init__(self, app):
        self.app = app
        self.bus = None
        self.root = Root(app)
        self.player = Player(app)
        self._last_status = None
        self._modes = None
        self._text = None      # (песня, её слова)
        self._art = None       # (песня, ссылка на её обложку)

    async def start(self):
        try:
            self.bus = await MessageBus().connect()
            self.bus.export(PATH, self.root)
            self.bus.export(PATH, self.player)
            await self.bus.request_name(NAME)
        except Exception:
            report.oops("кнопки медиа (MPRIS)")
            self.bus = None  # нет сессионной шины (например, в тестах) — просто без MPRIS

    def _changed(self, props: dict):
        if self.bus:
            try:
                self.player.emit_properties_changed(props)
            except Exception:
                report.oops("MPRIS: сведения")

    def track_changed(self, idx: int, cover: bytes | None):
        """Новый трек: название, исполнитель, альбом, длина и обложка (файлом, по ссылке file://)."""
        tr = self.app.tracks[idx]
        meta = {
            "mpris:trackid": Variant("o", f"/org/nota/track/{idx}"),
            "mpris:length": Variant("x", int((tr.duration or 0) * 1e6)),
            "xesam:title": Variant("s", tr.title),
            "xesam:artist": Variant("as", [tr.artist or tr.album_artist]),
            "xesam:album": Variant("s", tr.album),
            "xesam:albumArtist": Variant("as", [tr.album_artist or tr.artist]),
        }
        if tr.track_no:
            meta["xesam:trackNumber"] = Variant("i", tr.track_no)
        if cover:
            ART.mkdir(parents=True, exist_ok=True)
            f = ART / (hashlib.sha1(cover[:65536]).hexdigest()[:16] + ".jpg")
            if not f.exists():
                f.write_bytes(cover)
            self._art = (tr.uid, f.as_uri())
        if self._art and self._art[0] == tr.uid:   # о той же песне сказано заново (узнали альбом) — обложка остаётся
            meta["mpris:artUrl"] = Variant("s", self._art[1])
        if self._text and self._text[0] == idx:
            meta["xesam:asText"] = Variant("s", self._text[1])
        self.player.meta = meta
        self._changed({"Metadata": meta, "PlaybackStatus": self.player.PlaybackStatus,
                       "CanSeek": True})

    def status_changed(self):
        st = self.player.PlaybackStatus
        if st != self._last_status:
            self._last_status = st
            self._changed({"PlaybackStatus": st})

    def modes_changed(self):
        now = dict(LoopStatus=self.player.LoopStatus, Shuffle=self.player.Shuffle)
        if now != self._modes:
            self._modes = now
            self._changed(now)

    def text_changed(self, idx: int, text: str):
        """Нашлись слова песни: дописать их к тому, что уже отдано."""
        self._text = (idx, text) if text else None
        meta = self.player.meta
        if meta["mpris:trackid"].value != f"/org/nota/track/{idx}":
            return             # о самой песне ещё не сказано — слова уйдут вместе с ней
        had = meta.get("xesam:asText")
        if (had.value if had else "") != text:
            meta = {k: v for k, v in meta.items() if k != "xesam:asText"}
            if text:
                meta["xesam:asText"] = Variant("s", text)
            self.player.meta = meta
            self._changed({"Metadata": meta})

    def volume_changed(self):
        self._changed({"Volume": self.player.Volume})

    def seeked(self):
        if self.bus:
            try:
                self.player.Seeked()
            except Exception:
                report.oops("MPRIS: перемотка")

    def stop(self):
        if self.bus:
            self.bus.disconnect()
