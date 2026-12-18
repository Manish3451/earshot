"""Choosing adapters: .env names them, these factories build them. The ONLY place that knows which ones exist.

    make_speech(settings)       STT_PROVIDER, TTS_PROVIDER   service | fake   (ears and voice may differ)
    make_brain(settings, llm)   RESCUE_BRAIN                 keyword | llm | auto  (+ RESCUE_MODEL for the model)

Adding a speech provider: write a class with the methods in app/ports.py (look at SpeechClient and FakeSpeech in
app/duplex/speech_client.py), add it to SPEECH_PROVIDERS, add it to the contract test in tests/test_adapters.py.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from app.core.config import Settings
from app.core.llm import LLMClient
from app.duplex.speech_client import FakeSpeech, SpeechClient
from app.ports import Brain, Speech
from app.rescue.brains import KeywordBrain, LLMBrain

SPEECH_PROVIDERS: dict[str, Callable[[Settings], Speech]] = {
    "service": lambda s: SpeechClient(s.speech_url, s.speech_headers()),
    "fake": lambda s: FakeSpeech(),
}


class MixedSpeech:
    """Ears from one provider, voice from another (say Deepgram hearing + our Maya 2 voice)."""

    def __init__(self, ears: Speech, voice: Speech):
        self.ears, self.voice = ears, voice

    async def stt(self, pcm16k: bytes) -> dict[str, Any]:
        return await self.ears.stt(pcm16k)

    async def stt_file(self, audio: bytes) -> dict[str, Any]:
        return await self.ears.stt_file(audio)

    def tts(self, text: str, language: str) -> AsyncIterator[bytes]:
        return self.voice.tts(text, language)

    async def health(self, timeout: float = 5.0) -> dict[str, Any]:
        e, v = await self.ears.health(timeout), await self.voice.health(timeout)
        return {**e, "ok": bool(e.get("ok") and v.get("ok")), "tts": v.get("tts")}

    async def aclose(self) -> None:
        await self.ears.aclose()
        await self.voice.aclose()


def _provider(name: str, setting: str) -> Callable[[Settings], Speech]:
    if name not in SPEECH_PROVIDERS:  # a typo must fail at startup, not fall back to something else silently
        raise ValueError(f"{setting}={name!r}: choose one of {sorted(SPEECH_PROVIDERS)}")
    return SPEECH_PROVIDERS[name]


def make_speech(settings: Settings) -> Speech:
    ears_cls = _provider(settings.stt_provider, "STT_PROVIDER")
    voice_cls = _provider(settings.tts_provider, "TTS_PROVIDER")
    if settings.stt_provider == settings.tts_provider:
        return ears_cls(settings)  # one provider does both: one connection
    return MixedSpeech(ears_cls(settings), voice_cls(settings))


def make_brain(settings: Settings, llm: LLMClient) -> Brain:
    """Free keyword baseline unless RESCUE_BRAIN asks for the LLM (paid) AND a key exists."""
    if settings.rescue_brain not in ("keyword", "llm", "auto"):
        raise ValueError(f"RESCUE_BRAIN={settings.rescue_brain!r}: choose keyword, llm or auto")
    use_llm = settings.rescue_brain == "llm" or (settings.rescue_brain == "auto" and llm.configured)
    return LLMBrain(llm) if use_llm and llm.configured else KeywordBrain()
