"""Когда можно запускать тяжёлые фоновые разборы (nota-instr-all и ucheba-text). Только стандартная библиотека.

Можно, если: нет игры; не тихие часы; юзер не трогает комп AWAY секунд (или экран заблокирован) и не идёт
видео на весь экран/звонок (программа просит не гасить экран).
Очередь: расшифровка видео важнее — пока она работает, она обновляет файл VIDEO_FLAG, а nota ждёт.

Настройки (переменные служб): RAZBOR_IDLE_ONLY=1|0, RAZBOR_AWAY=300, RAZBOR_QUIET=23-8 (пусто = без тихих часов)

    python razbor.py   — можно ли сейчас и почему нет
"""
import os
import re
import signal
import subprocess
import time
from pathlib import Path

try:
    from . import gamecheck
except ImportError:
    import gamecheck

IDLE_ONLY = os.environ.get("RAZBOR_IDLE_ONLY", "1") == "1"
AWAY = float(os.environ.get("RAZBOR_AWAY", "300"))
QUIET = os.environ.get("RAZBOR_QUIET", "23-8")
VIDEO_FLAG = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "razbor-video"
FLAG_FRESH = 180


def _gdbus(dest, path, method, *args):
    try:
        return subprocess.run(["gdbus", "call", "--session", "--dest", dest, "--object-path", path, "--method", method,
                               *args], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return ""


def idle_s():
    """Сколько секунд не трогали мышь и клавиатуру; не узнать (не GNOME) → 0, то есть считаем, что юзер тут."""
    m = re.search(r"uint64 (\d+)", _gdbus("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                                          "org.gnome.Mutter.IdleMonitor.GetIdletime"))
    return int(m[1]) / 1000 if m else 0.0


def locked():
    return "true" in _gdbus("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver.GetActive")


def watching():
    """Плеер или звонок просит не гасить экран (8 = запрет простоя)."""
    return "true" in _gdbus("org.gnome.SessionManager", "/org/gnome/SessionManager",
                            "org.gnome.SessionManager.IsInhibited", "8")


def quiet_hours(hour=None):
    m = re.fullmatch(r"(\d+)-(\d+)", QUIET)
    if not m:
        return False
    a, b = int(m[1]), int(m[2])
    h = time.localtime().tm_hour if hour is None else hour
    return a <= h < b if a <= b else h >= a or h < b


def why_wait(started=False):
    """Почему разбирать нельзя ('' — можно). started=True — уже работаем: стоп, только когда юзер вернулся."""
    game = gamecheck.running()
    if game:
        return f"идёт игра: {game}"
    if quiet_hours():
        return f"тихие часы ({QUIET})"
    if IDLE_ONLY and not locked():
        if idle_s() < (30 if started else AWAY):
            return "ты за компом — жду, пока отойдёшь"
        if watching():
            return "идёт видео или звонок"
    return ""


def video_busy():
    try:
        return time.time() - VIDEO_FLAG.stat().st_mtime < FLAG_FRESH
    except OSError:
        return False


def video_mark():
    try: VIDEO_FLAG.touch()
    except OSError: pass


def video_clear():
    try: VIDEO_FLAG.unlink(missing_ok=True)
    except OSError: pass


class Awake:
    """Не давать компу уснуть, пока идёт разбор (экран гаснет как обычно)."""

    def __init__(self, reason):
        self.reason, self.p = reason, None

    def on(self):
        if self.p is None or self.p.poll() is not None:
            try:
                self.p = subprocess.Popen(["gnome-session-inhibit", "--inhibit", "suspend", "--reason", self.reason,
                                           "sleep", "infinity"], start_new_session=True,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.p = None

    def off(self):
        if self.p is not None:
            try: os.killpg(self.p.pid, signal.SIGTERM)
            except OSError: pass
            try: self.p.wait(5)
            except Exception: pass
            self.p = None


if __name__ == "__main__":
    print(why_wait() or "можно", "| не трогали", round(idle_s()), "с | видео разбираются:", video_busy())
