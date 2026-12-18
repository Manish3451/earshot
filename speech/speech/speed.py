"""Speak faster without sounding like a chipmunk: WSOLA time-stretch, applied to audio as it streams.

Playing audio 1.25x faster the naive way (fewer samples per second) also raises the pitch. WSOLA keeps the pitch:

    input   |──frame──|  skip ahead by Ha = Hs x speed  |──frame──|  ...      (Ha = 450 samples at 1.25x)
    output  |──frame──|  overlap by Hs  |──frame──|  ...                      (Hs = 360 samples, 15 ms)

It cuts the voice into short overlapping slices (30 ms), takes them from the input a bit further apart than it
lays them down in the output, and cross-fades them. Before each slice it slides the cut point by up to ±8 ms
to where the waveform best lines up with the previous slice ("waveform similarity"), so no clicks or warble.

Streaming: it needs only ~40 ms of audio before its first output, so the first sound is not delayed.
Paper: Verhelst & Roelands, "An overlap-add technique based on waveform similarity (WSOLA)…", ICASSP 1993.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import numpy as np

from speech.ports import TTS_RATE, Voice


class Stretcher:
    def __init__(self, speed: float, rate: int = TTS_RATE, frame_ms: int = 30, tol_ms: int = 8):
        self.n = int(rate * frame_ms / 1000) // 2 * 2  # slice length (even)
        self.hs = self.n // 2  # output hop: 50% overlap
        self.ha = self.hs * speed  # input hop: bigger when faster
        self.tol = int(rate * tol_ms / 1000)  # how far a cut may slide to line up
        self.win = np.hanning(self.n + 1)[: self.n]  # periodic Hann: overlapping halves sum to exactly 1
        self.buf = np.zeros(0)
        self.base = 0  # absolute sample index of buf[0] (old input is dropped as we go)
        self.k = 0  # slices made so far
        self.prev: int | None = None  # where the previous slice was cut from
        self.tail = np.zeros(self.hs)  # second half of the previous slice, waiting for its cross-fade
        self.odd = b""  # a lone byte if a chunk split a sample in two

    def _at(self, start: int, length: int) -> np.ndarray:
        return self.buf[start - self.base : start - self.base + length]

    def push(self, pcm: bytes) -> bytes:
        pcm = self.odd + pcm
        self.odd = pcm[len(pcm) // 2 * 2 :]
        x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float64)
        self.buf = np.concatenate([self.buf, x])
        out = []
        while True:
            nominal = round(self.k * self.ha)
            if self.prev is None:
                need, pos = nominal + self.n, nominal
            else:
                need = max(nominal + self.tol + self.n, self.prev + self.hs + self.n)
            if need > self.base + len(self.buf):
                break
            if self.prev is not None:  # slide the cut to where it best continues the previous slice
                natural = self._at(self.prev + self.hs, self.n)
                lo = max(nominal - self.tol, self.base)
                region = self._at(lo, nominal + self.tol + self.n - lo)
                pos = lo + int(np.argmax(np.correlate(region, natural, "valid")))
            piece = self._at(pos, self.n) * self.win
            out.append(self.tail + piece[: self.hs])
            self.tail = piece[self.hs :].copy()
            self.prev, self.k = pos, self.k + 1
            keep = min(round(self.k * self.ha) - self.tol, self.prev + self.hs)
            if keep > self.base:
                self.buf, self.base = self.buf[keep - self.base :], keep
        return _pcm(np.concatenate(out)) if out else b""

    def flush(self) -> bytes:
        return _pcm(self.tail)


def _pcm(x: np.ndarray) -> bytes:
    return np.clip(np.round(x), -32768, 32767).astype(np.int16).tobytes()


class FasterVoice:
    """Wraps any Voice adapter and speeds it up (TTS_SPEED=1.25). The voice itself never knows."""

    def __init__(self, voice: Voice, speed: float):
        self.voice, self.speed = voice, speed
        self.name = f"{voice.name}, {speed}x"

    async def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        s = Stretcher(self.speed)
        async for chunk in self.voice.stream(text, language, voice):
            if out := s.push(chunk):
                yield out
        yield s.flush()
