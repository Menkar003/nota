"""Передать файлы уже запущенному nota (лёгкий модуль, без интерфейса)."""
import json
import os
import socket

CTL_SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "nota-ctl.sock")


def send_to_running(paths, mode="play") -> bool:
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(2)
        s.connect(CTL_SOCK)
        s.sendall(json.dumps({"paths": [os.path.abspath(p) for p in paths], "mode": mode}).encode())
        s.shutdown(socket.SHUT_WR)
        ok = s.recv(16) == b"ok"
        s.close()
        return ok
    except OSError:
        return False
