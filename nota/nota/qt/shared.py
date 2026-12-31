"""Общие разборы в окне: согласия, когда спрашивать сервер, когда отдавать своё. Сам разговор с сервером — nota/share.py.

Без согласия к серверу не идёт ни одного обращения. Кроме двух просьб самого человека: «Время неверное» и «Удалить всё моё».
"""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from .. import align, lyrics as lyr, report, share, ytm
from ..i18n import T

AGAIN = 600          # одну и ту же песню за сеанс спрашиваем не чаще, с


class Shared(QObject):
    changed = Signal()
    _moved = Signal()                    # из потоков: Qt сам доставит в главный
    _missed = Signal(int)

    def __init__(self, player):
        super().__init__(player)
        self.p = player
        self._asked: dict = {}           # (песня, точнее) → когда спросили
        self._counts, self._old = (0, 0, 0), 0
        self._lock, self._wake, self._thread, self._end = threading.Lock(), threading.Event(), None, False
        self._moved.connect(self.changed)
        self._missed.connect(self._on_missed)
        self._refresh()
        if share.possible() and share.FILE.exists():      # осталось с прошлого раза
            QTimer.singleShot(15000, self._go)

    # согласие — только ясное «да»: испорченные настройки его не включат
    taking = Property(bool, lambda self: share.possible() and self.p.cfg.get("share_take") is True, notify=changed)
    giving = Property(bool, lambda self: share.possible() and self.p.cfg.get("share_give") is True, notify=changed)
    possible = Property(bool, lambda self: share.possible(), constant=True)
    sent = Property(int, lambda self: self._counts[0], notify=changed)
    waiting = Property(int, lambda self: self._counts[1], notify=changed)
    wiping = Property(int, lambda self: self._counts[2], notify=changed)
    old = Property(int, lambda self: self._old, notify=changed)      # уже разобраны раньше, можно отдать

    def _set(self, key, on):
        self.p.cfg[key] = on
        self.p._save({key: on})
        self.changed.emit()

    # ---------------- брать ----------------
    @Slot(bool)
    def setTaking(self, on):
        if on == self.taking or not share.possible():
            return
        self._set("share_take", on)
        if on:
            self._asked.clear()
            self._again()

    def _again(self):
        p, ly = self.p, self.p.lyrics
        if p._page == "zen" and p.opos >= 0 and ly and ly.lines and not ly.instrumental and ly.unheard() and not ly.asking and not p._tap:
            p._auto_sync(p.gen)

    def first(self, gen) -> bool:
        """Перед своим разбором: спросить готовый. True — спрашиваем, своему подождать."""
        p, ly = self.p, self.p.lyrics
        if not self.taking:
            self._hint(gen)
            return False
        tr = p.tracks[p.order[p.opos]]
        key = tr.uid, lyr.better
        if not ly or not ly.lines or ly.source == "heard" or time.monotonic() - self._asked.get(key, -AGAIN) < AGAIN:
            return False
        self._asked[key] = time.monotonic()
        threading.Thread(target=self._ask, args=(gen, tr, key[1]), daemon=True).start()
        return True

    def _ask(self, gen, tr, better):
        res = None
        try:
            texts, ref = body(tr)
            if texts and share.take(tr.uid, texts, ref, tr.duration, better):
                res = lyr.find(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration, False)
        except Exception:  # noqa: BLE001
            report.oops("общие разборы: взять")
        if self._end:
            return
        if res is not None:
            self.p._lyricsReady.emit(gen, res)
        else:
            self._missed.emit(gen)

    def _on_missed(self, gen):
        if gen == self.p.gen:
            self._again()

    def _hint(self, gen):
        """Один раз: у кого своего ИИ нет — что время слов можно брать готовым."""
        p = self.p
        if not share.possible() or p.cfg.get("share_told") or p._page != "zen" or p.lyrics is None or p.lyrics.source == "heard" or p.ownAi():
            return
        self._set("share_told", True)
        p.showToast(T("время слов этой песни, может быть, уже есть у других: «Настройки» → «Общее время слов»"))

    @Slot()
    def wrong(self):
        """«Время неверное»: взятый разбор выбросить, серверу сказать."""
        p = self.p
        if p.opos < 0 or not p.lyrics or not p.lyrics.srv:
            return
        tr = p.tracks[p.order[p.opos]]
        try:
            texts, ref = body(tr)
            done = share.wrong(tr.uid, texts, ref, lyr.better)
        except Exception:  # noqa: BLE001
            report.oops("общие разборы: пожаловаться")
            return
        if done:
            for b in (False, True):
                self._asked.pop((tr.uid, b), None)
                p._syncTried.discard((tr.uid, b))
            p.showToast(T("убрал это время слов, больше его не возьму"))
            p._reload_lyrics()
            self._go()

    # ---------------- отдавать ----------------
    @Slot(bool)
    def setGiving(self, on):
        if on == self.giving or not share.possible():
            return
        self._set("share_give", on)
        if on:
            self.count()
        else:
            self._do(share.forget_queue)

    def made(self, tr):
        """Свой разбор готов (зовут рабочие потоки)."""
        if self.giving:
            self._do(lambda: self._give(tr))

    def _give(self, tr, **k) -> str:
        texts, ref = body(tr)
        return share.give(tr.uid, texts, ref, tr.duration, **k) if texts else ""

    def _do(self, what):
        try:
            what()
        except Exception:  # noqa: BLE001
            report.oops("общие разборы")
        self._refresh()
        self._moved.emit()
        self._go()

    def _ready(self) -> list:
        """Песни, у которых есть разбор."""
        names = {f.name for d in (align.CACHE, align.BETTER) if d.is_dir() for f in d.iterdir()}
        return [t for t in list(self.p.index.tracks) if align._file(t.uid).name in names] if names else []

    def _pass(self, **k) -> int:
        """Пройти по разобранному раньше; → сколько разных можно отдать."""
        got = set()
        for t in self._ready():
            if self._end or not self.giving:
                break
            try:
                got.add(self._give(t, **k))
            except Exception:  # noqa: BLE001
                report.oops("общие разборы: старые")
        return len(got - {""})

    @Slot()
    def count(self):
        """Сколько разобранного раньше можно отдать."""
        def work():
            n = self._pass(dry=True)
            self._refresh()
            self._old = n
            if not self._end:
                self._moved.emit()
        if self.giving:
            threading.Thread(target=work, daemon=True).start()

    @Slot()
    def giveOld(self):
        self._old = 0
        self.changed.emit()
        if self.giving:
            threading.Thread(target=lambda: self._do(lambda: self._pass(soon=True)), daemon=True).start()

    @Slot()
    def wipe(self):
        """Удалить с сервера всё своё; делиться при этом перестаём."""
        self._set("share_give", False)
        self._do(share.wipe)

    # ---------------- очередь ----------------
    def _refresh(self):
        try:
            self._counts = share.counts() if share.possible() and share.FILE.exists() else (0, 0, 0)
        except Exception:  # noqa: BLE001
            report.oops("общие разборы: счёт")

    def _go(self):
        """Разбудить отправку; поток живёт, только пока есть что делать."""
        with self._lock:
            if self._end or not share.possible():
                return
            self._wake.set()
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

    def _run(self):
        while not self._end:
            self._wake.clear()
            try:
                wait = share.step(self.giving)
            except Exception:  # noqa: BLE001
                report.oops("общие разборы: отправка")
                wait = 600
            self._refresh()
            with self._lock:
                over = self._end or not wait and not self._wake.is_set()
                if over:
                    self._thread = None
            if not self._end:
                self._moved.emit()
            if over:
                return
            if wait:
                self._nap(wait)

    def _nap(self, wait):
        """Разбудили раньше срока (удалить, пожаловаться) — не раньше паузы между посылками."""
        till = time.monotonic() + wait
        self._wake.wait(wait)
        if not self._end and time.monotonic() < till:
            time.sleep(min(share.PAUSE, max(till - time.monotonic(), 0)))

    def close(self):
        with self._lock:
            self._end = True
        self._wake.set()


def body(tr) -> tuple[list, list | None]:
    """Текст песни, каким его получает разбор; услышанное с голоса — не текст."""
    raw = (lyr.find_yt if isinstance(tr, ytm.YtTrack) else lyr.find_raw)(tr.uid, tr.artist or tr.album_artist, tr.title, tr.album, tr.duration, online=False)
    if not raw or not raw.lines or raw.instrumental or raw.source == "heard":
        return [], None
    texts, ref = lyr.body(raw)
    return (texts, ref) if len(texts) >= 3 else ([], None)
