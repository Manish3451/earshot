"""Supabase login (M3): the token check, the gate with it, the per-user call log, and the daily limit. No network:
tokens are signed here with a test key, and Supabase's REST API is a fake (httpx.MockTransport)."""

import asyncio
import json
import time
from datetime import UTC, datetime

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, Request, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.calllog import CallLog
from app.core.auth import User, Verifier
from app.core.gate import Activity, Gate
from app.main import app
from app.rescue.brains import KeywordBrain
from app.supabase_log import SupabaseCallLog, india_midnight_utc
from tests.test_duplex import EnergyEndpointer, LongVoiceSpeech

URL = "https://demo.supabase.co"
KEY = ec.generate_private_key(ec.SECP256R1())  # stands in for Supabase's signing key
OTHER = ec.generate_private_key(ec.SECP256R1())  # someone else's key: a forged token


class FakeKeys:
    """What PyJWKClient gives the Verifier: Supabase's public key for this token."""

    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})()


def token(key=KEY, **over):
    claims = {"sub": "user-1", "email": "me@example.com", "aud": "authenticated", "iss": URL + "/auth/v1",
              "exp": int(time.time()) + 3600} | over  # fmt: skip
    return jwt.encode(claims, key, algorithm="ES256")


VERIFIER = Verifier(URL, jwks=FakeKeys())


def test_a_good_token_names_the_user():
    assert VERIFIER.verify(token()) == User(id="user-1", email="me@example.com")


@pytest.mark.parametrize(
    "bad",
    [
        token(key=OTHER),  # forged: not signed by Supabase
        token(exp=int(time.time()) - 10),  # expired
        token(aud="anon"),  # the public key's token, not a logged-in user
        token(iss="https://evil.supabase.co/auth/v1"),  # another project
        "not-a-token",
    ],
)
def test_bad_tokens_are_refused(bad):
    assert VERIFIER.verify(bad) is None


def gated():
    inner = FastAPI()

    @inner.get("/api/calls")
    def calls(request: Request):
        return {"user": request.state.user.email}

    @inner.get("/api/auth/config")
    def config():
        return {"mode": "supabase"}

    @inner.websocket("/ws/duplex")
    async def ws(sock: WebSocket):
        await sock.accept()
        await sock.send_json({"user": sock.state.user.id})
        await sock.close()

    inner.add_middleware(Gate, code="", activity=Activity(), verifier=VERIFIER)
    return TestClient(inner)


def test_the_gate_lets_in_only_logged_in_users_and_says_who():
    client = gated()
    assert client.get("/api/auth/config").status_code == 200  # how to log in: open
    assert client.get("/api/calls").status_code == 401
    assert client.get("/api/calls", headers={"Authorization": f"Bearer {token(key=OTHER)}"}).status_code == 401
    r = client.get("/api/calls", headers={"Authorization": f"Bearer {token()}"})
    assert r.status_code == 200 and r.json() == {"user": "me@example.com"}
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/duplex") as ws:
            ws.receive_json()
    with client.websocket_connect(f"/ws/duplex?code={token()}") as ws:  # a WebSocket sends it in the URL
        assert ws.receive_json() == {"user": "user-1"}


def fake_supabase(sent: list, rows=None, count=0):
    def handle(req: httpx.Request) -> httpx.Response:
        sent.append((req.method, req.url.path, dict(req.url.params), json.loads(req.content) if req.content else None))
        assert req.headers["apikey"] == "sb_secret_test"
        if req.method == "GET" and req.headers.get("prefer") == "count=exact":
            return httpx.Response(200, json=[], headers={"content-range": f"0-0/{count}"})
        if req.method == "GET":
            return httpx.Response(200, json=rows or [])
        return httpx.Response(201)

    return SupabaseCallLog(URL, "sb_secret_test", http=httpx.AsyncClient(transport=httpx.MockTransport(handle)))


def test_the_supabase_log_writes_a_call_in_order_under_its_owner():
    sent: list = []

    async def go():
        log = fake_supabase(sent)
        call_id = log.start("AWB1001", "Rahul", "hinglish", "keyword", user_id="user-1", case_id="failed_delivery")
        line = log.add_line(call_id, 1, "agent", "नमस्ते", [{"name": "reschedule", "ok": True}])
        log.update_line(line, timings={"first_audio_ms": 500})
        log.finish(call_id, outcome="RESCHEDULED", turns=1)
        await log.drain()
        return call_id

    call_id = asyncio.run(go())
    assert [(m, p) for m, p, _, _ in sent] == [
        ("POST", "/rest/v1/calls"),
        ("POST", "/rest/v1/lines"),
        ("PATCH", "/rest/v1/lines"),
        ("PATCH", "/rest/v1/calls"),
    ]
    assert sent[0][3]["user_id"] == "user-1" and sent[0][3]["id"] == call_id
    assert sent[1][3]["tools"] == [{"name": "reschedule", "ok": True}]
    assert sent[2][2] == {"call_id": f"eq.{call_id}", "n": "eq.1"}
    assert sent[3][2] == {"id": f"eq.{call_id}"} and sent[3][3]["outcome"] == "RESCHEDULED"


def test_a_call_with_no_owner_is_not_written():
    sent: list = []

    async def go():
        log = fake_supabase(sent)
        call_id = log.start("AWB1001", "Rahul", "hinglish", "keyword")
        log.add_line(call_id, 1, "agent", "नमस्ते")
        log.finish(call_id, outcome="NO_RESULT")
        await log.drain()

    asyncio.run(go())
    assert sent == []


def test_reads_ask_only_for_this_persons_calls():
    sent: list = []

    async def go():
        log = fake_supabase(sent, count=7)
        await log.recent_for(10, "user-1")
        used = await log.calls_today("user-1")
        assert await log.recent_for(10, None) == []  # nobody logged in: nothing
        return used

    assert asyncio.run(go()) == 7
    assert sent[0][2]["user_id"] == "eq.user-1" and sent[0][2]["order"] == "started_at.desc"
    assert sent[1][2]["user_id"] == "eq.user-1" and sent[1][2]["started_at"].startswith("gte.")


def test_a_day_starts_at_midnight_india_time():
    # 20:00 UTC on the 18th is 01:30 on the 19th in India: the day began at 18:30 UTC on the 18th
    assert india_midnight_utc(datetime(2026, 12, 18, 20, 0, tzinfo=UTC)) == "2026-12-18T18:30:00+00:00"
    assert india_midnight_utc(datetime(2026, 12, 18, 10, 0, tzinfo=UTC)) == "2026-12-17T18:30:00+00:00"


class FullLog(CallLog):
    async def calls_today(self, user_id: str) -> int:
        return 20  # this person used all of today's calls


def with_user(asgi, user):
    """The real app, as if the gate had let this person in."""

    async def wrapped(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope.setdefault("state", {})["user"] = user
        await asgi(scope, receive, send)

    return wrapped


def test_the_daily_limit_stops_a_new_live_call():
    with TestClient(with_user(app, User("user-1", "me@example.com"))) as client:
        app.state.rescue_brain = KeywordBrain()
        app.state.make_endpointer = EnergyEndpointer
        app.state.speech = LongVoiceSpeech(["Haan"])
        app.state.call_log = FullLog()
        with client.websocket_connect("/ws/duplex") as ws:
            ws.send_json({"type": "start", "awb": "AWB1001"})
            msg = ws.receive_json()
            while msg["type"] != "error":
                msg = ws.receive_json()
            assert "daily limit reached: 20" in msg["message"]
        me = client.get("/api/me").json()
        assert me == {"email": "me@example.com", "calls_today": 20, "daily_limit": 20}
