"""Время слов по голосу у всех, у кого нет tools/: песня → голос (Demucs) → буквы (MMS_FA) → align.py. Всё на процессоре.

Запускает плеер питоном скачанного ИИ (earsetup.py), тут нет ни Qt, ни mutagen. Задание — JSON на вход:
{"uid", "path", "start", "end", "texts": [строки], "ref": [время строк с сайта] или null}.
Разбор ложится в align.CACHE. Код выхода 3 — открыта игра или мало свободной памяти, считать не стали.
    python ear.py --check   — всё ли скачано и работает
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
W, C, STEP = 480000, 32000, 320         # куски по 30 с, запас 2 с по краям, буквы каждые 20 мс (16 кГц)


def model():
    import torchaudio
    return torchaudio.pipelines.MMS_FA.get_model(with_star=False, dl_kwargs={"model_dir": os.environ["NOTA_EAR_MODEL"]}).eval()


def voice(path, start, end):
    """Голос песни, 16 кГц."""
    import torch
    import torchaudio.functional as F
    from nota.separate import load, separate
    return F.resample(torch.from_numpy(separate(load(path, start, end))["vocals"].copy()), 44100, 16000)


def letters(y):
    """Голос → вероятности букв."""
    import numpy as np
    import torch
    m, n, out = model(), len(y), []
    with torch.inference_mode():
        for s in range(0, n, W):
            if n - s < 800:
                break
            a = max(0, s - C)
            x = y[a:min(n, s + W + C)]
            if x.abs().max() > 0:
                x = x / (x.std() + 1e-6) * 0.1
            e = torch.log_softmax(m(x[None])[0], -1)[0].numpy()
            i = (s - a) // STEP
            out.append(e[i:i + min(W, n - s) // STEP])
    return np.concatenate(out)


def one(job):
    from nota import align as A
    y = voice(job["path"], job["start"], job["end"])
    A.save(job["uid"], job["texts"], job["ref"], A.decide(job["texts"], job["ref"], A.align(job["texts"], letters(y))))


def check():
    """Полсекунды тишины через обе модели: битое скачивание видно сразу, а не на песне."""
    import numpy as np
    import torch
    from nota.separate import separate
    y = separate(np.random.default_rng(0).normal(0, 0.01, (2, 44100)).astype(np.float32))["vocals"]
    assert len(y) == 44100 and letters(torch.zeros(16000)).shape[1] == 28


if __name__ == "__main__":
    os.nice(19)
    if sys.argv[1:] == ["--check"]:
        check()
    else:
        from nota import gamecheck
        from nota.earsetup import enough_ram
        if gamecheck.running() or not enough_ram():
            sys.exit(3)
        one(json.load(sys.stdin))
