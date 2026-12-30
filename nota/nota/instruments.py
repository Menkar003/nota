"""zen: «живые» инструменты — барабаны вспыхивают на ударах, на грифах баса и гитары горят ноты,
сыгранные ноты вылетают вверх. Данные — из разбора Demucs (separate.py), считаются в фоне один раз.
"""
from __future__ import annotations

import base64

import functools

import numpy as np
import bisect
import hashlib
import math
import json
import os
import random
import subprocess
import threading
import time
from pathlib import Path

from . import gamecheck

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from .kind import NAME
from . import report

ROOT = Path(__file__).resolve().parent.parent
SEP_PY = ROOT / ".sep" / "bin" / "python"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / NAME / "instr"

C_BASS, C_GTR, C_DRUM = "#ff9f43", "#4cc9d8", "#e056fd"
C_DIM, C_STRING, C_FRET = "#2a2a3c", "#4a4a62", "#333348"


VERSION = 2   # как в separate.py: старые разборы (без громкости дорожек) делаются заново


def _load(f: Path) -> dict | None:
    try:
        d = json.loads(f.read_text())
    except Exception:
        return None
    return d if d.get("version", 1) >= VERSION else None


def available() -> bool:
    return SEP_PY.exists()


def _key(uid: str, path: str) -> Path:
    try:
        st = os.stat(path)
        stamp = f"{st.st_mtime}:{st.st_size}"
    except OSError:
        stamp = ""
    return CACHE / (hashlib.sha1(f"{uid}|{stamp}".encode()).hexdigest() + ".json")


