"""Инерция тачпада: пальцы убрали — прокрутка докатывается сама, как на телефоне.

Linux, в отличие от Mac, шлёт только само движение и «пальцы убраны». Дальше досылаем окну затухающие события сами,
поэтому докатывается всё, что умеет листаться. Любое касание, клик или клавиша останавливают.
"""
import math
import time

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QWheelEvent
from PySide6.QtQuick import QQuickItem

TAU = 0.325          # за столько секунд скорость падает в e раз
SLOW, FAST = 120, 6000        # точек в секунду: медленнее — не катить, быстрее — не разгонять
STOP = {QEvent.MouseButtonPress, QEvent.KeyPress, QEvent.TouchBegin, QEvent.FocusOut, QEvent.Resize}


class Glide(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.seen, self.v, self.mine = win, [], (0.0, 0.0), False
        self.left, self.at = (0.0, 0.0), None
        self.timer = QTimer(self, interval=8, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self._roll)
        win.installEventFilter(self)

    def eventFilter(self, obj, e):
        k = e.type()
        if k == QEvent.Wheel and not self.mine:
            self._wheel(e)
        elif k in STOP and not self.mine:
            self._stop()
        return False

    def _wheel(self, e):
        self._stop()
        now, d = time.monotonic(), e.pixelDelta()
        if e.phase() == Qt.ScrollBegin:
            self.seen = []
        if e.phase() in (Qt.ScrollBegin, Qt.ScrollUpdate) and not d.isNull():
            self.seen = [x for x in self.seen if now - x[0] < 0.1] + [(now, d.x(), d.y())]
            self.at = (e.position(), e.globalPosition(), e.modifiers(), e.device())
        elif e.phase() == Qt.ScrollEnd:
            seen, self.seen = [x for x in self.seen if now - x[0] < 0.1], []
            if len(seen) < 3 or now - seen[-1][0] > 0.05 or self.win.property("noGlide"):       # остановил пальцы и только потом убрал
                return
            t = max(seen[-1][0] - seen[0][0], 0.012)
            v = [sum(x[i] for x in seen[1:]) / t for i in (1, 2)]
            v = [v[0], 0.0] if abs(v[0]) > abs(v[1]) else [0.0, v[1]]
            speed = abs(v[0] + v[1])
            if speed < SLOW:
                return
            k = min(1.0, FAST / speed)
            self.v, self.left, self.was = (v[0] * k, v[1] * k), (0.0, 0.0), now
            QTimer.singleShot(0, self, self.timer.start)          # после того, как список сам обработает «пальцы убраны»

    def _roll(self):
        now = time.monotonic()
        dt, self.was = min(now - self.was, 0.05), now
        f = math.exp(-dt / TAU)
        go = [l + v * TAU * (1 - f) for l, v in zip(self.left, self.v)]
        self.v = (self.v[0] * f, self.v[1] * f)
        d = QPoint(int(go[0]), int(go[1]))
        self.left = (go[0] - d.x(), go[1] - d.y())
        if not d.isNull():
            self._send(d, Qt.ScrollMomentum)
        if abs(self.v[0] + self.v[1]) < 25:
            self._stop()

    def _stop(self):
        """Остановить и сказать спискам, что прокрутка кончилась: иначе они считают, что ещё едут, и перехватывают мышку."""
        if self.timer.isActive():
            self.timer.stop()
            self._send(QPoint(0, 0), Qt.ScrollEnd)

    def _send(self, d, phase):
        pos, glob, mods, dev = self.at
        self.mine = True
        try:
            QCoreApplication.sendEvent(self.win, QWheelEvent(QPointF(pos), QPointF(glob), d, QPoint(0, 0), Qt.NoButton, mods, phase, False, Qt.MouseEventSynthesizedByApplication, dev))
        finally:
            self.mine = False


class AutoScroll(QObject):
    """Нажал колёсико — страница едет за мышью, как в браузере. Едет и рисует метку AutoScroll.qml, здесь — кого листать и когда остановиться.
    Коротко нажал — до следующего клика; зажал, повёл и отпустил — стоп."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.on, self.held, self.eat = win, False, False, None
        self.mark = win.findChild(QQuickItem, "autoScroll")
        win.installEventFilter(self)

    def eventFilter(self, obj, e):
        k = e.type()
        if k in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            if self.on:                      # любой клик только останавливает, на песню под мышью не попадает
                self.stop()
                self.eat = e.button()
                return True
            if e.button() == Qt.MiddleButton and self.start(e.position()):
                self.held = True
                return True
        elif k == QEvent.MouseButtonRelease:
            if self.eat == e.button():
                self.eat = None
                return True
            if self.on and e.button() == Qt.MiddleButton:
                if self.held and self.far(e.position()):
                    self.stop()
                self.held = False
                return True
        elif self.on:
            if k == QEvent.MouseMove:
                self.move(e.position())
                return True
            if k == QEvent.KeyPress:
                self.stop()
                return e.key() == Qt.Key_Escape
            if k in (QEvent.Wheel, QEvent.TouchBegin, QEvent.FocusOut, QEvent.Resize, QEvent.Hide):
                self.stop()
        return False

    def far(self, p):
        a = self.mark.property("at")
        return max(abs(p.x() - a.x()), abs(p.y() - a.y())) > self.mark.property("dead")

    def start(self, p) -> bool:
        it, tall, side = self._top(self.win.contentItem(), p), None, None
        while it is not None:
            if it.inherits("QQuickFlickable") and it.property("interactive"):
                room = lambda size, view, a, b: it.property(size) + it.property(a) + it.property(b) > it.property(view) + 1
                tall = tall or (it if room("contentHeight", "height", "topMargin", "bottomMargin") else None)
                side = side or (it if room("contentWidth", "width", "leftMargin", "rightMargin") else None)
            it = it.parentItem()
        if not tall and not side:
            return False
        for f in (tall, side):
            if f:
                f.metaObject().invokeMethod(f, "cancelFlick")
        for name, v in (("at", p), ("mouse", p), ("sideways", side), ("upDown", tall)):
            self.mark.setProperty(name, v)
        self.on, self.shape = True, None
        self.move(p)
        return True

    def move(self, p):
        self.mark.setProperty("mouse", p)
        tall, side = self.mark.property("upDown"), self.mark.property("sideways")
        shape = Qt.SizeAllCursor if tall and side else Qt.SizeVerCursor if tall else Qt.SizeHorCursor
        if shape != self.shape:
            (QGuiApplication.changeOverrideCursor if self.shape else QGuiApplication.setOverrideCursor)(QCursor(shape))
            self.shape = shape

    def stop(self):
        self.on = self.held = False
        self.mark.setProperty("upDown", None)
        self.mark.setProperty("sideways", None)
        QGuiApplication.restoreOverrideCursor()

    def _top(self, it, p):
        """Верхний список под точкой — или окошко, которое закрывает всё под собой."""
        kids = sorted(it.childItems(), key=lambda c: c.z())
        for c in reversed(kids):
            if not c.isVisible() or not c.isEnabled() or c is self.mark:
                continue
            inside = c.contains(c.mapFromScene(p))
            if c.clip() and not inside:
                continue
            got = self._top(c, p)
            if got is not None:
                return got
            if inside and (c.inherits("QQuickFlickable") or c.inherits("QQuickPopupItem") or c.inherits("QQuickMouseArea") and c.property("acceptedButtons") == Qt.AllButtons):
                return c
        return None
