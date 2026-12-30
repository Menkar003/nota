"""Что слушали чаще всего: сколько раз и как долго звучала каждая песня. Считается на этом компьютере, аккаунт не нужен.

plays.json: days — день → uid песни → [прослушиваний, секунд]; songs — что это за песни; faces — фото исполнителей.
Прослушано = прозвучало 30 секунд (короткая песня — половина), как в истории YouTube. Секунды копятся все, пауза не в счёт.
"""
import json
import os
import threading
import time
from datetime import date, timedelta

from PySide6.QtCore import QObject

from .. import ytm
from .session import DIR

SHOW = 30                       # за сколько дней показывать
KEEP = 60                       # старше — забыть
SAVE = 60                       # раз в столько секунд — на диск
FIELDS = ("vid", "title", "artist", "album", "album_artist", "artist_id", "album_id", "cover", "duration")


def _day(s) -> bool:
    try:
        return date.fromisoformat(s) is not None
    except (TypeError, ValueError):
        return False


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e9


def read(f) -> dict:
    """Чего не разобрать — пропустить: испорченный файл не должен мешать ноте открыться."""
    try:
        d = json.loads(f.read_text())
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        d = {}
        try:
            os.replace(f, f.with_suffix(".bad"))
        except OSError:
            pass
    part = lambda k: d[k] if isinstance(d, dict) and isinstance(d.get(k), dict) else {}
    days = {k: {u: [int(v[0]), float(v[1])] for u, v in x.items() if isinstance(v, list) and len(v) == 2 and _num(v[0]) and _num(v[1])}
            for k, x in part("days").items() if _day(k) and isinstance(x, dict)}
    songs = {u: x for u, x in part("songs").items() if isinstance(x, dict) and isinstance(x.get("title"), str) and isinstance(x.get("who"), str)}
    faces = {k: x for k, x in part("faces").items() if isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("pic"), str) and _num(x.get("at"))}
    return dict(days=days, songs=songs, faces=faces)


class Plays(QObject):
    def __init__(self, player, who_of, step: float, parent=None, folder=DIR):
        super().__init__(parent)
        self.player, self.who_of, self.step = player, who_of, step      # who_of(песня) → имя главного исполнителя
        self.file = folder / "plays.json"
        d = read(self.file)
        self.days, self.songs, self.faces = d["days"], d["songs"], d["faces"]
        self._gen, self._heard, self._done = None, 0.0, False
        self._dirty, self._at = False, time.monotonic()
        self._lock = threading.Lock()
        self._no = self._wrote = 0

    def tick(self):
        """Зовётся каждые step секунд."""
        p = self.player
        if p.gen != self._gen:
            self._gen, self._heard, self._done = p.gen, 0.0, False
        i = p.cur_idx()
        if i is not None and not (p._paused or p._ended or p._waiting):
            self._heard += self.step
            t = p.tracks[i]
            x = self.days.setdefault(date.today().isoformat(), {}).setdefault(t.uid, [0, 0.0])
            x[1] += self.step
            if not self._done and self._heard >= min(30, (p._duration or 60) / 2):
                self._done = True
                x[0] += 1
            if self._done or t.uid not in self.songs:
                self.songs[t.uid] = dict({k: v for k in FIELDS if (v := getattr(t, k, None))}, title=t.title, who=self.who_of(i))
            self._dirty = True
        if self._dirty and time.monotonic() - self._at >= SAVE:
            self.save()

    def save(self, wait=False):
        """wait — нота закрывается: дождаться записи. Иначе пишет фоновый поток, чтобы окно не вздрогнуло."""
        if not self._dirty:
            return
        old = (date.today() - timedelta(days=KEEP)).isoformat()
        self.days = {k: v for k, v in self.days.items() if k > old}
        live = {u for x in self.days.values() for u in x}
        self.songs = {u: x for u, x in self.songs.items() if u in live}
        names = {x["who"].casefold() for x in self.songs.values()}
        self.faces = {k: x for k, x in self.faces.items() if k in names}
        self._dirty, self._at = False, time.monotonic()
        self._no += 1
        text = json.dumps(dict(days=self.days, songs=self.songs, faces=self.faces), ensure_ascii=False)
        job = threading.Thread(target=self._write, args=(self._no, text))
        job.start()
        if wait:
            job.join(5)

    def _write(self, no, text):
        with self._lock:
            if no < self._wrote:                # более свежая запись уже на диске
                return
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.file.with_suffix(".tmp")
                with open(tmp, "w") as h:
                    h.write(text)
                    h.flush()
                    os.fsync(h.fileno())
                os.replace(tmp, self.file)
                self._wrote = no
            except OSError as e:
                print("nota: счётчик прослушиваний не записался:", e)

    def top(self) -> list:
        """[(uid, прослушиваний, секунд)] за последние дни, без порядка."""
        old = (date.today() - timedelta(days=SHOW)).isoformat()
        got = {}
        for k, day in self.days.items():
            if k > old:
                for u, (n, s) in day.items():
                    x = got.setdefault(u, [0, 0.0])
                    x[0] += n
                    x[1] += s
        return [(u, n, s) for u, (n, s) in got.items() if u in self.songs]

    # ---------- фото исполнителей ----------
    def face(self, who: str) -> dict:
        return self.faces.get(who.casefold()) or {}

    def unknown(self, whos: list) -> list:
        """О ком ещё не спрашивали (или не нашли неделю назад)."""
        return [w for w in whos if not (f := self.face(w)) or not f["pic"] and time.time() - f["at"] > 7 * 86400]

    def keep_faces(self, got: dict):
        for who, (id, pic) in got.items():
            self.faces[who.casefold()] = dict(id=id, pic=pic, at=time.time())
        self._dirty = self._dirty or bool(got)


def ask_faces(whos: list) -> dict:
    """Фото с YouTube: {имя: (id, адрес)}. В фоновом потоке, по одному. Нет сети — вернуть, что успели."""
    out = {}
    for who in whos:
        try:
            got = ytm.artists(who)
        except Exception as e:  # noqa: BLE001
            print("nota: фото исполнителя:", type(e).__name__, str(e)[:160])
            break
        x = next((x for x in got if x["title"].casefold() == who.casefold()), None)     # только точное имя: чужое лицо хуже обложки
        out[who] = (x["id"], x["pic"]) if x else ("", "")
        time.sleep(0.4)
    return out
