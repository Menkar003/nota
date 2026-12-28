"""Разбор песни на инструменты (запускается отдельным Python 3.12 из .sep, где стоят torch + demucs).

    .sep/bin/python nota/separate.py <аудио> <выход.json> [начало_с] [конец_с]
    .sep/bin/python nota/separate.py --batch <список.jsonl>   (строки: {"src","dst","start","end"})

1. Demucs (модель htdemucs_6s) делит запись на дорожки: барабаны, бас, гитара, вокал, пианино, прочее.
2. Барабаны: удары бочки / малого / тарелок по энергии в своих частотах.
3. Бас и гитара: основная нота во времени (pYIN) → список нот (начало, конец, midi).
4. Громкость каждой дорожки 20 раз в секунду (колонки, нотные блоки) и доля дорожки в песне
   (по ней видно электронику: гитары почти нет, «прочее»/пианино много).
Звук дорожек не сохраняется — только этот маленький json.
"""
import base64
import json
import os
import subprocess
import sys
import time

import numpy as np

SR = 22050


def load(path, start=0.0, end=0.0, sr=44100):
    cut = (["-ss", f"{start:.3f}"] if start else []) + (["-t", f"{end - start:.3f}"] if end else [])
    def dec(fmt=()):
        return subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *cut, *fmt, "-i", path, "-vn", "-ac", "2",
                               "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    try:
        raw = dec()
    except subprocess.CalledProcessError:
        if not path.lower().endswith(".mp3"):
            raise
        raw = dec(("-f", "mp3"))    # «mp3», внутри которого RIFF/WAV с ID3 впереди: ffmpeg иначе не открывает
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T.copy()


VERSION = 2
ENV_HZ = 20
_model = None


def separate(wav):
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    global _model
    if _model is None:
        _model = get_model("htdemucs_6s")
        _model.eval()
    model = _model
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    x = torch.from_numpy(wav)[None]
    ref = x.mean(1)
    x = (x - ref.mean()) / (ref.std() + 1e-8)
    # половинная точность на видеокарте: на ~30 % быстрее, для громкости и нот разницы не видно
    with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16, enabled=dev == "cuda"):
        # трек целиком держим в ОЗУ, на карту идут только куски: длинные (30+ мин) не влезали в 8 ГБ
        out = apply_model(model, x, device=dev, split=True, overlap=0.1, progress=False)[0].float().cpu()
    out = out * (ref.std() + 1e-8) + ref.mean()
    return {name: out[i].mean(0).cpu().numpy() for i, name in enumerate(model.sources)}


def drums(y):
    """Удары: бочка (<150 Гц), малый (150–2500 Гц, с шумом), тарелки (>5 кГц)."""
    import librosa
    y = librosa.resample(y, orig_sr=44100, target_sr=SR)
    hop = 256
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop))
    f = librosa.fft_frequencies(sr=SR, n_fft=1024)
    res = {}
    for name, lo, hi in (("kick", 30, 150), ("snare", 150, 2500), ("hat", 5000, 11000)):
        band = S[(f >= lo) & (f < hi)].sum(0)
        env = np.maximum(np.diff(band, prepend=band[0]), 0)
        env = env / (np.percentile(env, 99) + 1e-9)
        on = librosa.onset.onset_detect(onset_envelope=env, sr=SR, hop_length=hop, units="time",
                                        backtrack=False, delta=0.12, wait=3)
        # сила удара — для яркости вспышки
        frames = librosa.time_to_frames(on, sr=SR, hop_length=hop)
        vel = [float(min(env[max(fr - 1, 0):fr + 2].max(), 1.5)) for fr in frames]
        res[name] = [[round(float(t), 3), round(v, 2)] for t, v in zip(on, vel) if v > 0.15]
    return res


