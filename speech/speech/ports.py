"""Ports: the two shapes every speech model must fit. The server only ever talks to these.

    POST /stt ─► Ears.transcribe(audio) ─► Transcript        Ears:  MayaTranscriber | FakeEars      (STT_BACKEND)
    POST /tts ─► Voice.stream(text)     ─► PCM chunks        Voice: Maya2Voice | MacSayVoice | FakeVoice (TTS_BACKEND)

To add a model: write one class with these attributes and methods (an "adapter"), register it in the table at the
bottom of stt.py or tts.py, and pick it with the environment variable. Nothing else changes: not the server, not
the app. Then run the tests (tests/test_adapters.py) and the latency/eval scripts to compare it with the old one.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

import numpy as np

STT_RATE = 16_000  # Ears always receive 16 kHz mono float32
TTS_RATE = 24_000  # Voices always return 16-bit mono PCM at 24 kHz


@dataclass
class Transcript:
    text: str
    audio_s: float  # how long the speech was
    ms: float  # how long transcribing took
    device: str


class Ears(Protocol):
    name: str  # shown in /health, e.g. the model id
    device: str  # cuda | mps | cpu | none
    load_s: float
    warm_s: float

    def transcribe(self, audio: np.ndarray, style: str = "mixed", language: str = "Hindi") -> Transcript:
        """audio: float32 samples at 16 kHz, mono, at most 30 seconds. Blocking: the server runs it in a thread."""
        ...


class Voice(Protocol):
    name: str  # shown in /health and the X-Voice header

    def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        """One sentence in; 16-bit mono PCM at 24 kHz out, chunk by chunk as it is made. language: hi|hinglish|en.
        voice: a speaker name for this sentence (None = the adapter's default); adapters with one voice ignore it."""
        ...
