"""Text to speech: one interface, two voices.

    MacSayVoice   macOS's built-in voices (Lekha for Hindi, Rishi for English/Hinglish). A STAND-IN for local
                  testing: free, offline, robotic, and it makes the whole clip before returning (no streaming).
    Maya2Voice    Maya 2 Native on an NVIDIA GPU (RunPod). Streams 80 ms frames as it generates.

Both produce the same thing: raw 16-bit PCM, mono, 24 kHz. So the app never knows (or cares) which one spoke.
Pick with TTS_BACKEND=say|maya2 (and MAYA2_URL for maya2).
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

RATE = 24_000  # Maya 2's native rate; the stand-in is made to match it
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


class MacSayVoice:
    name = "macOS say (stand-in for Maya 2)"

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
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

    # Nivedita: "natural conversational style, trained on English and Hindi" (Maya 2 README). Try Abhay (male),
    # or the all-language Ahana, with MAYA2_VOICE. Same voice for both languages, so the caller hears one person.
    def __init__(self, url: str, voice: str = "Nivedita"):
        self.url = url.rstrip("/")
        self.voice = voice
        self.name = f"Maya 2 Native ({voice})"
        self.http = httpx.AsyncClient(timeout=30.0)

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        lang = "en" if language == "en" else "hi"  # Maya 2 has no "hinglish"; Hindi voices read Roman Hinglish
        body = {
            "input": text,
            "language": lang,
            "voice": self.voice,
            "response_format": "pcm",
            "normalize": True,
        }
        async with self.http.stream("POST", f"{self.url}/v1/audio/speech", json=body) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                if chunk:
                    yield chunk


def make_voice() -> MacSayVoice | Maya2Voice:
    backend = os.environ.get("TTS_BACKEND", "say")
    if backend == "maya2":
        return Maya2Voice(
            os.environ.get("MAYA2_URL", "http://localhost:8080"), os.environ.get("MAYA2_VOICE", "Nivedita")
        )
    return MacSayVoice()
