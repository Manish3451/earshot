"""The GPU switch. The real stop command is never run here: stop_pod is replaced."""

from fastapi.testclient import TestClient

from app.api import gpu_routes
from app.api.gpu_routes import pod_env
from app.main import app


def test_on_a_mac_there_is_nothing_to_turn_off(monkeypatch):
    monkeypatch.setattr(gpu_routes, "pod_env", lambda: {})
    with TestClient(app) as client:
        assert client.get("/api/gpu").json()["on_runpod"] is False
        assert client.post("/api/gpu/stop").status_code == 400


def test_the_switch_is_off_unless_asked_for(monkeypatch):
    monkeypatch.delenv("GPU_SWITCH", raising=False)
    monkeypatch.setattr(gpu_routes, "pod_env", lambda: {"RUNPOD_POD_ID": "pod1"})
    with TestClient(app) as client:
        assert client.get("/api/gpu").json()["switch"] is False
        assert client.post("/api/gpu/stop").status_code == 403


def test_on_a_pod_the_button_stops_this_pod(monkeypatch):
    monkeypatch.setenv("GPU_SWITCH", "true")
    stopped = []

    async def fake_stop(env):
        stopped.append(env["RUNPOD_POD_ID"])

    monkeypatch.setattr(gpu_routes, "pod_env", lambda: {"RUNPOD_POD_ID": "pod1", "RUNPOD_API_KEY": "k"})
    monkeypatch.setattr(gpu_routes, "stop_pod", fake_stop)
    with TestClient(app) as client:
        info = client.get("/api/gpu").json()
        assert info["switch"] is True and info["pod_id"] == "pod1" and "RUNPOD_API_KEY" not in str(info)
        assert client.post("/api/gpu/stop").json()["stopping"] is True
    assert stopped == ["pod1"]


def test_pod_env_reads_the_main_process_environment(tmp_path, monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("RUNPOD_"):
            monkeypatch.delenv(k)
    f = tmp_path / "environ"
    f.write_bytes(b"PATH=/bin\0RUNPOD_POD_ID=abc\0RUNPOD_API_KEY=secret\0")
    assert pod_env(f) == {"RUNPOD_POD_ID": "abc", "RUNPOD_API_KEY": "secret"}
    assert pod_env(tmp_path / "missing") == {}
