"""POST /api/speech/prewake: open without a login, so it must cap what strangers can spend on the GPU."""

import time

from fastapi.testclient import TestClient

from app.api import rescue_routes
from app.api.rescue_routes import PREWAKE_COOLDOWN_S, PREWAKE_PER_DAY, Prewake
from app.main import app


def test_cooldown_then_daily_cap():
    p = Prewake()
    assert p.allow(1000.0, "2027-01-02") is None
    assert p.allow(1000.0 + PREWAKE_COOLDOWN_S - 1, "2027-01-02") == "cooldown"
    t = 1000.0
    for _ in range(PREWAKE_PER_DAY - 1):
        t += PREWAKE_COOLDOWN_S
        assert p.allow(t, "2027-01-02") is None
    assert p.allow(t + PREWAKE_COOLDOWN_S, "2027-01-02") == "daily_cap"
    assert p.allow(t + 2 * PREWAKE_COOLDOWN_S, "2027-01-03") is None  # a new day resets the count


def test_local_speech_needs_no_waking():
    with TestClient(app) as c:
        r = c.post("/api/speech/prewake")
    assert r.status_code == 202 and r.json() == {"started": False, "reason": "not_needed"}


class Sleepy:
    def __init__(self):
        self.waited: list[float] = []

    async def health(self, timeout: float = 5.0):
        self.waited.append(timeout)
        return {"ok": True}


def test_a_visitor_wakes_the_gpu_once_then_the_cooldown_holds(monkeypatch):
    modal = rescue_routes.get_settings().model_copy(update={"speech_url": "https://x--speech.modal.run"})
    monkeypatch.setattr(rescue_routes, "get_settings", lambda: modal)
    monkeypatch.setattr(rescue_routes, "PREWAKE", Prewake())
    with TestClient(app) as c:
        sleepy = Sleepy()
        real, app.state.speech = app.state.speech, sleepy
        try:
            first = c.post("/api/speech/prewake").json()
            second = c.post("/api/speech/prewake").json()
            for _ in range(50):
                if sleepy.waited:
                    break
                time.sleep(0.01)
        finally:
            app.state.speech = real
    assert first == {"started": True, "reason": None}
    assert second == {"started": False, "reason": "cooldown"}
    assert sleepy.waited == [rescue_routes.PREWAKE_WAIT_S]
