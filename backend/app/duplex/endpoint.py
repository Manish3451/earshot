"""Endpointing: watch a nonstop stream of microphone audio and decide when the customer starts and stops talking.

    frames in (16 kHz, 16-bit) ─► loud enough? ─► "speech_start" ... quiet for 700 ms ─► "speech_end" + the audio

This is an ENERGY detector: it measures loudness (RMS). Simple, fast, no model, but fooled by loud noise.
D2 swaps in Silero VAD (a small neural network) behind the same feed() interface.

Time here is counted in SAMPLES, not the wall clock: 16,000 samples = 1 second, whatever the network does.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

RATE = 16_000
CHUNK = 320  # 20 ms: the unit we judge "speech or not"


@dataclass
class Event:
    kind: str  # "speech_start" | "speech_end"
    audio: bytes = b""  # speech_end: the whole utterance (int16 PCM), including a little before the start
    speech_ms: float = 0.0


@dataclass
class EnergyEndpointer:
    silence_ms: int = 700  # this much quiet after speech = the turn is over (the biggest latency knob!)
    min_speech_ms: int = 200  # shorter blips (a cough, a click) are not speech
    preroll_ms: int = 300  # keep this much audio from just before speech_start, so the first syllable survives
    max_ms: int = 25_000  # the transcriber takes at most 30 s
    floor: float = 0.006  # never treat anything quieter than this as speech (RMS of float audio, 0..1)

    _pending: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int16))
    _pre: list[np.ndarray] = field(default_factory=list)
    _utt: list[np.ndarray] = field(default_factory=list)
    _noise: float = 0.0
    _chunks_seen: int = 0
    _speaking: bool = False
    _voiced: int = 0  # 20 ms chunks judged loud, in this utterance
    _quiet: int = 0  # 20 ms chunks of quiet since the last loud one

    @property
    def speaking(self) -> bool:
        return self._speaking

    def feed(self, pcm: bytes) -> list[Event]:
        """Give it any amount of audio; get back the events it caused (usually none)."""
        self._pending = np.concatenate([self._pending, np.frombuffer(pcm, np.int16)])
        events: list[Event] = []
        while len(self._pending) >= CHUNK:
            chunk, self._pending = self._pending[:CHUNK], self._pending[CHUNK:]
            event = self._judge(chunk)
            if event:
                events.append(event)
        return events

    def reset(self) -> None:
        self._utt, self._speaking, self._voiced, self._quiet = [], False, 0, 0

    def _judge(self, chunk: np.ndarray) -> Event | None:
        level = float(np.sqrt(np.mean((chunk.astype(np.float32) / 32768) ** 2)))
        self._chunks_seen += 1
        if self._chunks_seen <= 10:  # the first 200 ms: learn how loud the room is
            self._noise += level / 10
        loud = self._chunks_seen > 10 and level > max(self.floor, self._noise * 3)
        if not self._speaking:
            self._pre.append(chunk)
            if len(self._pre) > self.preroll_ms // 20:
                self._pre.pop(0)
            if not loud:
                return None
            self._speaking, self._utt, self._voiced, self._quiet = True, list(self._pre), 0, 0
            return Event("speech_start")
        self._utt.append(chunk)
        if loud:
            self._voiced += 1
            self._quiet = 0
        else:
            self._quiet += 1
        too_long = len(self._utt) * 20 >= self.max_ms
        if self._quiet * 20 < self.silence_ms and not too_long:
            return None
        speech_ms = self._voiced * 20
        audio = np.concatenate(self._utt).tobytes()
        self.reset()
        self._pre = []
        if speech_ms < self.min_speech_ms:
            return Event("speech_end", b"", speech_ms)  # a blip: the caller ignores empty audio
        return Event("speech_end", audio, speech_ms)
