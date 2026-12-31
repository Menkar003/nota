"""Загрузчик с YouTube — отдельный процесс.

yt-dlp разбирает мегабайты страниц и скриптов; внутри ноты он отбирал время у окна, и всё подёргивалось.
Здесь две половины: Loader (в ноте) шлёт задания строками JSON, main() (в процессе) качает файлы и отвечает.
Вход в аккаунт передаётся только по каналу между ними, на диск и в журнал не попадает. Закрылась нота — канал закрылся, процесс вышел.
"""
from __future__ import annotations

import json
import os
import queue
import re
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
FORMATS["quick"] = FORMATS["rich"]
CHUNK = 5 * 1024 ** 2              # делится на flow.BLOCK
MOST = 3 * 1024 ** 3               # больше не бывает даже у часового клипа: не дать забить диск


class Dropped(Exception):
    """Песня больше не нужна (перелистнули)."""


class Failed(Exception):
    """Не загрузилось; said — предупреждения yt-dlp."""

    def __init__(self, text, said=""):
        super().__init__(text)
        self.said = said


def robot(e) -> bool:
    """YouTube не пускает без аккаунта: слишком много запросов с этого адреса."""
    return bool(re.search(r"not a bot|Sign in to confirm you|\b429\b", str(e), re.I))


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
        from .win import python
        if self.proc is not None and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen([python(), "-u", os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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

    def look(self, vid, cookie="", key=0):
        """Песню, похоже, сейчас нажмут: взять ссылку заранее. cookie — если без аккаунта не пускают."""
        with self.lock:
            try:
                self._up()
                self._send(dict(look=vid, cookie=cookie, key=key))
            except OSError:
                pass

    def get(self, vid, kind, to="", alive=lambda: True, best="", have=False, cookie="", key=0, thrifty=False, began=None, spare=False) -> dict:
        """Скачать и вернуть {"format", "abr", "best", "formats", "said"}. best — куда положить звук Premium.

        began получит {"began": адрес, "took", "height", …}, как только можно играть. Клип (picture) не кончается, пока alive().
        spare — есть ещё путь через аккаунт: на «ты не робот?» не перебирать остальные способы, а сразу сказать."""
        q: queue.Queue = queue.Queue()
        with self.lock:
            self._up()
            self.no += 1
            no = self.no
            self.asked[no] = q
            try:
                self._send(dict(id=no, vid=vid, kind=kind, to=str(to), best=str(best), have=have, cookie=cookie, key=key, thrifty=thrifty, spare=spare))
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
                if "again" in d:
                    print(f"nota: {vid}: YouTube закрыл ссылку ({d['again']}), беру новую")
                    continue
                if "began" in d:
                    if began:
                        began(d)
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


WAYS = {                           # на какой секунде какой способ пускать, если прежние молчат; не вышло — следующий сразу
    "plain": ((0, "plain"), (2, "plain"), (4, "wide")),
    "picture": ((0, "picture"), (3, "picture-wide")),
    "rich": ((0, "quick"), (3, "rich")),         # quick — 1,8 с, rich спрашивает два вида плеера и ещё их настройки — 4 с (31.12)
}
_free: dict = {}                   # (вид, вход) → свободные сеансы yt-dlp
_links: dict = {}                  # ссылки про запас: (видео, вход) → Link
LIFE = 1800                        # сколько секунд такая ссылка годится (сама она живёт часов шесть; закроют — возьмём новую)
_guard = threading.Lock()
_answer = 0.0                      # за сколько секунд пришла прошлая ссылка
_speed = 0.0                       # сколько байт в секунду шло в последнее время


class Link:
    """Ссылка на песню, взятая заранее (на строку навели мышь)."""

    def __init__(self):
        self.born, self.done, self.ydl, self.info = time.monotonic(), threading.Event(), None, None


def _session(kind, cookie):
    import yt_dlp
    opts = dict(quiet=True, noprogress=True, noplaylist=True, logger=_Quiet(), socket_timeout=10, format=FORMATS[kind])
    if kind in ("plain", "picture") and not cookie:   # входа этот клиент не умеет; этот отвечает за полсекунды; обычный набор (wide) решает загадки и ждёт рекламу — секунд 7
        opts["extractor_args"] = {"youtube": {"player_client": ["visionos"]}}
    elif kind == "quick":
        opts["extractor_args"] = {"youtube": {"player_client": ["web_music"], "player_skip": ["configs"]}}
    elif kind == "rich":
        opts["extractor_args"] = {"youtube": {"player_client": ["web_music", "default"]}}
    ydl = yt_dlp.YoutubeDL(opts)
    if cookie:
        from http.cookiejar import Cookie
        for part in cookie.split("; "):
            k, _, v = part.partition("=")
            ydl.cookiejar.set_cookie(Cookie(0, k, v, None, False, ".youtube.com", True, True, "/", True, True, None, False, None, None, {}))
    return ydl


def _take(kind, key=0, cookie=""):
    """Свободный сеанс; им пользуется только взявший, потом _give."""
    with _guard:
        for k in [k for k in _free if k[0] == kind and k[1] != key]:       # вход сменился
            del _free[k]
        if box := _free.get((kind, key)):
            return box.pop()
    ydl = _session(kind, cookie)
    ydl.nota = (kind, key)
    return ydl


def _give(ydl):
    with _guard:
        box = _free.setdefault(ydl.nota, [])
        if len(box) < 4:
            box.append(ydl)


def _ask(vid, kind, key=0, cookie=""):
    """→ (сеанс, что ответил YouTube). Сеанс, на котором не вышло, больше не берётся."""
    if kind in ("plain", "quick"):
        with _guard:
            link = _links.pop((vid, key), None)
        if link and time.monotonic() - link.born < LIFE and link.done.wait(12) and link.info:
            return link.ydl, link.info
    ydl = _take(kind, key, cookie)
    try:
        return ydl, ydl.extract_info("https://music.youtube.com/watch?v=" + vid, download=False)
    except Exception as e:
        e.said = " | ".join(ydl.params["logger"].said)
        raise


def _opens(ydl, info) -> bool:
    """Пускает ли ссылка. Каждая третья бывает закрыта (403), и узнать это лучше до нажатия: новая — это ещё 0,8–2,4 с тишины."""
    from yt_dlp.networking import Request
    from yt_dlp.networking.exceptions import HTTPError, TransportError
    time.sleep(max(0.0, min(10.0, float(info.get("available_at") or 0) - time.time())))
    try:
        with ydl.urlopen(Request(info["url"], headers={**(info.get("http_headers") or {}), "Range": f"bytes=0-{CHUNK - 1}"})) as r:
            r.read(1024)
        return True
    except HTTPError:
        return False
    except TransportError:                           # сеть моргнула — ссылка ни при чём
        return True


def _ready_link(vid, key=0, cookie=""):
    """Взять ссылку заранее; качать — только если песню нажмут."""
    with _guard:
        now = time.monotonic()
        for v in [v for v, x in _links.items() if x.done.is_set() and now - x.born > LIFE]:
            del _links[v]
        if (vid, key) in _links:
            return
        if len(_links) > 30:                         # самую старую — забыть
            if not (old := next((v for v, x in _links.items() if x.done.is_set()), None)):
                return
            del _links[old]
        link = _links[vid, key] = Link()
    try:
        for _ in range(3):
            ydl = _take("quick" if cookie else "plain", key, cookie)
            info = ydl.extract_info("https://music.youtube.com/watch?v=" + vid, download=False)
            if _opens(ydl, info):
                link.ydl, link.info = ydl, info
                break
        else:
            raise Failed("ссылка закрыта")
    except Exception:  # noqa: BLE001                # нажмут — попробует обычным путём
        with _guard:
            _links.pop((vid, key), None)
    finally:
        link.done.set()


def _race(job, alive):
    """Ссылка от того способа, который ответит первым."""
    global _answer
    q, ways, out, since, err = queue.Queue(), list(WAYS[job["kind"]]), 0, time.monotonic(), None
    over = threading.Event()
    slack = max(0.0, _answer * 1.8 - 2)           # сеть медленная и ответы всегда долгие — второй запрос её только займёт

    def go(kind):
        try:
            got = _ask(job["vid"], kind, job["key"], job["cookie"])
        except Exception as e:  # noqa: BLE001
            q.put((None, e))
            return
        if over.is_set():
            _give(got[0])
        q.put((got, None))
    try:
        while True:
            if ways and (not out or time.monotonic() - since >= ways[0][0] + (slack if out else 0)):
                threading.Thread(target=go, args=(ways.pop(0)[1],), daemon=True).start()
                out += 1
            try:
                got, e = q.get(timeout=0.1)
            except queue.Empty:
                if not alive():
                    raise Dropped from None
                continue
            if got:
                took = time.monotonic() - since
                _answer = min(5.0, took) if job["kind"] == "plain" and took > 0.1 else _answer      # 0 — ссылка была про запас
                return got
            out, err = out - 1, e
            if job.get("spare") and robot(e):
                raise e
            if not ways and not out:
                raise err
    finally:
        over.set()


def _size(ydl, f) -> int:
    from yt_dlp.networking import Request
    n = int(f.get("filesize") or 0)
    if not n and (m := re.search(r"[?&]clen=(\d+)", f["url"])):
        n = int(m[1])
    if not n:
        with ydl.urlopen(Request(f["url"], headers={**(f.get("http_headers") or {}), "Range": "bytes=0-1"})) as r:
            m = re.search(r"/(\d+)$", r.headers.get("Content-Range") or "")
            n = int(m[1]) if m else 0
    if not n:
        raise Failed("размер файла неизвестен")
    if n > MOST:
        raise Failed("файл слишком большой")
    return n


def _films(info) -> list:
    """Клип в разном качестве: от лучшего к худшему, по одному на высоту."""
    out = {}
    for f in info.get("formats") or []:
        h = f.get("height") or 0
        if f.get("acodec") == "none" and str(f.get("vcodec")).startswith("avc1") and f.get("protocol") == "https" and 200 < h <= 720:
            if h not in out or (f.get("tbr") or 0) < (out[h].get("tbr") or 0):        # 60 кадров тяжелее, а разницы за словами не видно
                out[h] = f
    return [out[h] for h in sorted(out, reverse=True)] or [info]


def _step(films, thrifty) -> int:
    """С какого качества начать клип."""
    if thrifty:
        return next((i for i, f in enumerate(films) if (f.get("height") or 0) <= 360), len(films) - 1)
    if not _speed:
        return min(1, len(films) - 1)
    return next((i for i, f in enumerate(films) if (f.get("tbr") or 1000) * 125 * 2 < _speed), len(films) - 1)


def _grab(job, alive, say, server) -> dict:
    """Скачать звук в файл или держать клип в памяти, пока его смотрят. Играть можно сразу: адрес уходит в began.

    YouTube случайно невзлюбит сеанс yt-dlp целиком: 403 на любую его ссылку, даже посреди песни,
    а соседний сеанс в ту же секунду качает (2026-12-28). Поэтому на 403 — новый сеанс, и дальше с того же места."""
    global _speed
    from yt_dlp.networking import Request
    from yt_dlp.networking.exceptions import HTTPError, TransportError
    from yt_dlp.utils import DownloadError
    film = job["kind"] == "picture"
    ydl = flow = info = None
    part, last, fails, step, was = "", time.monotonic(), 0, -1, None
    try:
        while True:
            if not alive():
                raise Dropped
            try:
                if info is None:                          # ссылки ещё нет или она закрылась
                    t = time.monotonic()
                    ydl, info = _race(job, alive)
                    took = time.monotonic() - t
                    if film:
                        films = _films(info)
                        step = _step(films, job["thrifty"]) if step < 0 else min(step, len(films) - 1)
                        f = films[step]
                    else:
                        f = info
                        if was:                           # посреди песни — тот же самый файл
                            f = next((x for x in info.get("formats") or [] if x.get("format_id") == was[0]), info)
                    best = str(f.get("format_id", "")).split("-")[0] in ("774", "141")
                    res = dict(format=str(f.get("format_id")), abr=float(f.get("abr") or 0), best=best, said=" | ".join(ydl.params["logger"].said),
                               formats=sorted({str(x.get("format_id")) for x in info.get("formats") or [] if x.get("vcodec") == "none"}))
                    if job["kind"] == "rich" and not best and job["have"]:
                        return res                        # лучше того, что есть, не дают — не качать
                if flow is None or was != (f.get("format_id"), _size(ydl, f)):
                    was = (f.get("format_id"), _size(ydl, f))
                    old = flow
                    if not film:
                        os.makedirs(os.path.dirname(job["to"]), exist_ok=True)
                        part = f"{job['to']}.{os.getpid()}.{job['id']}.part"
                    flow = Flow(was[1], ("video/" if film else "audio/") + ("mp4" if f.get("ext") in ("mp4", "m4a") else "webm"), part)
                    say(began=server.add(flow), took=round(took, 2), height=f.get("height") or 0, size=was[1], **res)
                    slow, spent, came = False, 0.0, 0
                    if old:                               # плеер сначала перейдёт на новый адрес
                        threading.Timer(3, server.drop, (old,)).start()
                pause = float(f.get("available_at") or 0) - time.time()          # раньше срока ссылка закрыта
                if 0 < pause < 10:
                    time.sleep(pause)
                if slow:                                  # картинка не поспевает — качеством ниже
                    slow, spent, came = False, 0.0, 0
                    if step + 1 < len(films):
                        step += 1
                        f = films[step]
                        continue
                todo = flow.gap()
                if todo is None:
                    if not film:
                        flow.finish(job["best"] if best and job["best"] else job["to"])
                        return res
                    with flow.cond:                       # впереди запас есть — ждать, пока досмотрят
                        flow.cond.wait(0.3)
                    last = time.monotonic()
                    continue
                if (film or not flow.asked) and server.hungry():       # сначала — то, что слушают
                    time.sleep(0.05)
                    last = time.monotonic()
                    continue
                i, at = todo[0], todo[0] * BLOCK
                head = dict(f.get("http_headers") or {})
                # кусками: один большой файл YouTube нарочно отдаёт со скоростью просмотра
                head["Range"] = f"bytes={at}-{min(was[1], todo[1] * BLOCK, at + CHUNK) - 1}"
                end = min(todo[1], i + CHUNK // BLOCK)
                t, n = time.monotonic(), 0
                with ydl.urlopen(Request(f["url"], headers=head)) as r:
                    if r.status != 206 and i:
                        raise TransportError("сервер не дал кусок")
                    while i < end:
                        want = min(BLOCK, was[1] - i * BLOCK)
                        data = b""
                        while len(data) < want and (more := r.read(want - len(data))):
                            data += more
                        if len(data) < want:
                            raise TransportError("файл пришёл не целиком")
                        flow.put(i, data)
                        if film:                          # за последние 4 с пришло меньше, чем нужно картинке
                            spent, came = spent + time.monotonic() - max(t, last), came + want
                            if spent > 4:
                                slow = came / spent < (f.get("tbr") or 0) * 125 * 1.1 and 0 <= flow.got.find(0, flow.need) < flow.need + 60
                                spent, came = 0.0, 0
                        i, n, last, fails = i + 1, n + want, time.monotonic(), 0
                        if not alive():
                            raise Dropped
                        need = flow.need
                        if (flow.asked and not flow.got[need] and not i <= need < i + 16) or slow or ((film or not flow.asked) and server.hungry()):
                            break                         # плеер ушёл в другое место — качать там
                if n > 1 << 18:
                    now = n / max(0.001, time.monotonic() - t)
                    _speed = now if not _speed else _speed * 0.6 + now * 0.4
            except (HTTPError, TransportError, DownloadError) as e:
                # начатую песню терпеть дольше: сеть могла пропасть на минуту
                why = (getattr(e, "exc_info", None) or (0, None))[1]
                net = not isinstance(e, DownloadError) or (isinstance(getattr(why, "cause", None), TransportError) and not isinstance(why.cause, HTTPError))
                if time.monotonic() - last > (60 if flow else 12) or (flow is None and not net):
                    raise
                fails += 1
                if isinstance(e, HTTPError):
                    say(again=e.status)
                if isinstance(e, HTTPError) or fails > 2:
                    info = None                           # сеанс не возвращаем: на нём не вышло
                if fails > 1:
                    time.sleep(min(2, fails * 0.3))
    except BaseException:
        if flow:
            server.drop(flow)
        raise
    finally:
        if info is not None:
            _give(ydl)
        if part:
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
            say(no, **_grab(job, lambda: no not in dropped, lambda **d: say(no, **d), server))
        except Dropped:
            say(no, error="не нужна")
        except Exception as e:  # noqa: BLE001
            say(no, error=str(e)[:400] or type(e).__name__, said=getattr(e, "said", ""))
        dropped.discard(no)

    pool, server = ThreadPoolExecutor(8), Server()

    def warm():                                      # yt-dlp грузится долго — разбудить заранее
        import yt_dlp
        yt_dlp.YoutubeDL(dict(quiet=True, logger=_Quiet())).get_info_extractor("Youtube")
    pool.submit(warm)
    for line in sys.stdin:
        d = json.loads(line)
        if "drop" in d:
            dropped.add(d["drop"])
        elif "look" in d:
            pool.submit(_ready_link, d["look"], d.get("key") or 0, d.get("cookie") or "")
        else:
            pool.submit(run, d)
    os._exit(0)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # PYTHONSAFEPATH=1 (zapusk.sh) её убирает
    if sys.platform == "win32":
        import win  # noqa: F401 — соседний файл: без чёрных окошек и с терпением к антивирусу
    from flow import BLOCK, Flow, Server  # noqa: F401
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]     # соседние модули ноты сюда не нужны
    main()
