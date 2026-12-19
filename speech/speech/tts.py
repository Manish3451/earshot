"""Text to speech: one interface, several voice models.

    MacSayVoice   macOS's built-in voices (Lekha for Hindi, Rishi for English/Hinglish). A STAND-IN for local
                  testing: free, offline, robotic, and it makes the whole clip before returning (no streaming).
    Maya2Voice    Maya 2 Native on an NVIDIA GPU (RunPod). Streams 80 ms frames as it generates.
    KokoroVoice   Kokoro-82M (Apache-2.0): native US and UK English voices. Small enough for a CPU; one chunk per sentence.
    MixedVoice    a router: Kokoro voice names (af_heart, am_michael, ...) go to Kokoro, everything else to Maya 2.

    FakeVoice     silence, instantly: for tests and for running without any voice (TTS_BACKEND=fake).

All are adapters for the Voice port (ports.py): raw 16-bit PCM, mono, 24 kHz. So the app never knows (or cares)
which one spoke. Pick with TTS_BACKEND=say|maya2|kokoro|mixed|fake (and MAYA2_URL, MAYA2_VOICE for maya2). TTS_SPEED=1.25 speeds any of them up.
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


# The Kokoro voices we listened to and allow (Kokoro has more). First letter: a = American, b = British English;
# second: f = female, m = male. Each needs its language's pipeline (lang_code "a" or "b").
KOKORO_VOICES = {
    "af_heart": "Heart, US female",
    "af_bella": "Bella, US female",
    "am_michael": "Michael, US male",
    "am_fenrir": "Fenrir, US male",
    "bf_emma": "Emma, UK female",
    "bm_george": "George, UK male",
}


class KokoroVoice:
    """Kokoro-82M running in this process (CPU, CUDA or MPS). English only: Maya 2 keeps Hindi."""

    def __init__(self, voice: str = "af_heart", device: str | None = None):
        self.voice = voice
        self.device = device
        self.name = f"Kokoro-82M ({voice})"
        self._pipes: dict[str, object] = {}

    def warm(self) -> None:
        """Load both accents and every allowed voice now (start-up), so no caller waits for a first-use load."""
        for name in KOKORO_VOICES:
            for _ in self._pipe(name[0])("Hello.", voice=name):
                pass

    def _pipe(self, lang: str):
        if lang not in self._pipes:  # loaded on first use: ~0.3 GB of weights, a few seconds
            from kokoro import KPipeline

            self._pipes[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", device=self.device)
        return self._pipes[lang]

    async def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        name = voice or self.voice
        if name not in KOKORO_VOICES:
            raise ValueError(f"not a Kokoro voice: {name!r}")
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def work() -> None:  # the model blocks, so it runs in a thread and hands chunks back one by one
            try:
                for _, _, audio in self._pipe(name[0])(text, voice=name):
                    x = audio.numpy() if hasattr(audio, "numpy") else np.asarray(audio)
                    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()
                    loop.call_soon_threadsafe(queue.put_nowait, pcm)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        task = loop.run_in_executor(None, work)
        while (chunk := await queue.get()) is not None:
            yield chunk
        await task  # re-raises a model error here


class MixedVoice:
    """One service, two models: the requested voice name decides which one speaks."""

    def __init__(self, default: Voice, kokoro: KokoroVoice):
        self.default, self.kokoro = default, kokoro
        self.name = f"{default.name} + {kokoro.name.split(' (')[0]}"

    def warm(self) -> None:
        self.kokoro.warm()

    def stream(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        if voice in KOKORO_VOICES:
            return self.kokoro.stream(text, language, voice)
        return self.default.stream(text, language, voice)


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


def _kokoro() -> KokoroVoice:
    return KokoroVoice(os.environ.get("KOKORO_VOICE", "af_heart"), os.environ.get("KOKORO_DEVICE") or None)


# The adapter table: TTS_BACKEND picks one. Add a voice model here (and nowhere else in the service).
VOICES = {
    "maya2": _maya2,
    "kokoro": _kokoro,
    "mixed": lambda: MixedVoice(_sped(_maya2()), _kokoro()),  # production: Hindi by Maya 2, US/UK English by Kokoro
    "say": MacSayVoice,
    "fake": FakeVoice,
}


def _sped(voice: Voice) -> Voice:
    speed = float(os.environ.get("TTS_SPEED") or 1)
    return FasterVoice(voice, speed) if speed != 1 else voice  # TTS_SPEED=1.25: same voice, 25% quicker


def make_voice() -> Voice:
    backend = os.environ.get("TTS_BACKEND", "say")
    if backend not in VOICES:
        raise ValueError(f"TTS_BACKEND={backend!r}: choose one of {sorted(VOICES)}")
    voice = VOICES[backend]()
    # TTS_SPEED was tuned for Maya 2's pace; in "mixed" it applies to Maya 2 only, Kokoro keeps its natural pace.
    return voice if backend == "mixed" else _sped(voice)