def notes(y, fmin, fmax, min_len=0.07, sr=16000):
    """Основная нота во времени → [[начало, конец, midi], …]."""
    import librosa
    y = librosa.resample(y, orig_sr=44100, target_sr=sr)
    hop = sr // 50  # 20 мс
    if np.abs(y).max() < 1e-3:
        return []
    f0, voiced, prob = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=sr, frame_length=sr // 8, hop_length=hop)
    rms = librosa.feature.rms(y=y, frame_length=sr // 8, hop_length=hop)[0]
    quiet = rms < max(np.percentile(rms, 30), 1e-4)
    midi = np.where(voiced & ~quiet, np.round(librosa.hz_to_midi(np.nan_to_num(f0, nan=1.0))), -1)
    # новые атаки внутри одной ноты (повторы того же лада) — по всплескам громкости
    onset = librosa.onset.onset_detect(y=y, sr=sr, hop_length=hop, units="frames", delta=0.2)
    onset = set(int(o) for o in onset)
    dt = hop / sr
    out, cur, t0 = [], -1, 0
    for i, m in enumerate(midi):
        if m != cur or (m >= 0 and i in onset and i - t0 > 3):
            if cur >= 0 and (i - t0) * dt >= min_len:
                out.append([round(t0 * dt, 3), round(i * dt, 3), int(cur)])
            cur, t0 = m, i
    if cur >= 0 and (len(midi) - t0) * dt >= min_len:
        out.append([round(t0 * dt, 3), round(len(midi) * dt, 3), int(cur)])
    return out


def envelope(y, sr=44100) -> tuple[str, float]:
    """Громкость 20 раз в секунду → байты 0…255 (base64) и средняя громкость дорожки."""
    hop = sr // ENV_HZ
    n = len(y) // hop
    if n == 0:
        return "", 0.0
    r = np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(1))
    rms = float(np.sqrt((y ** 2).mean()))
    top = float(np.percentile(r, 98)) + 1e-9
    q = np.clip(r / top * 255, 0, 255).astype(np.uint8)
    return base64.b64encode(q.tobytes()).decode(), rms


def stems_info(stems):
    env, rms = {}, {}
    for k, y in stems.items():
        env[k], rms[k] = envelope(y)
    tot = sum(rms.values()) + 1e-9
    share = {k: round(v / tot, 4) for k, v in rms.items()}
    return env, share


def analyze(stems, duration):
    """Всё, что можно посчитать по дорожкам (на процессоре)."""
    env, share = stems_info(stems)
    keys = stems["other"] + stems["piano"]
    return {
        "version": VERSION,
        "duration": duration,
        "share": share,
        "env": env,
        "drums": drums(stems["drums"]) if share["drums"] > 0.03 else {},
        "bass": notes(stems["bass"], 30, 400, sr=8000) if share["bass"] > 0.04 else [],
        "guitar": notes(stems["guitar"], 70, 1200) if share["guitar"] > 0.06 else [],
        # мелодия синтов/пианино — для нотных блоков и электроники
        "keys": notes(keys, 110, 1800) if share["other"] + share["piano"] > 0.12 else [],
    }


CHUNK = 10 * 60 * 44100   # длинные записи — кусками по 10 минут (иначе не хватит памяти)


def merge(parts):
    """Склеить разборы кусков в один (время — со сдвигом)."""
    out = {"version": VERSION, "duration": 0.0, "share": {}, "env": {}, "drums": {}, "bass": [], "guitar": [],
           "keys": []}
    env_b = {}
    total = sum(p["duration"] for p in parts) or 1.0
    off = 0.0
    for p in parts:
        for k, v in p["share"].items():
            out["share"][k] = out["share"].get(k, 0.0) + v * p["duration"] / total
        for k, v in p["env"].items():
            env_b[k] = env_b.get(k, b"") + base64.b64decode(v)
        for k, v in p["drums"].items():
            out["drums"].setdefault(k, []).extend([[round(t + off, 3), vel] for t, vel in v])
        for k in ("bass", "guitar", "keys"):
            out[k].extend([[round(a + off, 3), round(b + off, 3), m] for a, b, m in p[k]])
        off += p["duration"]
    out["duration"] = off
    out["env"] = {k: base64.b64encode(v).decode() for k, v in env_b.items()}
    out["share"] = {k: round(v, 4) for k, v in out["share"].items()}
    return out


def analyze_wav(wav):
    """Разделить и разобрать в этом же процессе (длинные — кусками)."""
    parts = []
    for a in range(0, wav.shape[1], CHUNK):
        piece = wav[:, a:a + CHUNK]
        if piece.shape[1] < 44100 and parts:
            break
        parts.append(analyze(separate(piece), piece.shape[1] / 44100))
    return parts[0] if len(parts) == 1 else merge(parts)


def save(res, dst):
    with open(dst + ".tmp", "w") as f:
        json.dump(res, f, separators=(",", ":"))
    os.replace(dst + ".tmp", dst)


def _work(job_and_stems):
    job, stems, duration = job_and_stems
    try:
        save(analyze(stems, duration), job["dst"])
        return job["dst"], None
    except Exception as e:  # noqa
        return job["dst"], repr(e)


