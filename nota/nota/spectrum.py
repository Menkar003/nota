"""Спектр: трек заранее раскладывается в звук (ffmpeg), анализ идёт по текущей позиции mpv.

Так не нужно записывать звук системы (нет значка «запись» в GNOME),
спектр точно совпадает с тем, что играет, и пауза/перемотка работают сами.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

import numpy as np

from .win import IDLE, LOW

RATE = 22050
WIN = 2048


class Spectrum:
    def __init__(self):
        self.pcm: np.ndarray | None = None
        self.path: str | None = None
        self._lock = threading.Lock()
        self._gen = 0
        self.levels = np.zeros(0)
        self.offset = 0.0
        self._window = np.hanning(WIN).astype(np.float32)
        self._edges_for = 0
        self._edges = None
        self._peak = 1e-3

    def load(self, path: str, start: float = 0.0, end: float = 0.0, done=None, part=None):
        """Раскладывает трек в фоне (низкий приоритет), старый результат сразу забывается.
        start/end — кусок большого файла (песня из .cue).
        done(pcm) — позвать (в фоновом потоке), когда звук готов; part(pcm) — и по дороге, раз в полсекунды (песня ещё качается)."""
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.pcm = None
            self.path = path
            self.offset = start
        threading.Thread(target=self._decode, args=(path, gen, start, end, done, part), daemon=True).start()

    def clear(self):
        """Файла ещё нет: старый звук забыть."""
        with self._lock:
            self._gen += 1
            self.pcm = None

    def _decode(self, path, gen, start=0.0, end=0.0, done=None, part=None):
        cut = (["-ss", f"{start:.3f}"] if start else []) + (["-t", f"{end - start:.3f}"] if end else [])
        try:
            p = subprocess.Popen(
                [*LOW, "ffmpeg", "-v", "error", "-nostdin", *cut, "-i", path,
                 "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=IDLE)
        except OSError:
            return
        pcm, n, odd, told = np.zeros(RATE * 240, np.int16), 0, b"", time.monotonic()
        with p:
            while data := p.stdout.read1(1 << 17):
                if gen != self._gen:                 # уже другая песня
                    p.kill()
                    return
                data = odd + data
                odd = data[len(data) & ~1:]
                new = np.frombuffer(data[:len(data) & ~1], np.int16)
                if n + len(new) > len(pcm):
                    pcm = np.concatenate([pcm, np.zeros(max(len(pcm), len(new)), np.int16)])
                pcm[n:n + len(new)] = new
                n += len(new)
                if part and time.monotonic() - told > 0.5:
                    self._put(gen, pcm[:n])
                    part(pcm[:n])
                    told = time.monotonic()
        self._put(gen, pcm[:n].copy())
        if done is not None:
            done(pcm[:n])

    def _put(self, gen, pcm):
        with self._lock:
            if gen == self._gen:
                self.pcm = pcm

    def _band_edges(self, n):
        if self._edges_for != n:
            freqs = np.geomspace(45, 10000, n + 1)
            idx = np.clip((freqs / (RATE / 2) * (WIN // 2)).astype(int), 1, WIN // 2)
            for i in range(1, len(idx)):  # у каждой полосы хотя бы одна частота
                idx[i] = max(idx[i], idx[i - 1] + 1)
            self._edges = np.minimum(idx, WIN // 2)
            self._edges_for = n
            self.levels = np.zeros(n)
        return self._edges

    def update(self, pos: float, n: int, playing: bool) -> np.ndarray:
        """Возвращает n уровней 0..1 для позиции pos (с плавным спадом)."""
        edges = self._band_edges(n)
        pcm = self.pcm
        target = np.zeros(n)
        if playing and pcm is not None and WIN < len(pcm) > (pos - self.offset - 1) * RATE:         # дальше ещё не скачано
            i = int((pos - self.offset) * RATE)
            i = min(max(i, 0), len(pcm) - WIN)
            chunk = pcm[i:i + WIN].astype(np.float32) / 32768.0
            mag = np.abs(np.fft.rfft(chunk * self._window))
            bands = np.array([mag[edges[k]:edges[k + 1]].max() if edges[k + 1] > edges[k] else 0
                              for k in range(n)])
            bands *= np.linspace(1.0, 3.0, n)  # высокие частоты слабее — подтягиваем
            db = 20 * np.log10(bands + 1e-6)
            target = np.clip((db + 10) / 50, 0, 1)
        # быстро вверх, медленно вниз
        up = target > self.levels
        self.levels = np.where(up, self.levels * 0.3 + target * 0.7, self.levels * 0.82 + target * 0.18)
        return self.levels
