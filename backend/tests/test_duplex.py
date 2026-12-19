"""Duplex: the endpointer on synthetic audio, and a whole live call over the WebSocket with a fake speech service."""

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.duplex.endpoint import RATE, EnergyEndpointer
from app.main import app
from app.rescue.brains import KeywordBrain


def tone(ms: int, amp: float = 0.2) -> bytes:
    """A 220 Hz tone: loud enough to count as 'speech' for an energy detector."""
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * amp * 32767).astype(np.int16).tobytes()


def quiet(ms: int) -> bytes:
    rng = np.random.default_rng(0)
    return (rng.normal(0, 0.001, int(RATE * ms / 1000)) * 32767).astype(np.int16).tobytes()


def utterance(speech_ms: int = 800) -> bytes:
    return quiet(300) + tone(speech_ms) + quiet(900)


# ---- the endpointer ---------------------------------------------------------------------------


def test_one_utterance_gives_start_then_end_with_the_audio():
    ep = EnergyEndpointer()
    events = ep.feed(utterance(800))
    assert [e.kind for e in events] == ["speech_start", "speech_confirmed", "maybe_end", "speech_end"]
    end = events[3]
    assert events[2].pause == end.pause  # the early transcript can be used: nothing was said after it
    assert 750 <= end.speech_ms <= 850
    seconds = len(end.audio) / 2 / RATE
    assert 0.8 + 0.6 <= seconds <= 0.3 + 0.8 + 0.8  # pre-roll + speech + the silence window


def test_feeding_in_tiny_pieces_gives_the_same_result():
    ep = EnergyEndpointer()
    audio = utterance(600)
    events = [e for i in range(0, len(audio), 100) for e in ep.feed(audio[i : i + 100])]  # 50-sample pieces
    assert [e.kind for e in events] == ["speech_start", "speech_confirmed", "maybe_end", "speech_end"]


def test_a_short_blip_is_not_speech():
    ep = EnergyEndpointer()
    events = ep.feed(quiet(300) + tone(100) + quiet(900))
    assert events[-1].kind == "speech_end" and events[-1].audio == b""


def test_a_pause_shorter_than_the_silence_window_keeps_the_turn_open():
    ep = EnergyEndpointer(silence_ms=700)
    events = ep.feed(quiet(300) + tone(500) + quiet(400) + tone(500) + quiet(900))  # "kal... shaam"
    events = [e for e in events if e.kind != "speech_confirmed"]
    assert [e.kind for e in events] == ["speech_start", "maybe_end", "maybe_end", "speech_end"]
    assert events[3].speech_ms >= 950
    assert events[1].pause != events[3].pause  # "kal..." was a guess too early: never used
    assert events[2].pause == events[3].pause
    assert len(events[2].audio) > len(events[1].audio)


def test_early_end_can_be_switched_off():
    ep = EnergyEndpointer(early_ms=0)
    assert [e.kind for e in ep.feed(utterance(600))] == ["speech_start", "speech_confirmed", "speech_end"]


# ---- a live call, end to end ------------------------------------------------------------------


class FakeSpeech:
    def __init__(self, heard: list[str]):
        self.heard = list(heard)
        self.spoken: list[str] = []

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict:
        return {"text": self.heard.pop(0) if self.heard else "", "ms": 5.0}

    async def aclose(self) -> None:
        return None

    async def tts(self, text: str, language: str, voice: str | None = None):
        self.spoken.append(text)
        for _ in range(2):
            yield b"\x01\x00" * 480  # 20 ms of 24 kHz audio per chunk


@pytest.fixture
def client():
    with TestClient(app) as c:
        app.state.rescue_brain = KeywordBrain()
        app.state.make_endpointer = EnergyEndpointer  # synthetic tones are "speech" only to a loudness detector
        yield c


def read_until(ws, state: str):
    """Collect messages until the server reports `state`. Returns (json messages, audio bytes)."""
    msgs, audio = [], b""
    while True:
        m = ws.receive()
        if m.get("bytes") is not None:
            audio += m["bytes"]
            continue
        import json

        msg = json.loads(m["text"])
        msgs.append(msg)
        if msg["type"] == "state" and msg["state"] == state:
            return msgs, audio
        assert msg["type"] != "error", msg