def batch(listfile):
    """Много песен подряд: модель грузится один раз, видеокарта делит следующую песню,
    пока NOTA_WORKERS процессов (по умолчанию 2) считают ноты предыдущих. Прогресс — строками в stdout.
    NOTA_REST=k — после каждой песни пауза k × (время её разбора): видеокарта занята ~1/(1+k) времени.
    Ноты считаются уже во время паузы. SIGTERM — новых песен не брать, начатые дописать и выйти."""
    import multiprocessing as mp
    import signal
    import threading
    from concurrent.futures import ThreadPoolExecutor
    stop = threading.Event()
    jobs = [json.loads(l) for l in open(listfile) if l.strip()]
    ctx = mp.get_context("spawn")
    workers = int(os.environ.get("NOTA_WORKERS", "2"))
    rest = float(os.environ.get("NOTA_REST", "0"))
    todo = []
    for i, job in enumerate(jobs):
        if os.path.exists(job["dst"]):
            print(json.dumps({"i": i, "skip": job["dst"]}), flush=True)
        else:
            todo.append((i, job))

    def read(job):
        return load(job["src"], job.get("start", 0.0), job.get("end", 0.0))

    with ctx.Pool(workers) as pool, ThreadPoolExecutor(1) as reader:
        signal.signal(signal.SIGTERM, lambda *a: stop.set())   # после создания помощников: им обычный SIGTERM
        pending = []
        ahead = None    # следующая песня читается с диска, пока видеокарта занята этой
        for n, (i, job) in enumerate(todo):
            if stop.is_set():
                break
            fut = ahead or reader.submit(read, job)
            ahead = reader.submit(read, todo[n + 1][1]) if n + 1 < len(todo) else None
            nap = 0.0
            try:
                wav = fut.result()
                if wav.shape[1] < 44100:
                    raise ValueError("слишком короткий")
                if wav.shape[1] > CHUNK * 1.2:  # длинная запись — здесь же, кусками
                    save(analyze_wav(wav), job["dst"])
                    print(json.dumps({"i": i, "done": job["dst"]}), flush=True)
                    continue
                t0 = time.time()
                stems = separate(wav)
                nap = min(60.0, (time.time() - t0) * rest)  # отдых видеокарты = rest × время разбора
            except Exception as e:
                print(json.dumps({"i": i, "fail": job["dst"], "err": repr(e)[:300]}), flush=True)
                continue
            pending.append((i, pool.apply_async(_work, ((job, stems, wav.shape[1] / 44100),))))
            if nap:
                stop.wait(nap)
            # не копить дорожки в памяти: ждать, если впереди уже 3 песни
            while len(pending) > workers + 1 or (pending and pending[0][1].ready()):
                j, r = pending.pop(0)
                dst, err = r.get()
                print(json.dumps({"i": j, "done" if not err else "fail": dst, **({"err": err} if err else {})}),
                      flush=True)
        for j, r in pending:
            dst, err = r.get()
            print(json.dumps({"i": j, "done" if not err else "fail": dst, **({"err": err} if err else {})}),
                  flush=True)


def serve():
    """Постоянный разборщик для плеера: задания — строками JSON в stdin, ответы — в stdout.
    Модель загружена всё время, ноты считают 2 процесса, пока видеокарта делит следующую песню."""
    import multiprocessing as mp
    import queue
    import threading
    inbox: queue.Queue = queue.Queue()

    def reader():
        for line in sys.stdin:
            if line.strip():
                try:
                    inbox.put(json.loads(line))
                except Exception:
                    pass
        inbox.put(None)

    threading.Thread(target=reader, daemon=True).start()
    out_lock = threading.Lock()

    def say(d):
        with out_lock:
            print(json.dumps(d, ensure_ascii=False), flush=True)

    ctx = mp.get_context("spawn")
    with ctx.Pool(2) as pool:
        pending = []
        alive = True
        while alive or pending:
            # готовые — сразу ответить
            for item in [p for p in pending if p[1].ready()]:
                pending.remove(item)
                dst, err = item[1].get()
                say({"id": item[0], "done": dst} if not err else {"id": item[0], "fail": dst, "err": err})
            if not alive or len(pending) > 2:
                time.sleep(0.05)
                continue
            try:
                job = inbox.get(timeout=0.05)
            except queue.Empty:
                continue
            if job is None:
                alive = False
                continue
            try:
                wav = load(job["src"], job.get("start", 0.0), job.get("end", 0.0))
                if wav.shape[1] < 44100:
                    raise ValueError("слишком короткий")
                if wav.shape[1] > CHUNK * 1.2:
                    save(analyze_wav(wav), job["dst"])
                    say({"id": job.get("id"), "done": job["dst"]})
                    continue
                stems = separate(wav)
            except Exception as e:
                say({"id": job.get("id"), "fail": job["dst"], "err": repr(e)[:300]})
                continue
            pending.append((job.get("id"), pool.apply_async(_work, ((job, stems, wav.shape[1] / 44100),))))


def main():
    if sys.argv[1] == "--serve":
        serve()
        return
    if sys.argv[1] == "--batch":
        batch(sys.argv[2])
        return
    src, dst = sys.argv[1], sys.argv[2]
    start = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    end = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    save(analyze_wav(load(src, start, end)), dst)


if __name__ == "__main__":
    main()
