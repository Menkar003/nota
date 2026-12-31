"""«Это ИИ» в окне: выключатель, отметки человека и что убрать с экрана сразу. Кого прятать, решает nota/ai.py."""
from __future__ import annotations

import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

from .. import ai, ytm
from ..i18n import T


class NoAi(QObject):
    changed = Signal()
    _known = Signal(object, str)          # (песня, канал исполнителя) — из потока

    def __init__(self, browser):
        super().__init__(browser)
        self.b, self.p = browser, browser.player
        ai.setup(self.p.cfg)
        self._known.connect(self._on_known)

    on = Property(bool, lambda self: ai.on, notify=changed)
    marked = Property("QVariantList", lambda self: [dict(id=k, name=v) for k, v in reversed(ai.mine.items())], notify=changed)
    met = Property("QVariantList", lambda self: [dict(id=k, name=v) for k, v in reversed(ai.met.items()) if ai.known(k) == "list"][:60], notify=changed)

    @Slot()
    def look(self):
        """Открыли настройки: кого спрятали, пока их не было на экране."""
        self.changed.emit()

    def _save(self):
        self.p.cfg.update(ai_mine=dict(ai.mine), ai_fine=dict(ai.fine))
        self.p._save({"ai_mine": dict(ai.mine), "ai_fine": dict(ai.fine)})

    @Slot(bool)
    def setOn(self, on):
        if on == ai.on:
            return
        ai.on = self.p.cfg["ai_hide"] = on
        self.p._save({"ai_hide": on})
        self.b.aiTurned(on)
        self.changed.emit()

    def menu(self, t) -> list:
        """Пункт для песни."""
        return [[T("Это не ИИ"), "noai"] if ai.why(t) else [T("Это ИИ"), "ai"]] if ai.on else []

    def menu_who(self, it) -> list:
        return [[T("Это не ИИ"), "noai"] if ai.known(it["id"]) else [T("Это ИИ"), "ai"]] if ai.on and it["kind"] == "artist" and it["id"] else []

    def song(self, t, how):
        """Нажали пункт у песни."""
        if how == "noai":
            for id in (t.artist_id, t.vid):
                if ai.known(id):
                    self.back(id)
            return
        if t.artist_id:
            self.mark(t.artist_id, t.album_artist or t.artist)
            return

        def go():                         # исполнитель без ссылки — спросить, кто это
            try:
                id = ytm.link_of(t, "artist")
            except Exception as e:  # noqa: BLE001
                print("nota: это ИИ:", type(e).__name__, str(e)[:160])
                id = ""
            self._known.emit(t, id)
        threading.Thread(target=go, daemon=True).start()

    def _on_known(self, t, id):
        t.artist_id = t.artist_id or id
        if id:
            self.mark(id, t.album_artist or t.artist)
        else:                             # страницы у исполнителя нет — спрятать хотя бы эту песню
            self.mark(t.vid, f"{t.artist or t.album_artist} — {t.title}".strip(" —"))

    def mark(self, id, name):
        ai.mark(id, name)
        self._save()
        self.b.aiTurned(True)
        self.changed.emit()
        self.p.showToast(T("{0} — больше не покажу. Вернуть можно в настройках").format(name or "?"))

    @Slot(str)
    def back(self, id):
        """«Вернуть»: снять отметку или не слушать список."""
        name = ai.mine.get(id) or ai.met.get(id) or ""
        ai.clear(id, name)
        self._save()
        self.b.aiTurned(False)
        self.changed.emit()
        self.p.showToast(T("{0} — снова показываю").format(name) if name else T("снова показываю"))
