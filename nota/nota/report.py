"""Репорт о проблеме: один текстовый файл — что за система, что происходило, последние записи журнала.

Сам никуда не отправляется: файл ложится в «Загрузки» и в буфер обмена, дальше человек кидает его в чат.
Вход в аккаунт, куки и ссылки на звук в файл не попадают (clean).
"""
from __future__ import annotations

import atexit
import collections
import faulthandler
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from .kind import NAME

DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / NAME
LOG, OLD, CRASH = DIR / "log.txt", DIR / "log-old.txt", DIR / "crash.txt"
_file = _crash = None


def clean(s: str) -> str:
    """Убрать личное: имя пользователя, почту, вход, длинные ссылки."""
    s = s.replace(str(Path.home()), "~")
    s = re.sub(r"(?i)\b[a-z]:(?:[\\/]+|%5c)users(?:[\\/]+|%5c)[^\\/\n'\"<>|:*?]+", "~", s)        # C:\\Users\\имя в любой записи
    s = re.sub(r"/(?:var/)?home/[^/\s'\"]+", "~", s)
    s = re.sub(r"(?i)https?://[^\s'\"/]*googlevideo\.com[^\s'\"]*", "https://googlevideo.com/…", s)       # в ссылке на звук — IP и подпись
    s = re.sub(r"(https?://[^\s?'\"]+)\?[^\s'\"]+", r"\1?…", s)
    s = re.sub(r"(?i)/(ip|ei|sig|lsig|signature|pot|id)/[^/\s'\"]+", r"/\1/…", s)
    s = re.sub(r"(?i)\b(SAPISID\w*HASH)\s+[^\s'\"]+", r"\1 …", s)
    s = re.sub(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])", "<IP>", s)
    s = re.sub(r"(?i)(?<![\w:])(?:(?:[0-9a-f]{1,4}:){5,7}[0-9a-f]{1,4}|(?:[0-9a-f]{1,4}:){1,7}(?::[0-9a-f]{1,4}){1,7})(?![\w:])", "<IP>", s)
    s = re.sub(r"(?im)\b(cookie|set-cookie|authorization|x-goog-[\w-]+|SAPISID\w*|__Secure-[\w-]+|H?SID|SSID|LOGIN_INFO|token|visitor_?data)(['\"]?\s*[:=]\s*).*", r"\1\2…", s)
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "…@…", s)
    return re.sub(r"[A-Za-z0-9_%-]{60,}", "…", s)


class _Tee:
    """Всё, что печатает нота, — и на экран, и в журнал с отметкой времени."""

    def __init__(self, out):
        self.out, self.new = out, True

    def write(self, s):
        try:
            self.out.write(s)
        except Exception:
            pass
        try:
            for part in s.splitlines(True):
                if self.new and part.strip():
                    _file.write(time.strftime("%H:%M:%S "))
                _file.write(part)
                self.new = part.endswith("\n")
            _file.flush()
        except Exception:
            pass
        return len(s)

    def flush(self):
        try:
            self.out.flush()
        except Exception:
            pass

    def __getattr__(self, name):
        return getattr(self.out, name)


_seen = collections.Counter()


def oops(where: str):
    """Ошибка, которую нота пережила: строка в журнал. Нет файла — не ошибка; с одного места не больше пяти за запуск."""
    e = sys.exc_info()[1]
    if e is None or isinstance(e, FileNotFoundError):
        return
    _seen[where] += 1
    if _seen[where] <= 5:
        tb = e.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        at = f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}"
        print(f"nota: {where}: {type(e).__name__} {str(e)[:200]} ({at})" + (" — дальше не пишу" if _seen[where] == 5 else ""), file=sys.stderr)


def start():
    """Журнал этого запуска; прошлый остаётся рядом (вдруг нота упала, а репорт — уже после)."""
    global _file, _crash
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        if LOG.exists():
            LOG.replace(OLD)
        _file = open(LOG, "w", encoding="utf-8")
        _crash = open(CRASH, "a", encoding="utf-8")
        _crash.write(time.strftime("\n== запуск %Y-%m-%d %H:%M:%S\n"))
        _crash.flush()
        faulthandler.enable(_crash)
    except OSError:
        return
    sys.stdout, sys.stderr = _Tee(sys.stdout), _Tee(sys.stderr)
    from PySide6.QtCore import qInstallMessageHandler
    noise = re.compile("matching property|Failed to get image from provider: image://thumb|of null$")     # обычный шум, не ошибки
    qInstallMessageHandler(lambda kind, ctx, text: None if noise.search(text) else print("Qt:", text))
    atexit.register(qInstallMessageHandler, None)      # иначе Qt при закрытии позовёт уже выключенный Python — падение
    print("nota запущена", time.strftime("%Y-%m-%d"))


