"""Speech adapters for the app (ports in app/ports.py; chosen in app/adapters.py).

SpeechClient   our speech service (speech/ folder), on your Mac (localhost:8100) or a RunPod GPU: only SPEECH_URL
               changes. Which models it runs is the service's own choice (STT_BACKEND, TTS_BACKEND).
FakeSpeech     no service at all: always hears the same words, speaks silence. For UI work without a GPU.
"""

from __future__ import annotations

import io
import re
import wave
from collections.abc import AsyncIterator
from typing import Any

import httpx


def to_wav(pcm: bytes, rate: int = 16_000) -> bytes:
    """Raw 16-bit mono PCM → a WAV file in memory (the transcriber wants a file)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


# Maya Transcribe often writes the Hindi full stop "।" as a Latin "l" or "|": "हाँ हो रही है बोलिए l". The stray
# letter hid the full stop from smart turn (turn.py), so finished sentences waited 0.4 s longer (pod call log).
_DANDA = re.compile(r"\s+[l|](?=\s|$)")  # not "I": a real word in Hinglish


def tidy(text: str) -> str:
    return re.sub(r"\s+", " ", _DANDA.sub("।", text)).strip()


class SpeechClient:
    def __init__(self, url: str, headers: dict[str, str] | None = None):
        self.url = url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=30.0, headers=headers or {})

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict[str, Any]:
        return await self.stt_file(to_wav(pcm16k), language)

    async def stt_file(self, audio: bytes, language: str = "Hindi") -> dict[str, Any]:
        # Maya Transcribe is steered by a prompt: "Hindi" + style mixed keeps English words in Latin letters (Hinglish);
        # "English" writes English only, for calls with a US voice.
        r = await self.http.post(f"{self.url}/stt", params={"style": "mixed", "language": language}, content=audio)
        r.raise_for_status()
        out = r.json()
        out["text"] = tidy(out.get("text") or "")
        return out

    async def health(self, timeout: float = 5.0) -> dict[str, Any]:
        # 5 s just to ask (the service may be far away); longer to wake a sleeping Modal GPU (it starts on this request)
        r = await self.http.get(f"{self.url}/health", timeout=timeout)
        r.raise_for_status()
        return {"ok": True, **r.json()}

    async def tts(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        body = {"text": text, "language": language} | ({"voice": voice} if voice else {})
        async with self.http.stream("POST", f"{self.url}/tts", json=body) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                if chunk:
                    yield chunk

    async def aclose(self) -> None:
        await self.http.aclose()


class FakeSpeech:
    """Hears the same words every time, answers with 100 ms of silence per sentence. STT_PROVIDER=fake."""

    def __init__(self, heard: str = "haan ji"):
        self.heard = heard

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict[str, Any]:
        return {"text": self.heard, "ms": 0.0, "audio_s": round(len(pcm16k) / 2 / 16_000, 2), "device": "none"}

    async def stt_file(self, audio: bytes, language: str = "Hindi") -> dict[str, Any]:
        return {"text": self.heard, "ms": 0.0, "device": "none"}

    async def tts(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        yield b"\x00\x00" * 2_400  # 100 ms at 24 kHz

    async def health(self, timeout: float = 5.0) -> dict[str, Any]:
        return {"ok": True, "stt": "fake (no model)", "tts": "fake (silence)", "device": "none"}

    async def aclose(self) -> None:
        return None
