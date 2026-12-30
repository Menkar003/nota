"""Вход в YouTube Music: берётся из браузера, где человек уже вошёл. Пароль нота не видит.

На диск пишется только «какой браузер и который аккаунт» — сам вход живёт в памяти и при каждом запуске
читается из браузера заново (там он всегда свежий). В журнал и в репорт он не попадает.
Звук качается без входа (ytm.Fetcher) — аккаунт участвует только в главной, плейлистах и поиске.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from . import ytm
from .i18n import T
from .win import WIN
from .kind import NAME

FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / NAME / "account.json"
NAMES = {"firefox": "Firefox", "brave": "Brave", "chrome": "Google Chrome", "chromium": "Chromium",
         "vivaldi": "Vivaldi", "edge": "Microsoft Edge", "opera": "Opera"}
DIRS = {"firefox": ("mozilla/firefox",), "brave": ("BraveSoftware/Brave-Browser",), "chrome": ("google-chrome",),
        "chromium": ("chromium",), "vivaldi": ("vivaldi",), "edge": ("microsoft-edge",), "opera": ("opera",)}


class NoLogin(Exception):
    """Понятная человеку причина."""


def browsers() -> list[dict]:
    """Браузеры, у которых на этом компе есть профиль."""
    if WIN:                      # Chrome, Edge и Brave в Windows вход другим программам не отдают
        roots = [Path(os.environ.get("APPDATA", "")) / "Mozilla/Firefox",
                 *Path(os.environ.get("LOCALAPPDATA", "")).glob("Packages/Mozilla.Firefox_*/LocalCache/Roaming/Mozilla/Firefox")]
        return [dict(id="firefox", name=NAMES["firefox"])] if any(next(r.glob("Profiles/*/cookies.sqlite"), None) for r in roots) else []
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    out = []
    for b, dirs in DIRS.items():
        roots = [conf / d for d in dirs]
        if b == "firefox":
            home = Path.home()
            roots += [home / ".mozilla/firefox", home / ".var/app/org.mozilla.firefox/config/mozilla/firefox",
                      home / ".var/app/org.mozilla.firefox/.mozilla/firefox", home / "snap/firefox/common/.mozilla/firefox"]
        pats = ("*/cookies.sqlite", "Profiles/*/cookies.sqlite") if b == "firefox" else ("Cookies", "*/Cookies", "*/Network/Cookies")
        if any(next(r.glob(p), None) for r in roots if r.is_dir() for p in pats):
            out.append(dict(id=b, name=NAMES[b]))
    return out


def read(browser: str) -> str:
    """Вход YouTube из браузера — строкой для запросов. Всё остальное (другие сайты) сразу отбрасывается."""
    from yt_dlp.cookies import extract_cookies_from_browser
    try:
        jar = extract_cookies_from_browser(browser, logger=_Quiet(), container="none" if browser == "firefox" else None)
    except FileNotFoundError:
        raise NoLogin(T("не нашёл профиль {0}").format(NAMES[browser])) from None
    except Exception as e:  # noqa: BLE001
        print("nota: вход:", type(e).__name__)
        raise NoLogin(T("не вышло прочитать вход из {0}").format(NAMES[browser])) from None
    now, got = time.time(), {}
    for c in jar:
        if c.domain in (".youtube.com", "music.youtube.com", ".music.youtube.com") and c.value and (not c.expires or c.expires > now):
            got[c.name] = c.value
    if "__Secure-3PAPISID" not in got or not ("LOGIN_INFO" in got or "__Secure-3PSID" in got):
        raise NoLogin(T("в {0} нет входа в YouTube Music — войди там на music.youtube.com и попробуй снова").format(NAMES[browser]))
    return "; ".join(f"{k}={v}" for k, v in got.items())


def headers(cookie: str, user: int) -> dict:
    return {"cookie": cookie, "x-goog-authuser": str(user), "authorization": "SAPISIDHASH 0", "origin": "https://music.youtube.com",
            "user-agent": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
            "accept": "*/*", "content-type": "application/json"}


def who(cookie: str, user: int) -> dict | None:
    """Чей это вход. None — под этим номером никого."""
    from ytmusicapi import YTMusic
    from ytmusicapi.exceptions import YTMusicError
    try:
        d = YTMusic(headers(cookie, user)).get_account_info()
        return dict(user=user, name=d["accountName"], handle=d.get("channelHandle") or "")
    except (YTMusicError, KeyError, IndexError, TypeError, ValueError):
        return None


class _Quiet:
    def debug(self, *_, **__): pass
    info = warning = error = debug

    def progress_bar(self):
        return None


class Account(QObject):
    changed = Signal()
    switched = Signal()              # вошли, вышли или сменили аккаунт — перечитать главную и плейлисты
    _done = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._no, self._cookie = 0, ""
        self._state = "out"          # out / busy / choose / in
        self._error, self._name, self._handle, self._browser = "", "", "", ""
        self._list: list[dict] = []
        self._user = 0
        self._done.connect(self._on_done)
        ytm.renewer = self._fresh
        try:
            d = json.loads(FILE.read_text())
            if d["browser"] in NAMES:
                self._name = str(d.get("name", ""))
                self._begin(d["browser"], int(d["user"]))
        except Exception:
            pass

    state = Property(str, lambda self: self._state, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    name = Property(str, lambda self: self._name, notify=changed)
    handle = Property(str, lambda self: self._handle, notify=changed)
    foxOnly = Property(bool, lambda self: WIN, constant=True)
    choices = Property("QVariantList", lambda self: self._list, notify=changed)
    browserName = Property(str, lambda self: NAMES.get(self._browser, ""), notify=changed)

    def _fresh(self):
        """Вход устарел (ytm.py, из любого потока): те же браузер и аккаунт, свежие ключи."""
        if self._state != "in":
            return None
        no, cookie = self._no, read(self._browser)
        if no != self._no:
            return None
        self._cookie = cookie
        return headers(cookie, self._user)

    @Slot(result="QVariantList")
    def browsers(self):
        return browsers()

    @Slot(str)
    def login(self, browser):
        if browser in NAMES:
            self._begin(browser, None)

    def _begin(self, browser, user):
        """user — номер аккаунта из прошлого раза; None — входят заново, показать, какие есть."""
        self._no += 1
        no, self._browser, self._state, self._error = self._no, browser, "busy", ""
        self.changed.emit()

        def go():
            try:
                cookie = read(browser)
                found, seen = [], set()
                for u in ([user] if user is not None else range(6)):
                    d = who(cookie, u)
                    if d is None or (d["name"], d["handle"]) in seen:
                        break
                    seen.add((d["name"], d["handle"]))
                    found.append(d)
                if not found:
                    raise NoLogin(T("вход из {0} не подошёл — открой там music.youtube.com, проверь, что вошёл, и попробуй снова").format(NAMES[browser]))
                res = (cookie, found)
            except NoLogin as e:
                res = str(e)
            except Exception as e:  # noqa: BLE001
                print("nota: вход:", type(e).__name__)
                res = T("YouTube Music не ответил — проверь сеть")
            self._done.emit(no, res)
        threading.Thread(target=go, daemon=True).start()

    def _on_done(self, no, res):
        if no != self._no:
            return
        if isinstance(res, str):
            self._state, self._error = "out", res
            self.changed.emit()
            self.switched.emit()
            return
        self._cookie, self._list = res
        if len(self._list) > 1:
            self._state = "choose"
            self.changed.emit()
        else:
            self.choose(0)

    @Slot(int)
    def choose(self, n):
        if not self._cookie or not 0 <= n < len(self._list):
            return
        d = self._list[n]
        self._user, self._name, self._handle, self._state, self._error = d["user"], d["name"], d["handle"], "in", ""
        ytm.sign(headers(self._cookie, self._user), self._name + self._handle)
        try:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            FILE.touch(mode=0o600)
            FILE.write_text(json.dumps(dict(browser=self._browser, user=self._user, name=self._name), ensure_ascii=False))
        except OSError:
            pass
        self.changed.emit()
        self.switched.emit()

    @Slot()
    def logout(self):
        """Забыть вход. В браузере он остаётся."""
        self._no += 1
        self._cookie, self._list, self._state = "", [], "out"
        self._name = self._handle = self._error = ""
        ytm.sign(None)
        ytm.forget_lists()
        FILE.unlink(missing_ok=True)
        self.changed.emit()
        self.switched.emit()
