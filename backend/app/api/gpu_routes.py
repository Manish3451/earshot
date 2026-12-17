"""The GPU switch: turn the pod off from the app ("Turn off GPU"), instead of waiting for the 15-minute auto-stop.

    UI button ─► POST /api/gpu/stop (access code) ─► 2 s later: runpodctl stop pod <this pod> ─► billing stops
    Start again from the launcher (it wakes the pod).

Only works on a RunPod pod: RunPod sets RUNPOD_POD_ID (and a pod-scoped key for runpodctl) in the main process's
environment. Anywhere else (your Mac) the button is hidden and the route says so.
Off unless GPU_SWITCH=true: on a pod WITHOUT a network volume, a stop wipes /workspace (models, code, secrets).
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

log = logging.getLogger(__name__)
router = APIRouter()
STOP_DELAY_S = 2.0  # answer the browser first, then stop


def switch_on() -> bool:
    return os.environ.get("GPU_SWITCH", "").lower() in ("1", "true", "yes")


def pod_env(environ_file: Path = Path("/proc/1/environ")) -> dict[str, str]:
    """RUNPOD_* variables from our environment, or from PID 1's (where RunPod puts them). Never logged."""
    env = {k: v for k, v in os.environ.items() if k.startswith("RUNPOD_")}
    if "RUNPOD_POD_ID" not in env and environ_file.exists():
        for item in environ_file.read_bytes().split(b"\0"):
            key, _, value = item.decode(errors="ignore").partition("=")
            if key.startswith("RUNPOD_"):
                env.setdefault(key, value)
    return env


async def stop_pod(env: dict[str, str]) -> None:
    await asyncio.sleep(STOP_DELAY_S)
    proc = await asyncio.create_subprocess_exec(
        "runpodctl", "stop", "pod", env["RUNPOD_POD_ID"], env={**os.environ, **env}
    )
    await proc.wait()


@router.get("/api/gpu")
def gpu(request: Request) -> dict[str, Any]:
    env = pod_env()
    return {
        "on_runpod": "RUNPOD_POD_ID" in env,
        "switch": switch_on() and "RUNPOD_POD_ID" in env,
        "pod_id": env.get("RUNPOD_POD_ID"),
        "auto_stop_minutes": int(os.environ.get("IDLE_MINUTES", "15")),
        **request.app.state.activity.snapshot(),
    }


@router.post("/api/gpu/stop")
async def gpu_stop(request: Request) -> dict[str, Any]:
    env = pod_env()
    if "RUNPOD_POD_ID" not in env:
        raise HTTPException(400, "not running on a RunPod pod: nothing to turn off")
    if not switch_on():
        raise HTTPException(403, "the GPU switch is off on this pod (GPU_SWITCH=true turns it on)")
    log.warning("GPU stop requested from the app")
    request.app.state.stopping = asyncio.create_task(stop_pod(env))
    return {"stopping": True, "in_s": STOP_DELAY_S}
