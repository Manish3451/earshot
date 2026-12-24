"""The Continuity handoff: jobs in, a freight call with the keyword brain, events out. No real network, no LLM.

POST /api/handoff/jobs ──► /ws/rescue (or /ws/duplex) start {awb: job_id, case: freight_followup}
    ──► opening spoken ──► "Yeah, $300 is fine" ──► confirmation ──► POST to the fake Continuity (MockTransport)
    ──► call closes ──► "ended", exactly once
"""

import asyncio
import json
import time

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.rescue_routes import fresh_dms
from app.core.config import get_settings
from app.duplex.endpoint import RATE, EnergyEndpointer
from app.handoff import events
from app.handoff.store import JOBS
from app.main import app
from app.rescue.agent import RescueCall
from app.rescue.brains import KeywordBrain
from app.rescue.cases import CASES

SECRET = "test-handoff-secret"
CALLBACK = "http://continuity.test/api/integrations/earshot/events"


def job(**over):
    j = {
        "job_id": "J3f9a1c2b7e4d",
        "task_id": "LD-1042:DETENTION_OVERCLAIMED",
        "load_id": "LD-1042",
        "exception_code": "DETENTION_OVERCLAIMED",
        "broker": "Sample Freight Brokerage LLC",
        "contact": {"name": "Chris Malone", "company": "Prairie Line Carriers LLC", "phone": "(555) 010-4477"},
        "ask": "Ask them to accept $300 detention or send proof of the extra time.",
        "facts": {"load_id": "LD-1042", "claimed": 350.0, "allowed": 300.0, "hours_at_receiver": 6},
        "allowed": ["DETENTION_ACCEPTED", "DETENTION_DISPUTED", "NO_ANSWER", "CALLBACK", "WRONG_CONTACT", "ESCALATE"],
        "opening": "Hi Chris, this is an automated billing assistant for Sample Freight Brokerage LLC, calling about "
        "load LD-1042. Do you have a minute?",
        "callback_url": CALLBACK,
    }
    return {**j, **over}


