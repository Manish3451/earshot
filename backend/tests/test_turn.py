"""Smart turn: unfinished-sounding sentences wait longer; finished ones are answered at once."""

import pytest
from fastapi.testclient import TestClient

from app.duplex.endpoint import EnergyEndpointer
from app.duplex.turn import sounds_unfinished
from app.main import app
from app.rescue.brains import KeywordBrain
from tests.test_duplex import FakeSpeech, quiet, read_until, read_until_type, tone


@pytest.mark.parametrize(
    "text",
    ["कल शाम को और", "मैं सोच रहा था कि", "पार्सल के", "उम्म", "kal shaam ko aur", "I want it on Monday and", "कल शाम…"],
)
def test_these_sound_unfinished(text):
    assert sounds_unfinished(text)


@pytest.mark.parametrize("text", ["हाँ, कर दीजिए", "कल", "शाम पाँच से सात", "नहीं चाहिए।", "Haan ji", "", "हाँ जी?"])
def test_these_sound_finished(text):
    assert not sounds_unfinished(text)


def test_a_held_pause_waits_until_the_cap_or_end_now():
    ep = EnergyEndpointer(silence_ms=400, max_silence_ms=1200)
    events = ep.feed(quiet(300) + tone(600) + quiet(200))
    assert events[-1].kind == "maybe_end"
    ep.hold()
    assert [e.kind for e in ep.feed(quiet(600))] == []  # 800 ms of quiet: still held
    end = ep.end_now()
    assert end.kind == "speech_end" and 750 <= end.quiet_ms <= 850
    ep2 = EnergyEndpointer(silence_ms=400, max_silence_ms=1200)
    ep2.feed(quiet(300) + tone(600) + quiet(200))
    ep2.hold()
    ends = [e for e in ep2.feed(quiet(1200)) if e.kind == "speech_end"]
    assert len(ends) == 1 and ends[0].quiet_ms >= 1200  # the cap ends it anyway


@pytest.fixture
def client():
    with TestClient(app) as c:
        app.state.rescue_brain = KeywordBrain()
        app.state.make_endpointer = EnergyEndpointer
        yield c


def test_an_unfinished_sentence_is_not_cut_off(client):
    # the early transcript at the first pause ends on "और"; at the second pause it is the whole sentence
    fake = FakeSpeech(["हाँ मैं राहुल, कल शाम को और", "हाँ मैं राहुल, कल शाम को और पाँच बजे के बाद"])
    app.state.speech = fake
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        read_until(ws, "listening")
        ws.send_bytes(quiet(300) + tone(700) + quiet(500))  # "…कल शाम को और" + a half-second think
        held = read_until_type(ws, "turn_hold")
        assert held[-1]["text"].endswith("और") and all(m["type"] != "user_speech_end" for m in held)
        ws.send_bytes(tone(700) + quiet(900))  # "…पाँच बजे के बाद"
        msgs = read_until_type(ws, "transcript")
    assert msgs[-1]["text"] == "हाँ मैं राहुल, कल शाम को और पाँच बजे के बाद"  # ONE turn, the whole sentence


def test_release_never_ends_a_turn_before_the_normal_silence():
    ep = EnergyEndpointer(silence_ms=400, max_silence_ms=1200)
    ep.feed(quiet(300) + tone(600) + quiet(260))  # a 0.26 s pause, like "…बोल रहा हूँ ‖ कल शाम को…"
    ep.hold()
    assert ep.release() is None  # sounds finished, but only 260 ms of silence: keep listening
    assert [e.kind for e in ep.feed(tone(500))] == []  # they go on: same turn
    ep.hold()
    ep.feed(quiet(500))
    end = ep.release()
    assert end.kind == "speech_end" and end.speech_ms >= 1000  # one turn, both halves