def test_a_live_call_hears_thinks_and_speaks(client):
    fake = FakeSpeech(["Haan, main Rahul", "Kal shaam ko bhej do", "Haan"])
    app.state.speech = fake
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        msgs, audio = read_until(ws, "listening")  # the greeting is spoken first
        assert msgs[0]["type"] == "call" and audio and "राहुल" in " ".join(fake.spoken)  # spoken sentence by sentence
        for _ in range(2):
            ws.send_bytes(utterance())
            msgs, audio = read_until(ws, "listening")
            kinds = [m["type"] for m in msgs]
            assert kinds.index("user_speech_end") < kinds.index("transcript") < kinds.index("agent")
            assert audio and "turn_timings" in kinds
        ws.send_bytes(utterance())
        msgs, _ = read_until(ws, "ended")
    timings = next(m for m in msgs if m["type"] == "turn_timings")["timings"]
    assert timings.pop("early_stt") is True  # transcribing started at 200 ms of quiet, and was used
    assert set(timings) == {
        "endpoint_wait_ms",
        "stt_ms",
        "agent_ms",
        "first_sentence_ms",
        "first_audio_ms",
        "ack_audio_ms",
        "early_stt_took_ms",  # how long the early transcript itself took
    }
    assert timings["ack_audio_ms"] < timings["first_audio_ms"]  # the quick "अच्छा।" first, the answer after
    dms = next(m for m in msgs if m["type"] == "dms")
    assert dms["shipment"]["status"] == "RESCHEDULED" and dms["shipment"]["slot"]["start_hr"] == 17


def test_silence_and_bad_messages_do_not_break_the_call(client):
    app.state.speech = FakeSpeech([""])  # the transcriber hears nothing
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_bytes(tone(500))  # audio before "start" is ignored
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "start", "awb": "NOPE"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until(ws, "listening")
        ws.send_bytes(utterance())
        msgs, _ = read_until(ws, "listening")  # empty transcript → straight back to listening
        assert any(m["type"] == "transcript" and m["text"] == "" for m in msgs)


def test_speech_token_header_only_when_set():
    from pydantic import SecretStr

    from app.core.config import Settings

    assert Settings(speech_token=None).speech_headers() == {}
    assert Settings(speech_token=SecretStr("abc")).speech_headers() == {"x-speech-token": "abc"}


# ---- Silero VAD (D2): real speech clips -------------------------------------------------------

SAMPLES = __import__("pathlib").Path(__file__).resolve().parents[2] / "speech" / "samples"


def speech_clip(name: str = "hi_reschedule") -> bytes:
    import wave

    with wave.open(str(SAMPLES / f"{name}.wav")) as w:
        assert w.getframerate() == RATE
        return w.readframes(w.getnframes())


def noise(ms: int, amp: float = 0.2) -> bytes:
    rng = np.random.default_rng(1)
    return (rng.normal(0, amp, int(RATE * ms / 1000)).clip(-1, 1) * 32767).astype(np.int16).tobytes()


def feed_in_frames(ep, pcm: bytes, frame: int = 1280):
    """Feed like the browser does (40 ms frames); return [(event, seconds of audio fed so far)]."""
    out, fed = [], 0
    for i in range(0, len(pcm), frame):
        fed += len(pcm[i : i + frame]) // 2
        out += [(e, fed / RATE) for e in ep.feed(pcm[i : i + frame])]
    return out


def test_silero_hears_a_real_sentence_and_ends_the_turn_about_400_ms_after():
    from app.duplex.endpoint import SileroEndpointer

    speech = speech_clip()
    lead, tail = quiet(500), quiet(1500)
    events = feed_in_frames(SileroEndpointer(), lead + speech + tail)
    kinds = [
        e.kind for e, _ in events if e.kind not in ("maybe_end", "speech_confirmed")
    ]  # "maybe" fires at pauses; only the end counts
    assert kinds == ["speech_start", "speech_end"]
    end_event, at = next(x for x in events if x[0].kind == "speech_end")
    assert len(end_event.audio) > len(speech) * 0.8  # the utterance came back whole
    speech_ends_at = (len(lead) + len(speech)) / 2 / RATE
    assert kinds.count("speech_end") == 1  # the 288 ms pause mid-sentence did NOT split the turn
    assert 0.3 <= at - speech_ends_at <= 0.7  # ~400 ms window (+ the clip's own trailing quiet)


