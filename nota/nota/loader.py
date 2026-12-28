"""Загрузчик с YouTube — отдельный процесс.

yt-dlp разбирает мегабайты страниц и скриптов; внутри ноты он отбирал время у окна, и всё подёргивалось.
Здесь две половины: Loader (в ноте) шлёт задания строками JSON, main() (в процессе) качает файлы и отвечает.
Вход в аккаунт передаётся только по каналу между ними, на диск и в журнал не попадает. Закрылась нота — канал закрылся, процесс вышел.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time

SOUND = "bestaudio[protocol=https]/bestaudio"
FORMATS = {
    "plain": SOUND,
    "wide": SOUND,
    "rich": "774/141/" + SOUND,                   # эти два YouTube отдаёт только с Premium
    "picture": "bestvideo[height<=720][vcodec^=avc1][protocol=https]/bestvideo[height<=720][protocol=https]/bestvideo[height<=720]",
}
FORMATS["picture-wide"] = FORMATS["picture"]
CHUNK = 5 * 1024 ** 2


class Dropped(Exception):
    """Песня больше не нужна (перелистнули)."""


class Failed(Exception):
    """Не загрузилось; said — предупреждения yt-dlp."""

    def __init__(self, text, said=""):
        super().__init__(text)
        self.said = said


# ---------------- половина ноты ----------------
class Loader:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.no = 0
        self.asked: dict = {}         # номер задания → очередь ответов

    def start(self):
        with self.lock:
            self._up()

    def _up(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            q = self.asked.get(d.get("id"))
            if q is not None:
                q.put(d)
        with self.lock:                # процесс умер — ждущим сказать, следующий запрос поднимет новый
            waiting = list(self.asked.values()) if self.proc is proc or self.proc is None else []
        for q in waiting:
            q.put({"error": "загрузчик закрылся"})

    def _send(self, d):
        self.proc.stdin.write(json.dumps(d) + "\n")
        self.proc.stdin.flush()

    def get(self, vid, kind, to, alive, best="", have=False, cookie="", key=0, seen=None) -> dict:
        """Скачать и вернуть {"format", "abr", "best", "formats", "said"}. best — куда положить звук Premium."""
        q: queue.Queue = queue.Queue()
        with self.lock:
            self._up()
            self.no += 1
            no = self.no
            self.asked[no] = q
            try:
                self._send(dict(id=no, vid=vid, kind=kind, to=str(to), best=str(best), have=have, cookie=cookie, key=key))
            except OSError:
                self.asked.pop(no, None)
                raise Failed("загрузчик закрылся") from None
        try:
            while True:
                try:
                    d = q.get(timeout=0.2)
                except queue.Empty:
                    if alive():
                        continue
                    with self.lock:
                        try:
                            self._send(dict(drop=no))
                        except OSError:
                            pass
                    raise Dropped from None
                if "error" in d:
                    raise Failed(d["error"], d.get("said", ""))
                if "pct" in d:
                    if seen:
                        seen(d["pct"])
                    continue
                return d
        finally:
            self.asked.pop(no, None)

    def close(self):
        with self.lock:
            p, self.proc = self.proc, None
        if p is not None:
            try:
                p.stdin.close()
            except OSError:
                pass


# ---------------- половина процесса ----------------
class _Quiet:
    """Молчит, но последние предупреждения помнит — их видно в журнале, если песня не далась."""

    def __init__(self):
        self.said: list = []

    def debug(self, *_): pass
    info = error = debug

    def warning(self, s, *_, **__):
        self.said = self.said[-5:] + [str(s)[:220]]


_local = threading.local()


def _session(kind, cookie):
    import yt_dlp
    opts = dict(quiet=True, noprogress=True, noplaylist=True, logger=_Quiet(), socket_timeout=15, format=FORMATS[kind])
    if kind in ("plain", "picture"):   # этот отвечает за полсекунды; обычный набор (wide) решает загадки и ждёт рекламу — секунд 7
        opts["extractor_args"] = {"youtube": {"player_client": ["visionos"]}}
    elif kind == "rich":
        opts["extractor_args"] = {"youtube": {"player_client": ["web_music", "default"]}}
    ydl = yt_dlp.YoutubeDL(opts)
    if cookie:
        from http.cookiejar import Cookie
        for part in cookie.split("; "):
            k, _, v = part.partition("=")
            ydl.cookiejar.set_cookie(Cookie(0, k, v, None, False, ".youtube.com", True, True, "/", True, True, None, False, None, None, {}))
    return ydl


def _ydl(job, new=False):
    """Свой сеанс yt-dlp у каждого потока и вида загрузки."""
    box = _local.__dict__.setdefault("ydl", {})
    if new or box.get(job["kind"], (None,))[0] != job["key"]:
        box[job["kind"]] = (job["key"], _session(job["kind"], job["cookie"]))
    return box[job["kind"]][1]


def _grab(job, alive, say) -> dict:
    """Скачать файл целиком.

    YouTube случайно невзлюбит сеанс yt-dlp целиком: 403 на любую его ссылку, даже посреди песни,
    а соседний сеанс в ту же секунду качает (2026-12-28). Поэтому на 403 — новый сеанс, и дальше с того же места."""
    from yt_dlp.networking import Request
    from yt_dlp.networking.exceptions import HTTPError, TransportError
    ydl, vid = _ydl(job), job["vid"]
    os.makedirs(os.path.dirname(job["to"]), exist_ok=True)
    part = f"{job['to']}.{os.getpid()}.{job['id']}.part"
    late, was = time.monotonic() + 25, None
    try:
        with open(part, "wb") as out:
            while True:
                if not alive():
                    raise Dropped
                info = ydl.extract_info("https://music.youtube.com/watch?v=" + vid, download=False)
                best = str(info.get("format_id", "")).split("-")[0] in ("774", "141")
                res = dict(format=str(info.get("format_id")), abr=float(info.get("abr") or 0), best=best, said=" | ".join(ydl.params["logger"].said),
                           formats=sorted({str(f.get("format_id")) for f in info.get("formats") or [] if f.get("vcodec") == "none"}))
                if job["kind"] == "rich" and not best and job["have"]:
                    return res                       # лучше того, что есть, не дают — не качать
                size = int(info.get("filesize") or 0)
                if was != (info.get("format_id"), size) or not size:      # другой файл — сначала
                    out.seek(0)
                    out.truncate()
                    was = (info.get("format_id"), size)
                pause = float(info.get("available_at") or 0) - time.time()       # раньше срока ссылка закрыта
                if 0 < pause < 10:
                    time.sleep(pause)
                head = dict(info.get("http_headers") or {})
                pct = -1
                try:
                    while True:                 # кусками: один большой файл YouTube нарочно отдаёт со скоростью просмотра
                        at = out.tell()
                        head["Range"] = f"bytes={at}-" + (str(min(size, at + CHUNK) - 1) if size else "")
                        with ydl.urlopen(Request(info["url"], headers=head)) as r:
                            while data := r.read(1 << 18):
                                out.write(data)
                                late = max(late, time.monotonic() + 10)        # идёт — пусть идёт
                                if size and pct != (pct := min(99, out.tell() * 100 // size)) and job["kind"].startswith("picture"):
                                    say(pct=pct)
                                if not alive():
                                    raise Dropped
                        if not size or out.tell() >= size or out.tell() == at:
                            break
                    if out.tell() and (not size or out.tell() == size):
                        break
                    raise TransportError("файл пришёл не целиком")
                except (HTTPError, TransportError):
                    if time.monotonic() > late:
                        raise
                    ydl = _ydl(job, True)
        os.replace(part, job["best"] if best and job["best"] else job["to"])
        return res
    finally:
        try:
            os.unlink(part)
        except OSError:
            pass


def main():
    from concurrent.futures import ThreadPoolExecutor
    out, lock, dropped = sys.stdout, threading.Lock(), set()
    sys.stdout = open(os.devnull, "w")               # чужие print не должны портить канал

    def say(no, **d):
        with lock:
            out.write(json.dumps(dict(id=no, **d)) + "\n")
            out.flush()

    def run(job):
        no = job["id"]
        try:
            say(no, **_grab(job, lambda: no not in dropped, lambda **d: say(no, **d)))
        except Dropped:
            say(no, error="не нужна")
        except Exception as e:  # noqa: BLE001
            box = _local.__dict__.get("ydl", {}).pop(job["kind"], None)       # сеанс, на котором не вышло, больше не брать
            say(no, error=str(e)[:400], said=" | ".join(box[1].params["logger"].said) if box else "")
        dropped.discard(no)

    pool = ThreadPoolExecutor(4)

    def warm():                                      # yt-dlp грузится долго — разбудить заранее
        import yt_dlp
        yt_dlp.YoutubeDL(dict(quiet=True, logger=_Quiet())).get_info_extractor("Youtube")
    pool.submit(warm)
    for line in sys.stdin:
        d = json.loads(line)
        if "drop" in d:
            dropped.add(d["drop"])
        else:
            pool.submit(run, d)
    os._exit(0)


if __name__ == "__main__":
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]     # соседние модули ноты сюда не нужны
    main()
