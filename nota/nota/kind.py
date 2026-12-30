"""Чья это нота и что в ней играет. Код один, а данных два набора:

NAME — имя папок с настройками, входом и кэшем: «nota» (была нота с файлами) или «nota-ytm» (была только для YouTube Music).
       Его говорит пускатель (NOTA_NAME) или файл name.txt рядом с папкой nota; не сказано — nota-ytm.
MODE — что показывать, выбирается в «Настройках» и меняется на ходу (use), поэтому брать только как kind.MODE и kind.FILES:
       yt — только YouTube Music; both — YouTube Music и своя музыка; files — своя музыка и YouTube Music.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = ("nota", "nota-ytm")
MODES = ("yt", "both", "files")


def _name() -> str:
    n = os.environ.get("NOTA_NAME", "")
    if n not in NAMES:
        try:
            n = (ROOT / "name.txt").read_text().strip()
        except OSError:
            pass
    return n if n in NAMES else "nota-ytm"


NAME = _name()
CMD = "nota-qt" if NAME == "nota" else "nota-ytm"       # команда, ярлык, замок и имя на шине
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / NAME


def _mode() -> str:
    try:
        m = json.loads((CONFIG / "qt.json").read_text()).get("music")
    except (OSError, ValueError, AttributeError):
        m = None
    return m if m in MODES else "files" if NAME == "nota" else "yt"


MODE = _mode()
FILES = MODE != "yt"            # своя музыка с диска


def use(mode: str):
    global MODE, FILES
    MODE, FILES = mode, mode != "yt"
