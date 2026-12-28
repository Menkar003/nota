"""Управление mpv через JSON IPC (mpv играет звук, мы им командуем)."""
from __future__ import annotations

import asyncio
import itertools
import json
import os
import subprocess
import time


class Mpv:
    WATCH = ["time-pos", "duration", "pause", "volume", "audio-params", "mute"]

    def __init__(self, on_event):
        rt = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        self.sock = os.path.join(rt, f"nota-mpv-{os.getpid()}.sock")
        self.on_event = on_event
        self.props: dict = {}
        self._ids = itertools.count(100)
        self._pending: dict[int, asyncio.Future] = {}
        self.proc = None
        self.writer = None
        self._pos_at = 0.0  # когда пришёл последний time-pos

    async def start(self, volume: float):
        self._volume = volume
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        self.proc = subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no",
             "--gapless-audio=weak", "--replaygain=album", "--audio-client-name=nota",
             f"--volume={volume}", f"--input-ipc-server={self.sock}"]
            + ([f"--ao={os.environ['NOTA_AO']}"] if os.environ.get("NOTA_AO") else []),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(200):
            if os.path.exists(self.sock):
                break
            await asyncio.sleep(0.025)
        reader, self.writer = await asyncio.open_unix_connection(self.sock, limit=2**20)
        asyncio.create_task(self._read(reader))
        for i, p in enumerate(self.WATCH, 1):
            await self.cmd("observe_property", i, p)

    async def _read(self, reader):
        while True:
            try:
                line = await reader.readline()
            except (ConnectionError, OSError):
                line = b""
            if not line:
                self.writer = None
                for f in self._pending.values():
                    if not f.done():
                        f.set_result(None)
                self._pending.clear()
                self.on_event({"event": "mpv-died"})
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            rid = msg.get("request_id")
            if rid in self._pending:
                fut = self._pending.pop(rid)
                if not fut.done():
                    fut.set_result(msg)
                continue
            if msg.get("event") == "property-change":
                self.props[msg["name"]] = msg.get("data")
                if msg["name"] == "time-pos":
                    self._pos_at = time.monotonic()
            self.on_event(msg)

    async def restart(self):
        """mpv упал (или его убили) — поднять заново, громкость прежняя."""
        vol = self.props.get("volume", getattr(self, "_volume", 100))
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.props = {}
        await self.start(vol)

    async def cmd(self, *args):
        if not self.writer:
            return None
        rid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        try:
            self.writer.write((json.dumps({"command": list(args), "request_id": rid}) + "\n").encode())
            await self.writer.drain()
        except (ConnectionError, OSError):
            self._pending.pop(rid, None)
            return None
        try:
            return await asyncio.wait_for(fut, 5)
        except asyncio.TimeoutError:
            self._pending.pop(rid, None)
            return None

    def position(self) -> float:
        """Текущая позиция с плавной подстройкой между обновлениями от mpv."""
        pos = self.props.get("time-pos")
        if pos is None:
            return 0.0
        if self.props.get("pause"):
            return pos
        return pos + min(time.monotonic() - self._pos_at, 0.5)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if os.path.exists(self.sock):
            os.unlink(self.sock)
