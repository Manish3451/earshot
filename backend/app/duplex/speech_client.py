"""The app's side of the speech service: send an utterance, get text; send a sentence, get audio chunks.

The same client talks to the service on your Mac (localhost:8100) or on a RunPod GPU: only SPEECH_URL changes.
"""

from __future__ import annotations

import io
import wave
from collections.abc import AsyncIterator
from typing import Any, Protocol

import httpx


class Speech(Protocol):
    async def stt(self, pcm16k: bytes) -> dict[str, Any]: ...

    def tts(self, text: str, language: str) -> AsyncIterator[bytes]: ...


def to_wav(pcm: bytes, rate: int = 16_000) -> bytes:
    """Raw 16-bit mono PCM → a WAV file in memory (the transcriber wants a file)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class SpeechClient:
    def __init__(self, url: str, headers: dict[str, str] | None = None):
        self.url = url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=30.0, headers=headers or {})

    async def stt(self, pcm16k: bytes) -> dict[str, Any]:
        r = await self.http.post(f"{self.url}/stt", params={"style": "mixed"}, content=to_wav(pcm16k))
        r.raise_for_status()
        return r.json()

    async def tts(self, text: str, language: str) -> AsyncIterator[bytes]:
        async with self.http.stream("POST", f"{self.url}/tts", json={"text": text, "language": language}) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                if chunk:
                    yield chunk

    async def aclose(self) -> None:
        await self.http.aclose()
