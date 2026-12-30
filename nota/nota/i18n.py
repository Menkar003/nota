"""Язык ноты: ru (так написан код), uk, en. Словари — nota/lang/<язык>.json: русская строка → перевод.

В Python — T("…"), с подстановкой T("песен: {0}").format(n); в QML — qsTr("…"). Нет перевода — останется русский.
Перевод-список — формы числа по первой подстановке: en [одна, много], uk [одна, дві, багато].
Язык читается один раз при запуске, поэтому после смены нота открывается заново (reopen).
"""
import json
import os
import re
import sys
from pathlib import Path
from .kind import NAME

NAMES = {"ru": "Русский", "uk": "Українська", "en": "English"}
FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / NAME / "qt.json"
again = False


def _load(f) -> dict:
    try:
        d = json.loads(Path(f).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _pick() -> str:
    env = os.environ.get("NOTA_LANG")
    if env in NAMES:
        return env
    lang = _load(FILE).get("lang")
    if isinstance(lang, str) and lang in NAMES:
        return lang
    if FILE.is_file():                       # нотой уже пользовались, когда она была только русской
        return "ru"
    loc = next((v for k in ("LC_ALL", "LC_MESSAGES", "LANG") if (v := os.environ.get(k))), "")[:2].lower()
    if not loc and sys.platform == "win32":  # язык самой Windows
        import ctypes
        loc = {0x19: "ru", 0x22: "uk", 0x23: "be", 0x3F: "kk"}.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "")
    return {"uk": "uk", "ru": "ru", "be": "ru", "kk": "ru"}.get(loc, "en")


LANG = _pick()
WORDS = _load(Path(__file__).with_name("lang") / f"{LANG}.json") if LANG != "ru" else {}


class _Forms(str):
    """Строка, у которой при подстановке числа меняется форма."""
    forms: list = []

    def format(self, *a):
        m = re.search(r"\d+", str(a[0])) if a else None
        n = int(m[0]) if m else 0
        if LANG == "en":
            k = 0 if n == 1 else 1
        else:
            k = 2 if n % 10 in (0, 5, 6, 7, 8, 9) or n % 100 in range(11, 15) else 0 if n % 10 == 1 else 1
        return self.forms[min(k, len(self.forms) - 1)].format(*a)


def T(s: str) -> str:
    w = WORDS.get(s)
    if isinstance(w, list):
        out = _Forms(w[-1])
        out.forms = w
        return out
    return s if w is None else w


def dec(s: str) -> str:
    """1.5 → 1,5; по-английски остаётся точка."""
    return s if LANG == "en" else s.replace(".", ",")


def install(app):
    """Перевод для qsTr в QML. Звать до загрузки окна; app держит переводчик живым."""
    d = _load(FILE)
    if str(d.get("lang")) not in NAMES and "NOTA_LANG" not in os.environ:      # запомнить выбор первого запуска
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(dict(d, lang=LANG), ensure_ascii=False, indent=2))
    print("нота: язык", LANG)
    if not WORDS:
        return
    from PySide6.QtCore import QTranslator

    class Tr(QTranslator):
        def isEmpty(self):
            return False

        def translate(self, context, text, disambiguation=None, n=-1):
            w = WORDS.get(text if isinstance(text, str) else bytes(text).decode())
            return w if isinstance(w, str) else None         # пустая строка значила бы «переведено как ничего»
    app._nota_tr = Tr(app)
    app.installTranslator(app._nota_tr)


def reopen():
    """Последним делом перед выходом: сменили язык — открыть ноту заново."""
    if again:
        os.environ.pop("NOTA_LANG", None)
        start = os.environ.get("NOTA_START")
        sys.stdout.flush()
        from .win import rerun
        rerun(start)