@pytest.fixture
def posted(monkeypatch):
    """A fake Continuity: every event POST lands in this list (with the secret header it carried)."""
    got: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        got.append({"url": str(request.url), "secret": request.headers.get("x-handoff-secret"),
                    **json.loads(request.content)})  # fmt: skip
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(events, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(events, "BACKOFF_S", 0.0)
    return got


@pytest.fixture
def client(monkeypatch, posted):
    monkeypatch.setattr(get_settings(), "handoff_secret", SecretStr(SECRET))
    monkeypatch.setattr(get_settings(), "continuity_url", "")
    JOBS.clear()
    with TestClient(app) as c:
        app.state.rescue_brain = KeywordBrain()
        yield c
    JOBS.clear()


def create(c, **over):
    r = c.post("/api/handoff/jobs", json=job(**over), headers={"X-Handoff-Secret": SECRET})
    assert r.status_code == 200, r.text
    return r.json()


def wait_for(check, seconds: float = 2.0) -> None:
    """Events travel in the background: give them a moment (the test client's event loop runs in another thread)."""
    end = time.time() + seconds
    while time.time() < end and not check():
        time.sleep(0.01)


# ---- the endpoints -------------------------------------------------------------------------------


def test_the_secret_is_checked(client, monkeypatch):
    assert client.post("/api/handoff/jobs", json=job()).status_code == 401
    assert client.post("/api/handoff/jobs", json=job(), headers={"X-Handoff-Secret": "nope"}).status_code == 401
    monkeypatch.setattr(get_settings(), "handoff_secret", None)
    r = client.post("/api/handoff/jobs", json=job(), headers={"X-Handoff-Secret": SECRET})
    assert r.status_code == 503 and r.json()["detail"] == "handoff not configured"


def test_create_then_get_a_job_without_its_callback_url(client):
    made = create(client)
    assert made == {"job_id": "J3f9a1c2b7e4d", "url": "http://testserver/?job=J3f9a1c2b7e4d#live%20call"}
    got = client.get("/api/handoff/jobs/J3f9a1c2b7e4d").json()
    assert "callback_url" not in got
    assert got["status"] == "waiting" and got["confirmations"] == [] and got["load_id"] == "LD-1042"
    assert client.get("/api/handoff/jobs/Jnope").status_code == 404
    case = next(x for x in client.get("/api/rescue/cases").json() if x["id"] == "freight_followup")
    assert case["kind"] == "freight" and case["records"][0]["ref"] == "J3f9a1c2b7e4d"


def test_callbacks_only_go_to_continuity_when_it_is_set(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "continuity_url", "http://continuity.test")
    bad = client.post(
        "/api/handoff/jobs", json=job(callback_url="http://evil.test/x"), headers={"X-Handoff-Secret": SECRET}
    )
    assert bad.status_code == 422
    create(client, callback_url="")  # empty: Continuity's own events endpoint
    assert JOBS.get("J3f9a1c2b7e4d")["callback_url"] == CALLBACK


# ---- a whole text call ---------------------------------------------------------------------------


def agent_turn(ws):
    turn = ws.receive_json()
    assert turn["type"] == "agent", turn
    snap = ws.receive_json()
    assert snap["type"] == "dms"
    return turn["turn"], snap


def test_a_freight_text_call_records_reports_and_ends_once(client, posted):
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup", "voice": "us_female"})
        started = ws.receive_json()
        assert started["type"] == "call" and started["case"]["kind"] == "freight"
        greet, snap = agent_turn(ws)
        assert greet["say"] == job()["opening"]  # word for word: code says it, not the model
        assert snap["shipment"]["load_id"] == "LD-1042" and snap["outcome"] is None
        assert client.get("/api/handoff/jobs/J3f9a1c2b7e4d").json()["status"] == "in_call"
        ws.send_json({"type": "say", "text": "Yeah, $300 is fine."})
        final, snap = agent_turn(ws)
        assert final["done"] and final["stage"] == "CLOSE" and "$300" in final["say"]
        assert snap["outcome"] == {"title": "Detention accepted", "text": "Agreed at $300.", "tone": "success"}
        assert snap["confirmations"] == [
            {"type": "DETENTION_ACCEPTED", "value": {"amount": 300}, "quote": "Yeah, $300 is fine."}
        ]
    wait_for(lambda: len(posted) >= 2)
    time.sleep(0.1)  # the socket closing must NOT send a second "ended"
    assert [p["event"] for p in posted] == ["confirmation", "ended"]
    conf, ended = posted
    assert conf["url"] == CALLBACK and conf["secret"] == SECRET
    assert conf["confirmation"] == {
        "type": "DETENTION_ACCEPTED",
        "value": {"amount": 300},
        "quote": "Yeah, $300 is fine.",
    }
    assert conf["call"]["mode"] == "earshot:text" and conf["call"]["brain"] == "keyword"
    assert conf["call"]["voice"] == "us_female" and conf["call"]["ended_at"] is None
    assert conf["task_id"] == "LD-1042:DETENTION_OVERCLAIMED" and conf["load_id"] == "LD-1042"
    assert ended["call"]["ended_at"] and "confirmation" not in ended
    assert ended["call"]["turns"][:2] == [
        {"speaker": "agent", "text": job()["opening"]},
        {"speaker": "party", "text": "Yeah, $300 is fine."},
    ]
    assert ended["call"]["turns"][-1]["speaker"] == "agent"  # the goodbye
    assert client.get("/api/handoff/jobs/J3f9a1c2b7e4d").json()["status"] == "ended"


def test_hanging_up_mid_call_sends_ended_once(client, posted):
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": "Who is this again?"})
        turn, _ = agent_turn(ws)
        assert not turn["done"] and "$300" in turn["say"]  # the keyword brain asks the question again
    wait_for(lambda: len(posted) >= 1)
    time.sleep(0.1)
    assert [p["event"] for p in posted] == ["ended"]
    assert posted[0]["call"]["turns"][1] == {"speaker": "party", "text": "Who is this again?"}


@pytest.mark.parametrize(
    "said,kind,value",
    [
        ("I'm driving, call me back tomorrow.", "CALLBACK", {"when": "tomorrow"}),
        ("Sorry, wrong person, Chris doesn't work here.", "WRONG_CONTACT", {}),
        ("No way, we were there seven hours. I'll send the logs.", "DETENTION_DISPUTED", None),
    ],
)
def test_the_keyword_brain_handles_the_other_answers(client, posted, said, kind, value):
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": said})
        final, snap = agent_turn(ws)
    assert final["done"]
    got = snap["confirmations"][-1]
    assert got["type"] == kind and got["quote"] in said
    if value is not None:
        assert got["value"] == value


def test_a_pod_job_hears_a_promise_to_send(client, posted):
    create(
        client, exception_code="POD_MISSING", allowed=["POD_WILL_SEND", "POD_SENT", "CALLBACK", "ESCALATE"], facts={}
    )
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": "Sure, I'll email it tonight."})
        _, snap = agent_turn(ws)
    assert snap["confirmations"][-1] == {
        "type": "POD_WILL_SEND",
        "value": {"by": "tonight"},
        "quote": "Sure, I'll email it tonight.",
    }


def test_an_angry_carrier_is_handed_to_a_person(client, posted):
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": "This is ridiculous, stop calling me!"})
        final, snap = agent_turn(ws)
    assert final["done"] and final["stage"] == "ESCALATE"
    assert snap["confirmations"][-1]["type"] == "ESCALATE" and snap["outcome"]["title"] == "Handed to a person"


# ---- the checks on every confirmation ----------------------------------------------------------


def freight_call(heard: list[str], **over) -> RescueCall:
    JOBS.create(job(**over))
    call = RescueCall(fresh_dms(), "J3f9a1c2b7e4d", KeywordBrain(), case=CASES["freight_followup"], voice="us_female")
    call.toolbox.customer_spoke = True
    call.toolbox.heard.extend(heard)
    return call


def test_an_invented_quote_is_refused(client):
    call = freight_call(["Let me check with my manager."])
    r = call.toolbox.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 300},
                                                 "quote": "Yes, $300 is fine"})  # fmt: skip
    assert r["ok"] is False and "not in anything the person said" in r["error"]
    assert JOBS.get("J3f9a1c2b7e4d")["confirmations"] == []


