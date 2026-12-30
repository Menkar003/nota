"""Ссылки YouTube Music из других программ (Telegram…) — сразу в ноту.

Система умеет отдавать ссылки только одной программе. Поэтому ею становится «разводящий»: music.youtube.com он отдаёт ноте,
остальное — тому браузеру, что был раньше.

nota-ytm --links on / off / status — включить, выключить, спросить
nota-ytm --link АДРЕС — то, что вызывает система
"""
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from .kind import CMD, NAME

ID = f"{NAME}-links.desktop"
CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / NAME / "browser"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
SCHEMES = ("x-scheme-handler/https", "x-scheme-handler/http")


def ours(url: str) -> bool:
    return bool(re.match(r"https?://music\.youtube\.com(/|$)", url))


def _desktop(id: str) -> Path | None:
    dirs = [DATA] + [Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    dirs += [DATA / "flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    return next((d / "applications" / id for d in dirs if (d / "applications" / id).is_file()), None)


def browser_cmd(url: str) -> list[str]:
    """Чем открыть обычную ссылку: прежний браузер; пропал — любой, что найдётся."""
    try:
        id = CONF.read_text().strip()
    except OSError:
        id = ""
    f = _desktop(id) if id and id != ID else None
    if f:
        part = f.read_text(errors="replace").split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
        if m := re.search(r"^Exec\s*=\s*(.+)$", part, re.M):
            out, put = [], False
            for a in shlex.split(m[1]):
                if a in ("%u", "%U", "%f", "%F"):
                    out.append(url)
                    put = True
                elif not re.fullmatch(r"%[a-zA-Z]", a):
                    out.append(a.replace("%%", "%"))
            if out and shutil.which(out[0]):
                return out if put else out + [url]
    for b in ("firefox", "brave-browser", "brave", "chromium", "google-chrome-stable", "google-chrome", "librewolf"):
        if shutil.which(b):
            return [b, url]
    return []


def to_browser(url: str):
    cmd = [] if url.startswith("-") else browser_cmd(url)      # не адрес, а ключ для браузера
    if cmd:
        os.execvp(cmd[0], cmd)
    print("нота: не нашла браузер для", url)


def _now() -> str:
    return subprocess.run(["xdg-mime", "query", "default", SCHEMES[0]], capture_output=True, text=True).stdout.strip()


def is_on() -> bool:
    return _now() == ID


def switch(what: str) -> int:
    now = _now()
    if what == "on":
        if now != ID:
            CONF.parent.mkdir(parents=True, exist_ok=True)
            twin = CONF.parent.parent / now.removesuffix("-links.desktop") / "browser"
            if now in ("nota-links.desktop", "nota-ytm-links.desktop") and twin.is_file():
                now = twin.read_text().strip()        # была другая нота: взять её браузер, иначе ноты гоняли бы ссылки по кругу
            CONF.write_text(now + "\n")
        if not _desktop(ID):                  # в NixOS он уже лежит в пакете
            here = Path(__file__).resolve().parent.parent
            exe = shutil.which(CMD) or str(here / "zapusk.sh")
            if re.search(r"\s", exe):          # одинарных кавычек xdg-mime не понимает и ярлык отвергает
                exe = f'"{exe}"'
            f = DATA / "applications" / ID
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("[Desktop Entry]\nType=Application\nName=nota — ссылки\nNoDisplay=true\n"
                         f"Exec={exe} --link %u\nMimeType={';'.join(SCHEMES)};\n")
        subprocess.run(["xdg-mime", "default", ID, *SCHEMES], check=True)
    elif what == "off":
        try:
            old = CONF.read_text().strip()
        except OSError:
            old = ""
        if now == ID and old:
            subprocess.run(["xdg-mime", "default", old, *SCHEMES], check=True)
        elif now == ID:                       # прежнего браузера не было — просто убрать себя
            f = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mimeapps.list"
            f.write_text("".join(x for x in f.read_text().splitlines(True) if not (ID in x and x.startswith(SCHEMES))))
    now = _now()
    print("ссылки YouTube Music открывает", "нота, остальные — прежний браузер" if now == ID else f"браузер ({now})")
    return 0
