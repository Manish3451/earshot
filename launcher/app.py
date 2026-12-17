"""The launcher: a tiny always-on page (free hosting) that wakes the GPU pod and sends you to the app.

    you ─► launcher (code) ─► POST /api/start ─► RunPod API: resume the pod      (POST /api/stop: the off switch)
             │  GET /api/status every 3 s:
             │     stopped ─► booting (GPU machine starting) ─► loading (models into GPU memory) ─► ready
             ▼
           the app on the pod:  https://<pod id>-8000.proxy.runpod.net/?code=<code>

The pod stops itself after 15 idle minutes (speech/runpod/idle_stop.sh), so a forgotten tab costs nothing.
Settings (environment, never in git): RUNPOD_API_KEY, RUNPOD_POD_ID, ACCESS_CODE.
"""

from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

GRAPHQL = "https://api.runpod.io/graphql"
STATUS = "query Pod($id: String!) { pod(input: {podId: $id}) { id desiredStatus runtime { uptimeInSeconds } } }"
RESUME = "mutation Resume($id: String!) { podResume(input: {podId: $id, gpuCount: 1}) { id desiredStatus } }"
STOP = "mutation Stop($id: String!) { podStop(input: {podId: $id}) { id desiredStatus } }"
MAX_TRIES, WINDOW_S = 10, 600  # wrong codes allowed per address per 10 minutes


class Pods:
    """The two RunPod calls we need. `http` is swappable so tests never touch the real API."""

    def __init__(self, key: str, pod_id: str, http: httpx.AsyncClient | None = None):
        self.key, self.pod_id = key, pod_id
        self.http = http or httpx.AsyncClient(timeout=15)

    async def _gql(self, query: str) -> dict[str, Any]:
        r = await self.http.post(
            GRAPHQL,
            json={"query": query, "variables": {"id": self.pod_id}},
            headers={"Authorization": f"Bearer {self.key}"},
        )
        r.raise_for_status()
        body = r.json()
        if body.get("errors"):
            raise HTTPException(502, f"RunPod: {body['errors'][0].get('message', 'error')}"[:200])
        return body["data"]

    async def status(self) -> dict[str, Any]:
        return (await self._gql(STATUS))["pod"] or {}

    async def resume(self) -> None:
        await self._gql(RESUME)

    async def stop(self) -> None:
        await self._gql(STOP)

    def app_url(self) -> str:
        return f"https://{self.pod_id}-8000.proxy.runpod.net"

    async def app_phase(self, code: str) -> str:
        """loading = the pod is up but the app or its models are not yet; ready = the voice answers."""
        try:
            r = await self.http.get(f"{self.app_url()}/api/rescue/speech", headers={"Authorization": f"Bearer {code}"})
            return "ready" if r.status_code == 200 and r.json().get("ok") else "loading"
        except (httpx.HTTPError, ValueError):
            return "loading"


app = FastAPI(title="Earshot launcher")
tries: dict[str, deque[float]] = defaultdict(deque)


def pods() -> Pods:
    if not hasattr(app.state, "pods"):
        app.state.pods = Pods(os.environ["RUNPOD_API_KEY"], os.environ["RUNPOD_POD_ID"])
    return app.state.pods


def check(request: Request, code: str) -> None:
    """Right code, or 401. Too many wrong ones from one address: 429 (guessing the code takes forever)."""
    who = request.client.host if request.client else "?"
    recent = tries[who]
    while recent and recent[0] < time.time() - WINDOW_S:
        recent.popleft()
    if len(recent) >= MAX_TRIES:
        raise HTTPException(429, "too many wrong codes: wait 10 minutes")
    real = os.environ.get("ACCESS_CODE", "")
    if not real or not secrets.compare_digest(code.encode(), real.encode()):
        recent.append(time.time())
        raise HTTPException(401, "wrong access code")


@app.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/start")
async def start(request: Request, body: dict[str, str]) -> dict[str, Any]:
    check(request, body.get("code", ""))
    p = pods()
    pod = await p.status()
    if pod.get("desiredStatus") != "RUNNING":
        await p.resume()  # can fail if that machine has no free GPU right now: the message says so
    return {"started": True}


@app.post("/api/stop")
async def stop(request: Request, body: dict[str, str]) -> dict[str, Any]:
    """The off switch: stop the pod now (the network volume stays; only its storage bills)."""
    check(request, body.get("code", ""))
    p = pods()
    if (await p.status()).get("desiredStatus") == "RUNNING":
        await p.stop()
    return {"stopped": True}


@app.get("/api/status")
async def status(request: Request, code: str) -> dict[str, Any]:
    check(request, code)
    p = pods()
    pod = await p.status()
    if pod.get("desiredStatus") != "RUNNING":
        phase = "stopped"
    elif not pod.get("runtime"):
        phase = "booting"
    else:
        phase = await p.app_phase(code)
    out: dict[str, Any] = {"phase": phase, "uptime_s": (pod.get("runtime") or {}).get("uptimeInSeconds")}
    if phase == "ready":
        out["app_url"] = f"{p.app_url()}/?code={quote(code)}"
    return out
