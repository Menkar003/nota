"""Идёт ли сейчас игра? Тогда разбор песен на видеокарте не запускать (не мешать игре).

Признаки (по списку процессов, без root):
  • игра из Steam — процесс reaper с SteamLaunch (и родные, и через Proton);
  • gamescope;
  • программа Windows через Wine/Proton (*.exe), кроме служебных (Heroic, SA-MP, Bottles…);
  • Factorio (клиент, не сервер), клиент Minecraft (не сервер);
  • «Смена» (Godot), если это окно игры, а не проверка;
  • свои имена — по строке в ~/.config/nota/games.txt (часть имени процесса или командной строки).

    python gamecheck.py   — напечатать, что сейчас считается игрой
"""
import os
from pathlib import Path

WINE_HELPERS = {
    "services.exe", "winedevice.exe", "explorer.exe", "plugplay.exe", "svchost.exe", "rpcss.exe", "conhost.exe",
    "start.exe", "xalia.exe", "wineboot.exe", "rundll32.exe", "steam.exe", "steamservice.exe", "steamwebhelper.exe",
    "steamerrorreporter.exe", "tabtip.exe", "winemenubuilder.exe", "mscorsvw.exe", "cmd.exe", "regedit.exe",
    "msiexec.exe", "iexplore.exe", "control.exe", "winecfg.exe", "uninstaller.exe", "wineconsole.exe",
}
EXTRA = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "nota" / "games.txt"      # модуль зовут и отдельно от ноты


def _extra():
    try:
        return [l.strip().lower() for l in EXTRA.read_text().splitlines() if l.strip() and not l.startswith("#")]
    except OSError:
        return []


def running() -> str:
    """Название найденной игры или пустая строка."""
    if not hasattr(os, "getuid"):          # Windows: разборов там нет, проверять незачем
        return ""
    extra = _extra()
    me = os.getuid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != me:
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        if not argv:
            continue
        exe = argv[0].replace("\\", "/").rsplit("/", 1)[-1]
        low = exe.lower()
        line = " ".join(argv)
        if low == "reaper" and "SteamLaunch" in line:
            app = next((a.split("=", 1)[1] for a in argv if a.startswith("AppId=")), "?")
            return f"Steam (AppId {app})"
        if low.startswith("gamescope"):
            return "gamescope"
        if low.endswith(".exe") and low not in WINE_HELPERS:
            return exe
        if low == "factorio" and "--start-server" not in line:
            return "Factorio"
        # «Смена»: из исходников (окно, а не проверка без экрана и не пульт бота) или готовая сборка
        if low.startswith("godot") and "/smena" in line.lower() and not {"--headless", "--script", "-s"} & set(argv):
            return "Смена"
        if low.startswith("smena") and "--headless" not in argv:
            return "Смена"
        if low == "java" and any(k in line for k in ("net.minecraft.client", "KnotClient", "--accessToken")):
            return "Minecraft"
        if extra:
            ll = line.lower()
            for name in extra:
                if name in ll:
                    return name
    return ""


if __name__ == "__main__":
    print(running() or "игры нет")
