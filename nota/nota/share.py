"""Общие разборы: готовое время слов с сервера и (по желанию) свои — туда. Оба согласия выключены, пока человек сам не включит.

Уходит: отпечаток букв текста (sha256, сам текст не уходит), длина песни, время каждой буквы, уверенность, модель.
НЕ уходит: имя файла, исполнитель, название, музыка, имя компьютера. Адрес сети видит Cloudflare, как любой сайт; сервер его не пишет.
Берём полкой по 4 первым знакам отпечатка — какую именно песню ищут, серверу не видно.
Ответу сервера не верим: каждое число проверяется здесь заново, потом разбор сверяется со временем строк с сайта (align.decide strict).

Всё своё — в $XDG_DATA_HOME/nota/share.json (только для хозяина): секрет, очередь, отправленное, отвергнутое.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import secrets
import threading
import time
import unicodedata
from pathlib import Path

import numpy as np

from . import align, net
from .kind import NAME

SERVER = "https://nota-razbory.nota-player.workers.dev"      # адрес сервера; пусто — всего этого в ноте как будто нет
FILE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / NAME / "share.json"
UA = "nota"
FORMAT = "1"
WORK_BITS = 20
MODEL = {False: "mms1", True: "w2v1"}
ABC = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
NUM = {c: i for i, c in enumerate(ABC)}
ASK_AGAIN = 3 * 86400        # не нашлось — снова спросим через три дня
WAIT = (120, 7200)           # отправка не сразу: по времени нельзя понять, что играет сейчас
PAUSE = 6                    # между отправками, с: сервер берёт не больше 12 в минуту

_lock = threading.RLock()


def possible() -> bool:
    return bool(SERVER)


# ---------------- своё хранилище ----------------
def _read() -> dict:
    try:
        d = json.loads(FILE.read_text())
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    if not (isinstance(d.get("secret"), str) and len(d["secret"]) == 64):
        d["secret"] = secrets.token_hex(32)
    for k, t in (("queue", list), ("sent", dict), ("no", list), ("asked", dict), ("wipe", list)):
        if not isinstance(d.get(k), t):
            d[k] = t()
    return d


def _write(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(f".{os.getpid()}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(d, f)
    tmp.replace(FILE)


class _state:
    """with _state() as d: … — прочитать, поменять, записать; по одному."""
    def __enter__(self):
        _lock.acquire()
        self.d = _read()
        return self.d

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                _write(self.d)
        finally:
            _lock.release()


def _key(secret: str, fp: str) -> str:
    """Ключ записи: им её можно удалить; по двум ключам не понять, что они одного человека."""
    return hmac.new(bytes.fromhex(secret), fp.encode(), hashlib.sha256).hexdigest()


# ---------------- буквы и отпечаток ----------------
def letters(texts) -> tuple[list[tuple[int, int]], str]:
    """([(строка, номер знака)], отпечаток): только буквы и цифры, без регистра, ударений и пометок вроде [Припев]."""
    own, s = [], []
    for li, t in enumerate(texts):
        skip = align._unsung(t)
        for i, c in enumerate(t):
            if i in skip:
                continue
            x = "".join(a for a in unicodedata.normalize("NFKD", c) if unicodedata.category(a)[0] != "M").casefold()
            x = "".join(a for a in x if a.isalnum())
            if x:
                own.append((li, i))
                s.append(x)
    return own, hashlib.sha256(f"nota-{FORMAT}\n{''.join(s)}".encode()).hexdigest()


# ---------------- упаковка ----------------
def _two(v: int) -> str:
    return ABC[v >> 6] + ABC[v & 63]


def pack(texts, d: dict) -> tuple[str, str, int, str] | None:
    """Разбор ноты (align) → (отпечаток, data, число букв, ends)."""
    own, fp = letters(texts)
    if not own or len(d["chars"]) != len(texts):
        return None
    data, ends, last, k = [], [], 0, 0
    for li, row in enumerate(d["chars"]):
        n = 0
        while k + n < len(own) and own[k + n][0] == li:
            n += 1
        if not n:
            continue                         # строка без букв
        for j, (_, i) in enumerate(own[k:k + n]):
            t = row[i] if row else round(d["times"][li] * 100) if j == 0 else None
            if t is None:
                data.append("__")            # 4095: времени нет
                continue
            step = max(int(t) - last, 0)
            last += step
            data.append(_two(4094) * (step // 4094) + _two(step % 4094))
        ends.append(_two(n) + _two(min(max(int(row[-1]) - last, 0) if row else 0, 4093)))
        k += n
    return fp, "".join(data), len(own), "".join(ends)


def _nums(s: str) -> list[int]:
    return [NUM[s[i]] * 64 + NUM[s[i + 1]] for i in range(0, len(s), 2)]


def _int(x, a, b) -> bool:
    return type(x) is int and a <= x <= b


def _hex(x, n) -> bool:
    return isinstance(x, str) and len(x) == n and all(c in "0123456789abcdef" for c in x)


def _sung(t, ends) -> bool:
    """Похоже на пение, а не на набор чисел? Те же мерки, что sung() в check.js на сервере."""
    gaps, k = [], 0
    for c, _ in ends:
        row = [x for x in t[k:k + c] if x >= 0]
        gaps += [b - a for a, b in zip(row, row[1:])]
        k += c
    n = len(gaps)
    more = lambda v: sum(g > v for g in gaps)
    return len(t) >= 4 * len(ends) and gaps.count(0) * 2 <= n and more(40) * 2 <= n and more(100) * 5 <= n + 10 and more(500) * 30 <= n + 60


def check(r) -> tuple[list[int], list[tuple[int, int]]] | None:
    """Запись с сервера → (сотые каждой буквы или −1, [(букв, конец)]) или None. Те же правила, что и на сервере: ему не верим."""
    if not isinstance(r, dict) or not _hex(r.get("fp"), 64) or not _hex(r.get("id"), 24) or r.get("model") not in MODEL.values():
        return None
    n, data, ends = r.get("n"), r.get("data"), r.get("ends")
    if not _int(r.get("dur"), 200, 36000) or not _int(n, 30, 8000) or not _int(r.get("q"), 0, 100):
        return None
    if not isinstance(data, str) or not isinstance(ends, str) or len(data) % 2 or not 2 * n <= len(data) <= 2 * n + 400:
        return None
    if len(ends) % 4 or len(ends) > 6000 or not set(data) <= NUM.keys() or not set(ends) <= NUM.keys():
        return None
    t, now, more = [], 0, False
    for v in _nums(data):
        if v == 4095:
            if more:
                return None
            t.append(-1)
        else:
            now += v
            more = v == 4094
            if not more:
                t.append(now)
    e = _nums(ends)
    e = list(zip(e[::2], e[1::2]))
    known = [x for x in t if x >= 0]
    if more or len(t) != n or sum(c for c, _ in e) != n or any(c < 1 or x > 4093 for c, x in e):
        return None
    if len(known) * 2 < n or known[-1] > r["dur"] * 10 + 200 or (known[-1] - known[0]) * 40 < len(known) * 100:
        return None
    return (t, e) if _sung(t, e) else None


def unpack(texts, r: dict, ref, dur: float) -> dict | None:
    """Запись → разбор для align.save или None, если к этой песне не подходит."""
    own, fp = letters(texts)
    if not isinstance(r, dict) or r.get("fp") != fp or r.get("n") != len(own):
        return None
    got = check(r)
    if not got or abs(r["dur"] / 10 - dur) > 1.05:
        return None
    t, ends = got
    stop, k = {}, 0
    for c, x in ends:                        # строки у того человека могли быть разбиты иначе
        k += c
        if t[k - 1] >= 0:
            stop[k - 1] = t[k - 1] + x
    rows, start, full, k = [], [], [], 0
    for li, line in enumerate(texts):
        at = {}
        a = k
        while k < len(own) and own[k][0] == li:
            if t[k] >= 0:
                at[own[k][1]] = t[k] / 100
            k += 1
        full.append(k > a and len(at) * 2 >= k - a)
        start.append(min(at.values()) if at else np.nan)
        end = stop.get(k - 1)
        if end is None and at:               # строка кончилась посреди чужой: до следующей буквы, но не дольше полсекунды
            end = min(max(at.values()) * 100 + 50, t[k] if k < len(t) and t[k] >= 0 else 1e9)
        rows.append((at, (end or 0) / 100))
    start = np.array(start)
    ok = ~np.isnan(start)
    if ok.sum() < 3:
        return None
    start = np.interp(np.arange(len(texts)), np.flatnonzero(ok), start[ok])
    chars = []
    for (at, end), line, s in zip(rows, texts, start):
        cur, row = float(s), []
        for i in range(len(line)):
            cur = at.get(i, cur)
            row.append(cur)
        chars.append(row + [max(end, cur)])
    res = align.decide(texts, ref, (start, chars, np.full(len(texts), r["q"] / 100)), strict=True)
    if res["verdict"] == "low" or res["verdict"] != "keep" and abs(r["dur"] / 10 - dur) > 0.55:
        return None
    res["chars"] = [c if f else [] for c, f in zip(res["chars"], full)]
    return {**res, "srv": r["id"], "fp": fp}


# ---------------- разговор с сервером ----------------
def _work(path: str, raw: bytes, bits: int) -> str:
    """Секунда счёта на каждую отправку: человеку незаметно, а заваливать сервер мусором дорого."""
    head = f"{int(time.time()) // 3600:06d}."
    base = hashlib.sha256(f"nota1\n{path}\n{head}".encode())
    tail = f"\n{hashlib.sha256(raw).hexdigest()}".encode()
    k = secrets.randbits(32)
    while True:
        h = base.copy()
        h.update(b"%x" % k + tail)
        if int.from_bytes(h.digest()[:4], "big") >> (32 - bits) == 0:
            return head + f"{k:x}"
        k += 1
        if not k % 1024:
            time.sleep(0.0005)               # окно не должно дёргаться


def _post(path: str, o: dict) -> int:
    """Код ответа; 0 — сети нет."""
    raw = json.dumps(o, separators=(",", ":")).encode()
    try:
        return net.ask(SERVER + path, raw, {"User-Agent": UA, "Content-Type": "application/json", "x-nota-work": _work(path, raw, WORK_BITS)})[0]
    except OSError:
        return 0


def take(uid: str, texts, ref, dur: float, better=False) -> bool:
    """Есть ли готовый разбор этой песни. Да — сохранён рядом со своими, дальше всё как обычно."""
    if not SERVER or len(texts) < 3 or not 20 <= dur <= 3600:
        return False
    own, fp = letters(texts)
    if not 30 <= len(own) <= 8000:
        return False
    have = align.load(uid, texts, ref)
    own_ok = bool(have and have["verdict"] != "low")            # обычный уже есть: чужой на его место не ставим, нужен только точнее
    if own_ok and not better:
        return False
    with _lock:
        d = _read()
    if time.time() - _num(d["asked"].get(fp)) < ASK_AGAIN:
        return False
    try:
        code, raw = net.ask(f"{SERVER}/v1/look/{fp[:4]}", None, {"User-Agent": UA}, limit=2_000_000, timeout=6)
    except OSError:                                             # сети нет
        return False
    if code != 200:
        return False
    try:
        o = json.loads(raw)
        rows = [r for r in o["rows"][:64] if isinstance(r, dict) and r.get("fp") == fp and r.get("id") not in d["no"]]
    except (ValueError, TypeError, KeyError, RecursionError):
        return False
    if better:
        rows.sort(key=lambda r: r.get("model") != "w2v1")      # «Точнее» включено — его разборы первыми
    if own_ok:
        rows = [r for r in rows if r.get("model") == "w2v1"]
    for r in rows:
        if res := unpack(texts, r, ref, dur):
            align.save(uid, texts, ref, res, better=better and r["model"] == "w2v1")
            return True
    with _state() as d:
        now = time.time()
        d["asked"] = {k: v for k, v in d["asked"].items() if now - _num(v) < ASK_AGAIN}
        d["asked"][fp] = now
    return False


def _num(x) -> float:
    return x if type(x) in (int, float) else 0


def taken(uid: str, texts, ref, better=False) -> dict | None:
    """Разбор этой песни, если он пришёл с сервера."""
    d = _shown(uid, texts, ref, better)[0]
    return d if d and d.get("srv") else None


def _shown(uid: str, texts, ref, better) -> tuple[dict | None, bool]:
    """(разбор, который нота показывает, точнее ли он)"""
    for b in (True, False) if better else (False,):
        d = align.load(uid, texts, ref, b)
        if d and d["verdict"] != "low":
            return d, b
    return None, False


def wrong(uid: str, texts, ref, better=False) -> bool:
    """«Время неверное»: чужой разбор выбросить, больше не брать, серверу пожаловаться."""
    d = taken(uid, texts, ref, better)
    if not d:
        return False
    with _state() as st:
        st["no"] = (st["no"] + [d["srv"]])[-2000:]
        st["asked"][d["fp"]] = 0
        st["queue"].append({"to": "/v1/bad", "body": {"fp": d["fp"], "id": d["srv"], "key": _key(st["secret"], d["fp"])}, "at": time.time(), "try": 0})
    for b in (False, True):
        x = align.load(uid, texts, ref, b)
        if x and x.get("srv") == d["srv"]:
            align._file(uid, b).unlink(missing_ok=True)
    return True


def give(uid: str, texts, ref, dur: float, soon=False, dry=False) -> str:
    """Свой готовый разбор (точнее, если есть) — в очередь на отправку. → что отдаём или "".
    soon — старые разом: их время ничего не выдаёт; dry — только посмотреть, есть ли что отдать."""
    d, better = _shown(uid, texts, ref, True)
    if not SERVER or not d or d.get("srv") or not 20 <= dur <= 3600:
        return ""
    p = pack(texts, d)
    if not p:
        return ""
    fp, data, n, ends = p
    body = {"fp": fp, "dur": round(dur * 10), "n": n, "data": data, "ends": ends, "q": min(max(round(d["q"] * 100), 0), 100), "model": MODEL[better]}
    if not check({**body, "id": "0" * 24}) or len(data) + len(ends) > 31000:
        return ""
    tag = f"{fp}:{MODEL[better]}"
    same = {tag, f"{fp}:{MODEL[True]}"}                         # точнее уже отдан — обычный на его место не нужен
    with _lock:
        st = _read()
    if same & (st["sent"].keys() | {q.get("tag") for q in st["queue"] if isinstance(q, dict) and isinstance(q.get("tag"), str)}):
        return ""
    if dry:
        return tag
    with _state() as st:
        st["queue"] = [q for q in st["queue"] if not (isinstance(q, dict) and q.get("tag") == f"{fp}:{MODEL[False]}" and not _num(q.get("try")))]
        body["key"] = _key(st["secret"], fp)
        at = time.time() + (0 if soon else random.uniform(*WAIT))
        st["queue"].append({"to": "/v1/put", "tag": tag, "body": body, "at": at, "try": 0})
    return tag


def forget_queue():
    """«Делиться» выключили: что ещё не ушло — уже не уйдёт."""
    with _state() as d:
        d["queue"] = [q for q in d["queue"] if isinstance(q, dict) and q.get("to") != "/v1/put"]


def wipe():
    """Удалить с сервера всё, чем делился. И то, что могло дойти, хотя ответа не было."""
    with _state() as d:
        half = {q["tag"].split(":")[0] for q in d["queue"] if isinstance(q, dict) and isinstance(q.get("tag"), str) and _num(q.get("try"))}
        d["wipe"] = sorted({k.split(":")[0] for k in d["sent"]} | {x for x in d["wipe"] + sorted(half) if _hex(x, 64)})
    forget_queue()


def counts() -> tuple[int, int, int]:
    """(отправлено, ждёт отправки, ждёт удаления)"""
    with _lock:
        d = _read()
    return len(d["sent"]), sum(isinstance(q, dict) and q.get("to") == "/v1/put" for q in d["queue"]), len(d["wipe"])


def step(giving: bool) -> float:
    """Одно дело из очереди. → через сколько секунд звать снова; 0 — очередь пуста."""
    if not SERVER:
        return 0
    now = time.time()
    with _lock:
        d = _read()
    if d["wipe"]:
        fp = d["wipe"][0]
        code = _post("/v1/del", {"fp": fp, "key": _key(d["secret"], fp)}) if _hex(fp, 64) else 200
        if code != 200:
            return 1800 if code in (429, 503) else 600
        with _state() as d:
            d["wipe"] = [x for x in d["wipe"] if x != fp]
            d["sent"] = {k: v for k, v in d["sent"].items() if k.split(":")[0] != fp}
        return PAUSE
    q = [x for x in d["queue"] if isinstance(x, dict) and isinstance(x.get("body"), dict) and x.get("to") in ("/v1/put", "/v1/bad")]
    if not giving:
        q = [x for x in q if x["to"] == "/v1/bad"]
    if not q:
        return 0
    job = min(q, key=lambda x: _num(x.get("at")))
    wait = _num(job.get("at")) - now
    if wait > 0:
        return min(wait, 600)
    code = _post(job["to"], job["body"])
    with _state() as d:
        mine = [x for x in d["queue"] if x == job]
        rest = [x for x in d["queue"] if x != job]
        if code == 200:
            if job["to"] == "/v1/put" and mine:
                d["sent"][job["tag"]] = int(now)
            elif job["to"] == "/v1/put":     # пока отправляли, «Делиться» выключили — забрать назад
                d["wipe"].append(job["body"]["fp"])
        elif code in (429, 503):             # на сегодня хватит или закрыто: песня не виновата, просто позже
            if mine:
                rest.append({**job, "at": now + 1800 * random.uniform(1, 2)})
        elif code in (0, 403) or code >= 500:      # 403 — часы компьютера врут или Cloudflare занят: попробуем потом
            n = int(_num(job.get("try"))) + 1
            if n < 12 and mine:
                rest.append({**job, "try": n, "at": now + min(1800 * 2 ** n, 86400) * random.uniform(0.8, 1.2)})
        d["queue"] = rest
    return PAUSE if code == 200 else 1800 if code in (429, 503) else 60 if code else 600
