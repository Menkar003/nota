"""Пускатель установленной ноты. Сам по воздуху не обновляется, поэтому маленький.

Берёт самую новую из: сборка из пакета, скачанные в ~/.local/share/nota-ytm/app/<номер> (их кладёт nota/update.py).
Скачанная не запустилась — больше её не берёт и открывает прежнюю.
"""
import fcntl
import json
import os
import runpy
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nota-ytm" / "app"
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
        with open(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "nota-ytm.lock"), "a") as f:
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
    os.execv(sys.executable, [sys.executable, "-u", str(HERE / "nota_start.py"), *sys.argv[1:]])


def main():
    n, folder = choose()
    fresh = folder != HERE
    os.environ.update(NOTA_START=str(HERE / "nota_start.py"), NOTA_BASE=str(BASE))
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
    main()