def test_noise_fools_the_loudness_detector_but_not_silero():
    from app.duplex.endpoint import SileroEndpointer

    hiss = quiet(300) + noise(1500) + quiet(1000)  # e.g. a fan or traffic: loud, but not a voice
    assert [e.kind for e, _ in feed_in_frames(EnergyEndpointer(), hiss)][:1] == ["speech_start"]
    assert feed_in_frames(SileroEndpointer(), hiss) == []


def test_silero_is_fast_enough_to_run_on_every_chunk():
    import time

    from app.duplex.endpoint import SileroEndpointer

    ep, pcm = SileroEndpointer(), speech_clip()
    chunks = [np.frombuffer(pcm[i : i + 1024], np.int16) for i in range(0, len(pcm) - 1024, 1024)]
    start = time.perf_counter()
    for c in chunks:
        ep.probability(c)
    per_chunk_ms = (time.perf_counter() - start) * 1000 / len(chunks)
    assert per_chunk_ms < 5  # each chunk is 32 ms of audio; typically ~0.1 ms on a laptop


# ---- streaming the AI's answer --------------------------------------------------------------------


class SlowStreamingBrain:
    """Writes one sentence, 'thinks' 300 ms, writes another: like a real model streaming its reply."""

    name, simulated = "fake-stream", False

    def __init__(self):
        self.finished_at: list[float] = []

    async def think(self, call, on_text=None):
        import asyncio
        import time

        from app.core.llm import LLMResult

        parts = ["जी राहुल जी, धन्यवाद। ", "कल शाम पाँच से सात बजे ठीक रहेगा?"]
        for i, part in enumerate(parts):
            if on_text:
                await on_text(part)
            if i == 0:
                await asyncio.sleep(0.3)
        self.finished_at.append(time.perf_counter())
        return LLMResult("".join(parts), [], self.name, 0, 0, 0.0, 300.0, first_text_ms=1.0)


class TimedSpeech(FakeSpeech):
    def __init__(self, heard):
        super().__init__(heard)
        self.spoken_at: list[float] = []

    async def tts(self, text: str, language: str, voice: str | None = None):
        import time

        self.spoken_at.append(time.perf_counter())
        async for chunk in super().tts(text, language, voice):
            yield chunk


def test_the_voice_starts_on_the_first_sentence_while_the_ai_is_still_writing(client):
    brain, fake = SlowStreamingBrain(), TimedSpeech(["haan main Rahul"])
    app.state.rescue_brain, app.state.speech = brain, fake
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until(ws, "listening")  # the fixed greeting: no model involved
        assert len(fake.spoken) == 2 and fake.spoken[0].startswith("नमस्ते, मैं अर्थशॉट डिलीवरी से बोल रही हूँ")
        ws.send_bytes(utterance())
        msgs, audio = read_until(ws, "listening")
    assert fake.spoken[2:] == ["अच्छा।", "जी राहुल जी", "धन्यवाद।", "कल शाम पाँच से सात बजे ठीक रहेगा?"]  # ack first
    assert fake.spoken_at[3] < brain.finished_at[0]  # sentence 1 was being spoken before the brain finished
    turn = next(m for m in msgs if m["type"] == "agent")["turn"]
    assert turn["say"].startswith("जी राहुल जी") and turn["first_text_ms"] == 1.0


