"""Чёткая обложка без поддержки картинок в терминале: символ = 8 точек (2×4), 2 цвета на символ.

Для каждого символа 8 точек делятся на две группы цветов (тёмные/светлые по самому
изменчивому каналу, потом одно уточнение), по разбиению выбирается символ из блока
Unicode «октанты», цвета групп становятся цветом символа и фона.
"""
from __future__ import annotations

import unicodedata

import numpy as np
from PIL import Image
from rich.style import Style
from rich.text import Text


def _bits(*digits):
    r = 0
    for d in digits:
        r |= 1 << (d - 1)
    return r


def _table() -> list[str]:
    # точки пронумерованы как в Юникоде: 1 2 / 3 4 / 5 6 / 7 8
    pat = {}
    for cp in range(0x1CC00, 0x1CEC0):
        name = unicodedata.name(chr(cp), "")
        if name.startswith("BLOCK OCTANT-"):
            pat[_bits(*map(int, name.split("-")[1]))] = chr(cp)
    pat.update({
        0: " ", 255: "█",
        _bits(1, 2, 3, 4): "▀", _bits(5, 6, 7, 8): "▄", _bits(1, 3, 5, 7): "▌", _bits(2, 4, 6, 8): "▐",
        _bits(1, 3): "▘", _bits(2, 4): "▝", _bits(5, 7): "▖", _bits(6, 8): "▗",
        _bits(1, 3, 6, 8): "▚", _bits(2, 4, 5, 7): "▞",
        _bits(1, 3, 5, 6, 7, 8): "▙", _bits(1, 2, 3, 4, 5, 7): "▛",
        _bits(1, 2, 3, 4, 6, 8): "▜", _bits(2, 4, 5, 6, 7, 8): "▟",
        _bits(1, 2): "\U0001FB82", _bits(7, 8): "▂", _bits(1, 2, 3, 4, 5, 6): "\U0001FB85", _bits(3, 4, 5, 6, 7, 8): "▆",
        _bits(1): "\U0001CEA8", _bits(2): "\U0001CEAB", _bits(7): "\U0001CEA3", _bits(8): "\U0001CEA0",
        _bits(3, 5): "\U0001FBE6", _bits(4, 6): "\U0001FBE7",
    })
    # Python до 3.14 этих символов не знает — тогда самый похожий из простых блоков
    return [pat[min(pat, key=lambda k: (k ^ i).bit_count())] for i in range(256)]


CHARS = _table()
_WEIGHTS = 1 << np.arange(8)


def render(img: Image.Image, w: int, h: int) -> Text:
    """Картинка → w×h символов."""
    a = np.asarray(img.convert("RGB").resize((w * 2, h * 4), Image.LANCZOS), dtype=np.float32)
    # (h,4,w,2,3) → (h,w,8,3), порядок точек 1..8 построчно
    cells = a.reshape(h, 4, w, 2, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 8, 3)
    rng = cells.max(axis=2) - cells.min(axis=2)              # (h,w,3)
    ch = rng.argmax(axis=2)                                   # самый изменчивый канал
    v = np.take_along_axis(cells, ch[..., None, None].repeat(8, axis=2), axis=3)[..., 0]  # (h,w,8)
    mask = v > (v.max(axis=2, keepdims=True) + v.min(axis=2, keepdims=True)) / 2

    def means(m):
        cnt_fg = m.sum(axis=2, keepdims=True)
        cnt_bg = 8 - cnt_fg
        fg = (cells * m[..., None]).sum(axis=2) / np.maximum(cnt_fg, 1)
        bg = (cells * ~m[..., None]).sum(axis=2) / np.maximum(cnt_bg, 1)
        # пустая группа — берём цвет другой
        fg = np.where(cnt_fg == 0, bg, fg)
        bg = np.where(cnt_bg == 0, fg, bg)
        return fg, bg

    fg, bg = means(mask)
    # одно уточнение: каждую точку — к ближайшему из двух цветов
    dfg = ((cells - fg[:, :, None]) ** 2).sum(axis=3)
    dbg = ((cells - bg[:, :, None]) ** 2).sum(axis=3)
    mask = dfg < dbg
    fg, bg = means(mask)
    idx = (mask * _WEIGHTS).sum(axis=2)

    fg = fg.clip(0, 255).astype(np.uint8)
    bg = bg.clip(0, 255).astype(np.uint8)
    text = Text(no_wrap=True, overflow="crop")
    cache: dict = {}
    for y in range(h):
        for x in range(w):
            f, b = tuple(fg[y, x]), tuple(bg[y, x])
            key = (f, b)
            st = cache.get(key)
            if st is None:
                st = cache[key] = Style.parse(f"#{f[0]:02x}{f[1]:02x}{f[2]:02x} on #{b[0]:02x}{b[1]:02x}{b[2]:02x}")
            text.append(CHARS[idx[y, x]], style=st)
        if y < h - 1:
            text.append("\n")
    return text
