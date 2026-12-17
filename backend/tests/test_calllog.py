"""The call log: a live call is written down line by line, and can be read back."""

from fastapi.testclient import TestClient

from app.calllog import CallLog, Recorder
from app.main import app
from app.rescue.brains import KeywordBrain
from tests.test_duplex import EnergyEndpointer, LongVoiceSpeech, read_until_type, utterance


def test_a_recorder_writes_down_a_call_from_its_messages():
    log = CallLog()
    rec = Recorder(log, log.start("AWB1001", "Rahul Verma", "hinglish", "keyword"))
    rec.see({"type": "agent", "turn": {"say": "Namaste", "tools": [], "cost_usd": 0}})
    rec.see({"type": "turn_timings", "timings": {"endpoint_wait_ms": 0, "first_audio_ms": 3}})
    rec.see({"type": "transcript", "text": "Haan main Rahul"})
    turn = {
        "say": "Kal shaam book kar diya",
        "tools": [{"name": "reschedule", "result": {"ok": True}}],
        "cost_usd": 0.0002,
    }
    rec.see({"type": "agent", "turn": turn})
    rec.see({"type": "turn_timings", "timings": {"endpoint_wait_ms": 400, "first_audio_ms": 520.0}})
    rec.see({"type": "dms", "shipment": {"status": "RESCHEDULED"}})
    rec.see({"type": "something we do not log"})
    rec.finish()
    [row] = log.recent()
    assert row["outcome"] == "RESCHEDULED" and row["turns"] == 1 and row["median_answer_ms"] == 520.0
    assert row["cost_usd"] == 0.0002 and row["ended_at"]
    call = log.get(row["id"])
    assert [(x["who"], x["text"]) for x in call["lines"]] == [
        ("agent", "Namaste"),
        ("customer", "Haan main Rahul"),
        ("agent", "Kal shaam book kar diya"),
    ]
    assert call["lines"][2]["tools"] == [{"name": "reschedule", "ok": True}]


def test_a_broken_message_never_breaks_the_call():
    log = CallLog()
    rec = Recorder(log, log.start("AWB1001", "Rahul Verma", "hinglish", "keyword"))
    rec.see({"type": "agent"})  # no "turn": ignored, no exception
    rec.finish()
    assert log.recent()[0]["outcome"] == "NO_RESULT"


def test_live_calls_show_up_in_the_api_with_interruptions():
    with TestClient(app) as client:
        app.state.rescue_brain = KeywordBrain()
        app.state.make_endpointer = EnergyEndpointer
        app.state.call_log = CallLog()
        app.state.speech = LongVoiceSpeech(["Haan, main Rahul"])
        with client.websocket_connect("/ws/duplex") as ws:
            ws.send_json({"type": "start", "awb": "AWB1001"})
            call_id = read_until_type(ws, "call")[-1]["call_id"]
            read_until_type(ws, "audio_start")
            ws.send_bytes(utterance())  # talk over the greeting
            read_until_type(ws, "turn_timings")
        calls = client.get("/api/calls").json()
        assert calls[0]["id"] == call_id and calls[0]["interruptions"] == 1 and calls[0]["ended_at"]
        lines = client.get(f"/api/calls/{call_id}").json()["lines"]
        assert lines[0]["who"] == "agent" and lines[0]["heard"] is not None  # the greeting, cut off
        assert lines[1] == {**lines[1], "who": "customer", "text": "Haan, main Rahul"}
        assert client.get("/api/calls/nope").status_code == 404