def test_quotes_ignore_case_and_spacing(client):
    call = freight_call(["Yeah,   $300 is FINE by me."])
    r = call.toolbox.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 300},
                                                 "quote": "yeah, $300 is fine"})  # fmt: skip
    assert r["ok"] is True


def test_a_type_not_allowed_on_the_job_is_refused(client):
    call = freight_call(["I'll send the POD tomorrow."])
    r = call.toolbox.run(
        "record_confirmation", {"type": "POD_WILL_SEND", "value": {"by": "tomorrow"}, "quote": "I'll send the POD"}
    )
    assert r["ok"] is False and "not allowed" in r["error"]


def test_an_amount_above_the_rate_confirmation_is_refused(client):
    call = freight_call(["Okay, $350 works."])
    r = call.toolbox.run(
        "record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 350}, "quote": "$350 works"}
    )
    assert r["ok"] is False and "above what the rate confirmation allows" in r["error"]


def test_bad_arguments_never_raise(client):
    call = freight_call(["yes"])
    for args in ({}, {"type": None, "quote": 5}, {"type": "DETENTION_ACCEPTED", "value": {"amount": "lots"},
                                                   "quote": "yes"}):  # fmt: skip
        assert call.toolbox.run("record_confirmation", args)["ok"] is False
    assert call.toolbox.run("reschedule", {"slot_id": 1})["ok"] is False  # not a freight tool


def test_finish_sends_ended_once(client):
    call = freight_call([])
    call.finish()
    call.finish()
    assert call.handoff is not None and call.handoff.sent == ["ended"]


# ---- the sender ----------------------------------------------------------------------------------


def test_the_sender_retries_twice_then_gives_up_without_raising(monkeypatch):
    monkeypatch.setattr(get_settings(), "handoff_secret", SecretStr(SECRET))
    monkeypatch.setattr(events, "BACKOFF_S", 0.0)
    answers = [500, 500, 200]
    tries = []

    def handler(request: httpx.Request) -> httpx.Response:
        tries.append(1)
        return httpx.Response(answers.pop(0) if answers else 503)

    monkeypatch.setattr(events, "TRANSPORT", httpx.MockTransport(handler))
    assert asyncio.run(events.deliver(CALLBACK, {"event": "ended"})) is True and len(tries) == 3
    tries.clear()
    assert asyncio.run(events.deliver(CALLBACK, {"event": "ended"})) is False and len(tries) == 3

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(events, "TRANSPORT", httpx.MockTransport(down))
    assert asyncio.run(events.deliver(CALLBACK, {"event": "ended"})) is False


def test_nothing_is_sent_without_a_secret(monkeypatch):
    monkeypatch.setattr(get_settings(), "handoff_secret", None)
    monkeypatch.setattr(events, "TRANSPORT", httpx.MockTransport(lambda r: pytest.fail("must not post")))
    assert asyncio.run(events.deliver(CALLBACK, {"event": "ended"})) is False


# ---- a live (duplex) call ------------------------------------------------------------------------


