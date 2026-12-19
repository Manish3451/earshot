"""Every speech adapter must fit its port. Runs with no GPU and no model download (fake adapters)."""

from __future__ import annotations

import asyncio
import io
import sys

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from speech.ports import STT_RATE, TTS_RATE
from speech.stt import EARS, FakeEars, make_ears
from speech.tts import VOICES, FakeVoice, make_voice


def collect(voice, text: str, language: str = "hi") -> bytes:
    async def run() -> bytes:
        return b"".join([c async for c in voice.stream(text, language)])

    return asyncio.run(run())


# ---- the contract: what ANY adapter must do (add new adapters to these lists) ------------------------

LOCAL_EARS = [FakeEars()]  # MayaTranscriber needs a 1.7 GB download: checked on the GPU by the latency scripts
LOCAL_VOICES = [FakeVoice()] + ([VOICES["say"]()] if sys.platform == "darwin" else [])


@pytest.mark.parametrize("ears", LOCAL_EARS, ids=lambda e: e.name)
def test_every_ears_adapter_returns_a_transcript(ears):
    t = ears.transcribe(np.zeros(STT_RATE, dtype=np.float32))
    assert isinstance(t.text, str) and t.audio_s == pytest.approx(1.0) and t.ms >= 0
    assert ears.name and ears.device


@pytest.mark.parametrize("voice", LOCAL_VOICES, ids=lambda v: v.name)
def test_every_voice_adapter_returns_16_bit_pcm(voice):
    pcm = collect(voice, "नमस्ते")
    assert len(pcm) > 0 and len(pcm) % 2 == 0  # whole 16-bit samples
    assert voice.name


# ---- choosing an adapter with an environment variable ----------------------------------------------


def test_the_environment_picks_the_adapter(monkeypatch):
    monkeypatch.setenv("STT_BACKEND", "fake")
    monkeypatch.setenv("TTS_BACKEND", "fake")
    assert isinstance(make_ears(), FakeEars)
    assert isinstance(make_voice(), FakeVoice)
    assert {"maya", "fake"} <= set(EARS) and {"maya2", "say", "fake"} <= set(VOICES)


def test_an_unknown_adapter_name_fails_loudly_at_startup(monkeypatch):
    monkeypatch.setenv("TTS_BACKEND", "mayaa")  # a typo must not silently fall back to another voice
    with pytest.raises(ValueError, match="maya2"):
        make_voice()
    monkeypatch.setenv("STT_BACKEND", "whisperr")  # a typo
    with pytest.raises(ValueError, match="maya"):
        make_ears()


# ---- the server works the same with any adapter -------------------------------------------------------


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("STT_BACKEND", "fake")
    monkeypatch.setenv("TTS_BACKEND", "fake")
    from speech.server import app

    with TestClient(app) as c:
        yield c


def test_the_server_reports_which_models_it_runs(service):
    h = service.get("/health").json()
    assert h == {"ok": True, "stt": FakeEars.name, "tts": FakeVoice.name, "device": "none", "turn": None}


def test_the_server_hears_and_speaks_through_the_ports(service):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(8_000, dtype=np.float32), 8_000, format="WAV")  # 1 s at 8 kHz: resampled to 16 kHz
    r = service.post("/stt", content=buf.getvalue())
    assert r.status_code == 200 and r.json()["text"] == "haan ji" and r.json()["audio_s"] == pytest.approx(1.0)

    r = service.post("/tts", json={"text": "नमस्ते", "language": "hi"})
    assert r.status_code == 200 and r.headers["x-sample-rate"] == str(TTS_RATE) and len(r.content) > 0


def test_a_request_can_pick_the_male_or_female_speaker_and_nothing_else(service):
    assert service.post("/tts", json={"text": "नमस्ते", "voice": "Abhay"}).status_code == 200
    assert service.post("/tts", json={"text": "नमस्ते", "voice": "Nivedita"}).status_code == 200
    assert service.post("/tts", json={"text": "नमस्ते", "voice": "Ahana"}).status_code == 400
    assert service.post("/tts", json={"text": "Hello", "voice": "af_heart"}).status_code == 200  # Kokoro, US
    assert service.post("/tts", json={"text": "Hello", "voice": "am_adam"}).status_code == 400  # Kokoro, not allowed


class _FakePipe:
    """Stands in for Kokoro's KPipeline: two float chunks per call, so no 330 MB download in tests."""

    def __init__(self):
        self.calls = []

    def __call__(self, text, voice):
        self.calls.append(voice)
        yield "g", "p", np.array([0.5, -0.5], dtype=np.float32)
        yield "g", "p", np.array([1.5], dtype=np.float32)  # out of range: must be clipped, not wrapped


def test_kokoro_streams_16_bit_pcm_per_chunk_and_picks_the_accent_pipeline():
    from speech.tts import KokoroVoice

    v = KokoroVoice("af_heart")
    pipes = {"a": _FakePipe(), "b": _FakePipe()}
    v._pipe = lambda lang: pipes[lang]

    async def speak(voice):
        return [c async for c in v.stream("Hello there.", "en", voice)]

    chunks = asyncio.run(speak(None))
    assert [np.frombuffer(c, dtype=np.int16).tolist() for c in chunks] == [[16383, -16383], [32767]]
    asyncio.run(speak("bm_george"))
    assert pipes["a"].calls == ["af_heart"] and pipes["b"].calls == ["bm_george"]  # US voice → "a", UK → "b"
    with pytest.raises(ValueError):
        asyncio.run(speak("Nivedita"))


