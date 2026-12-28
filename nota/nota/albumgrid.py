"""Сетка альбомов с обложками: тык — и ты в альбоме."""
from __future__ import annotations

import hashlib
import io
import os
import queue
import threading
from pathlib import Path

from PIL import Image
from rich.text import Text
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Static
from .term import HDImage

from . import library, octant
from .term import REAL_HD

COVER_W, COVER_H = 22, 11          # обложка в символах (квадрат: символ вдвое выше, чем шире)
TILE_W, TILE_H = COVER_W + 2, COVER_H + 3
THUMBS = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "nota" / "covers"
THUMB_PX = 320 if REAL_HD else 88  # для HD нужна картинка покрупнее


def _trunc(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


class AlbumTile(Vertical, can_focus=True):
    DEFAULT_CSS = """
    AlbumTile { width: %d; height: %d; padding: 0 1; }
    AlbumTile:hover { background: #161a2a; }
    AlbumTile:focus { background: #22305a; }
    AlbumTile > .cov { width: %d; height: %d; }
    AlbumTile > .lbl { width: %d; height: 2; }
    """ % (TILE_W, TILE_H, COVER_W, COVER_H, COVER_W)

    def __init__(self, key, title: str, sub: str, n: int, first_path: str, pos: int, akey=None):
        super().__init__()
        self.akey = akey  # альбом, чья обложка на плитке
        self.key, self.title, self.sub, self.n = key, title, sub, n
        self.first_path, self.pos = first_path, pos
        self.cdir = os.path.dirname(first_path)  # ключ обложки (app ставит свой для папки-«свалки»)
        self.cover = None
        self.requested = False
        self.playing = False

    def compose(self):
        if REAL_HD:
            yield HDImage(classes="cov")
        else:
            ph = Text(no_wrap=True)
            for y in range(COVER_H):
                ph.append("·" * COVER_W + ("\n" if y < COVER_H - 1 else ""), style="#2a2a3a")
            yield Static(ph, classes="cov")
        yield Static(self._label(), classes="lbl")

    def _label(self) -> Text:
        t = Text(no_wrap=True, overflow="crop")
        mark = "▶ " if self.playing else ""
        t.append(_trunc(mark + self.title, COVER_W), style="bold #4cc9d8" if self.playing else "bold #e8e8f0")
        t.append("\n" + _trunc(self.sub, COVER_W), style="#7a7a90")
        return t

    def refresh_label(self):
        try:
            self.query_one(".lbl", Static).update(self._label())
        except Exception:
            pass

    def set_cover(self, obj):
        """obj — картинка PIL (HD) или готовый текст из символов."""
        if not self.is_attached:
            return
        self.cover = obj
        cov = self.query_one(".cov")
        if REAL_HD:
            cov.image = obj
        else:
            cov.update(obj)

    def on_focus(self):
        self.app.preview_album(self)

    def on_click(self):
        self.focus()
        self.app.open_album(self.key)

    def on_key(self, ev):
        grid = self.parent
        if ev.key == "enter":
            ev.stop()
            self.app.open_album(self.key)
        elif ev.key in ("left", "right", "up", "down"):
            ev.stop()
            cols = getattr(grid, "cols", 1)
            d = {"left": -1, "right": 1, "up": -cols, "down": cols}[ev.key]
            tiles = grid.children
            j = self.pos + d
            if j >= len(tiles) and grid.pending:
                self.app.run_worker(self._move_after_more(grid, j))
                return
            if 0 <= j < len(tiles):
                tiles[j].focus()
                tiles[j].scroll_visible(animate=False)

    async def _move_after_more(self, grid, j):
        await grid.more()
        tiles = grid.children
        j = min(j, len(tiles) - 1)
        tiles[j].focus()
        tiles[j].scroll_visible(animate=False)


class AlbumGrid(VerticalScroll):
    DEFAULT_CSS = """
    AlbumGrid { layout: grid; grid-size: 4; grid-columns: %d; grid-rows: %d; grid-gutter: 0 1; }
    """ % (TILE_W, TILE_H)
    cols = 4
    CHUNK = 60  # плиток за раз: остальные — по мере прокрутки

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.pending: list = []
        self._busy = False

    async def more(self, until=None):
        """Добавить следующую порцию плиток (или до плитки until включительно)."""
        if not self.pending or self._busy:
            return
        self._busy = True
        try:
            n = self.CHUNK
            if until is not None and until in self.pending:
                n = self.pending.index(until) + 1 + self.cols * 2
            chunk, self.pending = self.pending[:n], self.pending[n:]
            await self.mount_all(chunk)
        finally:
            self._busy = False

    def near_end(self) -> bool:
        return self.scroll_y + self.size.height >= self.virtual_size.height - TILE_H * 3

    def fit_columns(self):
        cols = max(1, (self.size.width - 1) // (TILE_W + 1))
        if cols != self.cols:
            self.cols = cols
            self.styles.grid_size_columns = cols

    def on_resize(self, ev):
        self.fit_columns()

    def visible_tiles(self):
        """Плитки в окне + пара рядов про запас — им грузим обложки в первую очередь."""
        top = int(self.scroll_y // TILE_H)
        rows = self.size.height // TILE_H + 3
        return list(self.children[top * self.cols:(top + rows) * self.cols])


class CoverLoader:
    """Фоновый поток: обложка альбома → маленькая картинка (кэш на диске) → «чёткий» текст."""

    def __init__(self, app):
        self.app = app
        self.q: queue.LifoQueue = queue.LifoQueue()  # последние запрошенные (то, что на экране) — первыми
        self.mem: dict = {}
        self.netq: queue.Queue = queue.Queue()  # поиск обложки в интернете — отдельно, чтобы не тормозить остальные
        self.net_sent: set = set()
        self._lock = threading.Lock()
        THUMBS.mkdir(parents=True, exist_ok=True)
        for _ in range(3):  # несколько потоков: медленный диск у одного альбома не держит остальные
            threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._net, daemon=True).start()

    def request(self, tile: AlbumTile):
        d = tile.cdir
        if d in self.mem:
            tile.set_cover(self.mem[d] if self.mem[d] is not None else self.placeholder(tile))
            return
        tile.requested = True
        self.q.put(tile)

    def _run(self):
        while True:
            tile = self.q.get()
            d = tile.cdir
            try:
                if d not in self.mem:
                    self.mem[d] = self._load(tile.first_path, d, tile.akey)
                text = self.mem[d]
                if text is None:
                    self.app.call_from_thread(tile.set_cover, self.placeholder(tile))
                    with self._lock:
                        if tile.akey and d not in self.net_sent and self.app.cfg.get("covers_online", True):
                            self.net_sent.add(d)
                            self.netq.put(tile)
                    continue
                self.app.call_from_thread(tile.set_cover, text)
            except RuntimeError:
                return  # приложение закрылось
            except Exception:
                continue  # битая картинка и т.п. — не роняем загрузчик

    def placeholder(self, tile):
        """Обложки нет нигде — рисуем свою: цветной фон, нота и название."""
        import colorsys
        from PIL import ImageDraw, ImageFont
        hsh = int(hashlib.sha1(tile.title.encode()).hexdigest()[:6], 16)
        hue = (hsh % 360) / 360
        px = THUMB_PX
        img = Image.new("RGB", (px, px))
        d = ImageDraw.Draw(img)
        for y in range(px):
            r, g, b = colorsys.hls_to_rgb(hue, 0.12 + 0.16 * (1 - y / px), 0.45)
            d.line([(0, y), (px, y)], fill=(int(r * 255), int(g * 255), int(b * 255)))
        try:
            import subprocess
            path = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans:bold:lang=ru"],
                                  capture_output=True, text=True, timeout=3).stdout.strip()
            big = ImageFont.truetype(path, px // 3)
            small = ImageFont.truetype(path, max(px // 14, 8))
        except Exception:
            big = small = ImageFont.load_default()
        r, g, b = colorsys.hls_to_rgb(hue, 0.7, 0.6)
        accent = (int(r * 255), int(g * 255), int(b * 255))
        d.text((px // 2, px * 0.42), "♪", font=big, fill=accent, anchor="mm")
        words, lines, cur = tile.title.lstrip("⧉ ").split(), [], ""
        for w in words:
            if small.getlength(cur + " " + w) > px * 0.85 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        for i, ln in enumerate(lines[:3]):
            d.text((px // 2, px * 0.72 + i * px // 12), ln, font=small, fill=(230, 230, 240), anchor="mm")
        if REAL_HD:
            return img
        return octant.render(img, COVER_W, COVER_H)

    def _net(self):
        while True:
            tile = self.netq.get()
            d = tile.cdir
            try:
                res = self._load(tile.first_path, d, tile.akey, online=True)
                if res is None:
                    continue
                self.mem[d] = res
                self.app.call_from_thread(tile.set_cover, res)
            except RuntimeError:
                return
            except Exception:
                continue

    def _load(self, path: str, d: str, tile_akey=None, online=False):
        thumb = THUMBS / (hashlib.sha1(d.encode()).hexdigest() + f"-v2-{THUMB_PX}.png")
        img = None
        if thumb.exists():
            try:
                img = Image.open(thumb).convert("RGB")
            except Exception:
                img = None
        if img is None:
            data = self.app.cover_for_album(tile_akey, online=online) if tile_akey else library.cover_bytes(path)
            if not data:
                return None
            try:
                img = Image.open(io.BytesIO(data)).convert("RGB")
            except Exception:
                return None
            w, h = img.size
            s = min(w, h)
            img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
            img = img.resize((THUMB_PX, THUMB_PX), Image.LANCZOS)
            try:
                img.save(thumb)
            except OSError:
                pass
        if REAL_HD:
            return img
        return octant.render(img, COVER_W, COVER_H)