def test_short_repeated_lines_are_spoken_from_the_cache(client):
    from app.duplex import session

    session.AUDIO_CACHE.clear()
    first, second = FakeSpeech([]), FakeSpeech([])
    for fake in (first, second):
        app.state.speech = fake
        with client.websocket_connect("/ws/duplex") as ws:
            ws.send_json({"type": "start", "awb": "AWB1001"})
            _, audio = read_until(ws, "listening")
        assert audio  # the caller hears the greeting both times
    opening = "नमस्ते, मैं अर्थशॉट डिलीवरी से बोल रही हूँ।"
    assert opening in first.spoken and opening not in second.spoken  # made once, replayed the second time


def test_speech_is_confirmed_once_after_500_ms_and_a_cough_never_is():
    ep = EnergyEndpointer()
    events = ep.feed(quiet(300) + tone(1000) + quiet(900))
    assert [e.kind for e in events].count("speech_confirmed") == 1
    assert 480 <= next(e for e in events if e.kind == "speech_confirmed").speech_ms <= 520
    assert "speech_confirmed" not in [e.kind for e in EnergyEndpointer().feed(quiet(300) + tone(400) + quiet(900))]


# ---- barge-in -----------------------------------------------------------------------------------


class LongVoiceSpeech(FakeSpeech):
    async def tts(self, text: str, language: str, voice: str | None = None):
        self.spoken.append(text)
        yield b"\x01\x00" * 24_000  # 1 s of audio per sentence: the agent is still "talking" when we cut in


def read_until_type(ws, kind: str):
    msgs = []
    while True:
        m = ws.receive()
        if m.get("bytes") is not None:
            continue
        import json

        msgs.append(json.loads(m["text"]))
        assert msgs[-1]["type"] != "error", msgs[-1]
        if msgs[-1]["type"] == kind:
            return msgs


def test_talking_over_the_agent_stops_it_and_it_remembers_only_what_was_heard(client):
    app.state.speech = LongVoiceSpeech(["Ruko, main Rahul hi hoon"])
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until_type(ws, "audio_start")  # the greeting is playing
        ws.send_bytes(utterance())  # the customer talks over it
        msgs = read_until_type(ws, "barge_in")
        greeting = next(m for m in msgs if m["type"] == "agent")["turn"]["say"]  # its text was already on screen
        assert msgs[-1]["shown"] is True and msgs[-1]["heard"] != greeting  # cut off: not the whole greeting
        after = read_until_type(ws, "agent")  # then what they said is answered as a normal turn
        assert "interrupted" not in after[-1]
        assert any(m["type"] == "transcript" and m["text"] == "Ruko, main Rahul hi hoon" for m in after)


def test_barge_in_can_be_switched_off(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "barge_in", False)
    app.state.speech = LongVoiceSpeech([])
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until_type(ws, "audio_start")
        ws.send_bytes(utterance())
        msgs = read_until_type(ws, "user_speech_end")
        assert msgs[-1].get("ignored") == "agent was busy" and all(m["type"] != "barge_in" for m in msgs)


def test_heard_counts_whole_sentences_then_a_share_of_the_cut_one():
    from app.duplex.session import PLAYBACK_MARGIN_S, _Voice

    v = _Voice(started_at=100.0, audio_s=4.0, parts=[("जी राहुल जी,", 0.0), ("आपका पार्सल कल शाम आएगा।", 1.0)])
    assert v.heard(100.0 + PLAYBACK_MARGIN_S + 0.2) == ""  # nothing yet
    assert v.heard(100.0 + PLAYBACK_MARGIN_S + 0.5) == "जी"  # half of a 3-word sentence: 1 word
    assert v.heard(100.0 + PLAYBACK_MARGIN_S + 2.5) == "जी राहुल जी, आपका पार्सल"  # half of the second
    assert v.heard(100.0 + PLAYBACK_MARGIN_S + 9) == "जी राहुल जी, आपका पार्सल कल शाम आएगा।"


# ---- live words ---------------------------------------------------------------------------------


class CountingSpeech(FakeSpeech):
    """Every transcription says how much audio it got, so live words visibly grow."""

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict:
        return {"text": f"{len(pcm16k) // 32_000 * 100} ms of words", "ms": 5.0}


