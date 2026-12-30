"""Обновление ноты по воздуху: только сама нота (код и картинки). yt-dlp, mpv и Python ставит система.

В репозитории лежат nota.json (номер, размер, хэш), подпись nota.sig и архив nota-N.tar.xz. Рядом зашифрованный nota-N.bin — для сборок до 5. Подпись делается ключом,
который есть только у автора: чужое или битое сюда не встанет. Новая сборка включается со следующего запуска (nota_start.py).
Работает, только когда ноту открыл пускатель; выключить — NOTA_UPDATE=0 или programs.nota-ytm.autoUpdate = false.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from .i18n import T
from .win import WIN
from .kind import NAME

URL = "https://github.com/Menkar003/nota/releases/latest/download/"
PUB = "8ee85ee48c2d628d86e9b530d0138e08d90b0ea086079bb81be96c7d5e4819cf"
APP = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / NAME / "app"
STATE = APP / "state.json"
MAX = 60_000_000


def _load(f: Path) -> dict:
    try:
        d = json.loads(f.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


BUILD = _load(Path(__file__).with_name("build.json"))


def _state(**kw):
    s = {k: v for k, v in {**_load(STATE), **kw}.items() if v is not None}
    APP.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(f".{os.getpid()}")
    tmp.write_text(json.dumps(s))
    tmp.replace(STATE)


def active() -> bool:
    return bool(os.environ.get("NOTA_START")) and os.environ.get("NOTA_UPDATE") != "0" and bool(BUILD.get("build"))


def begin():
    """Начали открываться. Не дойдём до done() дважды подряд — пускатель вернёт прежнюю сборку."""
    if active():
        s, n = _load(STATE), BUILD["build"]
        try:
            _state(**{"try": n, "n": s.get("n", 0) + 1 if s.get("try") == n else 1})
        except OSError as e:
            print("nota: обновления:", e)


def done():
    if active() and _load(STATE).get("try") == BUILD["build"]:
        try:
            _state(**{"try": None, "n": None, "ok": BUILD["build"]})
        except OSError as e:
            print("nota: обновления:", e)


def _get(name: str, limit: int, n: int = 0) -> bytes:
    url = os.environ.get("NOTA_UPDATE_TEST") or (URL.replace("latest/download", f"download/{n}") if n else URL)     # «latest» GitHub помнит несколько минут
    with urllib.request.urlopen(urllib.request.Request(url + name, headers={"User-Agent": "nota"}), timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError(T("файл больше обещанного"))
    return data


def _nums(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def old_ytdlp(need: str) -> bool:
    """Система ставит слишком старый yt-dlp: YouTube с ним уже не работает."""
    from importlib.metadata import version
    try:
        return bool(need) and _nums(version("yt-dlp")) < _nums(need)
    except Exception:  # noqa: BLE001
        return False


def check() -> tuple[str, int]:
    """("ready", номер) — скачана и ждёт перезапуска; ("system", 0) — нужно обновить пакет; ("", 0) — всё свежее."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    raw = _get("nota.json", 65536)
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUB)).verify(_get("nota.sig", 64), raw)       # чужая подпись — исключение
    d = json.loads(raw)
    n, s = int(d["build"]), _load(STATE)
    system = ("system", 0) if not WIN and old_ytdlp(d.get("ytdlp", "")) else ("", 0)
    if n <= BUILD["build"] or n in s.get("bad", []):
        return system
    if d.get("base", 1) > int(os.environ.get("NOTA_BASE", "1")):
        return "system", 0
    to = APP / str(n)
    if not (to / "nota/build.json").is_file():
        z = d.get("plain")
        if not z:                                # старый выпуск: только зашифрованный, он не для нас
            return system
        if z["size"] > MAX:
            raise ValueError(T("слишком большой архив"))
        plain = _get(f"nota-{n}.tar.xz", z["size"], n)
        if hashlib.sha256(plain).hexdigest() != z["sha256"]:
            raise ValueError(T("архив битый"))
        tmp = APP / f"tmp-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            with tarfile.open(fileobj=io.BytesIO(plain)) as t:
                t.extractall(tmp, filter="data")
            if _load(tmp / "nota/build.json").get("build") != n:
                raise ValueError(T("в архиве другая сборка"))
            shutil.rmtree(to, ignore_errors=True)
            tmp.rename(to)                       # целиком или никак
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    for old in APP.glob("[0-9]*"):               # новая и та, что открыта; остальные не нужны
        if old.name not in (str(n), str(BUILD["build"])):
            shutil.rmtree(old, ignore_errors=True)
    return "ready", n


class Updater(QObject):
    changed = Signal()
    _got = Signal(str, int)
    again = False                                # после закрытия открыть новую сборку

    def __init__(self, player):
        super().__init__(player)
        self.player, self._st, self._n, self._busy = player, "", 0, False
        self._got.connect(self._on)
        if active():
            QTimer.singleShot(6000, self, done)
            QTimer.singleShot(int(os.environ.get("NOTA_UPDATE_SOON", 15000)), self, self.look)
            t = QTimer(self, interval=3 * 3600 * 1000)
            t.timeout.connect(self.look)
            t.start()

    state = Property(str, lambda self: self._st, notify=changed)
    fromInstaller = Property(bool, lambda self: bool(os.environ.get("NOTA_USTANOVKA")), constant=True)
    build = Property(int, lambda self: BUILD.get("build", 0), constant=True)

    @Slot()
    def look(self):
        if self._busy or self._st == "ready":
            return
        self._busy = True

        def go():
            try:
                got = check()
            except Exception as e:  # noqa: BLE001 — нет сети или файл не наш: играем дальше на том, что есть
                print("nota: обновления:", type(e).__name__, str(e)[:150])
                got = None
            self._got.emit(*(got or ("?", 0)))
        threading.Thread(target=go, daemon=True).start()

    def _on(self, st, n):
        self._busy = False
        if st != "?" and st != self._st:
            print("nota: обновления:", {"ready": f"скачана сборка {n}", "system": "нужно обновить систему"}.get(st, "нет"))
            self._st, self._n = st, n
            self.changed.emit()

    @Slot()
    def click(self):
        if self._st == "ready":
            from PySide6.QtCore import QCoreApplication
            Updater.again = True
            os.environ["NOTA_PLAY"] = "0" if self.player._paused else "1"
            QCoreApplication.quit()
        elif self._st == "system":
            if WIN:
                self.player.showToast(T("этой ноте нужен свежий архив: скачай его на github.com/Menkar003/nota"))
                return
            if os.environ.get("NOTA_USTANOVKA"):          # поставлена ustanovit.sh: свежий yt-dlp он качает сам и ставит при запуске
                self.player.showToast(T("закрой ноту и через минуту открой снова; не поможет — поставь её заново из свежего архива"))
                return
            self.player.showToast(T("nix flake update и пересборка системы — тогда приедут свежие yt-dlp и библиотеки"))


def reopen():
    """Последним делом перед выходом: на месте этой ноты открыть новую."""
    if Updater.again:
        from .win import rerun
        rerun(os.environ["NOTA_START"])
