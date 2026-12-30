"""Главное работает: нота находит музыку, ищет, играет, перематывает, переключает, открывает окно и закрывается без ошибок.

Без сети, звука и чужих файлов: музыку делает сама. python proverki/proverka.py [папка для временного]"""
import json, os, re, signal, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SONGS = [("Утро", "Проба"), ("Вечер", "Проба"), ("Night Drive", "Sample")]


def prepare(out: Path) -> dict:
    music = out / "music"
    music.mkdir(parents=True, exist_ok=True)
    for k, (title, artist) in enumerate(SONGS):
        f = music / f"{k}.ogg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine={300 + k * 60}:d=30", "-metadata", f"title={title}",
                        "-metadata", f"artist={artist}", "-metadata", "album=Альбом", "-metadata", f"track={k + 1}", str(f)], check=True)
        f.with_suffix(".lrc").write_text("[00:01.00]первая строка\n[00:03.00]вторая строка\n", encoding="utf-8")
    # альбом одним файлом: вторая песня начинается не с нуля и кончается раньше файла
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=500:d=720", str(music / "disk.flac")], check=True)
    (music / "disk.cue").write_text('PERFORMER "Диск"\nTITLE "Одним файлом"\nFILE "disk.flac" WAVE\n' + "".join(
        f'  TRACK {k + 1:02} AUDIO\n    TITLE "Часть {k + 1}"\n    INDEX 01 {m:02}:00:00\n' for k, m in enumerate((0, 4, 8))), encoding="utf-8")
    conf = out / "config" / "nota-ytm"
    conf.mkdir(parents=True, exist_ok=True)
    (conf / "config.json").write_text(json.dumps({"roots": [str(music)], "lyrics_online": False, "covers_online": False}), encoding="utf-8")
    (conf / "qt.json").write_text(json.dumps({"music": "files"}), encoding="utf-8")
    return dict(os.environ, NOTA_NAME="nota-ytm", NOTA_LANG="ru", NOTA_AO="null", PYTHONPATH=str(ROOT), PYTHONSAFEPATH="1", PYTHONUNBUFFERED="1", QT_FORCE_STDERR_LOGGING="1",
                **{f"XDG_{k.upper()}_HOME": str(out / k) for k in ("config", "cache", "state", "data")})


def inside():
    """Внутри ноты: музыка, поиск, игра."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QGuiApplication
    from nota.library import tame
    from nota.qt.backend import CoverProvider, Player
    from nota.qt.browse import Browser
    app = QGuiApplication(sys.argv[:1])
    p = Player([], CoverProvider())
    b = Browser(p)
    bad = []

    def ok(what, get, sec=20):
        end = time.monotonic() + sec
        while not (got := get()) and time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.02)
        print("ок    " if got else "ПЛОХО ", what, flush=True)
        if not got:
            bad.append(what)
        return got
    ok("нашла всю музыку", lambda: b._loaded and len(p.tracks) >= len(SONGS))
    for q, want in (("вечер", "Вечер"), ("night", "Night Drive")):
        ok(f"поиск «{q}»", lambda: [p.tracks[i].title for i in p.index.search(q)][:1] == [want])
    ok("чужого не находит", lambda: not p.index.search("щщщщщ"))
    files = [str(f) for f in sorted((Path(os.environ["XDG_CONFIG_HOME"]).parent / "music").glob("*.ogg"))]
    p.open_files(files)
    ok("играет", lambda: p.rel_pos() > 0.5)
    p.seek(15.0)
    ok("перемотка", lambda: 14.5 < p.rel_pos() < 20)
    p.next()
    ok("следующая песня с начала", lambda: 0.2 < p.rel_pos() < 10)
    cue = sorted((i for i, t in enumerate(p.tracks) if t.title.startswith("Часть")), key=lambda i: p.tracks[i].start)
    if ok("альбом из .cue разобран на песни", lambda: len(cue) == 3):          # старый mpv (до 0.38) не начинал песню не с нуля
        p.play_list(cue, 1)
        ok("песня из середины файла", lambda: p.order[p.opos] == cue[1] and 0.5 < p.rel_pos() < 10)
        p.seekTo(238.0)
        ok("в конце сама включилась следующая", lambda: p.order[p.opos] == cue[2] and 0.3 < p.rel_pos() < 10)
    ok("навешанные на буквы значки убираются", lambda: len(tame("a" + "\u0489\u0310" * 20)) < 10)
    p.close()
    print("ИТОГ:", bad or "чисто", flush=True)
    os._exit(bool(bad))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="nota-proverka-")).resolve()
    env, bad = prepare(out), []
    r = subprocess.run([sys.executable, __file__, "--inside"], env=env, timeout=180)
    if r.returncode:
        bad.append(f"внутри: код {r.returncode}")
    # как у поставивших через ustanovit.sh: с PYTHONSAFEPATH=1 загрузчик не находил flow.py и песни с YouTube не играли
    r = subprocess.run([sys.executable, "-u", str(ROOT / "nota/loader.py")], env={k: v for k, v in env.items() if k != "PYTHONPATH"},
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    print("ок    " if not r.returncode else "ПЛОХО ", "загрузчик запускается", r.stderr[-1500:])
    if r.returncode:
        bad.append("загрузчик")
    log = out / "okno.log"
    with open(log, "w") as f:
        w = subprocess.Popen([sys.executable, "-m", "nota.qt"], env=env, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
        time.sleep(float(os.environ.get("NOTA_SEC", 15)))
        alive = w.poll() is None
        if alive:
            w.send_signal(signal.SIGTERM)
        try:
            code = w.wait(30)
        except subprocess.TimeoutExpired:
            w.kill()
            code = "не закрылась за 30 с"
    text = "\n".join(x.read_text(errors="replace") for x in (log, *out.glob("state/*/log.txt")))
    errs = sorted(set(re.findall(r".*(?:\.qml:\d+.*(?:Error|Unable|not defined|Cannot)|Traceback|is not installed).*", text)))
    print("ок    " if alive and code == 0 else "ПЛОХО ", "окно открылось и закрылось, код", code)
    print("ок    " if not errs else "ПЛОХО ", "ошибок в окне:", len(errs), *errs[:10], sep="\n" if errs else " ")
    if not alive or code != 0 or errs:
        bad.append("окно")
        print(text[-6000:])
    print("ВСЁ ЧИСТО" if not bad else f"ПЛОХО: {bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    inside() if "--inside" in sys.argv else main()
