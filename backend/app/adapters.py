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

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict[str, Any]:
        return await self.ears.stt(pcm16k, language)

    async def stt_file(self, audio: bytes, language: str = "Hindi") -> dict[str, Any]:
        return await self.ears.stt_file(audio, language)

    def tts(self, text: str, language: str, voice: str | None = None) -> AsyncIterator[bytes]:
        return self.voice.tts(text, language, voice)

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


# The models the page may pick per call (OpenRouter ids; prices from OpenRouter's model list, 2026-12-18, per million
# tokens in / out). A fixed list on the server, so a page can never run an expensive model; LLM_MAX_COST_USD caps
# the total either way. "tested" = scored on our scenarios (EVAL.md); the others are untested on Hindi calls.
MODEL_CHOICES: dict[str, dict[str, Any]] = {
    "deepseek/deepseek-v4.1-flash-1214": {"label": "DeepSeek V4.1 Flash", "price": "$0.03 / $0.46", "tested": True},
    "anthropic/claude-haiku-5.5": {"label": "Claude Haiku 5.5", "price": "$0.10 / $0.50", "tested": True},
    "openai/gpt-6-luna": {"label": "GPT-6 Luna", "price": "$0.10 / $0.50", "tested": False},
    "qwen/qwen4-35b-a3b": {"label": "Qwen4 35B-A3B", "price": "$0.06 / $0.36", "tested": False},
    "mistralai/mistral-5-flash": {"label": "Mistral 5 Flash", "price": "$0.08 / $0.24", "tested": False},
}
KEYWORD = "keyword"  # the free rule-follower, always on the list


def model_menu(default: Brain, llm: LLMClient) -> dict[str, Any]:
    """What the page shows in its model picker. Without an API key only the free keyword brain is offered."""
    rows = [{"id": KEYWORD, "label": "Keyword rules (free, no AI)", "price": "$0", "tested": True}]
    if llm.configured:
        rows += [{"id": k, **v} for k, v in MODEL_CHOICES.items()]
    return {"models": rows, "default": KEYWORD if default.simulated else default.name}


def brain_for(model: str | None, default: Brain, llm: LLMClient) -> Brain:
    """The brain for ONE call: the page's pick if it is on the list, else the server's default."""
    if not model:
        return default
    if model == KEYWORD:
        return default if default.simulated else KeywordBrain()
    if model not in MODEL_CHOICES:
        raise ValueError(f"model {model!r} is not on this server's list")
    if not llm.configured:
        raise ValueError("no API key on this server: only the free keyword brain is available")
    return default if default.name == model else LLMBrain(llm, model)
