"""Значок ноты в доке и в списке программ: тот же рисунок в разных цветах или «как в системе».

В ярлыке (.desktop) меняется только строка Icon. Ярлык из пакета (Nix) не наш — рядом кладётся своя копия, и она главнее.
«Как в системе»: своя тема значков — музыкальный значок из неё; обычная — цвет выделения системы, тёмный или светлый фон.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

from .kind import CMD, NAME

SRC = Path(__file__).resolve().parent.parent / "icon" / "nota.svg"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
DIR = DATA / NAME / "znachok"
DESK = DATA / "applications" / f"{CMD}.desktop"
WAS, COPY = "X-Nota-Icon=", "X-Nota-Copy=true"
#          фон сверху, снизу, рамка, стан, спектр снизу, в середине, сверху, ноты слева, справа
OWN = ("#1b1b2b", "#0c0c12", "#2f2f48", "#6b6b8e", "#5b3a8c", "#3d95e0", "#8de0d0", "#ffffff", "#8de0d0")
COLORS = {
    "classic": OWN,
    "red": ("#e8434a", "#8f1220", "#f0737a", "#ffb3b3", "#ff9d8a", "#ffc4b0", "#ffe9dc", "#ffffff", "#ffe0d6"),
    "orange": ("#f7913a", "#b34a0c", "#ffb878", "#ffd9b0", "#ffc27a", "#ffdca6", "#fff3dc", "#ffffff", "#ffeccf"),
    "green": ("#33b36b", "#0d5a35", "#6fd39b", "#b4ecca", "#8fe3b0", "#bdf2d0", "#e9fff1", "#ffffff", "#dcffe9"),
    "blue": ("#3b82f0", "#143a94", "#7daefb", "#bcd6ff", "#93bdff", "#c0daff", "#eaf3ff", "#ffffff", "#dceaff"),
    "pink": ("#ee5fa7", "#8c1f63", "#f893c5", "#ffc6e1", "#ffa3cf", "#ffc9e3", "#ffeaf5", "#ffffff", "#ffe0f0"),
    "light": ("#ffffff", "#dfe3ec", "#c9cfdb", "#a9b0c2", "#7a5bb0", "#3d8fd8", "#45bfae", "#23233a", "#3b5f86"),
    "black": ("#161616", "#000000", "#3a3a3a", "#6a6a6a", "#5a5a5a", "#9a9a9a", "#e0e0e0", "#ffffff", "#d0d0d0"),
}
KINDS = (*COLORS, "system")
STOCK = ("", "hicolor", "Adwaita", "AdwaitaLegacy", "gnome", "default", "breeze", "breeze-dark", "Breeze_Light")
NAMES = ("multimedia-audio-player", "audio-player", "multimedia-player", "org.gnome.Music", "rhythmbox")


def _mix(a, b, k):
    a, b = (tuple(int(x[i:i + 2], 16) for i in (1, 3, 5)) for x in (a, b))
    return "#" + "".join(f"{round(p + (q - p) * k):02x}" for p, q in zip(a, b))


def _run(*cmd) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _portal(space, key) -> str:
    return _run("gdbus", "call", "--session", "--timeout", "2", "--dest", "org.freedesktop.portal.Desktop", "--object-path", "/org/freedesktop/portal/desktop",
                "--method", "org.freedesktop.portal.Settings.ReadOne", space, key)


def _windows() -> tuple[str, bool]:
    import winreg

    def get(path, name, default):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return default
    c = get(r"Software\Microsoft\Windows\DWM", "AccentColor", 0xffd47800)              # байты задом наперёд: ABGR
    light = get(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 0)
    return f"#{c & 255:02x}{c >> 8 & 255:02x}{c >> 16 & 255:02x}", light == 1


def accent() -> tuple[str, bool]:
    """Цвет выделения системы и светлая ли она."""
    if sys.platform == "win32":
        return _windows()
    v = [float(x) for x in re.findall(r"-?\d+\.\d+(?:e-?\d+)?|-?\d+(?=[,)])", _portal("org.freedesktop.appearance", "accent-color"))][:3]
    color = "#" + "".join(f"{round(x * 255):02x}" for x in v) if len(v) == 3 and all(0 <= x <= 1 for x in v) else "#3584e4"
    return color, "uint32 1" not in _portal("org.freedesktop.appearance", "color-scheme")


def theme() -> str:
    """Какая тема значков стоит."""
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "kde" in desk:
        got = _portal("org.kde.kdeglobals.Icons", "Theme")
    elif "cinnamon" in desk:
        got = _run("gsettings", "get", "org.cinnamon.desktop.interface", "icon-theme")
    else:
        got = _portal("org.gnome.desktop.interface", "icon-theme") or _run("gsettings", "get", "org.gnome.desktop.interface", "icon-theme")
    m = re.search(r"'([^'/]+)'", got)
    return m[1] if m else ""


def from_theme(name) -> Path | None:
    """Музыкальный значок из темы или из тех, на которых она основана; обычные темы не считаются своими."""
    if sys.platform == "win32":
        return None
    roots = [Path.home() / ".icons", DATA / "icons", *(Path(d) / "icons" for d in _dirs())]
    todo, seen = [name], set()
    while todo:
        t = todo.pop(0)
        if t in STOCK or t in seen or "/" in t:
            continue
        seen.add(t)
        for d in (r / t for r in roots if (r / t).is_dir()):
            for n in NAMES:
                found = [f for x in ("svg", "png") for f in d.glob(f"*/*/{n}.{x}") if "symbolic" not in str(f.parent)]
                if found:
                    size = lambda f: (f.suffix == ".svg", "scalable" in str(f), max(map(int, re.findall(r"\d+", str(f.parent.relative_to(d)))), default=0))
                    return max(found, key=size)
            try:
                todo += [x.strip() for x in re.search(r"^Inherits=(.*)$", (d / "index.theme").read_text(errors="replace"), re.M)[1].split(",")]
            except (OSError, TypeError):
                pass
    return None


def _dirs():
    return [d for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]


def _draw(colors) -> str:
    s = SRC.read_text()
    marks = {}
    for i, (a, b) in enumerate(zip(OWN[:-1], colors)):          # ноты справа и верх спектра в исходном рисунке одного цвета
        marks[a] = b
    head, note = s.split('id="note"', 1)
    end, rest = note.split("</linearGradient>", 1)
    fix = lambda t: re.sub(r"#[0-9a-f]{6}", lambda m: marks.get(m[0], m[0]), t)
    return fix(head) + 'id="note"' + re.sub(re.escape(OWN[8]), colors[8], end).replace(OWN[7], colors[7]) + "</linearGradient>" + fix(rest)


def picture(kind) -> Path:
    """Файл с рисунком. Имя меняется вместе с цветом: доки помнят старую картинку по имени файла."""
    if kind == "classic" or kind not in KINDS:
        return SRC
    if kind == "system":
        f = from_theme(theme())
        if f:
            return f
        c, light = accent()
        colors = ("#ffffff", "#e4e7ee", _mix(c, "#ffffff", .6), _mix(c, "#ffffff", .5), _mix(c, "#000000", .25), c, _mix(c, "#ffffff", .3), _mix(c, "#000000", .5), c) if light else \
            (_mix(c, "#000000", .15), _mix(c, "#000000", .68), _mix(c, "#ffffff", .3), _mix(c, "#ffffff", .55), _mix(c, "#ffffff", .35), _mix(c, "#ffffff", .6), _mix(c, "#ffffff", .85), "#ffffff", _mix(c, "#ffffff", .75))
        out = DIR / f"system-{c[1:]}-{'light' if light else 'dark'}.svg"
    else:
        colors, out = COLORS[kind], DIR / f"{kind}.svg"
    text = _draw(colors)
    if not out.is_file() or out.read_text() != text:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{os.getpid()}")
        tmp.write_text(text)
        tmp.replace(out)
    return out


def _write(text):
    if DESK.is_file() and DESK.read_text() == text:
        return
    DESK.parent.mkdir(parents=True, exist_ok=True)
    tmp = DESK.with_suffix(f".{os.getpid()}")
    tmp.write_text(text)
    tmp.replace(DESK)


def apply(kind) -> bool:
    """Поставить значок в ярлык. False — ярлыка нет, менять нечего (в Windows ярлыков не трогаем)."""
    if sys.platform == "win32":
        return False
    own = DESK.read_text() if DESK.is_file() and not DESK.is_symlink() else ""
    if not own or COPY in own:                                   # ярлык из пакета: каждый раз берём свежий
        made = next((f for d in _dirs() if (f := Path(d) / "applications" / DESK.name).is_file() and f.resolve() != DESK.resolve()), None)
        if DESK.is_symlink():                                    # чужая ссылка на том же месте: не портить
            return False
        if made is None:
            return False
        if kind == "classic":
            DESK.unlink(missing_ok=True)
            return True
        own = re.sub(r"^\[Desktop Entry\]$", f"[Desktop Entry]\n{COPY}", made.read_text(), count=1, flags=re.M)
    was = re.search(rf"^{WAS}(.*)$", own, re.M) or re.search(r"^Icon=(.*)$", own, re.M)
    if was is None:
        return False
    own = re.sub(rf"^{WAS}.*\n", "", own, flags=re.M)
    icon = was[1] if kind == "classic" else str(picture(kind))
    line = f"Icon={icon}" + ("" if kind == "classic" else f"\n{WAS}{was[1]}")
    _write(re.sub(r"^Icon=.*$", lambda _m: line, own, count=1, flags=re.M))
    return True
