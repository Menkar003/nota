"""nota — консольный музыкальный плеер."""
from __future__ import annotations

import asyncio
import io
import math
import time
import json
import os
import random
import subprocess
import re
from pathlib import Path

from PIL import Image as PILImage
from rich.cells import cell_len
from rich.markup import escape
from rich.segment import Segment
from rich.text import Text
from textual.strip import Strip
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import DataTable, Input, OptionList, Static
from textual.widgets.option_list import Option
from textual_image.widget import HalfcellImage
from .term import HDImage
from .term import REAL_HD

from . import octant
from . import lyrics as lyr
from .mpris import Mpris
from . import instruments as ins
from . import musicinfo
from .albumgrid import AlbumGrid, AlbumTile, CoverLoader

# умеет ли терминал настоящие картинки (Sixel / Kitty); Ptyxis — нет

from . import library
from .mpvctl import Mpv
from .spectrum import Spectrum

from .ctl import CTL_SOCK, send_to_running
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "nota" / "config.json"
DEFAULTS = {
    "roots": ["~/Музыка", "~/Диск/Музыка"],
    "skip": ["voice_messages", "video_files", "round_video_messages"],
    "volume": 70,
    "cover": "hd",
    "shuffle": False,
    "repeat": "off",
    "grid": False,
    "lyrics_online": True,
    "covers_online": True,
}

# Русская раскладка → те же физические клавиши на английской
RU = "йцукенгшщзхъфывапролджэячсмитьбю."
EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,./"
RU2EN = {r: e for r, e in zip(RU, EN)} | {r.upper(): e.upper() for r, e in zip(RU, EN)}

COVER_MODES = ["ascii", "pixel", "hd"]
COVER_NAMES = {"ascii": "символы", "pixel": "пиксели", "hd": "HD" if REAL_HD else "чёткая"}
REPEAT_MODES = ["off", "all", "one"]
ASCII_RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"

# цвета спектра снизу вверх: фиолетовый → синий → голубой
GRADIENT = ["#5b3a8c", "#6a45a8", "#5a5fc8", "#4a7ad8", "#3d95e0", "#35b0e0", "#4cc9d8", "#8de0d0"]
GRADIENT_MC = ["#3b6b1e", "#4f8a30", "#5d9b3a", "#6bb045", "#80c850", "#a8e060", "#d8f070", "#ffff55"]
# цвета интерфейса: обычные и тема Minecraft (включается, когда играет музыка из Minecraft)
PAL = {"title": "#e8e8f0", "artist": "#8de0d0", "album": "#9a9ab0", "dim": "#6a6a80", "bar": "#4cc9d8",
       "knob": "#8de0d0", "rest": "#2a2a3a", "knob_ch": "●", "bar_ch": "━", "time": "#9a9ab0"}
PAL_MC = {"title": "#ffff55", "artist": "#55ff55", "album": "#aaaaaa", "dim": "#8a7a5a", "bar": "#80ff20",
          "knob": "#c8ff60", "rest": "#2c3a14", "knob_ch": "◆", "bar_ch": "▬", "time": "#ffff55"}
BLOCKS = " ▁▂▃▄▅▆▇█"


def fmt_time(s: float | None) -> str:
    if s is None or s < 0:
        return "--:--"
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def ascii_art(img: PILImage.Image, w: int, h: int) -> Text:
    small = img.convert("RGB").resize((w, h), PILImage.LANCZOS)
    px = small.load()
    text = Text(no_wrap=True, overflow="crop")
    n = len(ASCII_RAMP) - 1
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
            ch = ASCII_RAMP[int(lum * n)]
            # чуть ярче, чтобы символы на чёрном фоне не тонули
            k = 1.25
            text.append(ch, style=f"#{min(int(r * k), 255):02x}{min(int(g * k), 255):02x}{min(int(b * k), 255):02x}")
        if y < h - 1:
            text.append("\n")
    return text


class LiveView(Widget):
    """Виджет, который часто перерисовывается: без пересчёта раскладки всего экрана
    (Static.update() каждый раз раскладывает экран заново — с сеткой альбомов это тысячи элементов)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._content = Text()
        self._sig = None
        self._strips = None

    def show(self, text: Text, sig=None):
        if sig is None:  # цвета тоже: караоке меняет только длину цветного куска, текст тот же
            sig = hash((text.plain, tuple((sp.start, sp.end, str(sp.style)) for sp in text.spans)))
        if sig == self._sig:
            return  # ничего не поменялось — не трогаем экран
        self._sig = sig
        self._content = text
        self._strips = None
        self.refresh()

    def update(self, text):  # совместимость со старыми вызовами
        self.show(text if isinstance(text, Text) else Text(str(text)))

    def render(self):
        return self._content

    def render_line(self, y: int) -> Strip:
        """Кадр холста (огонь, лес…) — сразу готовыми сегментами: обычный путь Textual
        через Content на анимации во всю ширину съедал ~80 % времени и давал лаги."""
        if not hasattr(self._content, "segment_lines"):
            return super().render_line(y)
        w = self.size.width
        if self._strips is None or self._strips[0] != w:
            self._strips = (w, [Strip(Segment.adjust_line_length(l, w), w) for l in self._content.segment_lines()])
        lines = self._strips[1]
        return lines[y] if 0 <= y < len(lines) else Strip.blank(w)


class SpectrumView(LiveView):
    def render_levels(self, levels, rows: int, mirror=False):
        """Кадр спектра сразу строками сегментов (быстрый путь LiveView, как у огня)."""
        w = self.size.width
        n = len(levels)
        pad = " " * max((w - n * 2) // 2, 0)
        refl = 0
        if mirror:  # zen: снизу — отражение, как в воде
            refl = max(rows // 3, 1)
            rows = rows - refl
        grad = getattr(self, "gradient", GRADIENT)
        lines = []
        for row in range(rows - 1, -1, -1):
            color = grad[min(int(row / max(rows - 1, 1) * (len(grad) - 1)), len(grad) - 1)]
            line = []
            for lv in levels:
                fill = lv * rows - row
                if fill >= 1:
                    ch = "█"
                elif fill <= 0:
                    ch = " "
                else:
                    ch = BLOCKS[max(int(fill * 8), 1)]
                line.append(ch + " ")
            lines.append(((pad, None), ("".join(line), color)))
        for r in range(refl):  # отражение: чем ниже, тем тусклее и короче
            line = []
            for lv in levels:
                fill = lv * rows * 0.6 - r * (rows / refl) * 0.6
                ch = "█" if fill >= 1 else ("▀" if fill >= 0.5 else " ")
                line.append(ch + " ")
            lines.append(((pad, None), ("".join(line), ["#3a2a5c", "#2a2350", "#1c1a38"][min(r, 2)])))
        bg = self.background_colors[1].hex6 if self.background_colors[1].a else None
        lines = tuple(lines)
        return ins.CanvasText(lines, bg), hash((lines, bg))


def _mix(c1, c2, f: float) -> str:
    """Цвет между c1 и c2 (f = 0..1), цвета — «#rrggbb»."""
    f = min(max(f, 0.0), 1.0)
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * f) for x, y in zip(a, b))


_BIG_FONT = None


def _big_font(px: int):
    """Жирный шрифт с кириллицей для крупной строки (кэш по размеру)."""
    global _BIG_FONT
    if _BIG_FONT is None:
        _BIG_FONT = {}
    if px not in _BIG_FONT:
        from PIL import ImageFont
        try:
            path = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans:bold:lang=ru"],
                                  capture_output=True, text=True, timeout=3).stdout.strip()
            _BIG_FONT[px] = ImageFont.truetype(path, px)
        except Exception:
            _BIG_FONT[px] = None
    return _BIG_FONT[px]


BIG_CONFIGS = ((4, 2), (3, 2), (4, 3), (3, 3), (3, 4))


def big_fit(line: str, width: int, max_rows: int, configs=BIG_CONFIGS):
    """Как крупная строка ляжет: (высота букв, части переноса) — без рисования; None — не влезает."""
    for rows, maxp in configs:
        if rows * 2 > max_rows:
            continue
        font = _big_font(rows * 4)
        if font is None:
            return None
        words, parts, cur = line.split(), [], ""
        for wd in words:
            cand = (cur + " " + wd).strip()
            if font.getlength(cand) / 2 <= width - 2 or not cur:
                cur = cand
            else:
                parts.append(cur)
                cur = wd
        if cur:
            parts.append(cur)
        if len(parts) > maxp or len(parts) * rows > max_rows or any(font.getlength(pt) / 2 > width - 2 for pt in parts):
            continue
        return rows, parts
    return None


def big_text(line: str, sung: float | None, width: int, bg: str, fg: str, fg_sung: str, max_rows: int,
             configs=BIG_CONFIGS):
    """Строка крупными буквами из «октантов» (2×4 точки в символе): список строк Text или None, если не влезает."""
    from PIL import ImageDraw
    from . import octant
    # высота букв в строках терминала × сколько строк переноса: сначала крупно в 2 строки,
    # длинные — в 3 строки, потом мельче
    for rows, maxp in configs:
        if rows * maxp > max_rows and rows * 2 > max_rows:
            continue
        font = _big_font(rows * 4)
        if font is None:
            return None
        # перенос по словам на 1–2 строки
        words, parts, cur = line.split(), [], ""
        for wd in words:
            cand = (cur + " " + wd).strip()
            if font.getlength(cand) / 2 <= width - 2 or not cur:
                cur = cand
            else:
                parts.append(cur)
                cur = wd
        if cur:
            parts.append(cur)
        if len(parts) > maxp or len(parts) * rows > max_rows or any(font.getlength(pt) / 2 > width - 2 for pt in parts):
            continue
        joined = " ".join(parts)
        total = len(joined) or 1
        done = int(total * (sung or 0)) if sung is not None else 0
        # только целыми словами: дотянуть до конца слова (перенос строки сдвигал счёт на пробел)
        if 0 < done < total and not joined[done - 1].isspace():
            while done < total and not joined[done].isspace():
                done += 1
        out = []
        for pt in parts:
            cells = int(font.getlength(pt) / 2) + 2
            img = PILImage.new("RGB", (cells * 2, rows * 4), bg)
            d = ImageDraw.Draw(img)
            d.fontmode = "1"  # без сглаживания: в 2×4 точках серые края дают «грязь»
            x = 2
            y = round(rows * 4 * 0.8)  # базовая линия: под ней место для «у», «р»
            for ch in pt:
                d.text((x, y), ch, font=font, anchor="ls", fill=fg_sung if done > 0 else fg)
                x += font.getlength(ch)
                done -= 1
            done -= 1  # пробел на переносе
            out.extend(octant.render(img, cells, rows).split("\n"))
        return out
    return None


def cover_accent(img) -> str:
    """Главный «живой» цвет обложки: частый и не серый."""
    import colorsys
    small = img.convert("RGB").resize((48, 48))
    pal = small.quantize(8).convert("RGB").getcolors(48 * 48) or []
    best, score = (0x2c, 0x8c, 0x98), -1
    for cnt, (r, g, b) in pal:
        hh, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        sc = cnt * (0.15 + sat) * (1 if 0.12 < l < 0.85 else 0.2)
        if sc > score:
            best, score = (r, g, b), sc
    # поярче: подтянуть светлоту, чтобы свечение было видно
    hh, l, sat = colorsys.rgb_to_hls(*(c / 255 for c in best))
    r, g, b = colorsys.hls_to_rgb(hh, max(l, 0.5), min(sat * 1.2, 1))
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


