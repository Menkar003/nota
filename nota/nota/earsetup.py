"""ИИ, который слушает песню и ставит время слов: скачать, проверить, удалить. Кнопка — в «Настройках», «Время слов».

Всё лежит в одной папке, ~/.local/share/<NAME>/ii: свой python (от версии системного ничего не зависит), torch для процессора,
Demucs и модель MMS_FA. Качается у самих авторов. Оборвалась сеть — остаток догружается, «Отмена» и «Удалить» стирают папку целиком.
Сам разбор — ear.py."""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from . import report
from .i18n import T
from .kind import NAME
from .net import _Only

DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / NAME / "ii"
PY, READY = DIR / "env" / "bin" / "python", DIR / "gotovo"
VERSION = "1"                         # сменятся библиотеки или модель — поднять: у всех попросится заново
UV = "uv==0.14.0"
TORCH = "https://download.pytorch.org/whl/cpu"
LIBS = """anyio==4.17.0 click==8.5.1 demucs==4.1.0 einops==0.8.2 filelock==4.6.1 fsspec==2026.9.0 h11==0.16.0 hf-xet==1.8.2
        httpcore2==2.3.0 httpx2==2.3.0 huggingface-hub==2.9.0 idna==3.4 jinja2==3.1.6 julius==0.2.8 lameenc==1.9.0 markupsafe==3.0.3
        mpmath==1.3.0 networkx==3.7 numpy==2.5.5 packaging==24.1 pyyaml==6.0.5 safetensors==0.8.0 setuptools==78.1.0 sphn==0.2.2
        sympy==1.14.0 torch==2.11.0+cpu torchaudio==2.11.0+cpu tqdm==4.66.5 truststore==0.10.5 typing-extensions==4.16.0""".split()
MODEL = "https://dl.fbaipublicfiles.com/mms/torchaudio/ctc_alignment_mling_uroman/model.pt"       # © Meta, CC-BY-NC 4.0
SIZE, SHA = 1262047414, "20ef12963ab4924bef49ac4fc7f58ad5da2ee43b2c11bc8c853c9b90ecdbc680"
ENV_SIZE = 860e6                      # сколько занимают библиотеки: по этому считается ход, пока их ставит uv
NEED = 4e9                            # места на диске на время установки
RAM = 3.5e9                           # столько памяти просит разбор одной песни


def possible() -> bool:
    """Пойдёт ли здесь: обычный Linux с glibc от 2.28. На NixOS скачанный python не запустится."""
    if not sys.platform.startswith("linux") or platform.machine() not in ("x86_64", "aarch64") or os.path.exists("/etc/NIXOS"):
        return False
    try:
        return tuple(map(int, os.confstr("CS_GNU_LIBC_VERSION").split()[1].split(".")[:2])) >= (2, 28)
    except (ValueError, OSError, AttributeError, IndexError):
        return False


def ready() -> bool:
    try:
        return READY.read_text() == VERSION and PY.exists()
    except OSError:
        return False


def enough_ram() -> bool:
    try:
        with open("/proc/meminfo") as f:
            return next(int(x.split()[1]) * 1024 for x in f if x.startswith("MemAvailable")) >= RAM
    except (OSError, StopIteration, ValueError):
        return True


def env(**more) -> dict:
    """Окружение для скачанного питона: без путей ноты, модели — только из своей папки."""
    e = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "UV_", "PIP_", "HF_")) and k != "VIRTUAL_ENV"}
    return {**e, "NOTA_NAME": NAME, "NOTA_EAR_MODEL": str(DIR / "model"), "HF_HOME": str(DIR / "demucs"), "TORCH_HOME": str(DIR / "demucs"), "HF_HUB_DISABLE_TELEMETRY": "1",
            "CUDA_VISIBLE_DEVICES": "", "PYTHONSAFEPATH": "1", "PYTHONDONTWRITEBYTECODE": "1", **more}


def command() -> list[str]:
    return [str(PY), str(Path(__file__).with_name("ear.py"))]


def kill(proc):
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass


class Stop(Exception):
    pass


