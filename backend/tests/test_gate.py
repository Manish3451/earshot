"""The access code and the activity clock, on a tiny app (the real app is open in tests: no ACCESS_CODE)."""

import time

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.gate import Activity, Gate


def make(code: str = "s3cret"):
    inner = FastAPI()

    @inner.get("/api/health")
    def health():
        return {"ok": True}

    @inner.get("/api/calls")
    def calls():
        return []

    @inner.get("/")
    def page():
        return {"ui": True}

    @inner.websocket("/ws/duplex")
    async def ws(sock: WebSocket):
        await sock.accept()
        await sock.send_json({"hello": activity.calls})
        await sock.close()

    activity = Activity()
    inner.add_middleware(Gate, code=code, activity=activity)
    return TestClient(inner), activity


def test_health_and_the_page_are_open_but_the_api_needs_the_code():
    client, _ = make()
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/api/calls").status_code == 401
    assert client.get("/api/calls", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/calls", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/api/calls?code=s3cret").status_code == 200


def test_a_live_call_needs_the_code_and_counts_as_activity():
    client, activity = make()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/duplex") as ws:
            ws.receive_json()
    activity.last = time.time() - 600
    with client.websocket_connect("/ws/duplex?code=s3cret") as ws:
        assert ws.receive_json() == {"hello": 1}  # while the call is open, it counts
    assert activity.calls == 0 and activity.snapshot()["idle_s"] < 5


def test_no_code_set_means_open():
    client, _ = make(code="")
    assert client.get("/api/calls").status_code == 200