class FakeSpeech:
    def __init__(self, heard: list[str]):
        self.heard, self.spoken = list(heard), []

    async def stt(self, pcm16k: bytes, language: str = "Hindi") -> dict:
        return {"text": self.heard.pop(0) if self.heard else "", "ms": 5.0}

    async def tts(self, text: str, language: str, voice: str | None = None):
        self.spoken.append(text)
        yield b"\x01\x00" * 480

    async def aclose(self) -> None:
        return None


def tone(ms: int) -> bytes:
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * 0.2 * 32767).astype(np.int16).tobytes()


def read_until(ws, state: str) -> list[dict]:
    msgs = []
    while True:
        m = ws.receive()
        if m.get("bytes") is not None:
            continue
        msg = json.loads(m["text"])
        msgs.append(msg)
        assert msg["type"] != "error", msg
        if msg["type"] == "state" and msg["state"] == state:
            return msgs


def test_a_live_freight_call_reports_mode_live(client, posted):
    create(client)
    speech = FakeSpeech(["Yeah, 300 is fine."])
    app.state.speech = speech
    app.state.make_endpointer = EnergyEndpointer
    silence = np.zeros(int(RATE * 0.9), dtype=np.int16).tobytes()
    with client.websocket_connect("/ws/duplex") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup", "voice": "female"})
        read_until(ws, "listening")
        assert speech.spoken and "automated billing assistant" in " ".join(speech.spoken)
        ws.send_bytes(silence[:4800] + tone(800) + silence)
        msgs = read_until(ws, "ended")
    assert any(m["type"] == "dms" and m["confirmations"] for m in msgs)
    wait_for(lambda: len(posted) >= 2)
    time.sleep(0.1)
    assert [p["event"] for p in posted] == ["confirmation", "ended"]
    assert posted[0]["call"]["mode"] == "earshot:live" and posted[0]["call"]["voice"] == "us_female"


@pytest.mark.parametrize("said", ["Yeah this is Chris.", "Yes, speaking.", "Hmm, maybe, let me check with my driver."])
def test_greetings_and_hedges_are_not_a_yes(client, posted, said):
    """Found in the end-to-end test: "Yeah this is Chris" was recorded as accepting $300. It must not be."""
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": said})
        final, snap = agent_turn(ws)
    assert not final["done"]  # the agent asks again instead of hanging up
    assert snap.get("confirmations", []) == []


@pytest.mark.parametrize("said", ["Yeah this is Chris, and $300 is fine.", "Yes, that works."])
def test_a_clear_yes_still_counts(client, posted, said):
    create(client)
    with client.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "J3f9a1c2b7e4d", "case": "freight_followup"})
        ws.receive_json()
        agent_turn(ws)
        ws.send_json({"type": "say", "text": said})
        final, snap = agent_turn(ws)
    assert snap["confirmations"][-1]["type"] == "DETENTION_ACCEPTED"


# ---- the voices Continuity can pick (2026-12-24) -------------------------------------------------


@pytest.mark.parametrize("voice", ["us_female", "us_male", "us_female_2", "us_male_2", "uk_female", "uk_male"])
def test_every_english_voice_can_run_a_freight_call(client, voice):
    from app.rescue.agent import SPEAKERS

    JOBS.create(job())
    call = RescueCall(fresh_dms(), "J3f9a1c2b7e4d", KeywordBrain(), case=CASES["freight_followup"], voice=voice)
    assert call.voice == voice and call.english  # an English voice stays as picked
    assert SPEAKERS[voice].startswith(("af_", "am_", "bf_", "bm_"))  # a Kokoro voice the speech service allows


def test_each_english_voice_gets_its_own_persona_name():
    from app.rescue.agent import voiced

    text = "You are Ava, a relaxed, warm woman"
    assert voiced(text, "us_female") == text
    assert voiced(text, "us_male") == "You are Michael, a relaxed, warm man"
    assert voiced(text, "us_female_2") == "You are Bella, a relaxed, warm woman"
    assert voiced(text, "us_male_2") == "You are Ryan, a relaxed, warm man"
    assert voiced(text, "uk_female") == "You are Emma, a relaxed, warm woman"
    assert voiced(text, "uk_male") == "You are George, a relaxed, warm man"


def test_a_hindi_voice_on_a_freight_call_becomes_its_us_twin(client):
    JOBS.create(job())
    call = RescueCall(fresh_dms(), "J3f9a1c2b7e4d", KeywordBrain(), case=CASES["freight_followup"], voice="male")
    assert call.voice == "us_male"