def test_mixed_voice_sends_kokoro_names_to_kokoro_and_the_rest_to_maya():
    from speech.tts import KokoroVoice, MixedVoice

    heard = []

    class Tagged(FakeVoice):
        def __init__(self, tag):
            self.tag, self.name = tag, tag

        async def stream(self, text, language, voice=None):
            heard.append((self.tag, voice))
            yield b"\x00\x00"

    kokoro = KokoroVoice()
    kokoro.stream = Tagged("kokoro").stream
    mixed = MixedVoice(Tagged("maya"), kokoro)
    for name in ["am_michael", "Abhay", None]:
        asyncio.run(collect_with(mixed, name))
    assert heard == [("kokoro", "am_michael"), ("maya", "Abhay"), ("maya", None)]


def collect_with(voice, name):
    async def run():
        return [c async for c in voice.stream("hi", "en", name)]

    return run()


def test_maya2_sends_the_requested_speaker_or_its_default(monkeypatch):
    import asyncio

    from speech.tts import Maya2Voice

    sent = []

    class FakeStream:
        def __init__(self, body):
            sent.append(body["voice"])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            yield b"\x00\x00"

    v = Maya2Voice("http://maya", "Nivedita")
    monkeypatch.setattr(v.http, "stream", lambda method, url, json: FakeStream(json))

    async def speak(voice):
        return [c async for c in v.stream("hi", "en", voice)]

    asyncio.run(speak(None))
    asyncio.run(speak("Abhay"))
    assert sent == ["Nivedita", "Abhay"]


def test_speed_up_keeps_the_pitch_and_shortens_the_clip():
    from speech.speed import Stretcher

    t = np.arange(TTS_RATE) / TTS_RATE  # 1 s of a 220 Hz tone, fed in uneven chunks like a real stream
    pcm = (np.sin(2 * np.pi * 220 * t) * 10000).astype(np.int16).tobytes()
    s = Stretcher(1.25)
    out = b"".join(s.push(pcm[i : i + 3841]) for i in range(0, len(pcm), 3841)) + s.flush()
    y = np.frombuffer(out, dtype=np.int16).astype(float)
    assert abs(len(y) / TTS_RATE - 0.8) < 0.05  # 1 s / 1.25 = 0.8 s
    peak_hz = np.argmax(np.abs(np.fft.rfft(y))) * TTS_RATE / len(y)
    assert abs(peak_hz - 220) < 5  # same pitch, not a chipmunk


def test_tts_speed_wraps_any_voice(monkeypatch):
    monkeypatch.setenv("TTS_BACKEND", "fake")
    monkeypatch.setenv("TTS_SPEED", "1.25")
    voice = make_voice()
    assert voice.name.endswith("1.25x")


def test_in_mixed_mode_the_speed_up_is_for_maya_only(monkeypatch):
    from speech.speed import FasterVoice
    from speech.tts import KokoroVoice, MixedVoice

    monkeypatch.setenv("TTS_BACKEND", "mixed")
    monkeypatch.setenv("TTS_SPEED", "1.25")
    voice = make_voice()
    assert isinstance(voice, MixedVoice)
    assert isinstance(voice.default, FasterVoice) and isinstance(voice.kokoro, KokoroVoice)


def _wav(seconds: float) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.zeros(int(16_000 * seconds), dtype=np.float32), 16_000, format="WAV")
    return buf.getvalue()


def test_turn_detection_is_off_unless_asked_for(service):
    assert service.post("/turn", content=_wav(1)).status_code == 404


def test_turn_detection_answers_through_its_port(monkeypatch):
    monkeypatch.setenv("STT_BACKEND", "fake")
    monkeypatch.setenv("TTS_BACKEND", "fake")
    monkeypatch.setenv("TURN_BACKEND", "fake")
    monkeypatch.setenv("TURN_FAKE_P", "0.2")
    from speech.server import app

    with TestClient(app) as c:
        assert c.get("/health").json()["turn"] == "fake"
        assert c.post("/turn", content=_wav(1.5)).json() == {"complete": 0.2, "ms": 0.0}
        assert c.post("/turn", content=b"").status_code == 400


def test_a_typo_in_turn_backend_fails_loudly(monkeypatch):
    from speech.turn import make_turn

    monkeypatch.setenv("TURN_BACKEND", "smrt")
    with pytest.raises(ValueError):
        make_turn()


def test_mixed_ears_send_english_to_the_english_model_and_the_rest_to_maya():
    from speech.stt import MixedEars

    mixed = MixedEars(FakeEars("मैं ठीक हूँ"), FakeEars("I'm fine"))
    quiet = np.zeros(STT_RATE, dtype=np.float32)
    assert mixed.transcribe(quiet, "mixed", "English").text == "I'm fine"
    assert mixed.transcribe(quiet, "mixed", "en").text == "I'm fine"
    assert mixed.transcribe(quiet, "mixed", "Hindi").text == "मैं ठीक हूँ"
    assert mixed.transcribe(quiet).text == "मैं ठीक हूँ"  # no language: Hindi, as before


def test_the_stt_endpoint_passes_the_language_to_the_model(service):
    from speech.stt import MixedEars

    service.app.state.stt = MixedEars(FakeEars("हाँ जी"), FakeEars("yes please"))
    buf = io.BytesIO()
    sf.write(buf, np.zeros(16_000, dtype=np.float32), 16_000, format="WAV")
    assert service.post("/stt", params={"language": "English"}, content=buf.getvalue()).json()["text"] == "yes please"
    assert service.post("/stt", content=buf.getvalue()).json()["text"] == "हाँ जी"