class Analyzer:
    """Разбор песен в фоне: один постоянный процесс separate.py --serve (модель грузится один раз),
    до 2 песен в работе, остальные ждут в очереди. Простой 5 минут — процесс закрывается."""

    IDLE = 300
    INFLIGHT = 2

    def __init__(self):
        self.lock = threading.RLock()
        self.queue: list = []
        self.inflight: dict = {}
        self.failed: set = set()
        self.on_done = None  # callback(uid)
        self.proc = None
        self._idle_timer = None
        self._n = 0

    @property
    def busy(self):
        return next(iter(self.inflight), None)

    def cached(self, tr) -> dict | None:
        return _load(_key(tr.uid, tr.path))

    def state(self, tr) -> str:
        if tr.uid in self.failed:
            return "fail"
        if tr.uid in self.inflight:
            return "busy"
        return "wait"

    def _needed(self, tr) -> bool:
        return available() and tr.uid not in self.failed and tr.uid not in self.inflight and self.cached(tr) is None

    def request(self, tr, front=False):
        with self.lock:
            if not self._needed(tr):
                return
            self.queue = [t for t in self.queue if t.uid != tr.uid]
            if front:
                self.queue.insert(0, tr)
            else:
                self.queue.append(tr)
        self._pump()

    def plan(self, tracks):
        """Нужны именно эти (по порядку): лишнее из очереди убрать, недостающее добавить."""
        with self.lock:
            seen, q = set(), []
            for tr in tracks:
                if tr.uid not in seen and self._needed(tr):
                    seen.add(tr.uid)
                    q.append(tr)
            self.queue = q
        self._pump()

    def _start(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            ["nice", "-n", "19", "ionice", "-c3", str(SEP_PY), str(ROOT / "nota" / "separate.py"), "--serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1,
            start_new_session=True)  # своя группа процессов: при выходе убрать вместе с помощниками
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _pump(self):
        with self.lock:
            if self._idle_timer:
                self._idle_timer.cancel()
                self._idle_timer = None
            if (self.queue or self.proc is not None) and gamecheck.running():
                # идёт игра: видеокарту не трогать — разбор выключить, что было в работе — обратно в очередь
                self.queue = list(self.inflight.values()) + [t for t in self.queue if t.uid not in self.inflight]
                self.inflight.clear()
                p, self.proc = self.proc, None
                if p is not None:
                    import signal
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except Exception:
                        pass
                self._idle_timer = threading.Timer(30, self._pump)  # проверить снова через 30 с
                self._idle_timer.daemon = True
                self._idle_timer.start()
                return
            while self.queue and len(self.inflight) < self.INFLIGHT:
                tr = self.queue.pop(0)
                if not self._needed(tr):
                    continue
                if self.proc is None or self.proc.poll() is not None:
                    try:
                        self._start()
                    except Exception:
                        report.oops("запуск разбора инструментов")
                        self.failed.add(tr.uid)
                        continue
                dst = _key(tr.uid, tr.path)
                dst.unlink(missing_ok=True)  # старая версия разбора
                job = {"id": tr.uid, "src": tr.path, "dst": str(dst), "start": tr.start, "end": tr.end}
                try:
                    self.proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
                    self.proc.stdin.flush()
                    self.inflight[tr.uid] = tr
                except Exception:
                    report.oops("задание разбору инструментов")
                    self.proc = None
                    self.queue.insert(0, tr)
                    break
            if not self.queue and not self.inflight and self.proc is not None:
                self._idle_timer = threading.Timer(self.IDLE, self.close)
                self._idle_timer.daemon = True
                self._idle_timer.start()

    def _read(self, proc):
        for line in proc.stdout:
            try:
                d = json.loads(line)
            except Exception:
                continue
            uid = d.get("id")
            with self.lock:
                self.inflight.pop(uid, None)
                if "fail" in d:
                    self.failed.add(uid)
            if self.on_done:
                try:
                    self.on_done(uid)
                except Exception:
                    report.oops("готовый разбор инструментов")
            self._pump()
        # процесс закончился: что было в работе — вернуть в очередь (если не закрывали сами)
        with self.lock:
            if self.proc is proc:
                self.proc = None
                lost = list(self.inflight.values())
                self.inflight.clear()
                self._crashes = getattr(self, "_crashes", 0) + 1
                if self._crashes > 3:  # падает раз за разом — эти песни не мучить
                    self.failed.update(tr.uid for tr in lost)
                else:
                    self.queue = lost + self.queue
        if self.queue:
            self._pump()

    def close(self, kill=False):
        """Простой — закрыть вход (доделает и выйдет); выход из nota — убить сразу (kill)."""
        with self.lock:
            p, self.proc = self.proc, None
            self.inflight.clear()
            if self._idle_timer:
                self._idle_timer.cancel()
        if p is None:
            return
        try:
            p.stdin.close()
        except Exception:
            pass
        if kill:
            import signal
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass


class Notes:
    def __init__(self, lst):
        self.lst = lst
        self.starts = [n[0] for n in lst]

    def at(self, pos):
        i = bisect.bisect_right(self.starts, pos) - 1
        if i >= 0 and self.lst[i][1] >= pos:
            return self.lst[i]
        return None

    def started(self, a, b):
        i = bisect.bisect_right(self.starts, a)
        j = bisect.bisect_right(self.starts, b)
        return self.lst[i:j]


class Scene:
    """Состояние картинки: данные песни + летящие ноты.

    mode: «band» — барабаны и грифы, «speakers» — колонки (электроника), «mc» — нотные блоки Minecraft,
    «auto» — решить по звуку: гитары почти нет, а синтов много → колонки.
    """

    def __init__(self):
        self.data = None
        self.bass = self.gtr = self.keys = None
        self.hits = {}
        self.env = {}
        self.particles: list = []
        self.last_pos = None
        self.want = "band"
        self.mode = "band"
        self.backdrop = ""      # fire / winter / ambient — фон по жанру
        self.fx: dict = {}       # состояние фона (огонь, снег)
        self.sig = None
        self.bump: dict = {}

    def set(self, data, mode=None, backdrop=None):
        if mode is not None:
            self.want = mode
        if backdrop is not None:
            self.backdrop = backdrop
        self.data = data
        self.particles = []
        self.last_pos = None
        self.bump = {}
        self.env = {}
        if data:
            self.bass = Notes(data.get("bass", []))
            self.gtr = Notes(data.get("guitar", []))
            self.keys = Notes(data.get("keys", []))
            self.hits = {k: ([h[0] for h in v], [h[1] for h in v]) for k, v in data.get("drums", {}).items()}
            for k, v in data.get("env", {}).items():
                try:
                    self.env[k] = base64.b64decode(v)
                except Exception:
                    report.oops("громкости инструментов")
        self.mode = self.want
        if self.want == "auto":
            sh = (data or {}).get("share") or {}
            synth = sh.get("other", 0) + sh.get("piano", 0)
            self.mode = "speakers" if sh and sh.get("guitar", 1) < 0.1 and synth > 0.1 else "band"

    def level(self, name, pos) -> float:
        """Громкость дорожки 0…1 в момент pos (плавно между отсчётами)."""
        e = self.env.get(name)
        if not e:
            return 0.0
        x = pos * 20
        i = int(x)
        if i < 0 or i >= len(e) - 1:
            return 0.0
        f = x - i
        return (e[i] * (1 - f) + e[i + 1] * f) / 255

    def hit_level(self, name, pos, decay=0.18):
        if name not in self.hits:
            return 0.0
        ts, vs = self.hits[name]
        i = bisect.bisect_right(ts, pos + 0.02) - 1
        if i < 0:
            return 0.0
        dt = pos - ts[i]
        return max(0.0, min(vs[i], 1.0) * (1 - dt / decay)) if dt < decay else 0.0


@functools.lru_cache(maxsize=65536)
def _mix_q(c1: str, c2: str, f: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * f) for x, y in zip(a, b))


