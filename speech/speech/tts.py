"""Text to speech: one interface, two voices.

    MacSayVoice   macOS's built-in voices (Lekha for Hindi, Rishi for English/Hinglish). A STAND-IN for local
                  testing: free, offline, robotic, and it makes the whole clip before returning (no streaming).
    Maya2Voice    Maya 2 Native on an NVIDIA GPU (RunPod). Streams 80 ms frames as it generates.

    FakeVoice     silence, instantly: for tests and for running without any voice (TTS_BACKEND=fake).

All are adapters for the Voice port (ports.py): raw 16-bit PCM, mono, 24 kHz. So the app never knows (or cares)
which one spoke. Pick with TTS_BACKEND=say|maya2|fake (and MAYA2_URL, MAYA2_VOICE for maya2). TTS_SPEED=1.25 speeds any of them up.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from collections.abc import AsyncIterator

import httpx
import numpy as np
import soundfile as sf

from speech.ports import TTS_RATE, Voice
from speech.speed import FasterVoice

RATE = TTS_RATE  # Maya 2's native rate; the others are made to match it
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


class MacSayVoice:
    name = "macOS say (stand-in for Maya 2)"

    async def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        voice = "Lekha" if DEVANAGARI.search(text) or language == "hi" else "Rishi"
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            # Run `say` as a separate process WITHOUT blocking the server (others can be served meanwhile).
            proc = await asyncio.create_subprocess_exec(
                "say", "-v", voice, "--file-format=WAVE", f"--data-format=LEI16@{RATE}", "-o", f.name, text
            )
            if await asyncio.wait_for(proc.wait(), timeout=30) != 0:
                raise RuntimeError("say failed")
            audio, _ = sf.read(f.name, dtype="int16")
        yield np.ascontiguousarray(audio).tobytes()


class Maya2Voice:
    """Talks to Maya 2's own server (python -m maya3.server) through its OpenAI-style /v1/audio/speech."""

    # Nivedita (female) and Abhay (male): both "natural conversational style, trained on English and Hindi" (Maya 2
    # README). MAYA2_VOICE is the default; a /tts request may pick the other one. Same voice for both languages.
    def __init__(self, url: str, voice: str = "Nivedita", temperature: float | None = None):
        self.url = url.rstrip("/")
        self.voice = voice
        self.temperature = temperature  # None = Maya 2's own default (~0.9); higher = livelier, less steady
        self.name = f"Maya 2 Native ({voice})" + (f", temperature {temperature}" if temperature else "")
        self.http = httpx.AsyncClient(timeout=30.0)

    async def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        lang = "en" if language == "en" else "hi"  # Maya 2 has no "hinglish"; Hindi voices read Roman Hinglish
        body = {
            "input": text,
            "language": lang,
            "voice": voice or self.voice,
            "response_format": "pcm",
            "normalize": True,
        }
        if self.temperature:
            body["temperature"] = self.temperature
        async with self.http.stream("POST", f"{self.url}/v1/audio/speech", json=body) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                if chunk:
                    yield chunk


class FakeVoice:
    name = "fake (silence)"

    async def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        yield b"\x00\x00" * (RATE // 10)  # 100 ms of silence per sentence


def _maya2() -> Maya2Voice:
    temperature = os.environ.get("MAYA2_TEMPERATURE")
    return Maya2Voice(
        os.environ.get("MAYA2_URL", "http://localhost:8080"),
        os.environ.get("MAYA2_VOICE", "Nivedita"),
        float(temperature) if temperature else None,
    )


# The adapter table: TTS_BACKEND picks one. Add a voice model here (and nowhere else in the service).
VOICES = {"maya2": _maya2, "say": MacSayVoice, "fake": FakeVoice}


def make_voice() -> Voice:
    backend = os.environ.get("TTS_BACKEND", "say")
    if backend not in VOICES:
        raise ValueError(f"TTS_BACKEND={backend!r}: choose one of {sorted(VOICES)}")
    voice = VOICES[backend]()
    speed = float(os.environ.get("TTS_SPEED") or 1)
    return FasterVoice(voice, speed) if speed != 1 else voice  # TTS_SPEED=1.25: same voice, 25% quicker
