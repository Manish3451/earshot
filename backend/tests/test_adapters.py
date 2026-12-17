"""Adapters: every speech adapter fits the port, and .env picks them. A new adapter joins SPEECH_ADAPTERS below."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.adapters import MixedSpeech, make_brain, make_speech
from app.core.config import Settings
from app.core.llm import LLMClient
from app.duplex.speech_client import FakeSpeech, SpeechClient
from app.rescue.brains import KeywordBrain, LLMBrain


def run(coro):
    return asyncio.run(coro)


async def collect(speech, text: str) -> bytes:
    return b"".join([c async for c in speech.tts(text, "hi")])


def fake_service() -> SpeechClient:
    """Our speech service's HTTP API, answered in memory (no network, no GPU)."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"stt": "maya-research/maya-transcribe", "tts": "Maya 2", "device": "cuda"})
        if request.url.path == "/stt":
            assert request.content[:4] == b"RIFF"  # it always sends a WAV file
            return httpx.Response(200, json={"text": "haan ji", "ms": 12.0, "audio_s": 1.0, "device": "cuda"})
        if request.url.path == "/tts":
            assert json.loads(request.content) == {"text": "नमस्ते", "language": "hi"}
            return httpx.Response(200, content=b"\x01\x00" * 480)
        return httpx.Response(404)

    client = SpeechClient("http://speech", {"x-speech-token": "t"})
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(answer), headers={"x-speech-token": "t"})
    return client


# ---- the contract: what ANY speech adapter must do ---------------------------------------------------

SPEECH_ADAPTERS = {"service": fake_service, "fake": FakeSpeech}


@pytest.mark.parametrize("make", SPEECH_ADAPTERS.values(), ids=SPEECH_ADAPTERS.keys())
def test_every_speech_adapter_hears_speaks_and_reports_health(make):
    speech = make()
    one_second = b"\x00\x00" * 16_000
    assert isinstance(run(speech.stt(one_second))["text"], str)
    assert isinstance(run(speech.stt_file(b"RIFF....WAVE"))["text"], str)
    pcm = run(collect(speech, "नमस्ते"))
    assert len(pcm) > 0 and len(pcm) % 2 == 0  # whole 16-bit samples
    h = run(speech.health())
    assert h["ok"] is True and {"stt", "tts", "device"} <= h.keys()
    run(speech.aclose())


# ---- .env picks the adapters --------------------------------------------------------------------------


def test_env_picks_the_speech_adapters():
    assert isinstance(make_speech(Settings(stt_provider="service", tts_provider="service")), SpeechClient)
    assert isinstance(make_speech(Settings(stt_provider="fake", tts_provider="fake")), FakeSpeech)
    mixed = make_speech(Settings(stt_provider="fake", tts_provider="service"))  # ears and voice from different places
    assert isinstance(mixed, MixedSpeech)
    assert isinstance(mixed.ears, FakeSpeech) and isinstance(mixed.voice, SpeechClient)


def test_mixed_speech_hears_from_one_and_speaks_from_the_other():
    mixed = MixedSpeech(FakeSpeech(heard="kal shaam"), fake_service())
    assert run(mixed.stt(b"\x00\x00" * 160))["text"] == "kal shaam"  # FakeSpeech heard it
    assert run(collect(mixed, "नमस्ते")) == b"\x01\x00" * 480  # the service spoke it
    assert run(mixed.health())["tts"] == "Maya 2"


def test_a_typo_in_env_fails_at_startup_not_silently():
    with pytest.raises(ValueError, match="STT_PROVIDER"):
        make_speech(Settings(stt_provider="sarvam"))  # not written yet: must not fall back to something else
    with pytest.raises(ValueError, match="RESCUE_BRAIN"):
        make_brain(Settings(rescue_brain="gpt"), LLMClient(Settings(llm_api_key=None)))


def test_env_picks_the_brain_and_never_spends_without_a_key():
    no_key = LLMClient(Settings(llm_api_key=None))
    with_key = LLMClient(Settings(llm_api_key="sk-test", rescue_model="anthropic/claude-haiku-5.5"))
    assert isinstance(make_brain(Settings(rescue_brain="keyword"), with_key), KeywordBrain)
    assert isinstance(make_brain(Settings(rescue_brain="llm"), no_key), KeywordBrain)  # no key: free fallback
    brain = make_brain(Settings(rescue_brain="llm"), with_key)
    assert isinstance(brain, LLMBrain) and brain.name == "anthropic/claude-haiku-5.5"  # swapping models = one setting
