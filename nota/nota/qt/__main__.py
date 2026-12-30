"""nota в окне (Qt Quick).

nota-ytm                 — открыть библиотеку (если окно уже открыто — показать его)
nota-ytm файлы/папки     — играть их (в уже открытом окне, если оно есть)
nota-ytm --queue файлы   — добавить в очередь
"""
import json
import os
import signal
import socket
import sys
from pathlib import Path

from ..kind import CMD, NAME
from ..win import WIN, ask, lock, pipe

HERE = Path(__file__).resolve().parent
RUN = (os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache"))
CTL_SOCK = pipe(CMD + "-ctl") if WIN else os.path.join(RUN, CMD + "-ctl.sock")


def is_link(p: str) -> bool:
    return p.startswith(("https://", "http://"))


def send_to_running(paths, mode) -> bool:
    """Окно уже открыто — передать ему файлы (тот же протокол, что у консольной nota)."""
    # строка JSON + перевод строки; закрывать запись нельзя — Qt сочтёт это разрывом и не ответит
    data = json.dumps({"paths": [p if is_link(p) else os.path.abspath(p) for p in paths], "mode": mode,
                       "token": os.environ.get("XDG_ACTIVATION_TOKEN", "")}).encode() + b"\n"
    try:
        if WIN:
            return ask(CTL_SOCK, data) == b"ok"
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(1)
        s.connect(CTL_SOCK)        # окна нет — сразу отказ
        s.settimeout(15)           # окно есть, но ещё грузится — подождать ответа
        s.sendall(data)
        ok = s.recv(16) == b"ok"
        s.close()
        return ok
    except OSError:
        return False


def running() -> bool:
    """Окно уже открыто (или открывается): замок занят."""
    try:
        with open(os.path.join(RUN, CMD + ".lock"), "a") as f:
            lock(f)
        return False
    except OSError:
        return True


def few_arenas():
    """Каждый поток glibc заводит себе отдельный запас памяти и почти не отдаёт его. Двух на всех хватает."""
    if WIN:
        return
    try:
        import ctypes
        ctypes.CDLL(None).mallopt(-8, 2)            # M_ARENA_MAX
    except (OSError, AttributeError):
        pass                                        # не glibc — и ладно


def keep_lean(app, player):
    """Раз в минуту вернуть системе освобождённую память (обложки, ответы сети) — в стороне от окна."""
    if WIN:
        return
    import ctypes
    import threading
    from PySide6.QtCore import QTimer
    try:
        trim = ctypes.CDLL(None).malloc_trim
    except (OSError, AttributeError):
        return
    t = QTimer(app, interval=60000)
    t.timeout.connect(lambda: threading.Thread(target=trim, args=(0,), daemon=True).start())
    t.start()
    QTimer.singleShot(15000, app, t.timeout.emit)


def main():
    few_arenas()
    args = sys.argv[1:]
    if args and args[0] in ("--link", "--links"):
        from .. import links
        if args[0] == "--links":
            sys.exit(links.switch(args[1] if len(args) > 1 else "status"))
        if not links.ours(args[1] if len(args) > 1 else ""):
            links.to_browser(args[1] if len(args) > 1 else "about:blank")
            sys.exit(1)
        if not running():             # нота закрыта — ссылка открывается как обычно, в браузере
            links.to_browser(args[1])
            sys.exit(1)
        args = args[1:2]
    mode = "play"
    if args and args[0] == "--queue":
        mode, args = "queue", args[1:]
    # одно окно на всех: замок держит запущенное окно, пока живо
    global _LOCK
    import time
    _LOCK = open(os.path.join(RUN, CMD + ".lock"), "w")
    deadline = time.monotonic() + 20
    while True:
        try:
            lock(_LOCK)
            break                     # других окон нет — будем им
        except BlockingIOError:
            if send_to_running(args, mode if args else "raise"):
                return                # отдали уже открытому окну
            if time.monotonic() > deadline:
                print("nota: окно уже открыто, но не отвечает", file=sys.stderr)
                sys.exit(1)
            time.sleep(0.3)           # оно ещё запускается

    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtQml import QQmlApplicationEngine

    from .. import report, update
    report.start()
    print("nota-ytm: сборка", update.BUILD.get("build", "своя"))
    update.begin()
    from .. import i18n
    from . import items, session
    from .glide import AutoScroll, Glide
    from .backend import Player, CoverProvider
    from .browse import Browser, ThumbProvider
    if WIN:
        from .. import ytfresh
        from .smtc import Smtc as MprisQt
        if update.active():
            ytfresh.begin(update.APP.parent)
    else:
        from .mpris_qt import MprisQt

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    app = QGuiApplication(sys.argv[:1])
    i18n.install(app)
    app.setApplicationName(NAME)
    app.setDesktopFileName(CMD)
    icon = HERE.parent.parent / "icon" / "nota.svg"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    live, early = {}, []   # окно ещё грузится — запомнить, что прислали
    # приём файлов от второго запуска / «Файлов»
    QLocalServer.removeServer(CTL_SOCK)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(CTL_SOCK)

    def on_conn():
        c = server.nextPendingConnection()
        buf = bytearray()

        def done():
            try:
                msg = json.loads(bytes(buf).split(b"\n")[0] or b"{}")
            except (ValueError, RecursionError):
                msg = {}
            msg = msg if isinstance(msg, dict) else {}
            msg["paths"] = [x for x in msg["paths"] if isinstance(x, str)] if isinstance(msg.get("paths"), list) else []
            for x in [x for x in msg["paths"] if is_link(x)]:
                msg["paths"].remove(x)
                live["browser"].openLink(x) if "browser" in live else early.append((x, "link"))
            if msg.get("paths"):
                if "player" in live:
                    live["player"].open_files(msg["paths"], msg.get("mode", "play"))
                else:
                    early.append((msg["paths"], msg.get("mode", "play")))
            if "root" in live:
                if isinstance(msg.get("token"), str) and msg["token"] and "\0" not in msg["token"]:                 # разрешение выйти вперёд: иначе Wayland окно не поднимет
                    os.environ["XDG_ACTIVATION_TOKEN"] = msg["token"]
                live["root"].show()
                live["root"].raise_()
                live["root"].requestActivate()
            c.write(b"ok")
            c.flush()
            c.disconnectFromServer()

        def read():
            if c.property("done"):
                c.readAll()
                return
            buf.extend(bytes(c.readAll()))
            if len(buf) > 1_000_000 and b"\n" not in buf[:1_000_000]:      # столько путей не бывает — не копить чужой мусор
                c.setProperty("done", True)
                buf.clear()
                c.abort()
            elif b"\n" in buf:
                c.setProperty("done", True)
                done()
        c.readyRead.connect(read)
    server.newConnection.connect(on_conn)

    early += [(x, "link") for x in args if is_link(x)]
    args = [x for x in args if not is_link(x)]
    covers = CoverProvider()
    player = Player(args if mode == "play" else [], covers, resume=session.read())
    keeper = session.Session(player)
    live["player"] = player
    if mode == "queue" and args:
        player.open_files(args, "queue")
    for pp, mm in early:
        if mm != "link":
            player.open_files(pp, mm)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("cover", covers)
    browser = Browser(player)
    engine.addImageProvider("thumb", ThumbProvider(browser))
    engine.rootContext().setContextProperty("browser", browser)
    engine.rootContext().setContextProperty("player", player)
    engine.load(QUrl.fromLocalFile(str(HERE / "Main.qml")))
    if not engine.rootObjects():
        player.close()
        sys.exit(1)
    root = engine.rootObjects()[0]
    player.scene_item = root.findChild(items.SceneView, "scene")
    player.spec_item = root.findChild(items.SpectrumView, "spectrum")
    player.soft_item = root.findChild(items.SoftWave, "softWave")
    live["root"], live["browser"] = root, browser
    for x, mm in early:
        if mm == "link":
            browser.openLink(x)
    player.window = root
    keep_lean(app, player)
    glide, auto = Glide(root), AutoScroll(root)  # noqa: F841

    mpris = MprisQt(player)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *a: QTimer.singleShot(0, app, app.quit))      # не сразу: сигнал ловится и посреди кадра, а quit тут же рушит окно — Qt падал
    app.aboutToQuit.connect(mpris.stop)
    app.aboutToQuit.connect(keeper.save)
    app.aboutToQuit.connect(player.close)
    app.aboutToQuit.connect(server.close)
    ret = app.exec()
    update.done()          # открылась и закрылась сама — значит, рабочая
    del engine   # сначала окно, потом player — иначе QML ругается на пустой player
    update.reopen()
    i18n.reopen()
    sys.exit(ret)


if __name__ == "__main__":
    main()
