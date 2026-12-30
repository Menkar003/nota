"""Открыть ссылку так, чтобы браузер вышел вперёд. На Wayland для этого нужно разрешение (xdg-activation) от окна,
в котором щёлкнули: Qt его берёт, но отдаёт порталу, а тот до браузера не доносит. Берём сами и отдаём через xdg-open."""
import ctypes as C
import shutil
import sys
from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication


class _Iface(C.Structure): pass
class _Msg(C.Structure): _fields_ = [("name", C.c_char_p), ("sig", C.c_char_p), ("types", C.POINTER(C.c_void_p))]
_Iface._fields_ = [("name", C.c_char_p), ("version", C.c_int), ("nreq", C.c_int), ("req", C.POINTER(_Msg)), ("nev", C.c_int), ("ev", C.POINTER(_Msg))]
class _Arg(C.Union): _fields_ = [("u", C.c_uint32), ("s", C.c_char_p), ("p", C.c_void_p)]
_GLOBAL = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32, C.c_char_p, C.c_uint32)
_REMOVE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32)
_DONE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_char_p)
_wl = None


def _load():
    """Библиотека и описание протокола; живут до конца программы: Wayland держит на них указатели."""
    global _wl
    if _wl: return _wl
    lib = C.CDLL("libwayland-client.so.0"); V = C.c_void_p
    for name, res, args in (("wl_display_create_queue", V, [V]), ("wl_proxy_create_wrapper", V, [V]), ("wl_proxy_wrapper_destroy", None, [V]), ("wl_proxy_set_queue", None, [V, V]),
                            ("wl_proxy_marshal_array_flags", V, [V, C.c_uint32, V, C.c_uint32, C.c_uint32, C.POINTER(_Arg)]), ("wl_proxy_add_listener", C.c_int, [V, V, V]),
                            ("wl_proxy_destroy", None, [V]), ("wl_display_roundtrip_queue", C.c_int, [V, V]), ("wl_event_queue_destroy", None, [V]), ("wl_proxy_get_class", C.c_char_p, [V])):
        f = getattr(lib, name); f.restype, f.argtypes = res, args
    ext = lambda n: C.addressof(_Iface.in_dll(lib, n)); types = lambda *a: (V * max(1, len(a)))(*a)
    def msgs(*rows): return (_Msg * len(rows))(*[_Msg(n, s, C.cast(t, C.POINTER(V))) for n, s, t in rows])
    none, surf, seat = types(None, None), types(None, ext("wl_surface_interface")), types(None, ext("wl_seat_interface"))
    treq = msgs((b"set_serial", b"uo", seat), (b"set_app_id", b"s", none), (b"set_surface", b"o", types(surf[1])), (b"commit", b"", none), (b"destroy", b"", none)); tev = msgs((b"done", b"s", none))
    token = _Iface(b"xdg_activation_token_v1", 1, 5, treq, 1, tev)
    areq = msgs((b"destroy", b"", none), (b"get_activation_token", b"n", types(C.addressof(token))), (b"activate", b"so", surf))
    act = _Iface(b"xdg_activation_v1", 1, 3, areq, 0, None)
    _wl = (lib, ext("wl_registry_interface"), act, token, (none, surf, seat, treq, tev, areq))
    return _wl


def token():
    """Разрешение от последнего щелчка или клавиши; "" — не Wayland или система не дала."""
    if not sys.platform.startswith("linux") or QGuiApplication.platformName() != "wayland": return ""
    app = QGuiApplication.instance().nativeInterface(); display, seat, serial = int(app.display()), int(app.lastInputSeat()), app.lastInputSerial()
    if not display or not seat: return ""
    win = QGuiApplication.focusWindow(); surface = int(win.winId()) if win else 0        # на Wayland это указатель на wl_surface
    lib, registry_i, act_i, token_i, _ = _load(); found, got = [], []; alive = []
    def call(proxy, op, *args, new=None, version=1, last=False):
        return lib.wl_proxy_marshal_array_flags(proxy, op, C.addressof(new) if isinstance(new, _Iface) else new, version, 1 if last else 0, (_Arg * max(1, len(args)))(*args))
    def listen(proxy, *funcs): t = (C.c_void_p * len(funcs))(*[C.cast(f, C.c_void_p) for f in funcs]); alive.append((t, funcs)); lib.wl_proxy_add_listener(proxy, C.addressof(t), None)
    queue = lib.wl_display_create_queue(display); wrap = lib.wl_proxy_create_wrapper(display); lib.wl_proxy_set_queue(wrap, queue)        # своя очередь: события Qt не трогаем
    reg = act = tok = None
    try:
        reg = call(wrap, 1, _Arg(p=None), new=registry_i)
        listen(reg, _GLOBAL(lambda d, r, name, iface, ver: found.append(name) if iface == b"xdg_activation_v1" else None), _REMOVE(lambda d, r, name: None))
        if lib.wl_display_roundtrip_queue(display, queue) < 0 or not found: return ""
        act = call(reg, 0, _Arg(u=found[0]), _Arg(s=act_i.name), _Arg(u=1), _Arg(p=None), new=act_i)
        tok = call(act, 1, _Arg(p=None), new=token_i); listen(tok, _DONE(lambda d, t, s: got.append(s.decode())))
        if surface > 0xffffffff and lib.wl_proxy_get_class(surface) == b"wl_surface": call(tok, 2, _Arg(p=surface))        # без окна GNOME разрешение не признаёт
        call(tok, 0, _Arg(u=serial), _Arg(p=seat)); call(tok, 3); lib.wl_display_roundtrip_queue(display, queue)
    finally:
        if tok: call(tok, 4, last=True)
        if act: call(act, 0, last=True)
        if reg: lib.wl_proxy_destroy(reg)
        lib.wl_proxy_wrapper_destroy(wrap); lib.wl_event_queue_destroy(queue)
    return got[0] if got else ""


def open_url(url: QUrl) -> bool:
    try: t = token() if shutil.which("xdg-open") else ""
    except Exception: t = ""
    if t:
        env = QProcessEnvironment.systemEnvironment(); env.insert("XDG_ACTIVATION_TOKEN", t); env.remove("DESKTOP_STARTUP_ID")
        q = QProcess(); q.setProgram("xdg-open"); q.setArguments([url.toString(QUrl.ComponentFormattingOption.FullyEncoded)]); q.setProcessEnvironment(env)
        r = q.startDetached()        # PySide отдаёт то bool, то (bool, pid)
        if r[0] if isinstance(r, tuple) else r: return True
    return QDesktopServices.openUrl(url)
