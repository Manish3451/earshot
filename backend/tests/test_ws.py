import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.voice.models import SimulatedModel


@pytest.fixture
def client():
    with TestClient(app) as c:
        app.state.model = SimulatedModel(first_token_s=0.01, word_s=0.001, jitter=0.0)
        yield c


def events_until_done(ws):
    out = []
    while True:
        e = ws.receive_json()
        out.append(e)
        if e["type"] in ("done", "error"):
            return out


def test_config_says_when_the_model_is_simulated(client):
    r = client.get("/api/config").json()
    assert r["simulated"] is True and "simulated" in r["model"]


def test_a_turn_over_the_websocket(client):
    with client.websocket_connect("/ws/talk") as ws:
        ws.send_json({"type": "turn", "text": "Paracetamol hai?", "mode": "stream"})
        events = events_until_done(ws)
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert "delta" in kinds and "sentence" in kinds
    assert kinds.index("sentence") < len(kinds) - 2  # a sentence arrives before the last delta
    t = events[-1]["timings"]
    assert t["simulated"] and t["speak_at_ms"] == t["first_sentence_ms"]


def test_memory_lasts_for_the_connection(client):
    with client.websocket_connect("/ws/talk") as ws:
        for _ in range(2):
            ws.send_json({"type": "turn", "text": "hello", "mode": "full"})
            assert events_until_done(ws)[-1]["type"] == "done"


def test_bad_messages_get_an_error_and_the_session_survives(client):
    with client.websocket_connect("/ws/talk") as ws:
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "turn", "text": "x" * 501})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "turn", "text": "ok", "mode": "full"})
        assert events_until_done(ws)[-1]["type"] == "done"


def test_results_endpoint(client):
    r = client.get("/api/results").json()
    assert set(r) == {"results", "splitter", "load"}


class RecordingModel(SimulatedModel):
    def __init__(self):
        super().__init__(first_token_s=0.0, word_s=0.0, jitter=0.0)
        self.seen = []

    def stream(self, messages):
        self.seen.append(len(messages))
        return super().stream(messages)


def test_memory_flag_controls_what_the_model_sees(client):
    app.state.model = rec = RecordingModel()
    with client.websocket_connect("/ws/talk") as ws:
        for memory in (True, True, False):
            ws.send_json({"type": "turn", "text": "namaste", "mode": "full", "memory": memory})
            assert events_until_done(ws)[-1]["type"] == "done"
    # system + user, then + 1 earlier exchange, then memory off: system + user again
    assert rec.seen == [2, 4, 2]
