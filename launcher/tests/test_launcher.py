"""The launcher against a fake RunPod: the right code wakes the pod, the phases go stopped → ready."""

import httpx
import pytest
from fastapi.testclient import TestClient

import app as launcher


class FakeRunPod:
    def __init__(self):
        self.status, self.runtime, self.voice_ok, self.resumed = "EXITED", None, False, 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.runpod.io":
            assert request.headers["authorization"] == "Bearer rp-key"
            q = request.read().decode()
            if "podStop" in q:
                self.stopped = getattr(self, "stopped", 0) + 1
                self.status = "EXITED"
                return httpx.Response(200, json={"data": {"podStop": {"id": "pod1", "desiredStatus": "EXITED"}}})
            if "podResume" in q:
                self.resumed += 1
                self.status = "RUNNING"
                return httpx.Response(200, json={"data": {"podResume": {"id": "pod1", "desiredStatus": "RUNNING"}}})
            pod = {"id": "pod1", "desiredStatus": self.status, "runtime": self.runtime}
            return httpx.Response(200, json={"data": {"pod": pod}})
        assert str(request.url) == "https://pod1-8000.proxy.runpod.net/api/rescue/speech"
        if not self.voice_ok:
            return httpx.Response(502)
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "open sesame")
    fake = FakeRunPod()
    launcher.app.state.pods = launcher.Pods("rp-key", "pod1", httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    launcher.tries.clear()
    yield TestClient(launcher.app), fake
    del launcher.app.state.pods


def test_the_page_and_health_are_open(setup):
    client, _ = setup
    assert "Start GPU" in client.get("/").text
    assert client.get("/health").json() == {"status": "ok"}


def test_wrong_code_never_touches_runpod(setup):
    client, fake = setup
    assert client.post("/api/start", json={"code": "nope"}).status_code == 401
    assert client.get("/api/status?code=nope").status_code == 401
    assert fake.resumed == 0


def test_guessing_is_cut_off(setup):
    client, _ = setup
    for _ in range(launcher.MAX_TRIES):
        client.post("/api/start", json={"code": "guess"})
    assert client.post("/api/start", json={"code": "open sesame"}).status_code == 429


def test_start_wakes_the_pod_and_status_walks_to_ready(setup):
    client, fake = setup
    q = "/api/status?code=open%20sesame"
    assert client.get(q).json()["phase"] == "stopped"
    assert client.post("/api/start", json={"code": "open sesame"}).json() == {"started": True}
    assert fake.resumed == 1
    assert client.get(q).json()["phase"] == "booting"  # RUNNING, but the machine has no runtime yet
    fake.runtime = {"uptimeInSeconds": 20}
    assert client.get(q).json()["phase"] == "loading"  # app not answering yet: models loading
    fake.voice_ok = True
    ready = client.get(q).json()
    assert ready["phase"] == "ready" and ready["app_url"] == "https://pod1-8000.proxy.runpod.net/?code=open%20sesame"
    client.post("/api/start", json={"code": "open sesame"})
    assert fake.resumed == 1  # already running: no second resume


def test_runpod_errors_come_back_readable(setup):
    client, _ = setup

    def broken(request):
        return httpx.Response(200, json={"errors": [{"message": "There are no longer any instances available"}]})

    launcher.app.state.pods.http = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    r = client.post("/api/start", json={"code": "open sesame"})
    assert r.status_code == 502 and "no longer any instances" in r.json()["detail"]


def test_stop_turns_a_running_pod_off_and_needs_the_code(setup):
    client, fake = setup
    assert client.post("/api/stop", json={"code": "nope"}).status_code == 401
    client.post("/api/stop", json={"code": "open sesame"})
    assert getattr(fake, "stopped", 0) == 0  # already off: nothing to do
    client.post("/api/start", json={"code": "open sesame"})
    assert client.post("/api/stop", json={"code": "open sesame"}).json() == {"stopped": True}
    assert fake.stopped == 1 and client.get("/api/status?code=open%20sesame").json()["phase"] == "stopped"
