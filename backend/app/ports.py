"""Ports: the fixed shapes the app talks to. The call flow, the agent and the rules only ever use these.

                 ┌──────── core: call flow · agent loop · safety rules · tools ────────┐
                 └────┬─────────────────┬──────────────────┬──────────────────────────┘
                     Ears              Voice              Brain
                      │                 │                  │
   adapters ─►  service | fake    service | fake    llm (any model) | keyword
   chosen by    STT_PROVIDER      TTS_PROVIDER      RESCUE_BRAIN + RESCUE_MODEL      (all in .env)

"service" = our own speech service (speech/ folder, on the GPU). It has adapters of its own, for the model it runs
(STT_BACKEND, TTS_BACKEND: see speech/speech/ports.py). So there are two places to swap:
  - a hosted speech company instead of our GPU (Sarvam, Deepgram, ...): a new adapter here, in app/adapters.py
  - another model on our GPU: a new adapter in the speech service; the app does not change at all
A new language model is usually just RESCUE_MODEL (any OpenRouter model), or LLM_BASE_URL for any other server
that speaks the same API (a self-hosted vLLM, for example).

Every adapter must pass the same tests (tests/test_adapters.py) and then the eval, so a swap is measured, not hoped.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from app.rescue.agent import Brain

__all__ = ["Brain", "Ears", "Speech", "Voice"]


class Ears(Protocol):
    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict[str, Any]:
        """Raw 16-bit mono PCM at 16 kHz (a live call) → {"text", "ms", ...}. language: "Hindi" (Hindi + English
        mixed, the default) or "English" (US voices: English only, no Devanagari)."""
        ...

    async def stt_file(self, audio: bytes, language: str = "Hindi") -> dict[str, Any]:
        """A whole audio file (WAV from the browser's push-to-talk) → {"text", "ms", ...}."""
        ...


class Voice(Protocol):
    def tts(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        """One sentence → 16-bit mono PCM at 24 kHz, chunk by chunk as it is made. language: hi|hinglish|en.
        voice: the speaker's name (Nivedita | Abhay); None = the service's default."""
        ...


class Speech(Ears, Voice, Protocol):
    """What a live call needs: ears and a voice, plus a health check and a clean shutdown."""

    async def health(self, timeout: float = 5.0) -> dict[str, Any]:
        """{"ok": True, "stt": ..., "tts": ..., "device": ...}. Raises if the speech side is unreachable.

        timeout: how long to wait. Long (WAKE_S) to wake a sleeping GPU on Modal, short just to ask."""
        ...

    async def aclose(self) -> None: ...
