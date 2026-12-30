"""То, чем Windows отличается от Linux. На Linux — пустышки, поведение прежнее.

Папки (%LOCALAPPDATA%\\nota), PATH и UTF-8 задаёт nota.exe; здесь — всё, что можно сделать только изнутри.
Модуль без зависимостей: его зовёт и загрузчик (loader.py), где остальной ноты нет.
"""
import os
import subprocess
import sys
import time

WIN = sys.platform == "win32"
LOW = [] if WIN else ["nice", "-n", "19", "ionice", "-c3"]        # приставка к команде: работать, никому не мешая
IDLE = 0x4000 if WIN else 0                                        # то же для Windows: BELOW_NORMAL_PRIORITY_CLASS


def pipe(name: str) -> str:
    """Именованный канал — вместо сокета в файле. У каждого пользователя свой."""
    user = "".join(c if c.isalnum() else "_" for c in os.environ.get("USERNAME", ""))
    return rf"\\.\pipe\{name}-{user}"


def python() -> str:
    """Чем запускать помощников: nota.exe открыла бы вторую ноту."""
    return os.path.join(os.environ.get("PYTHONHOME", ""), "python.exe") if WIN else sys.executable


def lock(f):
    """Замок на открытый файл; занят — BlockingIOError."""
    if WIN:
        import msvcrt
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise BlockingIOError(str(e)) from None
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def ask(name: str, data: bytes, wait=15) -> bytes:
    """Отправить в канал открытой ноты и дождаться ответа."""
    import ctypes
    import threading
    ctypes.windll.user32.AllowSetForegroundWindow(-1)              # разрешить ей выйти вперёд
    f = open(name, "r+b", buffering=0)                             # окна нет — сразу OSError
    got = []

    def go():
        try:
            f.write(data)
            got.append(f.read(16))
        except OSError:
            pass
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(wait)
    return got[0] if got else b""


def rerun(start: str | None):
    """Открыть ноту заново на месте этой."""
    if WIN:                                                        # exec в Windows рвёт пути с пробелами
        subprocess.Popen([sys.executable])
        sys.stdout.flush()
        os._exit(0)
    os.execv(sys.executable, [sys.executable, "-u", *([start] if start else ["-m", "nota.qt"])])


_job = None


def tie(proc):
    """Помощник закроется вместе с нотой, даже если её убили."""
    global _job
    if not WIN:
        return
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    if _job is None:
        _job = k.CreateJobObjectW(None, None)
        info = (ctypes.c_byte * 144)()                             # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, 64 бита
        info[16:20] = [0, 0x20, 0, 0]                              # LimitFlags = KILL_ON_JOB_CLOSE (0x2000)
        k.SetInformationJobObject(_job, 9, ctypes.byref(info), 144)
    k.AssignProcessToJobObject(_job, int(proc._handle))


if WIN:
    _start = subprocess.Popen.__init__

    def _popen(self, *a, creationflags=0, **k):
        k.pop("preexec_fn", None)
        _start(self, *a, creationflags=creationflags | 0x08000000, **k)          # CREATE_NO_WINDOW: без чёрных окошек

    def _patient(move):
        """Антивирус любит на миг придержать свежий файл — подождать, а не падать."""
        def go(a, b, **k):
            for n in range(20):
                try:
                    return move(a, b, **k)
                except PermissionError:
                    if n == 19:
                        raise
                    time.sleep(0.05)
        return go
    subprocess.Popen.__init__, os.replace, os.rename = _popen, _patient(os.replace), _patient(os.rename)
