"""The rescue call over the WebSocket, with the keyword baseline (no key, no cost)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rescue.brains import KeywordBrain


@pytest.fixture
def client():
    with TestClient(app) as c:
        app.state.rescue_brain = KeywordBrain()
        yield c


def agent_turn(ws):
    """Read one agent turn and the DMS snapshot that follows it."""
    turn = ws.receive_json()
    assert turn["type"] == "agent", turn
    dms = ws.receive_json()
    assert dms["type"] == "dms"
    return turn["turn"], dms


def test_shipments_list(client):
    rows = client.get("/api/rescue/shipments").json()
    assert [r["awb"] for r in rows][:2] == ["AWB1001", "AWB1002"]


def test_a_whole_rescue_call(client):
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001"})
        call = ws.receive_json()
        assert call["type"] == "call" and call["simulated"] is True
        greet, _ = agent_turn(ws)
        assert "राहुल" in greet["say"] and greet["stage"] == "VERIFY"
        for line in ["Haan, main Rahul.", "Kal shaam ko bhej do."]:
            ws.send_json({"type": "say", "text": line})
            agent_turn(ws)
        ws.send_json({"type": "say", "text": "Haan."})
        final, dms = agent_turn(ws)
    assert final["done"] and final["stage"] == "CLOSE"
    assert [t["name"] for t in final["tools"]][:1] == ["reschedule"]
    assert dms["shipment"]["status"] == "RESCHEDULED" and dms["shipment"]["slot"]["start_hr"] == 17


def test_each_connection_has_its_own_data(client):
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "AWB1003"})
        ws.receive_json()
        agent_turn(ws)
        for line in ["Yes.", "I don't want it anymore."]:
            ws.send_json({"type": "say", "text": line})
            _, dms = agent_turn(ws)
        assert dms["shipment"]["status"] == "REFUSED"
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "AWB1003"})
        assert ws.receive_json()["shipment"]["status"] == "FAILED_ATTEMPT"


def test_bad_messages_get_errors_and_the_session_survives(client):
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "say", "text": "hello"})  # no call started yet
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "start", "awb": "NOPE"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "start", "awb": "AWB1001"})
        assert ws.receive_json()["type"] == "call"


def test_results_lists_saved_runs_without_transcripts(client):
    runs = client.get("/api/rescue/results").json()
    assert {r["file"] for r in runs} >= {"rescue_keyword_scripted_main.json", "rescue_keyword_scripted_alt.json"}
    assert all("rows" not in x for r in runs for x in r["runs"])


def test_rescue_brain_is_free_by_default_even_with_a_key():
    from pydantic import SecretStr

    from app.core.config import Settings

    assert Settings(llm_api_key=SecretStr("k"), _env_file=None).rescue_brain == "keyword"