def _tail(f: Path, n: int) -> str:
    try:
        with open(f, encoding="utf-8", errors="replace") as h:
            return "".join(collections.deque(h, n)).strip()
    except OSError:
        return ""


def _ver(*cmd) -> str:
    if not shutil.which(cmd[0]):
        return "НЕТ"
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.splitlines()[0][:90]
    except Exception:
        return "не ответил"


KINDS = {"problem": "Проблема", "idea": "Предложение", "complaint": "Жалоба", "other": "Другое"}
SHORT = ("idea", "other")       # тут журнал и что играло ни к чему: только слова и версии


def build(player, words: str, kind: str = "problem") -> str:
    import PySide6
    from . import ytm
    p, env = player, os.environ
    lib = lambda m: getattr(__import__("importlib.metadata", fromlist=["x"]), "version")(m)

    def safe(fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            return f"? ({type(e).__name__})"
    i = p.cur_idx()
    tr = p.tracks[i] if i is not None else None
    rows = [
        ("Вид", KINDS.get(kind, kind)), ("Слова", words.strip() or "(не написано)"), ("Когда", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Система", platform.platform() if os.name == "nt" else safe(lambda: platform.freedesktop_os_release().get("PRETTY_NAME"))), ("Ядро", platform.release()),
        ("Рабочий стол", f"{env.get('XDG_CURRENT_DESKTOP', '?')} · {env.get('XDG_SESSION_TYPE', '?')}"),
        ("Python / Qt", f"{platform.python_version()} / {PySide6.__version__}"),
        ("yt-dlp", safe(lambda: lib("yt-dlp"))), ("ytmusicapi", safe(lambda: lib("ytmusicapi"))),
        ("mpv", _ver("mpv", "--version")), ("ffmpeg", _ver("ffmpeg", "-version")), ("deno", _ver("deno", "--version")),
        ("Играет", f"{tr.artist} — {tr.title} [{tr.vid}]" if tr else "ничего"),
        ("Состояние", f"секунда {p.place():.0f} из {p._duration:.0f} · пауза {p._paused} · ждёт загрузку {bool(p._waiting)} · "
                      f"в очереди {len(p.order)} (сейчас {p.opos + 1}) · радио {p.radio} · громкость {p._volume:.0f}"),
        ("Страница", f"{p._page} / {p._view} · текст {p._lyrState}, по времени {p._synced}"),
        ("Последняя надпись", p._toast or "—"),
        ("Не загрузились", ", ".join(p.fetch.bad) or "нет"),
        ("Кэш звука", safe(lambda: f"{sum(f.stat().st_size for f in ytm.AUDIO.glob('*.audio')) // 1_000_000} МБ")),
    ]
    if kind in SHORT:
        rows = [r for r in rows if r[0] in ("Вид", "Слова", "Когда", "Система", "Рабочий стол", "Python / Qt")]
    text = f"РЕПОРТ {NAME}\n\n" + "\n".join(f"{k}: {v}" for k, v in rows)
    if kind in SHORT:
        return clean(text) + "\n"
    for name, body in (("Журнал", _tail(LOG, 300)), ("Прошлый запуск", _tail(OLD, 80)), ("Падения", _tail(CRASH, 60))):
        text += f"\n\n===== {name} =====\n{body or '(пусто)'}"
    return clean(text) + "\n"


def folder() -> Path:
    from PySide6.QtCore import QStandardPaths
    d = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home())
    return d if d.is_dir() else Path.home()


def save(player, words: str, kind: str = "problem", shot=None) -> list[Path]:
    """Текст и, если приложен, снимок (QImage) рядом с тем же именем."""
    f = folder() / time.strftime("nota-репорт-%Y-%m-%d-%H%M%S.txt")
    f.write_text(build(player, words, kind), encoding="utf-8")
    if shot is None:
        return [f]
    if not shot.save(str(f.with_suffix(".png")), "PNG"):
        raise OSError(0, "PNG")
    return [f, f.with_suffix(".png")]
