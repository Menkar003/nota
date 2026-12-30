"""mpv через JSON IPC, но на событиях Qt (QLocalSocket) — без asyncio."""
from __future__ import annotations

import json
import os
import subprocess
import time
import ctypes
import signal

from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtNetwork import QLocalSocket

from ..kind import CMD, NAME
from ..win import WIN, pipe, tie


def _die_with_parent():
    """mpv умирает вместе с nota, даже если nota убили (prctl PR_SET_PDEATHSIG)."""
    try:
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)
    except Exception:
        pass


class Mpv(QObject):
    event = Signal(dict)          # события mpv (end-file, property-change…)
    WATCH = ["time-pos", "duration", "pause", "volume", "mute", "paused-for-cache"]

    def __init__(self, volume: float):
        super().__init__()
        rt = (os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache"))
        self.sock_path = pipe(f"{CMD}-mpv-{os.getpid()}") if WIN else os.path.join(rt, f"{CMD}-mpv-{os.getpid()}.sock")
        self.props: dict = {"volume": volume}
        self.proc = None
        self._pos_at = 0.0
        self._buf = b""
        self.sock = QLocalSocket(self)
        self.sock.readyRead.connect(self._read)
        self.sock.disconnected.connect(self._died)
        self._closing = False
        self.start()

    def start(self):
        if not WIN and os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
        self.proc = subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no",
             "--ytdl=no", "--access-references=no", "--load-unsafe-playlists=no", "--autoload-files=no",     # «песня» с плейлистом внутри не должна ходить по чужим адресам
             "--network-timeout=150",          # песня ещё качается: сеть могла пропасть на минуту
             "--gapless-audio=weak", "--replaygain=album", "--audio-client-name=" + NAME,
             f"--volume={self.props.get('volume', 100)}", f"--input-ipc-server={self.sock_path}"]
            + (["--media-controls=no",                # кнопки Windows держит нота (smtc.py), а не mpv
                "--audio-fallback-to-null=yes"] if WIN else [])      # колонок нет — играть молча, а не проскакивать песни
            + ([f"--ao={os.environ['NOTA_AO']}"] if os.environ.get("NOTA_AO") else []),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **({} if WIN else {"preexec_fn": _die_with_parent}))
        tie(self.proc)
        for _ in range(200):
            if WIN:                          # канал не файл: проверить можно только подключением
                self.sock.connectToServer(self.sock_path)
                if self.sock.waitForConnected(50):
                    break
            elif os.path.exists(self.sock_path):
                break
            time.sleep(0.02)
        if not WIN:
            self.sock.connectToServer(self.sock_path)
            self.sock.waitForConnected(2000)
        for i, p in enumerate(self.WATCH, 1):
            self.cmd("observe_property", i, p)

    def _died(self):
        if self._closing:
            return
        QTimer.singleShot(300, self.start)   # mpv упал — поднять заново

    def load(self, path, at=0.0, end=0.0):
        """Включить с секунды at. По именам: место options в loadfile у mpv до 0.38 (Ubuntu 22 и 24) другое, и «replace, -1, start=…» там не играло (30.12)."""
        opts = {k: f"{v:.3f}" for k, v in (("start", at), ("end", end)) if v}
        self._send({"name": "loadfile", "url": str(path), "flags": "replace", **({"options": opts} if opts else {})})

    def cmd(self, *args):
        self._send(list(args))

    def _send(self, command):
        if self.sock.state() != QLocalSocket.ConnectedState:
            return
        self.sock.write((json.dumps({"command": command}) + "\n").encode())
        self.sock.flush()

    def set(self, name, value):
        self.cmd("set_property", name, value)

    def _read(self):
        self._buf += bytes(self.sock.readAll())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("event") == "property-change":
                self.props[msg["name"]] = msg.get("data")
                if msg["name"] == "time-pos":
                    self._pos_at = time.monotonic()
            if "event" in msg:
                self.event.emit(msg)

    def position(self) -> float:
        """Позиция с плавной подстройкой между обновлениями от mpv."""
        pos = self.props.get("time-pos")
        if pos is None:
            return 0.0
        if self.props.get("pause") or self.props.get("paused-for-cache"):
            return pos
        return pos + min(time.monotonic() - self._pos_at, 0.5)

    def stop(self):
        self._closing = True
        self.sock.abort()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if not WIN and os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