def _mix(c1: str, c2: str, f: float) -> str:
    return _mix_q(c1, c2, round(max(0.0, min(f, 1.0)) * 64) / 64)


def render(scene: Scene, pos: float, playing: bool, w: int, h: int, bg: str, status: str = "") -> Text:
    if scene.mode == "mc":
        return render_mc(scene, pos, playing, w, h, bg, status)
    if scene.backdrop == "ambient":
        return render_ambient(scene, pos, playing, w, h, bg)
    if scene.backdrop == "fire":
        return render_fire(scene, pos, playing, w, h, bg, status)
    if scene.backdrop == "winter":
        cv = Canvas(w, h)
        winter_bg(scene, cv, pos, playing)
        t, scene.sig = cv.to_text(bg)
        return t
    return None   # своего фона нет — в zen будет спектр


def has_backdrop(scene: Scene) -> bool:
    return scene.mode == "mc" or scene.backdrop in ("fire", "winter", "ambient")


# ======================= пиксельный холст (полублоки ▀: 1 клетка = 2 пикселя) =======================
class Canvas:
    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.px = [[None] * w for _ in range(h * 2)]
        self.ch: dict = {}

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h * 2:
            self.px[y][x] = c

    def get(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h * 2:
            return self.px[y][x]
        return None

    def text(self, x, y, s, fg, bold=True):
        for k, c in enumerate(s):
            if 0 <= x + k < self.w and 0 <= y < self.h:
                self.ch[(x + k, y)] = (c, fg, bold)

    def to_text(self, bg: str) -> tuple["CanvasText", int]:
        lines = []
        for y in range(self.h):
            top, bot = self.px[2 * y], self.px[2 * y + 1]
            line, run, cur = [], [], None
            chs = self.ch
            for x in range(self.w):
                a, b = top[x], bot[x]
                c = chs.get((x, y)) if chs else None
                if c:
                    under = _mix(a or bg, b or bg, 0.5) if (a or b) else None
                    st = ("bold " if c[2] else "") + c[1] + (f" on {under}" if under else "")
                    ch = c[0]
                elif a is None and b is None:
                    ch, st = " ", None
                elif a == b:
                    ch, st = "█", a
                elif b is None:
                    ch, st = "▀", a
                elif a is None:
                    ch, st = "▄", b
                else:
                    ch, st = "▀", f"{a} on {b}"
                if st != cur and run:
                    line.append(("".join(run), cur))
                    run = []
                cur = st
                run.append(ch)
            if run:
                line.append(("".join(run), cur))
            lines.append(tuple(line))
        lines = tuple(lines)
        return CanvasText(lines, bg), hash((lines, bg))


@functools.lru_cache(maxsize=8192)
def _style(s):
    return Style.parse(s) if s else None


class CanvasText:
    """Готовый кадр холста: строки из (текст, стиль) — без медленного rich.Text."""
    __slots__ = ("lines", "bg")

    def __init__(self, lines, bg=None):
        self.lines, self.bg = lines, bg

    def _st(self, st):
        if self.bg and (st is None or " on " not in st):   # пустое и половинки — на фоне zen
            st = f"{st} on {self.bg}" if st else f"on {self.bg}"
        return _style(st)

    def segment_lines(self):
        return [[Segment(t, self._st(st)) for t, st in line] for line in self.lines]

    @property
    def plain(self):
        return "\n".join("".join(t for t, _ in l) for l in self.lines)

    def __rich_console__(self, console, options):
        for i, l in enumerate(self.lines):
            for t, st in l:
                yield Segment(t, self._st(st))
            if i < len(self.lines) - 1:
                yield Segment.line()


def _smooth(scene, key, v, fall=0.80):
    """Быстро вверх, плавно вниз — чтобы колонки не дрожали."""
    old = scene.bump.get(key, 0.0)
    v = max(v, old * fall)
    scene.bump[key] = v
    return v


CAB, CAB_EDGE = "#191922", "#2c2c3a"


# ======================= Minecraft: нотные блоки =======================
_TEX: dict = {}


def _tex(kind: str, B: int):
    """Текстура блока B×B: свой «шум» из палитры, всегда одинаковый."""
    key = (kind, B)
    if key in _TEX:
        return _TEX[key]
    rnd = random.Random(kind)
    dirt = ["#866043", "#79553a", "#966c4a", "#6b4a30"]
    pal = {
        "dirt": dirt,
        "stone": ["#7f7f7f", "#727272", "#8c8c8c", "#666666"],
        "sand": ["#dbd3a0", "#d1c68c", "#e3dbb0", "#c8bc84"],
        "wool": ["#e9ecec", "#dfe2e2", "#f4f6f6", "#d4d8d8"],
        "planks": ["#a2834f", "#8f7343", "#b08c55"],
        "note": ["#5a3a24", "#4e3220", "#63412a"],
        "juke": ["#5a3a24", "#4e3220", "#63412a"],
    }
    tex = [[None] * B for _ in range(B)]
    for y in range(B):
        for x in range(B):
            if kind == "grass":
                g = ["#5d9b3a", "#4f8a30", "#6bb045"]
                if y < max(B // 4, 2) or (y == max(B // 4, 2) and rnd.random() < 0.5):
                    c = rnd.choice(g)
                else:
                    c = rnd.choice(dirt)
            elif kind == "glass":
                edge = x in (0, B - 1) or y in (0, B - 1)
                c = "#cfeef5" if edge else ("#a8d8e4" if (x - y) in (1, 2) and 1 < x < B - 2 else "#24405a")
            elif kind == "planks":
                c = "#6b5530" if y % (B // 2) == B // 2 - 1 else rnd.choice(pal["planks"])
                if (y < B // 2 and x == B - 2) or (y >= B // 2 and x == 2):
                    c = "#7a6238"
            elif kind in ("note", "juke"):
                edge = x in (0, B - 1) or y in (0, B - 1)
                c = "#3a2414" if edge else rnd.choice(pal[kind])
                if kind == "note" and not edge and (x + y) % 3 == 0 and 1 < y < B - 2:
                    c = "#2a180c"     # тёмные «дырки» динамика
                if kind == "juke" and y == 1 and 1 < x < B - 2:
                    c = "#1a120c"     # щель для пластинки
                if kind == "juke" and not edge and y > 2 and abs(x - B / 2 + 0.5) + abs(y - B * 0.65) < B * 0.22:
                    c = "#8a5e3c"     # ромб
            else:
                c = rnd.choice(pal.get(kind, dirt))
            tex[y][x] = c
    _TEX[key] = tex
    return tex


def mc_note_color(n: int) -> str:
    """Цвет частицы ноты, как в игре: 0…24 — от зелёного по кругу к зелёному."""
    f = (n % 25) / 24
    r = max(0.0, math.sin(f * 2 * math.pi) * 0.65 + 0.35)
    g = max(0.0, math.sin((f + 1 / 3) * 2 * math.pi) * 0.65 + 0.35)
    b = max(0.0, math.sin((f + 2 / 3) * 2 * math.pi) * 0.65 + 0.35)
    return "#%02x%02x%02x" % (int(min(r, 1) * 255), int(min(g, 1) * 255), int(min(b, 1) * 255))


def _mc_pitch(midi: int) -> int:
    """Нота → номер нотного блока 0…24 (F#3…F#5), лишние октавы сдвигаем внутрь."""
    n = midi - 54
    while n < 0:
        n += 12
    while n > 24:
        n -= 12
    return n


def render_mc(scene: Scene, pos: float, playing: bool, w: int, h: int, bg: str, status: str = "") -> Text:
    """Ночь в Minecraft: звёзды, облака, ряд нотных блоков на своих подставках и проигрыватель."""
    cv = Canvas(w, h)
    PH = 2 * h
    B = 8 if h >= 11 else 6
    ground_y = PH - B
    blocks_y = ground_y - B
    now = time.monotonic()
    # небо
    for y in range(blocks_y + B):
        c = _mix("#070b22", "#1b2a5e", y / max(PH - 1, 1))
        for x in range(w):
            cv.set(x, y, c)
    rnd = random.Random(7)
    for _ in range(w * blocks_y // 40 + 3):
        x, y = rnd.randrange(w), rnd.randrange(max(blocks_y, 1))
        tw = 0.5 + 0.5 * math.sin(now * rnd.uniform(0.6, 1.8) + rnd.random() * 6)
        cv.set(x, y, _mix("#1b2a5e", "#ffffff", 0.3 + 0.6 * tw))
    if blocks_y >= 6:   # квадратная луна
        mx = w - 12
        for y in range(1, 6):
            for x in range(mx, mx + 5):
                cv.set(x, y, "#c9ccb8" if (x - mx, y) in ((1, 2), (3, 4)) else "#e8ecd8")
    for i in range(3):  # облака плывут
        cw = 14 + i * 4
        x0 = int((now * (1.2 + i * 0.4) + i * w / 3) % (w + cw)) - cw
        y0 = 1 + i * 2
        if y0 + 2 >= blocks_y:
            continue
        for y in range(y0, y0 + 2):
            for x in range(x0, x0 + cw):
                cv.set(x, y, "#3c4878")
    # слоты: (что играет, подставка) — как в игре: камень=бочка, песок=малый, стекло=тарелки,
    # доски=контрабас, шерсть=гитара, земля=арфа (мелодия)
    pitch = B + 4
    nslots = max((w - 4) // pitch, 3)
    fixed = [("kick", "stone"), ("snare", "sand"), ("hat", "glass"), ("bass", "planks"), ("guitar", "wool")]
    if scene.data:
        sh = scene.data.get("share", {})
        fixed = [f for f in fixed if not (f[0] == "guitar" and not scene.data.get("guitar"))
                 and not (f[0] == "bass" and not scene.data.get("bass"))
                 and not (f[0] in ("kick", "snare", "hat") and sh.get("drums", 0) < 0.03)]
    fixed = fixed[:max(nslots - 3, 0)]
    harps = max(nslots - len(fixed) - 1, 1)
    slots = fixed[:]
    mid = len(slots) + harps // 2
    slots += [("harp", "dirt")] * harps
    slots.insert(min(mid, len(slots)), ("juke", "grass"))
    x_start = (w - len(slots) * pitch + 4) // 2
    # что звучит сейчас
    act, started = {}, []
    if scene.data and playing:
        for k in ("kick", "snare", "hat"):
            act[k] = scene.hit_level(k, pos, 0.15)
        for k, nts in (("bass", scene.bass), ("guitar", scene.gtr), ("harp", scene.keys)):
            if nts is None:
                continue
            cur = nts.at(pos)
            act[k] = 0.0 if not cur else max(0.0, 1 - (pos - cur[0]) / 0.25)
            if cur and k == "harp":
                act["harp_n"] = _mc_pitch(cur[2])
        if scene.last_pos is not None and 0 < pos - scene.last_pos < 1.0:
            a, b = scene.last_pos, pos
            for k in ("kick", "snare", "hat"):
                ts = scene.hits.get(k, ([], []))[0]
                if bisect.bisect_right(ts, b) > bisect.bisect_right(ts, a):
                    started.append((k, {"kick": 0, "snare": 12, "hat": 24}[k]))
            for k, nts in (("bass", scene.bass), ("guitar", scene.gtr), ("harp", scene.keys)):
                if nts is not None:
                    for nn in nts.started(a, b)[-2:]:
                        started.append((k, _mc_pitch(nn[2])))
        scene.last_pos = pos
    elif not playing:
        scene.last_pos = None
    harp_i = 0
    slot_x = {}
    for i, (kind, under) in enumerate(slots):
        x0 = x_start + i * pitch
        lvl = 0.0
        if kind == "harp":
            hn = act.get("harp_n")
            lvl = act.get("harp", 0.0) if hn is not None and hn % harps == harp_i else 0.0
            slot_x.setdefault("harp", []).append(x0)
            harp_i += 1
        elif kind == "juke":
            lvl = 0.25 if playing else 0.0
            slot_x["juke"] = [x0]
        else:
            lvl = act.get(kind, 0.0)
            slot_x[kind] = [x0]
        lift = 1 if lvl > 0.6 and kind != "juke" else 0
        top = _tex("juke" if kind == "juke" else "note", B)
        for y in range(B):
            for x in range(B):
                c = top[y][x]
                if c:
                    cv.set(x0 + x, blocks_y + y - lift, _mix(c, "#fff3b0", 0.5 * lvl))
        sub = _tex(under, B)
        for y in range(B):
            for x in range(B):
                if sub[y][x]:
                    cv.set(x0 + x, ground_y + y, sub[y][x])
    # земля между слотами — трава
    grass = _tex("grass", B)
    used = {x for i in range(len(slots)) for x in range(x_start + i * pitch, x_start + i * pitch + B)}
    for x in range(w):
        if x in used:
            continue
        for y in range(B):
            cv.set(x, ground_y + y, grass[y][(x - x_start) % B])
    # частицы нот: вылетают над блоком и поднимаются
    for kind, n in started:
        xs = slot_x.get(kind)
        if not xs:
            continue
        x0 = xs[n % len(xs)] if kind == "harp" else xs[0]
        scene.particles.append([x0 + B // 2, blocks_y // 2 - 1, now, mc_note_color(n), "♪", random.uniform(-0.5, 0.5)])
    if playing and slot_x.get("juke") and (not scene.particles or now - scene.particles[-1][2] > 0.6):
        if random.random() < 0.08:
            scene.particles.append([slot_x["juke"][0] + B // 2, blocks_y // 2 - 1, now,
                                    mc_note_color(random.randrange(25)), "♫", random.uniform(-0.5, 0.5)])
    life = 1.1
    alive = []
    for p in scene.particles:
        age = now - p[2]
        if age > life:
            continue
        alive.append(p)
        y = int(p[1] - age * 2.2)
        if y < 0:
            continue
        cv.text(int(p[0] + p[5] * age * 3), y, p[4], _mix(p[3], "#1b2a5e", max(0.0, age / life - 0.5) * 2))
    scene.particles = alive[-60:]
    if status and not scene.data:
        cv.text(max((w - len(status)) // 2, 0), 0, status, "#ffff55", bold=False)
    t, scene.sig = cv.to_text(bg)
    return t


# ======================= фоны по жанру =======================
def _loud(scene, pos, playing, keys=("drums", "bass", "guitar", "other", "vocals")) -> float:
    if not playing or not scene.env:
        return 0.0
    vals = [scene.level(k, pos) for k in keys if k in scene.env]
    return sum(vals) / len(vals) if vals else 0.0


def _dt(scene, key="t"):
    now = time.monotonic()
    last = scene.fx.get(key, now)
    scene.fx[key] = now
    return min(max(now - last, 0.0), 0.1), now


def _started_hits(scene, name, pos, key):
    """Сколько ударов name случилось с прошлого кадра."""
    lp = scene.fx.get(key)
    scene.fx[key] = pos
    if lp is None or not (0 < pos - lp < 1.0):
        return 0
    ts = scene.hits.get(name, ([], []))[0]
    return bisect.bisect_right(ts, pos) - bisect.bisect_right(ts, lp)


# ---------- огонь (метал): огонь и дым снизу, усилители вместо грифов, искры на бочку ----------
FIRE_PAL = ["#070707", "#1f0707", "#2f0f07", "#470f07", "#571707", "#671f07", "#771f07", "#8f2707", "#9f2f07",
            "#af3f07", "#bf4707", "#c74707", "#df4f07", "#df5707", "#df5707", "#d75f07", "#d7670f", "#cf6f0f",
            "#cf770f", "#cf7f0f", "#cf8717", "#c78717", "#c78f17", "#c7971f", "#bf9f1f", "#bf9f1f", "#bfa727",
            "#bfa727", "#bfaf2f", "#b7af2f", "#b7b72f", "#b7b737", "#cfcf6f", "#dfdf9f", "#efefc7", "#ffffff"]


def _fire_step(scene, w, PH, inten):
    import numpy as np
    heat = scene.fx.get("heat")
    if heat is None or heat.shape != (PH, w):
        heat = np.zeros((PH, w), dtype=np.int16)
    rng = np.random.default_rng()
    top = len(FIRE_PAL) - 1
    src = int(top * min(max(inten, 0.0), 1.0))
    heat[-1] = np.clip(src - rng.integers(0, 7, w), 0, top)
    # высота пламени: чем громче, тем медленнее гаснет вверх
    # средняя потеря жара на пиксель вверх: тихо — пламя ниже, громко — до половины высоты
    loss = 36 / (PH * (0.45 + 0.55 * min(max(inten, 0.0), 1.0)))
    xs = np.arange(w)
    for y in range(PH - 1):
        # случайное округление: в среднем ровно loss (int() при loss < 0.5 давал 0 — пламя не гасло)
        dec = np.floor(rng.random(w) * loss * 2 + rng.random(w)).astype(np.int16)
        shift = rng.integers(-1, 2, w)
        heat[y] = np.maximum(heat[y + 1][(xs - shift) % w] - dec, 0)
    scene.fx["heat"] = heat
    return heat


def render_fire(scene: Scene, pos: float, playing: bool, w: int, h: int, bg: str, status: str = "") -> Text:
    cv = Canvas(w, h)
    PH = 2 * h
    dt, now = _dt(scene)
    loud = _smooth(scene, "fire:loud", max(_loud(scene, pos, playing), scene.fx.get("ext_loud", 0.0)), 0.9)
    kicks = _started_hits(scene, "kick", pos, "fire:lp") if playing else 0
    kick_lvl = scene.hit_level("kick", pos, 0.2) if playing else 0.0
    if not scene.hits and playing:   # без разбора: искры на всплесках низов из спектра
        kb = scene.fx.get("ext_bass", 0.0)
        kicks = 1 if kb - scene.fx.get("fire:kb", 0.0) > 0.18 else 0
        scene.fx["fire:kb"] = kb
    heat = _fire_step(scene, w, PH, (0.35 if playing else 0.22) + 0.55 * loud + 0.25 * kick_lvl)
    # дым наверху
    sh = int(PH * 0.45)
    if sh > 0:   # дым — сразу всей сеткой (numpy), рисуем только видимые клочья
        ys, xs = np.mgrid[0:sh, 0:w]
        v = np.sin(xs * 0.11 + now * 0.6 + ys * 0.35) * np.sin(xs * 0.05 - now * 0.25 + ys * 0.2)
        f = (v - 0.55) * 1.6 * (1 - ys / (PH * 0.45)) + 0.1
        for y, x in zip(*np.nonzero(v > 0.55)):
            cv.set(int(x), int(y), _mix(bg, "#3a3236", float(f[y, x])))
    # огонь
    top = len(FIRE_PAL) - 1
    pal = [FIRE_PAL[v] if v > 8 else _mix(bg, FIRE_PAL[v], v / 8) for v in range(len(FIRE_PAL))]
    px = cv.px
    for y in range(min(PH, len(px))):
        row = heat[y].tolist()
        out = px[y]
        for x in range(min(w, len(out))):
            v = int(row[x])
            if v > 2:
                out[x] = pal[v]
    # искры на бочку
    sparks = scene.fx.setdefault("sparks", [])
    for _ in range(min(kicks, 2) * 6):
        sparks.append([random.uniform(0, w), PH - 2, random.uniform(-8, 8), random.uniform(-30, -14), now])
    alive = []
    for sp in sparks:
        age = now - sp[4]
        if age > 1.2:
            continue
        sp[0] += sp[2] * dt
        sp[1] += sp[3] * dt
        sp[3] += 9 * dt  # чуть тянет вниз
        alive.append(sp)
        cv.set(int(sp[0]), int(sp[1]), _mix("#ffe9a0", "#ff4400", age / 1.2))
    scene.fx["sparks"] = alive[-150:]
    t, scene.sig = cv.to_text(bg)
    return t


# ---------- зимний лес (блэк / DSBM): ели, луна, снег ----------
def winter_bg(scene: Scene, cv: Canvas, pos: float, playing: bool):
    w, PH = cv.w, cv.h * 2
    dt, now = _dt(scene)
    loud = _smooth(scene, "win:loud", _loud(scene, pos, playing), 0.92)
    for y in range(PH):
        c = _mix("#04060c", "#1a2232", y / max(PH - 1, 1))
        for x in range(w):
            cv.set(x, y, c)
    rnd = random.Random(11)
    for _ in range(w * PH // 60):
        x, y = rnd.randrange(w), rnd.randrange(max(PH // 2, 1))
        cv.set(x, y, _mix("#1a2232", "#c8d0e0", 0.25 + 0.25 * math.sin(now * rnd.uniform(0.3, 1.2) + rnd.random() * 6)))
    # луна с ореолом (дышит под бас)
    bass = scene.level("bass", pos) if playing else 0.0
    mr = max(PH * 0.16, 2.5)
    mx, my = w * 0.78, PH * 0.28
    for y in range(int(my - mr * 3), int(my + mr * 3) + 1):
        for x in range(int(mx - mr * 3), int(mx + mr * 3) + 1):
            d = math.hypot(x + 0.5 - mx, y + 0.5 - my)
            if d <= mr:
                c = "#e6ecf2" if (x + y) % 5 else "#cdd5de"
                cv.set(x, y, c)
            elif d < mr * 3:
                g = (1 - (d - mr) / (mr * 2)) ** 2 * (0.22 + 0.25 * bass)
                base = cv.get(x, y) or "#0a0e18"
                cv.set(x, y, _mix(base, "#9fb0c8", g))
    # ели: дальний ряд светлее, ближний — почти чёрный
    for layer, (step, lo, hi, col) in enumerate(((7, 0.35, 0.6, "#111a26"), (11, 0.5, 0.95, "#070b11"))):
        r2 = random.Random(100 + layer)
        x = -r2.randrange(step)
        while x < w + step:
            th = int(PH * r2.uniform(lo, hi))
            cx = x + r2.uniform(-1.5, 1.5)
            for k in range(th):
                y = PH - 1 - k
                hw = (th - k) * 0.42 - (k % 4) * 0.5     # «ярусы» веток
                for xx in range(int(cx - hw), int(cx + hw) + 1):
                    cv.set(xx, y, col)
                cv.set(int(cx), y, col)
                # снег на ветках у ближних
                if layer == 1 and k % 4 == 3 and hw > 1.5:
                    cv.set(int(cx - hw), y, "#3a4656")
                    cv.set(int(cx + hw), y, "#3a4656")
            x += step + r2.randrange(step // 2 + 1)
    # сугробы
    for x in range(w):
        for y in (PH - 2, PH - 1):
            cv.set(x, y, "#8794a6" if (x * 7 + y) % 5 else "#a8b4c4")
    # снег: падает, качается; громче музыка — гуще и быстрее
    flakes = scene.fx.get("snow")
    if flakes is None or scene.fx.get("snow_w") != (w, PH):
        r3 = random.Random()
        flakes = [[r3.uniform(0, w), r3.uniform(0, PH), r3.uniform(2.5, 7), r3.uniform(0, 6), r3.random() < 0.35]
                  for _ in range(max(w * PH // 70, 15))]
        scene.fx["snow"], scene.fx["snow_w"] = flakes, (w, PH)
    speed = 1.0 + loud * 1.4 if playing else 0.6
    for f in flakes:
        f[1] += f[2] * dt * speed * (0.6 if f[4] else 1.0)
        f[0] += math.sin(now * 0.9 + f[3]) * dt * 2.2
        if f[1] >= PH - 2:
            f[1] -= PH
            f[0] = random.uniform(0, w)
        cv.set(int(f[0]) % w, int(f[1]), "#4a5464" if f[4] else "#c8d2de")


# ---------- эмбиент: медленные волны и звёзды, без инструментов ----------
def render_ambient(scene: Scene, pos: float, playing: bool, w: int, h: int, bg: str) -> Text:
    cv = Canvas(w, h)
    PH = 2 * h
    dt, now = _dt(scene)
    acc = getattr(scene, "accent", None) or "#3a7ab8"
    raw = _loud(scene, pos, playing, ("other", "piano", "bass", "vocals", "drums")) if scene.env else \
        (0.35 + 0.15 * math.sin(now * 0.5) if playing else 0.15)
    loud = _smooth(scene, "amb:loud", raw, 0.97)
    sky_top = bg
    for y in range(PH):
        c = _mix(sky_top, _mix(bg, acc, 0.22), y / max(PH - 1, 1))
        for x in range(w):
            cv.set(x, y, c)
    rnd = random.Random(5)
    for _ in range(w * PH // 50):
        x, y = rnd.randrange(w), rnd.randrange(max(int(PH * 0.45), 1))
        tw = 0.5 + 0.5 * math.sin(now * rnd.uniform(0.2, 0.9) + rnd.random() * 6)
        cv.set(x, y, _mix(bg, "#dfe8ff", 0.15 + 0.5 * tw))
    # падающая звезда изредка
    ss = scene.fx.get("shoot")
    if ss is None and random.random() < 0.004:
        ss = scene.fx["shoot"] = [random.uniform(w * 0.2, w), random.uniform(0, PH * 0.25), now]
    if ss is not None:
        age = now - ss[2]
        if age > 0.9:
            scene.fx["shoot"] = None
        else:
            for k in range(8):
                x, y = int(ss[0] - age * 60 + k * 1.6), int(ss[1] + age * 14 - k * 0.4)
                cv.set(x, y, _mix(bg, "#ffffff", (1 - k / 8) * (1 - age / 0.9)))
    # три слоя волн: дальний светлее и спокойнее
    layers = [(0.50, 0.050, 0.25, 0.22), (0.64, 0.075, 0.38, 0.42), (0.80, 0.11, 0.55, 0.70)]
    for i, (base, k, sp, cf) in enumerate(layers):
        amp = (1.2 + 5.0 * loud) * (0.6 + 0.25 * i)
        col = _mix(bg, acc, cf)
        crest = _mix(col, "#e8f4ff", 0.35)
        for x in range(w):
            y0 = PH * base + amp * math.sin(x * k + now * sp + i * 1.7) + amp * 0.45 * math.sin(x * k * 2.3 - now * sp * 1.6)
            yi = int(y0)
            for y in range(max(yi, 0), PH):
                cv.set(x, y, _mix(col, bg, min((y - y0) / (PH * 0.9), 0.6)) if y > yi else crest)
    # блики нот мелодии на ближней волне
    glints = scene.fx.setdefault("glints", [])
    lp = scene.fx.get("amb:lp")
    scene.fx["amb:lp"] = pos
    if playing and scene.keys is not None and lp is not None and 0 < pos - lp < 1.0:
        for n in scene.keys.started(lp, pos)[-3:]:
            glints.append([((n[2] * 37) % 97) / 97 * w, now])
    alive = []
    for g in glints:
        age = now - g[1]
        if age > 1.5:
            continue
        alive.append(g)
        x = int(g[0])
        y = int(PH * 0.80 + (1.2 + 5.0 * loud) * 1.1 * math.sin(x * 0.11 + now * 0.55 + 2 * 1.7)) - 1
        c = _mix("#ffffff", acc, age / 1.5)
        for dx in (-1, 0, 1):
            cv.set(x + dx, y, c if dx == 0 else _mix(cv.get(x + dx, y) or bg, c, 0.5))
    scene.fx["glints"] = alive[-40:]
    t, scene.sig = cv.to_text(bg)
    return t


# ======================= маленькие инструменты по бокам текста (zen, режим «по бокам») =======================
C_PIANO, C_KICK = "#f9f871", "#ff6b6b"


