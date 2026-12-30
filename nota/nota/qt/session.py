"""Сеанс: очередь, песня и секунда переживают закрытие окна и перезагрузку.

Очередь (бывает 7000 песен) пишется, только когда меняется; место в песне — отдельным маленьким файлом
раз в 5 секунд, поэтому даже при отключении света теряется не больше пяти секунд.
"""
import json
import math
import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from .. import kind as KIND
from ..kind import NAME

DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / NAME


def _write(f: Path, d: dict):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    with open(tmp, "w") as h:
        json.dump(d, h, ensure_ascii=False)
        h.flush()
        os.fsync(h.fileno())
    os.replace(tmp, f)          # целиком или никак


def read(folder: Path = DIR) -> dict | None:
    try:
        q = json.loads((folder / "queue.json").read_text())
        if not q["order"] or len(q["mine"]) != len(q["order"]) or not isinstance(q["mine"], list) or not all(isinstance(u, str) for u in q["order"]):
            return None
        q["opos"], q["pos"] = int(q["opos"]), float(q["pos"])
        q["auto"] = [u for u in q.get("auto") or [] if isinstance(u, str)]
    except Exception:
        return None
    try:
        p = json.loads((folder / "place.json").read_text())
        if p["stamp"] == q["stamp"]:
            q["opos"], q["pos"] = int(p["opos"]), float(p["pos"])
    except Exception:
        pass
    q["pos"] = q["pos"] if math.isfinite(q["pos"]) else 0.0
    return q


def read_yt(folder: Path = DIR) -> list:
    """Песни с YouTube из прошлого сеанса — и из того, что был в другом виде ноты (со своей музыкой или без)."""
    from .. import ytm
    got = {}
    for name in ("youtube.json", "library.json") if KIND.FILES else ("youtube.json",):
        try:
            for d in json.loads((folder / name).read_text())["tracks"]:
                if t := ytm.load_track(d):
                    got.setdefault(t.uid, t)
        except Exception:  # noqa: BLE001 — такого файла нет или испорчен
            pass
    return list(got.values())


def fit(q: dict, find) -> tuple[list, list, int, float] | None:
    """uid → номера песен; пропавшие файлы выкидываются, место в очереди сдвигается следом."""
    order, mine, opos, pos = [], [], -1, 0.0
    for k, (uid, m) in enumerate(zip(q["order"], q["mine"])):
        i = find(uid)
        if i is None:
            continue
        if k >= q["opos"] and opos < 0:
            opos = len(order)
            pos = q["pos"] if k == q["opos"] else 0.0      # сама песня пропала — следующая с начала
        order.append(i)
        mine.append(bool(m))
    return (order, mine, max(opos, 0), pos) if order else None


class Session(QObject):
    def __init__(self, player, folder: Path = DIR):
        super().__init__(player)
        self.player, self.folder = player, folder
        self.stamp, self._was = "", None
        self.later = QTimer(self, singleShot=True, interval=1500)
        self.later.timeout.connect(self.save)
        self.beat = QTimer(self, interval=5000)
        self.beat.timeout.connect(lambda: None if player._paused else self.save())
        player.queueChanged.connect(self.later.start)
        player.pausedChanged.connect(self.later.start)
        player.seeked.connect(self.later.start)
        self.beat.start()
        player.musicTurning.connect(self.save)          # пока вид ноты прежний: у каждого своя библиотека на диске

    def save(self):
        p = self.player
        if not p.order or p.opos < 0:
            return
        try:
            now = (KIND.FILES, list(p.order), list(p.mine), p.repeat_all, p.repeat_one, p.radio, p.yt_played if KIND.FILES else len(p.index.kept))
            if now != self._was:
                self.stamp = f"{time.time():.3f}"
                _write(self.folder / ("youtube.json" if KIND.FILES else "library.json"), dict(tracks=p.index.dump_yt(p.order)) if KIND.FILES else p.index.dump(p.order))
                _write(self.folder / "queue.json", dict(
                    stamp=self.stamp, order=[p.tracks[i].uid for i in p.order], mine=p.mine,
                    repeat=p.repeat_all, one=p.repeat_one, radio=p.radio, auto=[p.tracks[i].uid for i in p.auto if i in p.order], opos=p.opos, pos=0.0))
                self._was = now
            _write(self.folder / "place.json", dict(stamp=self.stamp, opos=p.opos, pos=round(p.place(), 2)))
        except OSError as e:
            print("nota: не вышло сохранить очередь:", e)