class Setup:
    """state: "" — ничего не идёт, work — качается, error — не вышло (error — почему). changed зовётся из чужого потока."""

    def __init__(self, changed):
        self.changed, self.state, self.error, self.percent = changed, "", "", 0
        self._proc, self._stop, self._wipe, self._thread = None, False, False, None

    def _say(self, state, percent=0, error=""):
        new = state, int(percent), error
        if new != (self.state, self.percent, self.error):
            self.state, self.percent, self.error = new
            self.changed()

    def start(self):
        if self.state == "work" or ready() or not possible():
            return
        self._stop = self._wipe = False
        self._say("work")
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def cancel(self):
        """Кнопка «Отмена»: остановить и стереть скачанное."""
        self._wipe = True
        self.close()

    def close(self):
        """Ноту закрывают: остановить, скачанное оставить — догрузится в другой раз."""
        self._stop = True
        kill(self._proc)

    def remove(self):
        if self.state != "work":
            shutil.rmtree(DIR, ignore_errors=True)
            self._say("")
            self.changed()

    # ---------------- сама установка (свой поток) ----------------
    def _work(self):
        try:
            DIR.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(DIR).free < NEED:
                raise RuntimeError(T("мало места на диске: нужно 4 ГБ"))
            READY.unlink(missing_ok=True)
            self._libs()
            self._model()
            self._run([*command(), "--check"], env(), 97, 99)
            shutil.rmtree(DIR / "kesh", ignore_errors=True)
            shutil.rmtree(DIR / "uv", ignore_errors=True)
            READY.write_text(VERSION)
            self._say("")
        except Stop:
            if self._wipe:
                shutil.rmtree(DIR, ignore_errors=True)
            self._say("")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            self._say("error", error=T("пропал интернет — скачанное осталось, нажми ещё раз"))
        except RuntimeError as e:
            self._say("error", error=str(e))
        except Exception:  # noqa: BLE001
            report.oops("установка ИИ")
            self._say("error", error=T("не вышло — подробности в журнале ноты"))

    def _run(self, cmd, e, a, b, size=0.0):
        """Команда; ход от a до b — по тому, сколько уже набралось в папке kesh."""
        with open(DIR / "zhurnal.txt", "wb") as log:
            if self._stop:
                raise Stop
            self._proc = p = subprocess.Popen(["nice", "-n", "19", *map(str, cmd)], env=e, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                              start_new_session=True, cwd=DIR)
            if self._stop:                       # «Отмена» успела между проверкой и запуском
                kill(p)
            self._say("work", a)
            while True:
                try:
                    code = p.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    if size:
                        self._say("work", a + (b - a) * min(1.0, _du(DIR / "kesh") / size))
        self._proc = None
        if self._stop:
            raise Stop
        if code:
            print("nota: установка ИИ:", Path(str(cmd[0])).name, "код", code, (DIR / "zhurnal.txt").read_text(errors="replace").strip()[-600:])
            raise RuntimeError(T("не вышло скачать или запустить — проверь интернет и нажми ещё раз"))
        self._say("work", b)

    def _libs(self):
        e = env(UV_CACHE_DIR=str(DIR / "kesh"), UV_PYTHON_INSTALL_DIR=str(DIR / "python"), UV_NO_CONFIG="1", UV_HTTP_TIMEOUT="60")
        mark = DIR / "biblioteki"
        if mark.exists() and mark.read_text() == VERSION and PY.exists():
            return
        self._run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--only-binary", ":all:", "--upgrade",
                   "--target", DIR / "uv", UV], {k: v for k, v in e.items() if k != "PYTHONSAFEPATH"}, 0, 2)
        uv = DIR / "uv" / "bin" / "uv"
        self._run([uv, "venv", "-q", "--clear", "--managed-python", "--python", "3.12", DIR / "env"], e, 2, 5)
        self._run([uv, "pip", "install", "-q", "--no-deps", "--only-binary", ":all:", "--python", PY, "--index", TORCH, *LIBS], e, 5, 35, ENV_SIZE)
        mark.write_text(VERSION)

    def _model(self):
        d = DIR / "model"
        d.mkdir(exist_ok=True)
        f, part = d / "model.pt", d / "model.pt.part"
        if f.exists():
            return
        have = part.stat().st_size if part.exists() else 0
        if have < SIZE:
            req = urllib.request.Request(MODEL, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.build_opener(_Only).open(req, timeout=30) as r, open(part, "ab" if r.status == 206 else "wb") as out:
                have = out.tell()
                while have < SIZE and (b := r.read(min(1 << 20, SIZE - have))):
                    if self._stop:
                        raise Stop
                    out.write(b)
                    have += len(b)
                    self._say("work", 35 + 60 * have / SIZE)
            if have < SIZE:
                raise ConnectionError("обрыв")
        h = hashlib.sha256()
        with open(part, "rb") as src:
            while b := src.read(1 << 22):
                if self._stop:
                    raise Stop
                h.update(b)
        if h.hexdigest() != SHA:
            part.unlink()
            raise RuntimeError(T("файл скачался с ошибкой — нажми ещё раз"))
        part.replace(f)


def _du(d) -> int:
    n = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                n += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return n
