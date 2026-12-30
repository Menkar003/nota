"""Windows: свежий yt-dlp. YouTube меняется, и старый перестаёт играть. Раз в сутки качается с PyPI в сторону, встаёт при следующем запуске.

В Linux это делает установщик или сама система.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from importlib.metadata import version

from .net import fetch, fetch_json
from .win import python


def _nums(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _wheel(name, ver=""):
    d = fetch_json(f"https://pypi.org/pypi/{name}/{ver + '/' if ver else ''}json", 30, limit=20_000_000)
    return d["info"], next(x for x in d["urls"] if x["filename"].endswith("-none-any.whl"))


def look(root):
    new, mark = root / "ytdlp.novaya", root / "ytdlp.kogda"
    if mark.is_file() and time.time() - mark.stat().st_mtime < 86400:
        return
    info, whl = _wheel("yt-dlp")
    root.mkdir(parents=True, exist_ok=True)
    mark.touch()
    if _nums(info["version"]) <= _nums(version("yt-dlp")):
        return
    ejs = next((m[1] for x in info["requires_dist"] or [] if (m := re.match(r"yt-dlp-ejs==([\w.]+)", x))), "")
    tmp = root / f"ytdlp.tmp{os.getpid()}"
    try:
        for w in [whl] + ([_wheel("yt-dlp-ejs", ejs)[1]] if ejs else []):
            data = fetch(w["url"], 60_000_000, 60)
            if hashlib.sha256(data).hexdigest() != w["digests"]["sha256"]:
                raise ValueError("битый архив")
            zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
        subprocess.run([python(), "-c", "import yt_dlp, yt_dlp_ejs; yt_dlp.YoutubeDL({'quiet': True})"],
                       env={**os.environ, "PYTHONPATH": str(tmp)}, check=True, timeout=120)
        shutil.rmtree(new, ignore_errors=True)
        tmp.rename(new)
        print("nota: yt-dlp", info["version"], "скачан, встанет при следующем запуске")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def begin(root):
    def go():
        time.sleep(20)
        try:
            look(root)
        except Exception as e:  # noqa: BLE001 — нет сети: попробуем в другой раз
            print("nota: yt-dlp:", type(e).__name__, str(e)[:150])
    threading.Thread(target=go, daemon=True).start()
