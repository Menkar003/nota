"""Пускатель установленной ноты. Сам по воздуху не обновляется, поэтому маленький.

Берёт самую новую из: сборка из пакета, скачанные в ~/.local/share/<имя>/app/<номер> (их кладёт nota/update.py).
Скачанная не запустилась — больше её не берёт и открывает прежнюю.
"""
import json
import os
import runpy
import sys
import traceback
from pathlib import Path

WIN = sys.platform == "win32"
HERE = Path(__file__).resolve().parent
try:                                  # чья это нота (см. nota/kind.py): папки nota или nota-ytm
    NAME = os.environ.get("NOTA_NAME") or (HERE / "name.txt").read_text().strip()
except OSError:
    NAME = ""
NAME = NAME if NAME in ("nota", "nota-ytm") else "nota-ytm"
APP = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / NAME / "app"
STATE = APP / "state.json"            # bad — не запускаются, try — запускается сейчас, n — сколько раз подряд не вышло
BASE = 1                              # растёт, когда новой ноте нужны новые библиотеки из пакета


def load(f):
    try:
        d = json.loads(f.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mark_bad(n):
    s = load(STATE)
    s["bad"] = sorted({*s.get("bad", []), n})
    s.pop("try", None)
    s.pop("n", None)
    tmp = STATE.with_suffix(f".{os.getpid()}")
    tmp.write_text(json.dumps(s))
    tmp.replace(STATE)


def running():
    """Окно уже открыто — тогда незаконченный запуск не поломка, а просто ещё идёт."""
    try:
        with open(os.path.join((os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache")), ("nota-qt" if NAME == "nota" else NAME) + ".lock"), "a") as f:
            if WIN:
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def choose():
    own = load(HERE / "nota/build.json").get("build", 0)
    if os.environ.get("NOTA_UPDATE") == "0":
        return own, HERE
    s = load(STATE)
    if s.get("try") and s.get("n", 0) >= 2 and not running():       # дважды упала, не успев открыться
        mark_bad(s["try"])
        s = load(STATE)
    best = own, HERE
    for d in APP.glob("[0-9]*"):
        b = load(d / "nota/build.json")
        n = b.get("build", 0)
        if d.name == str(n) and n > best[0] and n not in s.get("bad", []) and b.get("base", 1) <= BASE:
            best = n, d
    return best


def again():
    sys.stdout.flush()
    if WIN:                           # nota.exe сама знает, что запускать
        import subprocess
        subprocess.Popen([sys.executable, *sys.argv[1:]])
        os._exit(0)
    os.execv(sys.executable, [sys.executable, "-u", str(HERE / "nota_start.py"), *sys.argv[1:]])


def windows():
    """Консоли нет — писать в файл; свежий yt-dlp, скачанный в прошлый раз (nota/ytfresh.py), поставить на место."""
    if sys.stdout is None:
        state = Path(os.environ["XDG_STATE_HOME"]) / NAME
        state.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(state / "start.txt", "w", encoding="utf-8", buffering=1)
    try:                              # Windows подгружает корневые сертификаты по мере надобности, и Python их не находит
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except ImportError:
        pass
    new, now = APP.parent / "ytdlp.novaya", APP.parent / "ytdlp"
    if new.is_dir() and not running():
        import shutil
        try:
            shutil.rmtree(now, ignore_errors=True)
            new.rename(now)
        except OSError as e:
            print("nota-ytm: yt-dlp не встал:", e)
    if now.is_dir():
        sys.path.insert(1, str(now))
        os.environ["PYTHONPATH"] = str(now)


def main():
    if WIN:
        windows()
    n, folder = choose()
    fresh = folder != HERE
    os.environ.update(NOTA_START=str(HERE / "nota_start.py"), NOTA_BASE=str(BASE), NOTA_NAME=NAME)
    sys.path[:] = [str(folder)] + [p for p in sys.path if os.path.abspath(p or ".") != str(HERE)]
    try:
        runpy.run_module("nota.qt", run_name="__main__", alter_sys=True)
    except SystemExit as e:
        if not (fresh and e.code not in (0, None) and load(STATE).get("try") == n):
            raise
        print(f"nota-ytm: сборка {n} не открылась (выход {e.code}), возвращаю прежнюю")
    except Exception:
        if not fresh or load(STATE).get("ok") == n:
            raise
        traceback.print_exc()
        print(f"nota-ytm: сборка {n} не запускается, возвращаю прежнюю")
    else:
        return
    mark_bad(n)
    again()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        if not WIN:
            raise
        traceback.print_exc()
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"{type(e).__name__}: {e}\n\n{os.environ.get('XDG_STATE_HOME', '')}\\nota-ytm\\start.txt", "nota", 0x10)
        sys.exit(1)
