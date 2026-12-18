"""Waking the voice: on Modal the GPU sleeps, and the health request itself wakes it, so wake=true waits longer."""

from fastapi.testclient import TestClient

from app.api.rescue_routes import WAKE_S
from app.main import app


class Sleepy:
    """A speech side that records how long the app was willing to wait."""

    def __init__(self):
        self.waited: list[float] = []

    async def health(self, timeout: float = 5.0):
        self.waited.append(timeout)
        return {"ok": True, "stt": "x", "tts": "y", "device": "cuda"}


def test_asking_is_quick_and_waking_waits_long():
    with TestClient(app) as c:
        sleepy = Sleepy()
        real, app.state.speech = app.state.speech, sleepy
        try:
            assert c.get("/api/rescue/speech").json()["ok"] is True
            assert c.get("/api/rescue/speech?wake=true").json()["ok"] is True
        finally:
            app.state.speech = real
    assert sleepy.waited == [5.0, WAKE_S] and WAKE_S > 30


def test_the_page_is_told_whether_the_gpu_sleeps():
    with TestClient(app) as c:
        assert c.get("/api/rescue/speech").json()["sleeps"] is False  # tests use local speech, not Modal
