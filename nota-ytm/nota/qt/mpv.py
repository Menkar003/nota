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


def _die_with_parent():
    """mpv умирает вместе с nota, даже если nota убили (prctl PR_SET_PDEATHSIG)."""
    try:
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)
    except Exception:
        pass


class Mpv(QObject):
    event = Signal(dict)          # события mpv (end-file, property-change…)
    WATCH = ["time-pos", "duration", "pause", "volume", "mute"]

    def __init__(self, volume: float):
        super().__init__()
        rt = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        self.sock_path = os.path.join(rt, f"nota-ytm-mpv-{os.getpid()}.sock")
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
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
        self.proc = subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no",
             "--gapless-audio=weak", "--replaygain=album", "--audio-client-name=nota-ytm",
             f"--volume={self.props.get('volume', 100)}", f"--input-ipc-server={self.sock_path}"]
            + ([f"--ao={os.environ['NOTA_AO']}"] if os.environ.get("NOTA_AO") else []),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            preexec_fn=_die_with_parent)
        for _ in range(200):
            if os.path.exists(self.sock_path):
                break
            time.sleep(0.02)
        self.sock.connectToServer(self.sock_path)
        self.sock.waitForConnected(2000)
        for i, p in enumerate(self.WATCH, 1):
            self.cmd("observe_property", i, p)

    def _died(self):
        if self._closing:
            return
        QTimer.singleShot(300, self.start)   # mpv упал — поднять заново

    def cmd(self, *args):
        if self.sock.state() != QLocalSocket.ConnectedState:
            return
        self.sock.write((json.dumps({"command": list(args)}) + "\n").encode())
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
        if self.props.get("pause"):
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
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
