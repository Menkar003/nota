"""Картинки, которые рисует Python: фон по жанру (огонь, лес, волны, Minecraft) и спектр."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Property, Signal, Qt, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QLinearGradient
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickItem, QQuickPaintedItem

from .. import instruments as ins

QML_IMPORT_NAME = "Nota"
QML_IMPORT_MAJOR_VERSION = 1

# Фоны из консольной nota рисуют на «холсте» (Canvas.px — цвета пикселей) и в конце
# превращают его в текст для терминала. Здесь текст не нужен: отдаём сам холст.
ins.Canvas.to_text = lambda self, bg: (self, None)

_RGB: dict = {}


def _argb(c):
    v = _RGB.get(c)
    if v is None:
        v = _RGB[c] = 0xFF000000 | int(c.lstrip("#")[:6], 16)
    return v


def canvas_image(cv) -> QImage:
    h, w = len(cv.px), cv.w
    arr = np.zeros((h, w), dtype=np.uint32)
    for y, row in enumerate(cv.px):
        arr[y] = [_argb(c) if c else 0 for c in row]
    img = QImage(arr.data, w, h, w * 4, QImage.Format_ARGB32)
    return img.copy()   # своя память: массив numpy сейчас исчезнет


@QmlElement
class SceneView(QQuickPaintedItem):
    """Фон zen. Кадры даёт Player.render_scene() — сюда приходит готовая QImage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None
        self._pixel = False

    def set_frame(self, img: QImage | None, pixel: bool):
        self._img, self._pixel = img, pixel
        self.update()

    def paint(self, p: QPainter):
        if self._img is None:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, not self._pixel)
        p.drawImage(QRectF(0, 0, self.width(), self.height()), self._img)


@QmlElement
class WaveView(QQuickPaintedItem):
    """Волна песни одним цветом. Перерисовывается только при смене песни/размера/цвета:
    сыгранная часть — второй такой же слой, обрезанный по позиции (Main.qml)."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._peaks: list = []
        self._color = QColor("#ffffff")
        self._color2 = QColor()           # задан — столбики переливаются от color к нему

    def _set_peaks(self, v):
        self._peaks = list(v or [])
        self.changed.emit()
        self.update()

    def _set_color(self, c):
        self._color = QColor(c)
        self.changed.emit()
        self.update()

    peaks = Property(list, lambda self: self._peaks, _set_peaks, notify=changed)
    color = Property(QColor, lambda self: self._color, _set_color, notify=changed)

    def _set_color2(self, c):
        self._color2 = QColor(c)
        self.changed.emit()
        self.update()

    color2 = Property(QColor, lambda self: self._color2, _set_color2, notify=changed)

    def geometryChange(self, new, old):
        super().geometryChange(new, old)
        if new.width() != old.width():
            self.changed.emit()

    def _heights(self):
        """Столбики под ширину окна: на каждый — среднее своих кусочков волны."""
        n, src = int(self.width() // 5), self._peaks
        if not src or n < 2:
            return []
        e = np.linspace(0, len(src), n + 1)
        cum = np.concatenate([[0.0], np.cumsum(src)])
        return (np.diff(np.interp(e, np.arange(len(src) + 1), cum)) / np.diff(e)).tolist()

    bars = Property(list, _heights, notify=changed)

    def paint(self, p: QPainter):
        w, h, v = self.width(), self.height(), self._heights()
        n = len(v)
        if not n:
            return
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        if self._color2.isValid() and self._color2.alpha():
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0, self._color)
            g.setColorAt(1, self._color2)
            p.setBrush(g)
        step = w / n
        for i, a in enumerate(v):
            bh = max(float(a) * h, 2.0)
            p.drawRoundedRect(QRectF(i * step + 1, (h - bh) / 2, step - 2, bh), 1.2, 1.2)


@QmlElement
class SoftWave(QQuickItem):
    """АЧХ для волны позади обложки в zen: 24 полосы от басов к верхам, быстро и плавно; рисует шейдер fx/wave.frag."""
    moved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fast = np.zeros(24)
        self.slow = np.zeros(24)

    bands = Property(list, lambda self: self.fast.tolist() + self.slow.tolist(), notify=moved)

    def feed(self, lv, dt):
        """48 полос спектра; на паузе всё плавно ложится в линию и больше не перерисовывается."""
        if len(lv) == 48:
            t = np.clip((lv.reshape(24, 2).max(axis=1) - 0.12) / 0.88, 0, 1)
            near = np.convolve(np.pad(t, 4, mode="edge"), np.ones(9) / 9, "valid")
            t = np.clip(t ** 1.5 + 1.3 * (t - near), 0.02, 1)         # выделить полосы громче соседних — иначе ровная полка
        else:
            t = np.zeros(24)
        k = np.where(t > self.fast, 1 - np.exp(-dt / 0.04), 1 - np.exp(-dt / 0.16))       # вверх сразу, вниз мягче
        self.fast = self.fast + (t - self.fast) * k
        self.slow = self.slow + (self.fast - self.slow) * (1 - np.exp(-dt / 0.45))
        if max(self.fast.max(), self.slow.max()) < 0.004:
            if not self.fast.any() and not self.slow.any():
                return
            self.fast, self.slow = np.zeros(24), np.zeros(24)
        self.moved.emit()


@QmlElement
class SpectrumView(QQuickPaintedItem):
    """Столбики спектра снизу; цвет — от обложки."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.levels = np.zeros(0)
        self._color = QColor("#7ad")

    def getColor(self):
        return self._color

    def setColor(self, c):
        self._color = QColor(c)
        self.update()

    colorChanged = Signal()
    color = Property(QColor, getColor, setColor, notify=colorChanged)

    def set_levels(self, lv):
        self.levels = lv
        self.update()

    def paint(self, p: QPainter):
        n = len(self.levels)
        if not n:
            return
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        bw = w / n
        top = QColor(self._color).lighter(150)
        g = QLinearGradient(0, h, 0, 0)
        c0 = QColor(self._color)
        c0.setAlphaF(0.25)
        g.setColorAt(0, c0)
        g.setColorAt(1, top)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        for i, v in enumerate(self.levels):
            bh = max(float(v) * h, 2)
            p.drawRoundedRect(QRectF(i * bw + bw * 0.18, h - bh, bw * 0.64, bh), bw * 0.25, bw * 0.25)