def test_words_appear_while_the_customer_is_still_talking(client, monkeypatch):
    import time

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "live_words", True)  # off by default: it slows the end of every turn
    app.state.speech = CountingSpeech([])
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until(ws, "listening")
        speech = quiet(200) + tone(2000) + quiet(900)
        for i in range(0, len(speech), 1280):  # 40 ms frames, in real time, like a microphone
            ws.send_bytes(speech[i : i + 1280])
            time.sleep(0.04)
        msgs = read_until_type(ws, "transcript")
    partials = [m["text"] for m in msgs if m["type"] == "partial"]
    assert partials, "no live words while talking"
    assert msgs.index(next(m for m in msgs if m["type"] == "partial")) < len(msgs) - 1  # before the final one


def test_the_quick_acknowledgement_changes_every_turn():
    from app.duplex.session import ACK

    assert len(set(ACK["hi"])) == 3 and ACK["hi"][0] != "जी।"  # one "जी।" every turn sounded robotic


def test_a_stray_l_from_the_transcriber_is_a_full_stop():
    from app.duplex.speech_client import tidy

    assert tidy("हाँ हो रही है बोलिए l") == "हाँ हो रही है बोलिए।"  # real call log, 2026-12-17
    assert tidy("नहीं l") == "नहीं।"
    assert tidy("I think कल ठीक है") == "I think कल ठीक है"  # "I" is a word, not a full stop


def test_the_agent_never_narrates_the_call():
    from app.voice.speakable import speakable

    assert speakable("धन्यवाद, राहुल जी। The call has ended.") == "धन्यवाद, राहुल जी।"


def test_after_the_first_sentence_the_rest_is_voiced_in_one_piece():
    import asyncio
    import time

    from app.duplex.session import DuplexSession, _Voice

    async def run():
        q: asyncio.Queue = asyncio.Queue()
        for item in ["आपका पार्सल आज नहीं आया।", "कल शाम भेज दें?", None]:
            q.put_nowait(item)
        playing = _Voice(started_at=time.perf_counter(), audio_s=2.0)  # 2 s of the first sentence still playing
        joined = await DuplexSession._gather("तो सुनिए।", q, playing)
        q.put_nowait("बाद वाला।")
        nearly_over = _Voice(started_at=time.perf_counter() - 2.0, audio_s=2.1)  # 0.1 s left: speak, don't wait
        t = time.perf_counter()
        alone = await DuplexSession._gather("अच्छा।", asyncio.Queue(), nearly_over)
        return joined, alone, time.perf_counter() - t

    joined, alone, waited = asyncio.run(run())
    assert joined == ("तो सुनिए। आपका पार्सल आज नहीं आया। कल शाम भेज दें?", True)
    assert alone == ("अच्छा।", False) and waited < 0.05  # never opens a gap in the audio to wait for more


# ---- transcription language follows the voice ---------------------------------------------------


class LanguageSpeech(FakeSpeech):
    """Remembers which language each transcription asked for."""

    def __init__(self, heard: list[str]):
        super().__init__(heard)
        self.languages: list[str] = []

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict:
        self.languages.append(language)
        return await super().stt(pcm16k, language)


@pytest.mark.parametrize("voice,expected", [("us_female", "English"), ("us_male", "English"), ("female", "Hindi")])
def test_a_us_voice_call_is_transcribed_in_english_only(client, voice, expected):
    speech = LanguageSpeech(["yes, tomorrow evening works"])
    app.state.speech = speech
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001", "voice": voice})
        read_until(ws, "listening")
        ws.send_bytes(quiet(200) + tone(800) + quiet(900))
        read_until_type(ws, "transcript")
    assert speech.languages and set(speech.languages) == {expected}


def test_the_speech_client_sends_the_language_to_the_service():
    import asyncio

    import httpx

    from app.duplex.speech_client import SpeechClient

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"text": "hello", "ms": 1.0})

    client = SpeechClient("http://speech")
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    asyncio.run(client.stt(b"\x00\x00" * 160, "English"))
    asyncio.run(client.stt(b"\x00\x00" * 160))
    assert seen == [{"style": "mixed", "language": "English"}, {"style": "mixed", "language": "Hindi"}]
