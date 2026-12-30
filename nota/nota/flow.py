"""Играть, пока качается: песня или клип лежит кусочками, а плеер берёт их у нас по адресу 127.0.0.1.

Живёт в процессе загрузчика. Качается то место, которое плееру нужно сейчас, потом остальное. Звук пишется в файл и, скачавшись
целиком, остаётся на диске; клип живёт только в памяти, и далеко вперёд не качается. В адресе секрет: чужая программа его не знает.
"""
from __future__ import annotations

import os
import re
import secrets
import socketserver
import threading
from http.server import BaseHTTPRequestHandler

BLOCK = 1 << 14
AHEAD = 24 * 1024 ** 2 // BLOCK    # клип: столько держим впереди…
BEHIND = 8 * 1024 ** 2 // BLOCK    # …и столько позади


class Flow:
    def __init__(self, size: int, mime: str, path: str = ""):
        """path — куда писать звук; пусто — держать в памяти."""
        self.cond = threading.Condition()
        self.size, self.mime, self.path = size, mime, path
        self.n = (size + BLOCK - 1) // BLOCK
        self.got = bytearray(self.n)
        self.left = self.n
        self.need = 0                 # кусочек, который плееру нужен сейчас
        self.readers: list = []       # кто читает; место указывает последний пришедший
        self.asked = self.closed = False
        self.mem: dict = {}
        self.file = open(path, "w+b") if path else None

    # ---- качающий ----
    def gap(self):
        """(с какого, до какого кусочка) качать дальше; None — пока нечего."""
        with self.cond:
            a = self.got.find(0, self.need)
            if self.path:
                a = a if a >= 0 else self.got.find(0)
                last = self.n
            else:
                last = min(self.n, self.need + AHEAD)
            if a < 0 or a >= last:
                return None
            b = self.got.find(1, a)
            return a, min(b if b >= 0 else last, last)

    def put(self, i: int, data: bytes):
        with self.cond:
            if self.closed or self.got[i]:
                return
            if self.file:
                self.file.seek(i * BLOCK)
                self.file.write(data)
            else:
                self.mem[i] = data
                if len(self.mem) > AHEAD + BEHIND + 8:       # самое дальнее от плеера — забыть
                    far = max(self.mem, key=lambda k: abs(k - self.need))
                    del self.mem[far]
                    self.got[far] = 0
                    self.left += 1
                    if far == i:
                        self.left -= 1
                        return
            self.got[i] = 1
            self.left -= 1
            self.cond.notify_all()

    def finish(self, to: str):
        """Скачано всё: теперь это обычный файл, читать из него."""
        with self.cond:
            self.file.close()
            os.replace(self.path, to)
            self.path, self.file = to, None

    def close(self):
        with self.cond:
            self.closed = True
            self.mem.clear()
            if self.file:
                self.file.close()
                self.file = None
            self.cond.notify_all()

    # ---- читающий ----
    def come(self, who):
        with self.cond:
            self.asked = True
            self.readers.append(who)

    def go(self, who):
        with self.cond:
            self.readers.remove(who)

    def take(self, i: int, who=None) -> bytes:
        """Кусочек i; ещё не скачан — подождать. Пусто — больше не будет. who=None — читает волна, её место не важно."""
        with self.cond:
            lead = who is not None and self.readers and self.readers[-1] is who
            if lead and self.need != i:
                self.need = i
                self.cond.notify_all()
            while not self.closed and not self.got[i]:
                if who is not None and self.readers[-1] is who and self.need != i:
                    self.need = i
                    self.cond.notify_all()
                self.cond.wait(0.5)
            if self.closed:
                return b""
            if not self.path:
                return self.mem[i]
            if self.file:
                self.file.seek(i * BLOCK)
                return self.file.read(BLOCK)
        try:
            with open(self.path, "rb") as f:       # каждый раз заново: открытый файл Windows не даёт заменить или стереть
                f.seek(i * BLOCK)
                return f.read(BLOCK)
        except OSError:
            return b""


class Server:
    """Раздаёт Flow по номеру; старые звуки забывает сам."""

    def __init__(self):
        self.flows: dict = {}
        self.no = 0
        self.lock = threading.Lock()
        self.secret = secrets.token_urlsafe(18)
        outer = self

        class Hand(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 900

            def log_message(self, *_): pass

            def do_HEAD(self):
                self.do_GET()

            def do_GET(self):
                m = re.fullmatch(r"/([\w-]+)/(\d+)(\?p)?", self.path)
                flow = outer.flows.get(int(m[2])) if m and secrets.compare_digest(m[1], outer.secret) else None
                if flow is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                at, end = (int(r[1]), min(int(r[2]) if r[2] else flow.size - 1, flow.size - 1)) if r else (0, flow.size - 1)
                if at > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{flow.size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(206 if r else 200)
                self.send_header("Content-Type", flow.mime)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(end - at + 1))
                if r:
                    self.send_header("Content-Range", f"bytes {at}-{end}/{flow.size}")
                self.end_headers()
                if self.command == "HEAD":
                    return
                who = None if m[3] else object()
                if who:
                    flow.come(who)
                try:
                    while at <= end:
                        i = at // BLOCK
                        data = flow.take(i, who)[at - i * BLOCK:end + 1 - i * BLOCK]
                        if not data:
                            self.close_connection = True       # обрыв: плеер увидит, что отдали меньше обещанного
                            break
                        self.wfile.write(data)
                        at += len(data)
                except OSError:                                # плеер закрыл соединение
                    self.close_connection = True
                finally:
                    if who:
                        flow.go(who)

        class Web(socketserver.ThreadingTCPServer):
            daemon_threads = True

            def handle_error(self, *_): pass

        self.web = Web(("127.0.0.1", 0), Hand)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

    def add(self, flow: Flow) -> str:
        with self.lock:
            self.no += 1
            no = self.no
            self.flows[no] = flow
            done = [k for k, f in self.flows.items() if f.closed or (f.path and not f.left)]
            for k in done[:-6]:
                del self.flows[k]
        return f"http://127.0.0.1:{self.web.server_address[1]}/{self.secret}/{no}"

    def drop(self, flow: Flow):
        with self.lock:
            self.flows = {k: f for k, f in self.flows.items() if f is not flow}
        flow.close()

    def hungry(self) -> bool:
        """Звуку, который сейчас слушают, не хватает запаса: остальным загрузкам подождать."""
        with self.lock:
            return any(f.file and f.asked and f.got.find(0, f.need, f.need + 20) >= 0 for f in self.flows.values())