class LyricsView(LiveView):
    can_focus = True   # пока открыт текст, клавиши не уходят в спрятанную под ним сетку
    """Текст песни: текущая строка разгорается и заливается цветом по ходу пения,
    прошлая плавно гаснет; клик по строке — перемотка на неё."""

    FADE = 0.45  # секунды на смену яркости строк
    C_PAST, C_NEAR, C_FAR, C_CUR, C_SUNG = "#4a4a60", "#9a9ab0", "#6a6a80", "#ffffff", "#8de0d0"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._cur = None
        self._prev = None
        self._changed = 0.0
        self.row_map: dict[int, int] = {}  # строка экрана → номер строки текста
        self.hover: int | None = None
        self.ly = None
        self.dur = None
        self.upnext = None  # (название, исполнитель, яркость 0..1) — «дальше: …» в конце песни
        self.big_cache = (None, None)
        self.big_song = (None, None)
        self._slide = None       # идущая анимация смены строки
        self._last_big = None    # (строки, номер, картинка) — последняя показанная без анимации
        self._mouse = None
        self.row_len: dict[int, int] = {}

    def hit(self, ev):
        """Номер строки текста под мышкой — только если мышь на самих словах, а не сбоку или между строк."""
        off = ev.get_content_offset(self)
        self._mouse = tuple(off) if off is not None else None
        return self._hit_at(self._mouse)

    def _hit_at(self, pos):
        if pos is None:
            return None
        x, y = pos
        j = self.row_map.get(y)
        if j is None:
            return None
        n = self.row_len.get(y, 0)
        x0 = (self.content_size.width - n) // 2  # текст по центру
        return j if x0 - 1 <= x <= x0 + n else None

    def on_mouse_move(self, ev):
        h = self.hit(ev)
        if h != self.hover:
            self.hover = h
            self._sig = None

    def on_leave(self, ev):
        self._mouse = None
        self.hover = None
        self._sig = None

    def on_click(self, ev):
        j = self.hit(ev)
        ly = self.ly
        if j is None or ly is None or not ly.lines:
            return
        if ly.synced:
            t = ly.lines[j][0]
        elif self.dur:
            t = j / max(len(ly.lines) - 1, 1) * self.dur
        else:
            return
        if t is not None:
            self.app.seek_to(t - 0.05)
            self._cur = j  # сразу подсветить, не дожидаясь mpv
            self._changed = time.monotonic()

    def draw(self, ly, state: str, pos: float, dur: float | None):
        import time as _t
        now = _t.monotonic()
        self.ly, self.dur = ly, dur
        h, w = self.size.height, self.size.width
        nxt = self.upnext
        if nxt:
            h = max(h - 2, 1)  # две нижние строки — под «дальше: …»
        t = Text(justify="center", no_wrap=True, overflow="crop")
        self.row_map = {}
        self.row_len: dict[int, int] = {}
        try:
            self._draw_body(t, ly, state, pos, dur, h, w, now)
        finally:
            if nxt:
                n = t.plain.count("\n") + 1
                t.append("\n" * max(h - n + 2, 1))
                a = nxt[2]
                t.append("дальше ▸ ", style=_mix("#0c0c12", "#6a6a80", a))
                t.append(nxt[0], style="bold " + _mix("#0c0c12", "#c8c8d8", a))
                t.append(" · " + nxt[1], style=_mix("#0c0c12", "#8de0d0", a))
            self.show(t)
            under = self._hit_at(self._mouse)
            if under != self.hover:
                self.hover = under
                self._sig = None

    def _draw_body(self, t, ly, state, pos, dur, h, w, now):
        if ly is None or (not ly.lines and not ly.instrumental):
            msg = {"loading": "ищу текст…", "none": "текста не нашлось",
                   "neterr": "сайт с текстами не ответил — пробую ещё раз…",
                   "off": "поиск текстов в сети выключен", "idle": "ничего не играет"}.get(state, "")
            t.append("\n" * max(h // 2 - 1, 0) + "♪\n" + msg, style="#4a4a60")
            return
        if ly.instrumental:
            t.append("\n" * max(h // 2 - 1, 0) + "♪ ♪ ♪\nинструментал", style="#6a6a80")
            return
        lines = ly.lines
        if ly.synced:
            cur = ly.index_at(pos)
        else:  # обычный текст — прокрутка по прогрессу песни
            cur = int(min(pos / dur, 1) * (len(lines) - 1)) if dur else 0
        if cur != self._cur:
            self._prev, self._cur, self._changed = self._cur, cur, now
        fade = min((now - self._changed) / self.FADE, 1.0)
        fade = 1 - (1 - fade) ** 3  # плавное замедление в конце

        # доля спетого в текущей строке (караоке-заливка)
        sung = None
        if ly.synced and 0 <= cur < len(lines):
            t0 = lines[cur][0]
            t1 = next((lines[k][0] for k in range(cur + 1, len(lines)) if lines[k][0] is not None), None)
            if t0 is not None and t1 and t1 > t0:
                # слово за словом: время строки делится по громкости голоса из разбора
                sung = musicinfo.karaoke(lines[cur][1] or "", self.app.scene.env.get("vocals"), t0, t1, pos)

        zen = self.screen.has_class("zen")
        gap = 2 if zen else 1  # в zen — строки через одну, просторнее
        big_cur, pre = cur, False
        if zen and ly.synced and cur < 0 and lines:
            # вступление: первая строка уже крупная, но приглушённая — потом просто разгорится
            big_cur = next((k for k, (tt, l) in enumerate(lines) if l and tt is not None), -1)
            pre, sung = True, None
        if zen and ly.synced and 0 <= big_cur < len(lines) and h >= 12 \
                and self.app.cfg.get("zen_big", True):
            if self._big_line(t, lines, big_cur, sung, fade, h, w, now, pre):
                self._subtitle(f"  {ly.source} · клик по строке — перемотка")
                return
        rows = max(h // gap, 1)
        start = max(0, min(cur - rows // 2, len(lines) - rows))  # в начале песни — с верха, без пустоты
        out_rows = 0
        for k in range(rows):
            j = start + k
            if 0 <= j < len(lines):
                line = lines[j][1] or ("♪" if ly.synced else "")
                if cell_len(line) > w - 2:
                    line = line[: max(w - 3, 1)] + "…"
                self.row_map[out_rows] = j
                self.row_len[out_rows] = cell_len(line)
                d = j - cur
                if j == cur:
                    base = _mix(self.C_NEAR, self.C_CUR, fade)
                    if sung is not None and line != "♪":
                        cut = int(len(line) * sung)
                        t.append(line[:cut], style=f"bold {_mix(self.C_NEAR, self.sung_color(), fade)}")
                        t.append(line[cut:], style=f"bold {base}")
                    else:
                        t.append(line, style=f"bold {base}")
                elif j == self._prev and j < cur:
                    t.append(line, style=_mix(self.C_CUR, self.C_PAST, fade))
                elif d < 0:
                    t.append(line, style=self.C_PAST)
                else:
                    t.append(line, style=self.C_NEAR if d <= 2 else self.C_FAR)
                if j == self.hover and j != cur:
                    t.stylize("underline #e8e8f0", len(t) - len(line), len(t))
            out_rows += gap
            if k < rows - 1:
                t.append("\n" * gap)
        self._subtitle(f"  {ly.source}{'' if ly.synced else ' · без времени'} · клик по строке — перемотка")


    def _subtitle(self, txt: str):
        """Подпись рамки — только если поменялась: каждое присваивание перерисовывает весь блок."""
        if self.border_subtitle != txt:
            self.border_subtitle = txt

    def _song_big(self, lines, w, max_rows):
        """Размер крупных букв для всей песни: самый крупный, в который влезает ≥ 85 % строк."""
        texts = [l for _, l in lines if l]
        if not texts:
            return BIG_CONFIGS, 0
        for rows in (4, 3):
            cfgs = tuple(c for c in BIG_CONFIGS if c[0] == rows)
            fits = [big_fit(l, w, max_rows, cfgs) for l in texts]
            ok = [f for f in fits if f]
            if len(ok) >= 0.85 * len(texts) or rows == 3:
                block = max((f[0] * len(f[1]) for f in ok), default=0)
                rest = tuple(c for c in BIG_CONFIGS if c[0] < rows)   # редкие длинные — мельче
                return cfgs + rest, block
        return BIG_CONFIGS, 0

    def sung_color(self) -> str:
        """У металла (фон-огонь) спетое горит огнём и чуть мерцает."""
        if getattr(self.app.scene, "backdrop", "") == "fire" and self.screen.has_class("zen"):
            return "#ff9a3c"
        return self.C_SUNG

    SLIDE = 0.38   # с — строка уезжает вверх при смене

    def _big_line(self, t, lines, cur, sung, fade, h, w, now=0.0, pre=False) -> bool:
        """zen: текущая строка крупно по центру, соседние — обычные, через строку.
        При смене строки текст плавно едет вверх: следующая поднимается на место крупной и разгорается."""
        built = self._big_rows(lines, cur, sung, fade, h, w, pre)
        if built is None:
            return False
        rows_new, top_new = built
        rows_out = rows_new
        st = self._slide
        if st and st["lines"] is lines and st["to"] == cur:
            e = min((now - st["t0"]) / self.SLIDE, 1.0)
            e = 1 - (1 - e) ** 3                      # плавно тормозит в конце
            s_ = round((1 - e) * st["d"])             # на сколько строк новая картинка ещё ниже своего места
            if s_ > 0:
                old = self._fade_old(st, e, w, h)
                cut = top_new + s_                    # выше — старая картинка (уезжает вверх), ниже — новая
                shift = st["d"] - s_
                rows_out = []
                for y in range(h):
                    if y < cut:
                        k = y + shift
                        rows_out.append(old[k] if 0 <= k < len(old) else ("", None, None))
                    else:
                        k = y - s_
                        rows_out.append(rows_new[k] if 0 <= k < len(rows_new) else ("", None, None))
            else:
                self._slide = None
        elif self._last_big and self._last_big[0] is lines and self._last_big[1] != cur and not pre:
            # строка сменилась: где была новая строка на прошлой картинке → столько и ехать
            prev_rows = self._last_big[2]
            pos_old = next((y for y, r in enumerate(prev_rows) if r[1] == cur), None)
            if pos_old is not None and 0 < pos_old - top_new <= h:
                self._slide = {"lines": lines, "to": cur, "t0": now, "d": pos_old - top_new, "rows": prev_rows,
                               "from": self._last_big[1], "top": self._last_big[3]}
                return self._big_line(t, lines, cur, sung, fade, h, w, now, pre)
        if not self._slide:
            self._last_big = (lines, cur, rows_new, top_new)
        self._emit_rows(t, rows_out, w)
        return True

    def _fade_old(self, st, e, w, h):
        """Прошлая крупная строка, пока уезжает вверх, гаснет в фон (4 шага)."""
        step = round(e * 4) / 4
        key = ("fade", id(st), step)
        if st.get("fk") == key:
            return st["fr"]
        rows = list(st["rows"])
        line = st["lines"][st["from"]][1] or "♪"
        bg = getattr(self.app, "zen_bg", None) or "#0c0c12"
        configs, block = self.big_song[1]
        fg = _mix("#ffffff", bg, step)
        sc = _mix(self.sung_color(), bg, step)
        big = big_text(line, 1.0, w, bg, fg, sc, h - 4, configs) if step < 1 else None
        big = list(big or [])
        pad = max(block - len(big), 0)
        big = [Text("")] * (pad // 2) + big + [Text("")] * (pad - pad // 2)
        for k, b_ in enumerate(big):
            y = st["top"] + k
            if 0 <= y < len(rows):
                rows[y] = (b_, st["from"], "big")
        st["fk"], st["fr"] = key, rows
        return rows

    @staticmethod
    def _plain_block(line, cut, w, fg, sc):
        import textwrap
        out, pos = [], 0
        for part in textwrap.wrap(line, max(w - 6, 10)) or [line]:
            k = line.find(part, pos)
            k = pos if k < 0 else k
            done = max(0, min(cut - k, len(part)))
            tx = Text(justify="center", no_wrap=True, overflow="ellipsis")
            tx.append(part[:done], style="bold " + sc)
            tx.append(part[done:], style="bold " + fg)
            out.append(tx)
            pos = k + len(part)
        return out

    def _emit_rows(self, t, rows_out, w):
        for r, (txt, j, style) in enumerate(rows_out):
            if j is not None and txt:
                self.row_map[r] = j
                self.row_len[r] = txt.cell_len if isinstance(txt, Text) else cell_len(txt[: max(w - 2, 1)])
            if isinstance(txt, Text):
                t.append_text(txt)
            elif txt:
                if cell_len(txt) > w - 2:
                    txt = txt[: max(w - 3, 1)] + "…"
                t.append(txt, style=style)
                if j == self.hover:
                    t.stylize("underline #e8e8f0", len(t) - len(txt), len(t))
            if r < len(rows_out) - 1:
                t.append("\n")

    def _big_rows(self, lines, cur, sung, fade, h, w, pre=False):
        """Картинка zen-текста строками: [(текст или Text, номер строки, стиль)], и где начинается крупный блок."""
        line = lines[cur][1] or "♪"      # проигрыш — крупная нотка, а не скачок в мелкий список
        if not lines[cur][1]:
            sung = None
        cut = int(len(line) * sung) if sung is not None else 0
        bg = getattr(self.app, "zen_bg", None) or "#0c0c12"
        # один размер букв на всю песню (а не «эта строка крупнее, та мельче») и место под самую высокую
        skey = (id(lines), w, h)
        if self.big_song[0] != skey:
            self.big_song = (skey, self._song_big(lines, w, h - 4))
        configs, block = self.big_song[1]
        # новая строка плавно проявляется: из цвета соседних строк в белый; во вступлении — приглушённая
        step = 0.0 if pre else round(min(fade, 1.0) * 6) / 6
        base = self.C_FAR if pre else self.C_NEAR
        fg = _mix(base, "#ffffff", step)
        sc = _mix(base, self.sung_color(), step)
        key = (line, cut, w, bg, h, sc, fg, configs)
        if self.big_cache[0] == key:
            big = self.big_cache[1]
        else:
            big = big_text(line, (cut / len(line)) if sung is not None else None, w, bg, fg, sc, h - 4, configs)
            if not big:   # строка не влезает крупно — обычными буквами, но на месте крупной (вид не прыгает)
                big = self._plain_block(line, cut if sung is not None else 0, w, fg, sc)
            self.big_cache = (key, big)
        if not big:
            return None
        # строка ниже самой высокой в песне — по центру своего места: блок не прыгает вверх-вниз
        pad = max(block - len(big), 0)
        big = [Text("")] * (pad // 2) + list(big) + [Text("")] * (pad - pad // 2)
        rest = h - len(big) - 2           # пустая строка над и под крупной
        above = rest // 2
        rows_out = []
        up = [cur - 1 - k for k in range(above // 2)]
        down = [cur + 1 + k for k in range((rest - above) // 2 + 2)]
        for j in reversed(up):
            rows_out += [("" if j < 0 else (lines[j][1] or "♪"), j if j >= 0 else None, self.C_PAST), ("", None, None)]
        rows_out = rows_out[-above:] if above else []
        while len(rows_out) < above:
            rows_out.insert(0, ("", None, None))
        rows_out.append(("", None, None))
        top = len(rows_out)
        for b_ in big:
            rows_out.append((b_, cur, "big"))
        rows_out.append(("", None, None))
        for k, j in enumerate(down):
            ok = j < len(lines)
            rows_out += [("", None, None), ((lines[j][1] or "♪") if ok else "", j if ok else None,
                                            self.C_NEAR if k < 2 else self.C_FAR)]
        return rows_out[:h], top


class ProgressView(LiveView):
    """Полоска прогресса: клик — перемотать, зажать и тащить — мотать туда-сюда."""

    def _frac(self, x: int):
        app = self.app
        x0, w = getattr(app, "bar_geom", (0, 0))
        if w <= 0:
            return None
        return min(max((x - x0) / w, 0.0), 1.0)

    def on_mouse_scroll_up(self, ev):
        ev.stop()
        self.app.run_worker(self.app.action_volume(5))

    def on_mouse_scroll_down(self, ev):
        ev.stop()
        self.app.run_worker(self.app.action_volume(-5))

    def on_mouse_down(self, ev):
        v0, v1 = getattr(self.app, "vol_geom", (0, 0))
        if v0 <= ev.x < v1:
            self.app.run_worker(self.app.mpv.cmd("cycle", "mute"))
            return
        f = self._frac(ev.x)
        if f is None or self.app.current is None:
            return
        self.capture_mouse()
        self.app.drag_frac = f
        self.app.seek_frac(f)

    def on_mouse_move(self, ev):
        if self.app.drag_frac is not None:
            f = self._frac(ev.x)
            if f is not None:
                self.app.drag_frac = f
                self.app.seek_frac(f)

    def on_mouse_up(self, ev):
        if self.app.drag_frac is not None:
            self.release_mouse()
            self.app.seek_frac(self.app.drag_frac, final=True)
            self.app.drag_frac = None


class Nota(App):
    TITLE = "nota"
    CSS = """
    Screen { background: #0c0c12; }
    #search { dock: top; display: none; border: tall #4a7ad8; background: #14141c; }
    #search.shown { display: block; }
    #top { height: 1fr; }
    #left { width: 48; padding: 1 1 0 1; }
    #cover-box { height: auto; align: center top; }
    #cover-ascii, #cover-pixel, #cover-hd { display: none; }
    #cover-box.ascii #cover-ascii { display: block; }
    #cover-box.pixel #cover-pixel { display: block; }
    #cover-box.hd #cover-hd { display: block; }
    #cover-box.sharp #cover-sharp { display: block; }
    #cover-sharp { display: none; }
    #info { height: auto; padding: 1 0 0 0; }
    #browser { width: 1fr; }
    #artists { width: 34; border: round #2a2a3a; background: #0c0c12; }
    #artists { text-wrap: nowrap; text-overflow: ellipsis; }
    #tracks { width: 1fr; border: round #2a2a3a; background: #0c0c12; }
    #grid { width: 1fr; border: round #2a2a3a; background: #0c0c12; display: none; }
    #browser.grid #grid { display: block; }
    #browser.grid #tracks { display: none; }
    #grid:focus-within { border: round #4a7ad8; }
    #artists:focus, #tracks:focus { border: round #4a7ad8; }
    #spectrum { height: 7; }
    #progress { height: 1; padding: 0 1; }
    #keys { height: 1; padding: 0 1; color: #6a6a80; }
    #lyrics { display: none; width: 1fr; height: 1fr; border: round #2a2a3a; padding: 0 2; background: #0c0c12; }
    #browser.lyr #lyrics { display: block; }
    #browser.lyr #tracks, #browser.lyr #grid { display: none; }
    Screen.zen #artists, Screen.zen #tracks, Screen.zen #grid { display: none; }
    Screen.zen #browser.grid #grid { display: none; }
    Screen.zen #lyrics { display: block; border: none; padding: 1 4; background: transparent; }
    Screen.zen #artists, Screen.zen #tracks, Screen.zen #grid { background: transparent; }
    Screen.zen #left { padding: 1 2 0 3; }
    Screen.zen #cover-box { height: auto; width: auto; }
    Screen.zen.solo #left { padding: 1 2 0 2; align: center top; }
    Screen.zen.solo #info, Screen.zen.solo #beat { width: 100%; text-align: center; }
    #glow { height: auto; width: 100%; align: center top; }
    #glow-mid { height: auto; width: auto; }
    #cover-box { width: auto; }
    .glowbar { display: none; }
    Screen.zen .glowbar { display: block; }
    #glow-t, #glow-b { height: 1; }
    #glow-l, #glow-r { width: 2; }
    #lyrics { text-align: center; }
    Screen.zen #spectrum { height: 10; }
    DataTable > .datatable--cursor { background: #2a3a6a; }
    /* маленькое окно */
    #nowline { height: 1; padding: 0 1; display: none; }
    Screen.narrow #artists { width: 24; }
    Screen.tiny #artists { width: 20; }
    Screen.micro #artists { display: none; }
    Screen.micro.art #artists { display: block; width: 1fr; }
    Screen.micro.art #browser #tracks, Screen.micro.art #browser.grid #grid,
    Screen.micro.art #browser.lyr #lyrics, Screen.micro.art #browser #grid { display: none; }
    Screen.flat #keys { display: none; }
    #instr { display: none; height: 12; }
    #beat { display: none; height: 1; }
    Screen.zen #beat { display: block; }
    /* тема Minecraft: тёмная земля, рамки травой, выделение золотом */
    Screen.mc { background: #17110b; }
    Screen.mc #artists, Screen.mc #tracks, Screen.mc #grid, Screen.mc #lyrics { border: round #4f8a30; background: #17110b; }
    Screen.mc #artists:focus, Screen.mc #tracks:focus, Screen.mc #grid:focus-within { border: round #ffaa00; }
    Screen.mc DataTable > .datatable--cursor { background: #3d5f22; }
    Screen.mc DataTable > .datatable--header { background: #2a1d12; color: #ffff55; }
    Screen.mc #keys { color: #8a7a5a; }
    Screen.mc AlbumTile:focus { background: #3d5f22; }
    Screen.mc AlbumTile:hover { background: #2a3a18; }
    Screen.mc.zen #lyrics { border: none; background: transparent; }
    Screen.tiny #lyrics { padding: 0 1; }
    """

    BINDINGS = [
        Binding("left", "seek(-5)", "−5 с", priority=True, show=False),
        Binding("right", "seek(5)", "+5 с", priority=True, show=False),
        Binding("shift+left", "seek(-30)", show=False, priority=True),
        Binding("shift+right", "seek(30)", show=False, priority=True),
        Binding("f1", "left_mode('artists')", show=False),
        Binding("f2", "toggle_grid", show=False),
        Binding("backspace", "back_to_grid", show=False),
        Binding("f3", "all_tracks", show=False),
        Binding("escape", "escape", show=False),
    ]

    KEYS_FULL = (
        "␣ пауза  n/p след/пред  ←→ ±5с  +/- громк (или колёсико внизу)  v отметить  e в очередь  l текст  s перемеш  r повтор  g обложка  z zen  / поиск  c текущий  o в файлах  F2 обложки  q выход")
    # клавиши-буквы обрабатываются в on_key, чтобы работала и русская раскладка
    KEYS = {
        " ": "toggle_pause", "n": "next", "p": "prev", "b": "prev", "s": "shuffle", "r": "repeat",
        "g": "cover_mode", "z": "zen", "/": "search", "q": "quit", "+": "volume(5)", "=": "volume(5)",
        "-": "volume(-5)", "c": "show_current", "]": "seek(5)", "[": "seek(-5)",
        "v": "mark", "e": "enqueue", "l": "toggle_lyrics", "i": "toggle_instr",
        "o": "reveal",
    }

    def __init__(self):
        super().__init__()
        self.cfg = dict(DEFAULTS)
        try:
            self.cfg.update(json.loads(CONFIG.read_text()))
        except Exception:
            pass
        self.tracks: list[library.Track] = []
        self.dupes = 0
        self.by_artist: dict[str, list[int]] = {}
        self.by_album: dict[tuple, list[int]] = {}
        self.left_mode = "artists"
        self.left_keys: list = []
        self.shown: list[int] = []  # что сейчас в таблице
        self.marked: set[int] = set()
        self.mark_order: dict[int, int] = {}
        self.path_idx: dict[str, int] = {}
        self.by_file: dict[str, list[int]] = {}
        self.lib_ready = False
        self.pending_open: list = []
        self.open_args: list[str] = []
        self.drag_frac: float | None = None
        self.group_of: dict[int, str] = {}
        self.albums: dict[tuple, list[int]] = {}
        self.album_meta: dict[tuple, tuple[str, str]] = {}
        self.sel_artist: str | None = None
        self.grid_mode = False      # справа сетка обложек
        self.in_album: tuple | None = None  # открыт альбом из сетки
        self.in_editions: tuple | None = None  # открыта стопка изданий
        self.in_collection: str | None = None  # открыта коллекция (Minecraft) из общей сетки
        self.collections: dict[str, str] = {}   # папка → имя коллекции
        self.coll_of: dict[int, str] = {}
        self.artist_kind: dict[str, str] = {}
        self.artist_scene: dict[str, str] = {}
        self.adir = lambda t: library.album_dir(t.path)
        self.minfo: dict = {}
        self.pal = PAL
        self.lyr = None
        self.lyr_state = "idle"
        self._zen_pulse = -1
        self._lyr_tick = 0
        self.zen_bg, self.accent = "#0c0c12", "#2c8c98"
        self.kept: set[int] = set()
        self.editions: dict = {}
        self.shown_title, self.sort_col, self.sort_rev = "", None, False
        self.bar_geom = (0, 0)
        self.vol_geom = (0, 0)
        self._last_seek = 0.0
        self.queue: list[int] = []
        self.order: list[int] = []
        self.opos = -1
        self.current: int | None = None
        self.cover_img: PILImage.Image | None = None
        self.mpv = Mpv(self.on_mpv)
        self.mpris = Mpris(self)  # подключается к шине в on_mount
        self.scene = ins.Scene()
        self.analyzer = ins.Analyzer()
        self.analyzer.on_done = lambda uid: self.call_from_thread(self.instr_ready, uid)
        self.spec = Spectrum()
        self.status = "Загружаю библиотеку…"

    # ---------- интерфейс ----------
    def compose(self) -> ComposeResult:
        yield Input(placeholder="Поиск: название, исполнитель, альбом…  (Enter — к трекам, Esc — закрыть)", id="search")
        with Horizontal(id="top"):
            with Vertical(id="left"):
                # свечение в zen — 4 отдельные полоски вокруг обложки: смена их цвета
                # не перерисовывает саму картинку (иначе в kitty она мигает)
                with Vertical(id="glow"):
                    yield Static(id="glow-t", classes="glowbar")
                    with Horizontal(id="glow-mid"):
                        yield Static(id="glow-l", classes="glowbar")
                        with Vertical(id="cover-box", classes=self.cover_class()):
                            yield Static(id="cover-ascii")
                            yield HalfcellImage(id="cover-pixel")
                            yield HDImage(id="cover-hd")
                            yield Static(id="cover-sharp")
                        yield Static(id="glow-r", classes="glowbar")
                    yield Static(id="glow-b", classes="glowbar")
                yield Static(id="info")
                yield LiveView(id="beat")
            with Horizontal(id="browser"):
                yield OptionList(id="artists")
                yield DataTable(id="tracks", cursor_type="row", zebra_stripes=False)
                yield AlbumGrid(id="grid")
                yield LyricsView(id="lyrics")
        yield Static(id="nowline")
        yield SpectrumView(id="spectrum")
        yield LiveView(id="instr")
        yield ProgressView(id="progress")
        yield Static(id="keys")

    async def on_mount(self):
        t = self.query_one("#tracks", DataTable)
        t.add_column("#", width=4, key="n")
        t.add_column("Название", width=40, key="title")
        t.add_column("Исполнитель", width=24, key="artist")
        t.add_column("Альбом", width=28, key="album")
        t.add_column("Длина", width=7, key="len")
        self.layout_cover()
        self.show_cover(None)
        await self.mpv.start(self.cfg["volume"])
        self.set_interval(1 / 30, self.tick)
        self.covers = CoverLoader(self)
        self.set_interval(0.2, self.grid_tick)
        await self.control_server()
        await self.mpris.start()
        self.load_library()
        if self.open_args:
            self.open_paths(self.open_args)

    def on_resize(self, event):
        self._win = (event.size.width, event.size.height)
        self.layout_cover()

    def layout_cover(self):
        """Раскладка под размер окна: от «на весь экран» до маленького окошка."""
        W, H = getattr(self, "_win", None) or tuple(self.size)
        scr = self.screen
        zen = scr.has_class("zen")
        scr.set_class(W < 120, "narrow")
        scr.set_class(W < 90, "tiny")
        scr.set_class(W < 64, "micro")
        scr.set_class(H < 30, "short")
        scr.set_class(H < 20, "flat")
        if not scr.has_class("micro"):
            scr.remove_class("art")
        self.call_after_refresh(self._fix_focus)
        self.call_after_refresh(self._refit_left)
        # спектр: в низком окне ниже, в совсем низком — нет
        spec_h = 0 if H < 20 else (3 if H < 30 else 7)
        if zen and H >= 20:
            spec_h = 4 if H < 30 else 10
        view = self.zen_view()
        # zen, а текста у песни точно нет (не «ищу»): обложка по центру, снизу эквалайзер
        solo = zen and self.current is not None and getattr(self, "lyr_state", "") in ("none", "off") \
            and not (self.lyr and self.lyr.lines)
        solo = solo or (zen and bool(self.lyr and self.lyr.instrumental and not self.lyr.lines))
        if solo != scr.has_class("solo"):
            scr.set_class(solo, "solo")
            self.call_later(self.update_info)
        if zen and view == "off" and not solo:
            spec_h = 0                       # снизу пусто: больше места тексту
        instr = zen and H >= 24 and view == "scene" and ins.has_backdrop(self.scene)
        if instr:
            spec_h = 12 if H >= 34 else 9   # инструменты вместо спектра
        self.query_one("#spectrum").styles.height = spec_h
        self.query_one("#spectrum").display = spec_h > 0 and not instr
        self.query_one("#instr").styles.height = spec_h
        self.query_one("#instr").display = instr
        bottom = spec_h + (1 if H < 20 else 2)
        left, browser = self.query_one("#left"), self.query_one("#browser")
        show_left, show_browser = True, True
        has_lyr = bool(self.lyr and (self.lyr.lines or self.lyr.instrumental))
        if solo:
            show_browser = False
            left.styles.width = "1fr"
            # сведения 4 + пусто 1 + статус 1 + темп 1 + свечение 2 + отступы
            h = max(min(H - bottom - 2 - 9, (W - 10) // 2), 4)
        elif zen and W < 90:
            # узкий zen: либо текст на всю ширину, либо (если текста нет) обложка по центру
            if has_lyr:
                show_left = False
                h = 6
            else:
                show_browser = False
                h = max(min(H - bottom - 8, (W - 6) // 2), 4)
                left.styles.width = "1fr"
        elif zen:
            # сведения о треке 5 + отступы 2 + свечение 1
            side_w = 0
            # сведения 4 + пусто 1 + статус 1 + отступ 1 + строка темпа 1 + свечение 2
            h = max(min(H - bottom - 2 - 8, (W - (80 if side_w else 64) - side_w) // 2), 4) - 1
            left.styles.width = h * 2 + 9
        elif W < 90:
            show_left = False
            h = 6
        elif W < 120:
            left.styles.width = 34
            h = max(min(15, H - bottom - 9), 4)
        else:
            left.styles.width = 48
            h = max(min(21, H - bottom - 9), 4)
        keys = self.KEYS_FULL if W >= 150 else (
            "␣ пауза  n/p след/пред  ←→ ±5с  v отм  e очередь  l текст  z zen  / поиск  F2 обложки  q выход"
            if W >= 100 else "␣ пауза  n/p ⏭  l текст  z zen  / поиск  F1 исп  F2 обл  q")
        if keys != getattr(self, "_keys_text", None):
            self._keys_text = keys
            self.query_one("#keys", Static).update(keys)
        left.display = show_left
        browser.display = show_browser
        self.query_one("#nowline").display = not show_left
        w = h * 2
        self.query_one("#glow-t").styles.width = w + 4
        self.query_one("#glow-b").styles.width = w + 4
        self.query_one("#glow-l").styles.height = h
        self.query_one("#glow-r").styles.height = h
        for wid in ("#cover-ascii", "#cover-pixel", "#cover-hd", "#cover-sharp"):
            node = self.query_one(wid)
            node.styles.width = w
            node.styles.height = h
        if (w, h) != getattr(self, "cover_size", None) or show_left != getattr(self, "_left_shown", None):
            self.cover_size = (w, h)
            self._left_shown = show_left
            self.render_cover()
        self.update_info()
        self.call_after_refresh(self.fit_track_columns)

    def fit_track_columns(self):
        """Колонки таблицы под ширину: в узком окне прячем исполнителя/альбом, длина всегда видна."""
        t = self.query_one("#tracks", DataTable)
        avail = t.size.width - 2 - 2 * 5 - 4 - 7  # рамка, отступы ячеек, «#», «Длина»
        if avail <= 0:
            return
        if avail < 40:
            widths = {"title": avail, "artist": 0, "album": 0}
        elif avail < 70:
            widths = {"title": avail * 6 // 10, "artist": avail - avail * 6 // 10, "album": 0}
        else:
            widths = {"title": min(avail * 45 // 100, 60), "artist": min(avail * 25 // 100, 30)}
            widths["album"] = avail - widths["title"] - widths["artist"]
        changed = False
        for key, w in widths.items():
            col = t.columns.get(key)
            if col is not None and col.width != w:
                col.width, col.auto_width = w, False
                changed = True
        if changed:
            t._require_update_dimensions = True
            t.refresh()

    # ---------- библиотека ----------
    @work(thread=True, exclusive=True)
    def load_library(self):
        def progress(i, total):
            self.call_from_thread(self.set_status, f"Читаю теги: {i}/{total}…")
        tracks = library.load(self.cfg["roots"], self.cfg["skip"], progress)
        # скрытые файлы (cfg hide): на диске остаются, в плеере не показываются
        hide = {os.path.realpath(os.path.expanduser(h)) for h in self.cfg.get("hide", [])}
        if hide:
            tracks = [t for t in tracks if os.path.realpath(t.path) not in hide]
        kept, dupes = library.dedupe(tracks)
        kept_paths = {t.uid for t in kept}
        tracks.sort(key=library.sort_key)
        self.call_from_thread(self.library_ready, tracks, dupes, kept_paths)

    def library_ready(self, tracks, dupes, kept_paths=None):
        """tracks — все файлы (для альбомов), kept_paths — без повторов (для списков и поиска)."""
        if kept_paths is None:
            kept_paths = {t.uid for t in tracks}
        old = self.tracks
        lib_paths = {t.uid for t in tracks}
        extras = [t for t in old if t.uid not in lib_paths]
        self.tracks, self.dupes = tracks + extras, dupes
        self.path_idx = {t.uid: i for i, t in enumerate(self.tracks)}
        self.by_file: dict[str, list[int]] = {}
        for i, t in enumerate(self.tracks):
            self.by_file.setdefault(t.path, []).append(i)
        remap = lambda i: self.path_idx[old[i].uid]
        self.queue = [remap(i) for i in self.queue]
        if self.current is not None:
            self.current = remap(self.current)
        self.marked = {remap(i) for i in self.marked}
        self.lib_ready = True
        self.by_artist, self.by_album = {}, {}
        self.albums, self.album_meta, self.group_of = {}, {}, {}
        self.editions: dict[tuple, list[tuple]] = {}
        self.kept = {i for i, t in enumerate(tracks) if t.uid in kept_paths}
        kept_tracks = [t for t in tracks if t.uid in kept_paths]
        # одинаковых по сути исполнителей сводим под самым частым написанием
        from collections import Counter
        spell: dict[str, Counter] = {}
        for t in tracks:
            spell.setdefault(library.artist_key(t.group_artist), Counter())[t.group_artist] += 1
        name = {k: c.most_common(1)[0][0] for k, c in spell.items()}
        # исполнители с одним треком (ремиксы, трибьюты, сплиты) — к «маме»
        mama = library.parent_groups(kept_tracks, self.cfg["roots"])
        self.adopted = len(mama)
        # саундтрек-коллекции (Minecraft: 30 композиторов, 80 альбомов) — одним «исполнителем»
        self.collections = library.collections(tracks, self.cfg["roots"], self.cfg.get("collections", []))
        coll_dirs = sorted(self.collections, key=len, reverse=True)
        self.coll_of = {}
        dir_groups: dict[str, Counter] = {}
        for i, t in enumerate(tracks):  # только библиотека, без открытых извне
            k = library.artist_key(t.group_artist)
            g = mama.get(k) or name[k]
            if coll_dirs:
                rp = os.path.realpath(t.path)
                for d in coll_dirs:
                    if rp.startswith(d + os.sep):
                        g = self.coll_of[i] = self.collections[d]
                        break
            self.group_of[i] = g
        # склейка: псевдонимы, совместные, опечатки (коллекции не трогаем)
        cnt = Counter(self.group_of[i] for i in range(len(tracks)) if i in self.kept)
        coll_names = set(self.collections.values())
        merge = library.merge_artists({g: n for g, n in cnt.items() if g not in coll_names},
                                      self.cfg.get("aliases", {}))
        # гости (дуэты, совместные синглы) в папке другого исполнителя — к нему
        guests = library.guest_artists(
            [(os.path.realpath(tracks[i].path), merge.get(self.group_of[i], self.group_of[i]))
             for i in sorted(self.kept) if self.group_of[i] not in coll_names],
            self.cfg["roots"], self.cfg.get("separate", []))
        for g in cnt:
            to = guests.get(merge.get(g, g))
            if to and g not in coll_names:
                merge[g] = to
        self.merged = len(merge)
        self.merge_map = merge
        # папка-«свалка» (песни из разных альбомов, напр. «проверка»): альбом = папка + название из тега
        dir_albums: dict[str, Counter] = {}
        for t in tracks:
            dir_albums.setdefault(library.album_dir(t.path), Counter())[library.album_norm(t.album or "")] += 1
        mixed = {d for d, c in dir_albums.items()
                 if len(c) >= 3 and c.most_common(1)[0][1] < 0.5 * sum(c.values())}

        def adir(t):
            d = library.album_dir(t.path)
            return os.path.join(d, "\u2063" + (library.album_norm(t.album or "") or "?")) if d in mixed else d
        self.adir = adir
        for i, t in enumerate(tracks):
            g = self.group_of[i] = merge.get(self.group_of[i], self.group_of[i])
            if i in self.kept:
                self.by_artist.setdefault(g, []).append(i)
            dir_groups.setdefault(adir(t), Counter())[g] += 1
        # альбом = папка (диски CD 1/CD 2 — вместе); все файлы, даже повторы.
        # Сплит или сборник с разными исполнителями — ОДИН альбом у главного исполнителя папки,
        # а у остальных он тоже виден (album_groups), но не отдельной копией.
        self.dir_owner = {d: c.most_common(1)[0][0] for d, c in dir_groups.items()}
        self.album_groups: dict[tuple, set] = {}
        for i, t in enumerate(tracks):
            d = adir(t)
            akey = (self.dir_owner[d], d)
            self.albums.setdefault(akey, []).append(i)
            self.album_groups.setdefault(akey, set()).add(self.group_of[i])
            if akey not in self.album_meta:
                self.album_meta[akey] = (library.clean_album_title(t.album), t.year)
        # совместный альбом виден у каждого участника, который есть в библиотеке (если он хотя бы на половине песен)
        by_key = {library.artist_key(a): a for a in self.by_artist if a not in coll_names}
        joint: dict[str, set] = {}
        for akey, idxs in self.albums.items():
            if akey[0] in coll_names:
                continue
            who: Counter = Counter()
            for i in idxs:
                n = tracks[i].group_artist
                if n not in joint:
                    ps = library.SPLIT_ARTISTS.split(n) if library.is_joint(n) else []
                    found = {library.find_artist(p, by_key) for p in ps}
                    joint[n] = {merge.get(a, a) for a in found if a}
                who.update(joint[n])
            self.album_groups[akey] |= {a for a, c in who.items() if c * 2 >= len(idxs)}
        # издания одного альбома: исполнитель + название без пометок
        for akey, (title, year) in self.album_meta.items():
            self.editions.setdefault((akey[0], library.album_norm(title)), []).append(akey)
        self.merge_typo_editions()
        # жанр исполнителя: если большинство его песен с тегом — электроника/группа, то и песни без тега
        kinds: dict[str, Counter] = {}
        for i, t in enumerate(tracks):
            kd = library.genre_kind(t.genre)
            if kd:
                kinds.setdefault(self.group_of[i], Counter())[kd] += 1
        self.artist_kind = {g: c.most_common(1)[0][0] for g, c in kinds.items()
                            if c.most_common(1)[0][1] >= 0.6 * sum(c.values())}
        scenes: dict[str, Counter] = {}
        for i, t in enumerate(tracks):
            if t.genre:
                scenes.setdefault(self.group_of[i], Counter())[library.scene_kind(t.genre)] += 1
        # фон исполнителя: самый частый «фоновый» жанр, если он хотя бы у трети песен с тегом
        # (Deftones: Nu Metal + «Rock» + без тегов → огонь на всех); сборники не трогаем
        self.artist_scene = {}
        for g, c in scenes.items():
            top = Counter({k: v for k, v in c.items() if k}).most_common(1)
            if top and top[0][1] >= sum(c.values()) / 3 and not re.match(r"(various|сборник|va$)", g, re.I):
                self.artist_scene[g] = top[0][0]
        for g, sc in (self.cfg.get("scenes") or {}).items():   # вручную в config.json: {"Исполнитель": "fire"}
            self.artist_scene[g] = sc
        for eds in self.editions.values():
            eds.sort(key=lambda k: (self.album_meta[k][1] or "9999", len(os.path.basename(k[1])), k[1]))
        self.set_status(f"{len(self.kept)} треков, {len(self.by_artist)} исполнителей"
                        + (f", убрано повторов: {dupes}" if dupes else ""))
        self.fill_left()
        if extras and self.current is not None:
            self.fill_tracks([self.path_idx[t.uid] for t in extras], "Открытые файлы")
            self.query_one("#tracks").focus()
        else:
            self.query_one("#artists").focus()
        if self.cfg.get("grid") and not (extras and self.current is not None):
            self.action_toggle_grid()
        for paths, mode in self.pending_open:
            self.open_paths(paths, mode)
        self.pending_open = []

    def fill_left(self):
        ol = self.query_one("#artists", OptionList)
        ol.clear_options()
        ol.border_title = "Исполнители"
        opts = [Option(Text(f"★ Все треки ({sum(map(len, self.by_artist.values()))})", style="bold",
                            no_wrap=True, overflow="ellipsis"))]
        self.left_keys = [None]
        if self.left_mode == "artists":
            lw = ol.content_size.width - 2 if ol.content_size.width > 6 else 999
            self._left_w = ol.content_size.width
            for a in sorted(self.by_artist, key=str.lower):
                n = f"  {len(self.by_artist[a])}"
                name = a if cell_len(a) + len(n) <= lw else a[:max(lw - len(n) - 1, 3)] + "…"   # число не сливается с именем
                opts.append(Option(Text.assemble(name, (n, "#6a6a80"), no_wrap=True, overflow="ellipsis")))
                self.left_keys.append(("artist", a))
        else:
            for (alb, art) in sorted(self.by_album, key=lambda k: (k[0].lower(), k[1].lower())):
                opts.append(Option(Text.assemble(alb, (f"  {art}", "#6a6a80"),
                                                 no_wrap=True, overflow="ellipsis")))
                self.left_keys.append(("album", (alb, art)))
        ol.add_options(opts)
        ol.highlighted = 0

    def on_option_list_option_highlighted(self, ev: OptionList.OptionHighlighted):
        key = self.left_keys[ev.option_index] if ev.option_index < len(self.left_keys) else None
        self.sel_artist = key[1] if key and key[0] == "artist" else None
        self.in_collection = None
        if self.grid_mode:
            self.in_album = None
            try:
                self.query_one("#browser").add_class("grid")
            except NoMatches:
                return   # плеер закрывается
            self.fill_grid()
            return
        if key is None:
            self.fill_tracks(self.all_lib(), "Все треки", sort="artist")
        elif key[0] == "artist":
            self.fill_tracks(self.by_artist[key[1]], key[1])
        else:
            self.fill_tracks(self.by_album[key[1]], f"{key[1][0]} — {key[1][1]}")

    def on_option_list_option_selected(self, ev):
        self.screen.remove_class("art")
        if self.grid_mode and not self.in_album:
            g = self.query_one("#grid", AlbumGrid)
            if g.children:
                g.children[0].focus()
        else:
            self.query_one("#tracks").focus()

    # ---------- сетка альбомов ----------
    def _distinct_labels(self, items):
        """Две плитки «оригинал» неотличимы — дописать формат (FLAC / MP3), а если и он один — папку."""
        from collections import Counter

        def fmt(k):
            c = Counter(os.path.splitext(self.tracks[i].path)[1].lstrip(".").upper() for i in self.albums[k])
            return c.most_common(1)[0][0] if c else ""
        cnt = Counter(it[2] for it in items)
        out = [(*it[:2], f"{it[2]} · {fmt(it[0])}" if cnt[it[2]] > 1 and fmt(it[0]) else it[2], *it[3:]) for it in items]
        cnt = Counter(it[2] for it in out)
        res = []
        for it in out:
            if cnt[it[2]] > 1:
                # чем путь отличается от остальных с той же подписью: первая несовпадающая папка (+ последняя)
                me = [p.lstrip("\u2063") for p in it[0][1].split(os.sep) if p]
                others = [[p.lstrip("\u2063") for p in o[0][1].split(os.sep) if p] for o in out
                          if o[2] == it[2] and o is not it]
                k = 0
                while k < len(me) - 1 and all(k < len(o) and o[k] == me[k] for o in others):
                    k += 1
                diff = me[k:]
                tail = diff[0] if len(diff) == 1 else f"{diff[0]}/…/{diff[-1]}" if len(diff) > 2 else "/".join(diff)
                base = it[2] if len(it[2]) + len(tail) < 68 else it[2][:max(68 - len(tail), 12)] + "…"
                it = (*it[:2], f"{base} · {tail}", *it[3:])
            res.append(it)
        return res

    def fill_grid(self, editions_of: tuple | None = None, focus_key=None, focus_first=False):
        """Сетка: альбомы исполнителя (издания одного альбома — одной стопкой) или издания одной стопки."""
        grid = self.query_one("#grid", AlbumGrid)
        a = self.sel_artist
        self.in_editions = editions_of
        cur_album = self.album_of(self.current)
        items = []  # (ключ плитки, ключ альбома для обложки, название, подпись, играет ли)
        if self.in_collection and not editions_of:
            a = self.in_collection
        coll_names = set(self.collections.values())
        if editions_of:
            for k in self.editions[editions_of]:
                title, year = self.album_meta[k]
                n = len(self.albums[k])
                items.append((k, k, library.edition_label_for(k[1], title),
                              (f"{year} · " if year else "") + f"{n} тр.", k == cur_album))
            items = self._distinct_labels(items)
            first = self.album_meta[self.editions[editions_of][0]]
            grid.border_title = Text(f"{first[0]} — {editions_of[0]}: издания ({len(items)})   Esc — назад")
        else:
            groups = [g for g in self.editions if a is None or g[0] == a
                      or any(a in self.album_groups.get(k, ()) for k in self.editions[g])]
            if a is None and coll_names:
                # в общей сетке коллекция — одна плитка-папка, внутри все её альбомы
                for cn in sorted(coll_names):
                    cg = [g for g in groups if g[0] == cn]
                    if not cg:
                        continue
                    groups = [g for g in groups if g[0] != cn]
                    akeys = [k for g in cg for k in self.editions[g]]
                    low = cn.casefold()
                    k0 = min(akeys, key=lambda k: (low not in self.album_meta[k][0].casefold(),
                                                   self.album_meta[k][1] or "9999", self.album_meta[k][0]))
                    ntr = sum(len(self.albums[k]) for k in akeys)
                    playing = cur_album in akeys
                    items.append((("col", cn), k0, "▦ " + cn, f"{len(cg)} альб. · {ntr} тр.", playing))
            groups.sort(key=lambda g: (g[0].casefold(), self.album_meta[self.editions[g][0]][1] or "9999",
                                       self.album_meta[self.editions[g][0]][0].casefold()))
            for g in groups:
                eds = self.editions[g]
                k0 = eds[0]
                title, year = self.album_meta[k0]
                who = g[0] if a is None else ""
                if len(eds) == 1:
                    n = len(self.albums[k0])
                    sub = " · ".join(x for x in (year, who or f"{n} тр.") if x)
                    items.append((k0, k0, title, sub, k0 == cur_album))
                else:
                    sub = " · ".join(x for x in (year, who, f"⧉ {len(eds)} изд.") if x)
                    items.append((("ed", g), k0, "⧉ " + title, sub, cur_album in eds))
            grid.border_title = Text(f"F2 Альбомы — {a or 'все'}  ({len(items)})"
                                     + ("   Esc — назад" if self.in_collection else ""))
        tiles = []
        for pos, (key, akey, title, sub, playing) in enumerate(items):
            idxs = self.albums[akey]
            if key[0] == "col":
                idxs = [i for g in self.editions if g[0] == key[1] for k in self.editions[g] for i in self.albums[k]]
            first = min((self.tracks[i] for i in idxs), key=library.album_track_key)
            tile = AlbumTile(key, title, sub, len(idxs), first.path, pos, akey=akey)
            tile.cdir = self.adir(first)  # у папки-«свалки» у каждого альбома своя обложка
            tile.playing = playing
            tiles.append(tile)
        self.run_worker(self._mount_grid(tiles, focus_key, focus_first), group="grid", exclusive=True)

    async def _mount_grid(self, tiles, focus_key=None, focus_first=False):
        """Сначала убрать старые плитки, потом показать новые — одним обновлением экрана."""
        grid = self.query_one("#grid", AlbumGrid)
        first, rest = tiles[:grid.CHUNK], tiles[grid.CHUNK:]
        with self.batch_update():
            grid.pending = []
            await grid.remove_children()
            await grid.mount_all(first)
        grid.pending = rest
        grid.fit_columns()
        target = None
        if focus_key is not None:
            want = next((t for t in tiles if t.key == focus_key), None)
            if want is not None and want in grid.pending:
                await grid.more(until=want)
            target = want
        elif focus_first and grid.children:
            target = grid.children[0]
        if target is not None:
            target.focus()
            self.call_after_refresh(lambda: target.scroll_visible(animate=False))
        else:
            grid.scroll_home(animate=False)

    def merge_typo_editions(self):
        """Один исполнитель, почти одинаковые названия (опечатка в 1–2 буквы) и тот же год → одна стопка."""
        import difflib
        by_artist: dict[str, list] = {}
        for g in self.editions:
            by_artist.setdefault(g[0], []).append(g)
        for groups in by_artist.values():
            groups.sort(key=lambda g: g[1])
            for i, g1 in enumerate(groups):
                if g1 not in self.editions:
                    continue
                for g2 in groups[i + 1:]:
                    if g2 not in self.editions or min(len(g1[1]), len(g2[1])) < 6:
                        continue
                    if abs(len(g1[1]) - len(g2[1])) > 2:
                        continue
                    y1 = {int(self.album_meta[k][1]) for k in self.editions[g1] if self.album_meta[k][1].isdigit()}
                    y2 = {int(self.album_meta[k][1]) for k in self.editions[g2] if self.album_meta[k][1].isdigit()}
                    near = not y1 or not y2 or min(abs(a - b) for a in y1 for b in y2) <= 1
                    r = difflib.SequenceMatcher(None, g1[1], g2[1]).ratio()
                    if near and (r >= 0.9 or (r >= 0.88 and y1 & y2)):
                        self.editions[g1] += self.editions.pop(g2)
            # одни и те же песни под разными названиями (переиздание, «Japanese Edition», «MMVI»)
            def songs(g):
                return {library._norm(self.tracks[i].title) for k in self.editions[g] for i in self.albums[k]}
            sets = {g: songs(g) for g in groups if g in self.editions}
            gl = [g for g in groups if g in self.editions and len(sets[g]) >= 3]
            for i, g1 in enumerate(gl):
                for g2 in gl[i + 1:]:
                    if g1 not in self.editions or g2 not in self.editions:
                        continue
                    a, b = sets[g1], sets[g2]
                    if len(a & b) / len(a | b) >= 0.8:
                        self.editions[g1] += self.editions.pop(g2)
                        sets[g1] = a | b

    def preview_album(self, tile):
        """Пока ничего не играет — слева крупно обложка выделенного альбома."""
        if self.current is not None:
            return
        if getattr(self, "_preview_timer", None):
            self._preview_timer.stop()
        img = self.covers.mem.get(tile.cdir) if REAL_HD else None
        if img is not None and not isinstance(img, Text):
            self.show_cover(img)
        else:
            self._preview_timer = self.set_timer(0.25, lambda: self.load_cover(tile.first_path, akey=tile.akey))
        t = Text()
        t.append(tile.title.lstrip("⧉ ") + "\n", style="bold #e8e8f0")
        t.append(tile.sub, style="#8de0d0")
        t.append("\n\nEnter или клик — открыть", style="#6a6a80")
        self.query_one("#info", Static).update(t)

    def album_of(self, i):
        if i is None or i not in self.group_of:
            return None
        d = self.adir(self.tracks[i])
        return (self.dir_owner.get(d, self.group_of[i]), d)

    def grid_tick(self):
        if not self.grid_mode or self.in_album:
            return
        grid = self.query_one("#grid", AlbumGrid)
        if grid.pending and grid.near_end():
            self.run_worker(grid.more(), group="grid-more", exclusive=True)
        for tile in grid.visible_tiles():
            if tile.cover is None and not tile.requested:
                self.covers.request(tile)

    def open_album(self, key):
        if key[0] == "col":  # коллекция → все её альбомы
            self.in_collection = key[1]
            self.fill_grid(focus_first=True)
            return
        if key[0] == "ed":  # стопка изданий → показать издания
            self.fill_grid(editions_of=key[1], focus_first=True)
            return
        idxs = sorted(self.albums[key], key=lambda i: library.album_track_key(self.tracks[i]))
        title, year = self.album_meta[key]
        self.in_album = key
        self.query_one("#browser").remove_class("grid")
        self.fill_tracks(idxs, f"{title}{f' ({year})' if year else ''} — {key[0]}   Esc — назад к обложкам")
        tbl = self.query_one("#tracks", DataTable)
        tbl.move_cursor(row=0)
        tbl.focus()

    def action_back_to_grid(self):
        if not self.in_album:
            if self.grid_mode and self.in_editions:  # из изданий — к общей сетке, на эту стопку
                ed, self.in_editions = self.in_editions, None
                self.fill_grid(focus_key=("ed", ed))
                return True
            if self.grid_mode and self.in_collection:  # из коллекции — к общей сетке, на её плитку
                cn, self.in_collection = self.in_collection, None
                self.fill_grid(focus_key=("col", cn))
                return True
            return False
        key, self.in_album = self.in_album, None
        self.query_one("#browser").add_class("grid")
        grid = self.query_one("#grid", AlbumGrid)
        for tile in grid.children:
            if tile.key == key:
                tile.focus()
                tile.scroll_visible(animate=False)
                break
        return True

    def action_toggle_grid(self):
        self.grid_mode = not self.grid_mode
        self.cfg["grid"] = self.grid_mode
        self.in_album = None
        browser = self.query_one("#browser")
        browser.remove_class("lyr")  # F2 при открытом тексте — показать обложки/список, а не прятать их под текстом
        if self.grid_mode:
            browser.add_class("grid")
            self.fill_grid(focus_first=True)
        else:
            browser.remove_class("grid")
            ol = self.query_one("#artists", OptionList)
            self.on_option_list_option_highlighted(OptionList.OptionHighlighted(ol, ol.get_option_at_index(ol.highlighted or 0), ol.highlighted or 0))
            self.query_one("#tracks").focus()

    SORT_KEYS = {
        "title": lambda t: (t.title.casefold(),),
        "artist": lambda t: ((t.artist or t.album_artist).casefold(), t.year, t.album.casefold(), t.disc_no, t.track_no),
        "album": lambda t: (t.album.casefold(), t.disc_no, t.track_no),
        "len": lambda t: (t.duration,),
        "n": lambda t: (t.track_no,),
    }
    SORT_NAMES = {"title": "название", "artist": "исполнитель", "album": "альбом", "len": "длина", "n": "номер"}

    def fill_tracks(self, idxs: list[int], title: str, sort: str | None = None, reverse=False):
        t = self.query_one("#tracks", DataTable)
        self.call_after_refresh(self.fit_track_columns)
        t.clear()
        if sort:
            key = self.SORT_KEYS[sort]
            idxs = sorted(idxs, key=lambda i: key(self.tracks[i]), reverse=reverse)
        self.shown = idxs
        self.shown_title, self.sort_col, self.sort_rev = title, sort, reverse
        arrow = f"  ↓ {self.SORT_NAMES[sort]}{' ↑' if reverse else ''}" if sort else ""
        t.border_title = Text(f"{title}  ({len(idxs)}){arrow}")
        for i in idxs:
            tr = self.tracks[i]
            t.add_row(self.mark(i), tr.title, tr.artist or tr.album_artist, tr.album,
                      fmt_time(tr.duration), key=str(i))

    def all_lib(self) -> list[int]:
        return sorted(i for lst in self.by_artist.values() for i in lst)

    def mark(self, i: int) -> Text:
        if i == self.current:
            return Text("▶", style="bold #4cc9d8")
        if i in self.marked:
            return Text("●", style="bold #e0a040")
        tr = self.tracks[i]
        return Text(str(tr.track_no) if tr.track_no else "", style="#6a6a80")

    def on_data_table_header_selected(self, ev: DataTable.HeaderSelected):
        """Клик по заголовку колонки — сортировка; второй клик — в обратную сторону."""
        col = str(ev.column_key.value)
        rev = (not self.sort_rev) if self.sort_col == col else False
        cur = self.shown[ev.data_table.cursor_row] if self.shown else None
        self.fill_tracks(self.shown, self.shown_title, sort=col, reverse=rev)
        if cur is not None:
            ev.data_table.move_cursor(row=self.shown.index(cur))

    def on_data_table_row_selected(self, ev: DataTable.RowSelected):
        if self.marked:
            # отмеченные треки играют подряд, начиная с того, на котором Enter (если он отмечен)
            sel = [i for i in self.shown if i in self.marked] + \
                  [i for i in sorted(self.marked, key=self.mark_order.get) if i not in self.shown]
            cur = self.shown[ev.cursor_row] if ev.cursor_row < len(self.shown) else None
            self.play_list(sel, sel.index(cur) if cur in sel else 0)
            self.clear_marks()
            self.set_status(f"Играю отмеченные: {len(sel)}")
        else:
            self.play_list(self.shown, ev.cursor_row)

    def clear_marks(self):
        old, self.marked, self.mark_order = self.marked, set(), {}
        for i in old:
            self.refresh_mark(i)

    def action_reveal(self):
        """o: показать файл в «Файлах» (выделенный в таблице, иначе тот, что играет)."""
        tbl = self.query_one("#tracks", DataTable)
        i = None
        if tbl.has_focus and self.shown and 0 <= tbl.cursor_row < len(self.shown):
            i = self.shown[tbl.cursor_row]
        if i is None:
            i = self.current
        if i is None:
            self.set_status("нечего показывать: ничего не играет и ничего не выделено")
            return
        path = self.tracks[i].path          # у песен из .cue — сам файл альбома
        if not os.path.exists(path):
            self.set_status("файла уже нет: " + path)
            return
        from urllib.parse import quote
        uri = "file://" + quote(os.path.abspath(path))
        # ShowItems: открыть папку и выделить файл (Nautilus, Dolphin…); не вышло — просто папку.
        # В отдельном потоке: зависший D-Bus не должен вешать плеер
        def go():
            try:
                r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                                    "--object-path", "/org/freedesktop/FileManager1",
                                    "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                                   capture_output=True, timeout=5)
                ok = r.returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            msg = "показал в файлах: " + os.path.basename(path)
            if not ok:
                try:
                    subprocess.Popen(["xdg-open", os.path.dirname(path)], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                except OSError as e:
                    msg = f"не получилось открыть файлы: {e}"
            self.call_from_thread(self.set_status, msg)
        self.run_worker(go, thread=True, exclusive=False)

    def action_mark(self):
        if self.table_hidden():
            self.set_status("Отмечать можно в списке песен (Enter на альбоме)")
            return
        tbl = self.query_one("#tracks", DataTable)
        if not self.shown or not (0 <= tbl.cursor_row < len(self.shown)):
            return
        i = self.shown[tbl.cursor_row]
        if i in self.marked:
            self.marked.discard(i)
        else:
            self.marked.add(i)
            self.mark_order[i] = len(self.mark_order)
        self.refresh_mark(i)
        if tbl.cursor_row + 1 < len(self.shown):
            tbl.move_cursor(row=tbl.cursor_row + 1)
        self.set_status(f"Отмечено: {len(self.marked)}  (Enter — играть подряд, e — в очередь, Esc — снять)"
                        if self.marked else "Отметки сняты")

    def action_enqueue(self):
        """Добавить отмеченные (или трек под курсором) в конец очереди."""
        tbl = self.query_one("#tracks", DataTable)
        if self.table_hidden() and not self.marked:
            k = self.tile_under_focus()
            if k in self.albums:   # e на обложке — весь альбом в очередь
                self.enqueue(sorted(self.albums[k], key=lambda i: library.album_track_key(self.tracks[i])))
            return
        if self.marked:
            add = [i for i in self.shown if i in self.marked] + \
                  [i for i in sorted(self.marked, key=self.mark_order.get) if i not in self.shown]
            self.clear_marks()
        elif self.shown and 0 <= tbl.cursor_row < len(self.shown):
            add = [self.shown[tbl.cursor_row]]
        else:
            return
        self.enqueue(add)

    def enqueue(self, add: list[int]):
        if self.current is None:
            self.play_list(add, 0)
        else:
            n = len(self.queue)
            self.queue += add
            self.order += list(range(n, n + len(add)))
            self.update_info()
        self.set_status(f"В очередь: +{len(add)}")

    # ---------- открытие файлов и папок (из «Файлов» или командной строки) ----------
    def open_paths(self, paths: list[str], mode: str = "play"):
        files = []
        for p in paths:
            p = os.path.abspath(os.path.expanduser(p))
            if os.path.isdir(p):
                found = library.find_files([p], [])
                found.sort(key=lambda f: [int(x) if x.isdigit() else x.lower()
                                          for x in re.split(r"(\d+)", f)])
                files += found
            elif os.path.splitext(p)[1].lower() in library.AUDIO_EXT:
                files.append(p)
        idxs = []
        for f in files:
            if len(self.by_file.get(f, ())) > 1:  # альбом одним файлом — все его песни
                idxs += sorted(self.by_file[f], key=lambda k: self.tracks[k].start)
                continue
            i = self.path_idx.get(f)
            if i is None:
                tr = library.read_track(f)
                if tr is None:
                    continue
                self.tracks.append(tr)
                i = self.path_idx[f] = len(self.tracks) - 1
            idxs.append(i)
        idxs = list(dict.fromkeys(idxs))   # один файл дважды (папка + файл в ней) — одна строка
        if not idxs:
            self.set_status("В выбранном нет музыки")
            return
        if mode == "queue":
            self.enqueue(idxs)
        else:
            title = "Открытые файлы"
            if self.grid_mode:  # в режиме обложек таблица скрыта — показать открытое, Esc вернёт к обложкам
                self.in_album = ("open", "")
                self.query_one("#browser").remove_class("grid")
                title += "   Esc — назад к обложкам"
            self.fill_tracks(idxs, title)
            self.play_list(idxs, 0)
            self.query_one("#tracks").focus()
            self.set_status(f"Открыто треков: {len(idxs)}")

    async def control_server(self):
        """Сокет: второй запуск nota с файлами передаёт их сюда, а не открывает новое окно."""
        if os.path.exists(CTL_SOCK):
            try:
                os.unlink(CTL_SOCK)
            except OSError:
                pass

        async def handle(reader, writer):
            try:
                msg = json.loads(await reader.read(1 << 20))
                if not msg.get("paths"):
                    pass  # просто проверка «плеер открыт?»
                elif self.lib_ready:
                    self.open_paths(msg.get("paths", []), msg.get("mode", "play"))
                else:
                    self.pending_open.append((msg.get("paths", []), msg.get("mode", "play")))
                writer.write(b"ok")
                await writer.drain()
            except Exception:
                pass
            writer.close()
        self._ctl = await asyncio.start_unix_server(handle, CTL_SOCK)

    # ---------- очередь и воспроизведение ----------
    def play_list(self, idxs: list[int], start: int):
        self.queue = list(idxs)
        self.make_order(start)
        self.play_at(self.opos)

    def make_order(self, first: int):
        n = len(self.queue)
        self.order = list(range(n))
        if self.cfg["shuffle"] and n:
            rest = [k for k in self.order if k != first]
            random.shuffle(rest)
            self.order = [first] + rest
        self.opos = self.order.index(first) if n else -1

    def play_at(self, opos: int):
        if not self.order:
            return
        self.opos = opos
        idx = self.queue[self.order[opos]]
        old = self.current
        self.current = idx
        tr = self.tracks[idx]
        if tr.start or tr.end:  # песня из .cue — играем кусок большого файла
            opts = f"start={tr.start:.3f}" + (f",end={tr.end:.3f}" if tr.end else "")
            self.run_worker(self.mpv.cmd("loadfile", tr.path, "replace", -1, opts), exclusive=False)
        else:
            self.run_worker(self.mpv.cmd("loadfile", tr.path, "replace"), exclusive=False)
        self.run_worker(self.mpv.cmd("set_property", "pause", False))
        self.spec.load(tr.path, tr.start, tr.end)
        self.scene.set(self.analyzer.cached(tr), self.instr_mode(idx), self.instr_backdrop(idx))
        if self.screen.has_class("zen"):
            self.call_later(self.layout_cover)   # у песни свой фон или спектр
        self.scene.fx = {}
        self.minfo = musicinfo.describe(self.scene.data)
        self.apply_theme()
        if self.screen.has_class("zen"):
            self.request_instr()
        self.lyr, self.lyr_state = None, "loading"
        self.load_lyrics(idx)
        self.refresh_mark(old)
        self.refresh_mark(idx)
        self.update_info()
        cur_album = self.album_of(idx)
        for tile in self.query(AlbumTile):
            k = tile.key
            now = (k == cur_album or (k[0] == "ed" and cur_album in self.editions.get(k[1], ()))
                   or (k[0] == "col" and self.coll_of.get(idx) == k[1]))
            if tile.playing != now:
                tile.playing = now
                tile.refresh_label()
        self.load_cover(tr.path, idx=idx)

    def rel_pos(self) -> float:
        """Позиция от начала песни (у песен из .cue — не от начала файла)."""
        p = self.mpv.position()
        if self.current is None:
            return p
        return max(p - self.tracks[self.current].start, 0.0)

    def cur_dur(self):
        if self.current is None:
            return None
        tr = self.tracks[self.current]
        if tr.start or tr.end:
            return tr.duration
        return self.mpv.props.get("duration")

    def seek_to(self, rel: float):
        """Перемотка на rel секунд от начала песни."""
        start = self.tracks[self.current].start if self.current is not None else 0.0
        self.run_worker(self.mpv.cmd("seek", max(rel, 0) + start, "absolute"))

    def refresh_mark(self, i):
        if i is None:
            return
        t = self.query_one("#tracks", DataTable)
        try:
            t.update_cell(str(i), "n", self.mark(i))
        except Exception:
            pass

    def on_mpv(self, msg):
        ev = msg.get("event")
        if ev == "end-file" and msg.get("reason") in ("eof", "error"):
            self.track_finished(msg.get("reason") == "error")
        elif ev == "property-change" and msg.get("name") in ("pause", "volume", "audio-params"):
            self.update_info()
            if msg["name"] == "pause":
                self.mpris.status_changed()
            elif msg["name"] == "volume":
                self.mpris.volume_changed()
        elif ev == "mpv-died" and not getattr(self, "_quitting", False):
            self.run_worker(self._revive_mpv(), exclusive=False)
        elif ev == "playback-restart":  # после перемотки — сказать GNOME новую позицию
            self.mpris.seeked()
            self.mpris.status_changed()

    async def _revive_mpv(self):
        """Плеер звука упал — перезапустить и продолжить ту же песню с того же места."""
        pos, paused = self.mpv.props.get("time-pos") or 0, self.mpv.props.get("pause")
        self.set_status("Звук упал — перезапускаю…")
        await asyncio.sleep(0.3)
        try:
            await self.mpv.restart()
        except Exception as e:  # noqa: BLE001
            self.set_status(f"Не удалось перезапустить звук: {e}")
            return
        if self.current is not None:
            self.play_at(self.opos)
            await asyncio.sleep(0.4)
            if pos > 2:
                await self.mpv.cmd("seek", pos, "absolute")
            if paused:
                await self.mpv.cmd("set_property", "pause", True)
        self.set_status("Звук перезапущен")

    def track_finished(self, error=False):
        if self.cfg["repeat"] == "one" and not error:
            self.play_at(self.opos)
        elif self.opos + 1 < len(self.order):
            self.play_at(self.opos + 1)
        elif self.cfg["repeat"] == "all" and self.order:
            if self.cfg["shuffle"]:
                random.shuffle(self.order)
            self.play_at(0)
        else:
            old, self.current = self.current, None
            self.refresh_mark(old)
            self.apply_theme()
            self.update_info()
            self.mpris.status_changed()

    # ---------- текст песни ----------
    @work(thread=True, exclusive=True, group="lyrics")
    def load_lyrics(self, idx: int):
        tr = self.tracks[idx]
        lyr.net_error = False
        found = lyr.find(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration,
                         online=self.cfg.get("lyrics_online", True))
        self.call_from_thread(self.lyrics_ready, idx, found, lyr.net_error)

    def lyrics_ready(self, idx, found, net_error=False):
        if idx != self.current:
            return
        self.lyr = found
        self.lyr_state = "ok" if found else ("none" if self.cfg.get("lyrics_online", True) else "off")
        if not found and net_error:
            # lrclib не ответил — это не «нет текста»: повторить через 20 с (до 3 раз на песню)
            n = self._lyr_retry = (getattr(self, "_lyr_retry", 0) + 1) if getattr(self, "_lyr_retry_idx", None) == idx else 1
            self._lyr_retry_idx = idx
            if n <= 3:
                self.lyr_state = "neterr"
                self.set_timer(20, lambda: self.current == idx and self.load_lyrics(idx))
        if self.screen.has_class("zen"):
            self.layout_cover()   # нет текста → обложка по центру; появился → обратно

    def action_toggle_lyrics(self):
        if self.screen.has_class("zen"):
            return
        b = self.query_one("#browser")
        if not b.has_class("lyr"):
            self._pre_lyr_focus = self.focused
        b.toggle_class("lyr")
        self.query_one("#lyrics").border_title = "Текст  (l / Esc — закрыть)"
        if b.has_class("lyr"):
            self.query_one("#lyrics").focus()
        else:
            self.call_after_refresh(lambda: self._fix_focus(getattr(self, "_pre_lyr_focus", None)))

    # ---------- обложка ----------
    def cover_for_album(self, akey, online=None) -> bytes | None:
        """Обложка альбома: своя (файлы → скачанная → из сети), иначе — от другого издания."""
        idxs = sorted(self.albums.get(akey, ()), key=lambda i: library.album_track_key(self.tracks[i]))
        if not idxs:
            return None
        paths = list(dict.fromkeys(self.tracks[i].path for i in idxs))
        tr = self.tracks[idxs[0]]
        if online is None:
            online = self.cfg.get("covers_online", True)
        data = library.album_cover(paths, tr.album_artist or tr.artist, self.album_meta[akey][0], online=online,
                                   key=self.adir(tr))
        if data:
            return data
        title = self.album_meta[akey][0]
        for other in self.editions.get((akey[0], library.album_norm(title)), ()):
            if other != akey:
                oidx = self.albums[other]
                data = library.album_cover(list(dict.fromkeys(self.tracks[i].path for i in oidx)))
                if data:
                    return data
        return None

    def cover_for_track(self, idx) -> bytes | None:
        akey = self.album_of(idx)
        if akey in self.albums:
            return self.cover_for_album(akey)
        return library.cover_bytes(self.tracks[idx].path)

    @work(thread=True, exclusive=True, group="cover")
    def load_cover(self, path: str, idx=None, akey=None):
        if akey is not None:
            data = self.cover_for_album(akey)
        elif idx is not None:
            data = self.cover_for_track(idx)
        else:
            data = library.cover_bytes(path)
        img = None
        if data:
            try:
                img = PILImage.open(io.BytesIO(data))
                img.load()
                img = img.convert("RGB")
                img.thumbnail((800, 800))
            except Exception:
                img = None
        self.call_from_thread(self.show_cover, img)
        if idx is not None:
            self.call_from_thread(self._mpris_track, idx, data)

    def _mpris_track(self, idx, data):
        if idx == self.current:
            self.mpris.track_changed(idx, data)

    def show_cover(self, img):
        if img is None:
            img = PILImage.new("RGB", (400, 400), "#15151f")
            from PIL import ImageDraw
            d = ImageDraw.Draw(img)
            d.ellipse((60, 60, 340, 340), outline="#3a3a55", width=10)
            d.ellipse((170, 170, 230, 230), fill="#3a3a55")
        # квадрат: обрезаем края у неквадратных картинок
        w, h = img.size
        s = min(w, h)
        self.cover_img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        self.accent = cover_accent(self.cover_img)
        self.scene.accent = self.accent
        self.zen_bg = _mix("#0c0c12", self.accent, 0.16)
        self.apply_zen_bg()
        self.render_cover()

    def apply_zen_bg(self):
        """zen: фон окна — тёмный оттенок главного цвета обложки."""
        zen = self.screen.has_class("zen") and self.cfg.get("zen_tint", True)
        if self.screen.has_class("mc"):
            self.zen_bg = "#0a0f2a"  # ночное небо, как над нотными блоками
        self.screen.styles.background = self.zen_bg if zen else None
        self._zen_pulse = -1
        self.term_bg(self.zen_bg if zen else ("#17110b" if self.screen.has_class("mc") else "#0c0c12"))

    def term_bg(self, color: str | None):
        """Фон самого терминала (OSC 11) = фон плеера: в kitty по нему красится шапка окна.
        None — вернуть как было (OSC 111)."""
        if color == getattr(self, "_term_bg", ""):
            return
        self._term_bg = color
        drv = getattr(self, "_driver", None)
        if drv is None:
            return
        try:
            drv.write("\x1b]111\x1b\\" if color is None else f"\x1b]11;{color}\x1b\\")
            drv.flush()
        except Exception:
            pass

    def render_cover(self):
        if self.cover_img is None or not hasattr(self, "cover_size"):
            return
        mode = self.cfg["cover"]
        w, h = self.cover_size
        if mode == "ascii":
            self.query_one("#cover-ascii", Static).update(ascii_art(self.cover_img, w, h))
        elif mode == "pixel":
            self.query_one("#cover-pixel", HalfcellImage).image = self.cover_img
        elif REAL_HD:
            self.query_one("#cover-hd", HDImage).image = self.cover_img
        else:
            self.query_one("#cover-sharp", Static).update(octant.render(self.cover_img, w, h))

    # ---------- информация, прогресс, спектр ----------
    def set_status(self, s: str):
        self.status = s
        self.update_info()

    def update_info(self):
        info = self.query_one("#info", Static)
        t = Text()
        if self.current is not None:
            tr = self.tracks[self.current]
            P = self.pal
            t.append(tr.title + "\n", style=f"bold {P['title']}")
            t.append(tr.artist or tr.album_artist, style=P["artist"])
            t.append("\n" + tr.album + (f" ({tr.year})" if tr.year else ""), style=P["album"])
            tail = f"{self.opos + 1}/{len(self.order)} в очереди"
            narrow = self.query_one("#left").size.width < len(tr.fmt) + len(tail) + 5
            t.append(f"\n{tr.fmt}" + ("\n" if narrow else "   ") + tail, style="#6a6a80")
        else:
            t.append("Ничего не играет\n", style="bold #9a9ab0")
            t.append("Выбери трек и нажми Enter", style="#6a6a80")
        if not self.screen.has_class("zen"):   # в zen — только про песню
            t.append("\n\n" + self.status, style="#4a4a60")
        info.update(t)
        line = Text(no_wrap=True, overflow="ellipsis")
        if self.current is not None:
            tr = self.tracks[self.current]
            line.append("⏸ " if self.mpv.props.get("pause") else "▶ ", style="#4cc9d8")
            line.append(tr.title, style=f"bold {self.pal['title']}")
            line.append(" · ", style="#4a4a60")
            line.append(tr.artist or tr.album_artist, style=self.pal["artist"])
            line.append(" · ", style="#4a4a60")
            line.append(tr.album, style="#6a6a80")
        else:
            line.append(self.status or "Ничего не играет", style="#6a6a80")
        self.query_one("#nowline", Static).update(line)

    def tick(self):
        try:
            self._tick()
        except NoMatches:
            pass  # плеер закрывается

    def _tick(self):
        playing = self.current is not None and not self.mpv.props.get("pause")
        pos = self.mpv.position()
        sp = self.query_one("#spectrum", SpectrumView)
        n = max(min(sp.size.width // 2, 140), 8)
        levels = self.spec.update(pos, n, playing)
        zen = self.screen.has_class("zen")
        if sp.display and (playing or levels.max() > 0.002 or sp._sig is None):
            sp.show(*sp.render_levels(levels, sp.size.height or 7, mirror=zen))
        k = max(min(len(levels) // 8, 6), 2)
        self.scene.fx["ext_bass"] = float(levels[:k].mean()) if len(levels) else 0.0
        self.scene.fx["ext_loud"] = float(levels.mean()) * 1.6 if len(levels) else 0.0
        iv = self.query_one("#instr", LiveView)
        if iv.display and iv.size.height:
            frame = ins.render(self.scene, self.rel_pos(), playing, iv.size.width, iv.size.height,
                               self.zen_bg if self.cfg.get("zen_tint", True) else "#0c0c12", "")
            if frame is not None:
                iv.show(frame, sig=self.scene.sig)
        rel = self.rel_pos()
        self.draw_progress(rel)
        bv = self.query_one("#beat", LiveView)
        if bv.display:
            bt = Text(no_wrap=True, overflow="crop")
            for txt, st in musicinfo.beat_line(self.minfo, rel, playing):
                bt.append(txt, style=st or None)
            bv.show(bt)
        self._lyr_tick = (self._lyr_tick + 1) % 2
        lv = self.query_one("#lyrics", LyricsView)
        lv.upnext = self.upnext_info(rel) if zen else None
        if (self._lyr_tick == 0 or lv._slide) and lv.display and lv.size.height:   # смена строки — каждый кадр
            lv.draw(self.lyr, self.lyr_state if self.current is not None else "idle", rel, self.cur_dur())
        if zen:
            # рамка обложки «дышит» под бас
            k = max(min(len(levels) // 8, 6), 2)
            bass = float(levels[:k].mean()) if len(levels) else 0.0
            step = int(min(bass * 1.3, 1) * 10)
            if step != self._zen_pulse:
                self._zen_pulse = step
                f = (step / 10) ** 1.5
                base = self.zen_bg if self.cfg.get("zen_tint", True) else "#12121c"
                c = _mix(base, getattr(self, "accent", "#2c8c98"), 0.15 + f * 0.6)  # свечение цвета обложки
                for b in self.query(".glowbar"):
                    b.styles.background = c

    def upnext_info(self, rel):
        """За 12 с до конца: (название, исполнитель, яркость) следующей песни."""
        dur = self.cur_dur()
        if self.current is None or not dur or dur - rel > 12 or self.cfg["repeat"] == "one":
            return None
        if self.opos + 1 < len(self.order):
            nx = self.queue[self.order[self.opos + 1]]
        elif self.cfg["repeat"] == "all" and self.order:
            nx = self.queue[self.order[0]]
        else:
            return None
        tr = self.tracks[nx]
        return (tr.title, tr.artist or tr.album_artist, min((12 - (dur - rel)) / 1.5, 1.0))

    def draw_progress(self, pos):
        pr = self.query_one("#progress", ProgressView)
        w = pr.size.width - 2
        dur = self.cur_dur()
        icon = "⏸" if self.mpv.props.get("pause") or self.current is None else "▶"
        vol = int(self.mpv.props.get("volume") or self.cfg["volume"])
        muted = bool(self.mpv.props.get("mute"))
        left = f"{icon} {fmt_time(pos if self.current is not None else None)} "
        r_time = f" {fmt_time(dur)}   "
        # громкость самого плеера (поверх системной): колёсико — менять, клик — выключить звук
        # громкость — полоски уровня, без цветных смайликов (они выбиваются из стиля)
        bars = "▁▃▅▇█"
        lit = 0 if muted else min(max(round(vol / 20 + 0.49), 1 if vol > 0 else 0), 5)
        r_vol = f"плеер {bars} " + ("без звука" if muted else f"{vol}%")
        r_tail = f"  {'⤮' if self.cfg['shuffle'] else ' '} " + {"off": "  ", "all": "↻ ", "one": "↻1"}[self.cfg["repeat"]]
        from rich.cells import cell_len
        right_w = cell_len(r_time) + cell_len(r_vol) + cell_len(r_tail)
        bar_w = max(w - cell_len(left) - right_w - 1, 5)
        if self.drag_frac is not None and dur:
            pos = self.drag_frac * dur
            left = f"{icon} {fmt_time(pos)} "
        self.bar_geom = (1 + cell_len(left), bar_w)  # отступ слева 1 + текст времени
        frac = min(pos / dur, 1) if dur else 0
        done = int(frac * bar_w)
        t = Text(no_wrap=True)
        P = self.pal
        t.append(left, style=f"bold {P['title']}")
        t.append(P["bar_ch"] * done, style=P["bar"])
        t.append(P["knob_ch"] if dur else "─", style=f"bold {P['knob']}")
        t.append("─" * (bar_w - done), style=P["rest"])
        t.append(r_time, style=P["time"])
        x0 = 1 + t.cell_len  # +1: отступ слева
        P = self.pal
        t.append("плеер ", style="#e0a040" if muted else P["time"] if P is PAL_MC else "#9a9ab0")
        for k, b in enumerate(bars):
            t.append(b, style=("#e0a040" if muted else P["bar"]) if k < lit or muted else P["rest"])
        t.append(" " + ("без звука" if muted else f"{vol}%"), style="#e0a040" if muted else "#9a9ab0")
        self.vol_geom = (x0, x0 + cell_len(r_vol))
        t.append(r_tail, style=f"bold {P['bar']}")
        pr.update(t)

    # ---------- клавиши ----------
    async def on_key(self, ev):
        if isinstance(self.focused, Input):
            return
        ch = ev.character
        if ch is None:
            return
        ch = RU2EN.get(ch, ch)
        if ch.isalpha():
            ch = ch.lower()
        action = self.KEYS.get(ch)
        if action:
            ev.stop()
            ev.prevent_default()
            await self.run_action(action)

    def check_action(self, action, parameters):
        if action == "seek" and isinstance(self.focused, (Input, AlbumTile)):
            return False
        return True

    async def action_toggle_pause(self):
        if self.current is None:
            tbl = self.query_one("#tracks", DataTable)
            if self.table_hidden():
                k = self.tile_under_focus()
                if k in self.albums:   # пробел на обложке — играть этот альбом
                    self.play_list(sorted(self.albums[k], key=lambda i: library.album_track_key(self.tracks[i])), 0)
                return
            if self.shown:
                self.play_list(self.shown, max(tbl.cursor_row, 0))
            return
        await self.mpv.cmd("cycle", "pause")

    def action_next(self):
        if self.order and self.opos + 1 < len(self.order):
            self.play_at(self.opos + 1)
        elif self.order and self.cfg["repeat"] == "all":
            self.play_at(0)

    async def action_prev(self):
        if self.rel_pos() > 3 or self.opos <= 0:
            self.seek_to(0)
        else:
            self.play_at(self.opos - 1)

    def seek_frac(self, f: float, final=False):
        """Перемотка мышкой: во время перетаскивания не чаще 12 раз в секунду."""
        import time
        dur = self.cur_dur()
        if not dur:
            return
        now = time.monotonic()
        if final or now - self._last_seek > 0.08:
            self._last_seek = now
            self.seek_to(f * dur)

    async def action_seek(self, sec: int):
        if self.current is not None:
            await self.mpv.cmd("seek", sec, "relative")

    async def action_volume(self, d: int):
        # быстрое колёсико: считать от ещё не применённой громкости, а не от старой из mpv
        base = self._vol_target if getattr(self, "_vol_target", None) is not None else \
            int(self.mpv.props.get("volume") or self.cfg["volume"])
        vol = max(0, min(150, base + d))
        self.cfg["volume"] = self._vol_target = vol
        await self.mpv.cmd("set_property", "volume", vol)
        if self._vol_target == vol:
            self._vol_target = None

    def action_shuffle(self):
        self.cfg["shuffle"] = not self.cfg["shuffle"]
        if self.order:
            cur = self.order[self.opos]
            self.make_order(cur)
        self.set_status("Перемешивание " + ("включено" if self.cfg["shuffle"] else "выключено"))

    def action_repeat(self):
        m = REPEAT_MODES[(REPEAT_MODES.index(self.cfg["repeat"]) + 1) % 3]
        self.cfg["repeat"] = m
        self.set_status({"off": "Повтор выключен", "all": "Повтор очереди", "one": "Повтор трека"}[m])

    def action_cover_mode(self):
        m = COVER_MODES[(COVER_MODES.index(self.cfg["cover"]) + 1) % 3]
        self.cfg["cover"] = m
        box = self.query_one("#cover-box")
        box.set_classes(self.cover_class())
        self.render_cover()
        self.set_status(f"Обложка: {COVER_NAMES[m]}")

    def cover_class(self) -> str:
        m = self.cfg["cover"]
        return "sharp" if m == "hd" and not REAL_HD else m

    def instr_status(self) -> str:
        if self.current is None:
            return "ничего не играет"
        if not ins.available():
            return "инструменты: Demucs не установлен"
        st = self.analyzer.state(self.tracks[self.current])
        return {"busy": "разбираю песню на инструменты…  ~10–30 с, один раз",
                "fail": "эту песню разобрать не получилось",
                "wait": "в очереди на разбор…"}[st]

    PREFETCH = 2   # инструментов больше нет: разбор только для караоке и темпа — меньше нагрузки

    def request_instr(self):
        """Разобрать текущую песню (первой) и несколько следующих по очереди — заранее."""
        if self.current is None:   # разбор нужен для караоке по голосу, темпа и искр огня
            return
        nxt = []
        for k in range(1, self.PREFETCH + 1):
            j = self.opos + k
            if j >= len(self.order):
                if self.cfg["repeat"] != "all" or not self.order:
                    break
                j %= len(self.order)
            nxt.append(self.tracks[self.queue[self.order[j]]])
        self.analyzer.plan([self.tracks[self.current]] + nxt)

    def instr_mode(self, idx) -> str:
        """Что рисовать в zen: mc — нотные блоки, speakers — колонки, band — барабаны и грифы, auto — по звуку."""
        cn = self.coll_of.get(idx, "")
        if "minecraft" in cn.casefold() or "майн" in cn.casefold():
            return "mc"
        tr = self.tracks[idx]
        kd = library.genre_kind(tr.genre) or self.artist_kind.get(self.group_of.get(idx, ""), "")
        return kd or "auto"

    def instr_backdrop(self, idx) -> str:
        """Фон zen по жанру: fire (метал), winter (блэк, DSBM), ambient — или ничего."""
        tr = self.tracks[idx]
        g = self.group_of.get(idx, "")
        if g in (self.cfg.get("scenes") or {}):
            return self.cfg["scenes"][g]
        if tr.genre:   # свой жанр решает: у метал-группы бывают и спокойные песни
            return library.scene_kind(tr.genre)
        return self.artist_scene.get(g, "")   # без жанра — как у большинства песен исполнителя

    def apply_theme(self):
        mc = self.current is not None and self.instr_mode(self.current) == "mc"
        if mc == self.screen.has_class("mc"):
            return
        self.screen.set_class(mc, "mc")
        self.pal = PAL_MC if mc else PAL
        if not mc:
            self.zen_bg = _mix("#0c0c12", self.accent, 0.16)  # снова в цвет обложки
        self.query_one("#spectrum", SpectrumView).gradient = GRADIENT_MC if mc else GRADIENT
        self.apply_zen_bg()
        self.update_info()

    def instr_ready(self, uid):
        if self.current is not None and self.tracks[self.current].uid == uid:
            self.scene.set(self.analyzer.cached(self.tracks[self.current]))
            self.minfo = musicinfo.describe(self.scene.data)

    ZEN_VIEWS = ["scene", "spectrum", "off"]
    ZEN_VIEW_NAMES = {"scene": "фон по жанру (огонь, лес, волны; иначе спектр)",
                      "spectrum": "спектр", "off": "ничего"}

    def zen_view(self) -> str:
        v = self.cfg.get("zen_view")
        if v == "mini":
            v = "scene"
        if v not in self.ZEN_VIEWS:  # старая настройка zen_instr: вкл/выкл
            v = "scene" if self.cfg.get("zen_instr", True) else "spectrum"
        return v

    def action_toggle_instr(self):
        """i: в zen по кругу — фон по жанру → спектр → ничего."""
        v = self.ZEN_VIEWS[(self.ZEN_VIEWS.index(self.zen_view()) + 1) % len(self.ZEN_VIEWS)]
        self.cfg["zen_view"] = v
        self.cfg.pop("zen_instr", None)
        self.set_status("zen: " + self.ZEN_VIEW_NAMES[v] + "   (i — дальше)")
        self.layout_cover()
        self.request_instr()

    # ---------- что сейчас видно и куда ставить фокус ----------
    def table_hidden(self) -> bool:
        b = self.query_one("#browser")
        return b.has_class("grid") or b.has_class("lyr")

    def _visible(self, w) -> bool:
        if w is None or not w.is_attached:
            return False
        n = w
        while n is not None and n is not self.screen:
            if not n.display or not n.visible:
                return False
            n = n.parent
        return w.region.area > 0

    def tile_under_focus(self):
        f = self.focused
        k = getattr(f, "key", None)
        return k if k and f in self.query_one("#grid").children else None

    def _fix_focus(self, prefer=None):
        """Фокус на виджете, которого не видно (скрыт, в zen, в узком окне), — перенести на видимый."""
        if self._visible(self.focused) and prefer is None:
            return
        cands = [prefer, self.query_one("#tracks")]
        grid = self.query_one("#grid")
        cands += [t for t in grid.children if self._visible(t)][:1]
        cands.append(self.query_one("#artists"))
        for w in cands:
            if w is not None and self._visible(w) and w.focusable:
                w.focus()
                return

    def _refit_left(self):
        """Ширина списка исполнителей поменялась — перестроить подписи (обрезка имени под число)."""
        ol = self.query_one("#artists", OptionList)
        if not self.lib_ready or self.left_mode != "artists" or ol.content_size.width == getattr(self, "_left_w", None):
            return
        hl = ol.highlighted
        with self.prevent(OptionList.OptionHighlighted):
            self.fill_left()
            if hl is not None and hl < ol.option_count:
                ol.highlighted = hl

    def _show_list(self, kind: str):
        """Показать таблицу треков (поиск, «все треки», текущий) и в режиме обложек; Esc вернёт к обложкам."""
        b = self.query_one("#browser")
        b.remove_class("lyr")
        if b.has_class("grid"):
            b.remove_class("grid")
            self.in_album = (kind, "")
            return "   Esc — назад к обложкам"
        return ""

    def action_zen(self):
        if not self.screen.has_class("zen"):
            self._pre_zen_focus = self.focused
        self.screen.toggle_class("zen")
        if not self.screen.has_class("zen"):
            self.call_after_refresh(lambda: self._fix_focus(getattr(self, "_pre_zen_focus", None)))
        if self.screen.has_class("zen"):
            self.request_instr()
        self._zen_pulse = -1
        if not self.screen.has_class("zen"):
            for b in self.query(".glowbar"):
                b.styles.background = None
        self.apply_zen_bg()
        self.call_after_refresh(self.layout_cover)

    def action_search(self):
        s = self.query_one("#search", Input)
        s.add_class("shown")
        s.focus()

    def on_input_changed(self, ev: Input.Changed):
        if getattr(self, "_search_timer", None):
            self._search_timer.stop()
        self._search_timer = self.set_timer(0.25, lambda: self.do_search(ev.value))

    def do_search(self, value: str):
        q = value.strip().lower()
        if not q:
            self._leave_search()
            return
        words = q.split()
        res = [i for i, t in enumerate(self.tracks) if i in self.kept
               if all(w in f"{t.title} {t.artist} {t.album_artist} {t.album}".lower() for w in words)]
        self._searching = True
        tail = self._show_list("search")
        self.fill_tracks(res, f"Поиск: {value.strip()}" + tail)

    def _leave_search(self):
        """Запрос стёрли или закрыли поиск — вернуть то, что было до него."""
        if not getattr(self, "_searching", False):
            return
        self._searching = False
        if self.in_album and self.in_album[0] == "search":
            self.action_back_to_grid()
        elif not self.grid_mode:
            ol = self.query_one("#artists", OptionList)
            if ol.option_count:
                self.on_option_list_option_highlighted(OptionList.OptionHighlighted(ol, ol.get_option_at_index(ol.highlighted or 0), ol.highlighted or 0))

    def on_input_submitted(self, ev):
        self.query_one("#tracks").focus()

    def action_escape(self):
        s = self.query_one("#search", Input)
        if self.marked:
            self.clear_marks()
            self.set_status("Отметки сняты")
        elif self.query_one("#browser").has_class("lyr"):
            self.action_toggle_lyrics()
        elif s.has_class("shown"):
            s.remove_class("shown")
            s.value = ""
            self._leave_search()
            self.call_after_refresh(self._fix_focus, self.query_one("#tracks"))
        elif self.in_album or (self.grid_mode and (self.in_editions or self.in_collection)):
            self.action_back_to_grid()
        elif self.screen.has_class("zen"):
            self.action_zen()

    def action_left_mode(self, mode: str):
        if self.screen.has_class("micro"):
            self.screen.toggle_class("art")
        self.left_mode = mode
        self.fill_left()
        self.query_one("#artists").focus()

    def action_all_tracks(self):
        if self.grid_mode:
            tail = self._show_list("all")
            self.fill_tracks(self.all_lib(), "Все треки" + tail, sort="artist")
        else:
            self.query_one("#artists", OptionList).highlighted = 0
        self.query_one("#tracks").focus()

    def action_show_current(self):
        if self.current is None:
            return
        tbl = self.query_one("#tracks", DataTable)
        if self.table_hidden():
            self.query_one("#browser").remove_class("lyr")
            ak = self.album_of(self.current)
            if self.grid_mode and ak in self.albums:   # в обложках — открыть альбом, где он играет
                self.open_album(ak)
            else:
                self._show_list("current")
        if self.current not in self.shown:
            artist = self.group_of.get(self.current, self.tracks[self.current].group_artist)
            if self.left_mode == "artists" and ("artist", artist) in self.left_keys:
                self.query_one("#artists", OptionList).highlighted = self.left_keys.index(("artist", artist))
                self.call_after_refresh(self.action_show_current)
                return
            self.fill_tracks(self.all_lib(), "Все треки", sort="artist")
        try:
            tbl.move_cursor(row=tbl.get_row_index(str(self.current)))
        except Exception:
            pass
        tbl.focus()

    async def action_quit(self):
        self._quitting = True
        self.mpris.stop()
        self.save_cfg()
        self.mpv.stop()
        self.exit()

    MANUAL_KEYS = ("hide", "aliases", "separate", "collections", "scenes", "skip")  # правятся руками/мной в файле — не затирать

    def save_cfg(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        cfg = dict(self.cfg)
        try:
            disk = json.loads(CONFIG.read_text())
            for k in self.MANUAL_KEYS:
                if k in disk:
                    cfg[k] = disk[k]
        except Exception:
            pass
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))

    def on_unmount(self):
        self._quitting = True
        self.term_bg(None)
        self.mpv.stop()
        self.analyzer.close(kill=True)
        try:
            os.unlink(CTL_SOCK)
        except OSError:
            pass


def main():
    import sys
    args = sys.argv[1:]
    mode = "play"
    if args and args[0] in ("--queue", "-q"):
        mode, args = "queue", args[1:]
    if args and send_to_running(args, mode):
        return
    app = Nota()
    app.open_args = args
    try:
        app.run()
    finally:
        app.mpv.stop()
        app.save_cfg()


if __name__ == "__main__":
    main()
