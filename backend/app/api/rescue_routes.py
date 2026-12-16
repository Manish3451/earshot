"""The rescue call over a WebSocket: pick a failed shipment, the agent "calls", you play the customer.

Every connection gets its OWN fresh mock DMS, so visitors never see or change each other's data.

Client -> server   {"type": "start", "awb": "AWB1001"}       the agent dials and speaks first
                   {"type": "say", "text": "..."}             what the customer said
Server -> client   {"type": "call", "brain", "simulated", "shipment"}
                   {"type": "agent", "turn": {say, stage, tools, think_ms, total_ms, done, ...}}
                   {"type": "dms", "shipment", "notes", "escalations"}   the delivery system after the turn
                   {"type": "error", "message"}
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings
from app.core.llm import BudgetExceeded, LLMError
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.rescue.agent import RescueCall

log = logging.getLogger(__name__)
router = APIRouter()
MAX_MESSAGES = 80


class StartIn(BaseModel):
    type: Literal["start"]
    awb: str = Field(min_length=1, max_length=20)


class SayIn(BaseModel):
    type: Literal["say"]
    text: str = Field(min_length=1, max_length=500)


def fresh_dms() -> DMS:
    conn = connect()
    seed(conn)
    return DMS(conn)


def snapshot(dms: DMS, awb: str) -> dict[str, Any]:
    conn = dms.conn
    s = dms.get_shipment(awb)["shipment"]
    slot = conn.execute("SELECT day, start_hr, end_hr FROM slots WHERE id = ?", (s["slot_id"],)).fetchone()
    return {
        "type": "dms",
        "shipment": {**s, "slot": dict(slot) if slot else None},
        "notes": [dict(r) for r in conn.execute("SELECT driver_id, message, created_at FROM driver_notes")],
        "escalations": [dict(r) for r in conn.execute("SELECT reason, summary FROM escalations WHERE awb = ?", (awb,))],
    }


@router.get("/api/rescue/shipments")
def shipments() -> list[dict[str, Any]]:
    dms = fresh_dms()
    rows = dms.conn.execute("SELECT awb FROM shipments ORDER BY awb").fetchall()
    out = []
    for r in rows:
        s = dms.get_shipment(r["awb"])["shipment"]
        out.append({k: s[k] for k in ("awb", "customer_name", "language", "pincode", "cod_amount", "failure_reason")})
    return out


@router.websocket("/ws/rescue")
async def rescue(ws: WebSocket) -> None:
    await ws.accept()
    brain = ws.app.state.rescue_brain
    dms = fresh_dms()
    call: RescueCall | None = None
    count = 0
    try:
        while True:
            raw = await ws.receive_text()
            count += 1
            if count > MAX_MESSAGES:
                await ws.send_json({"type": "error", "message": "message limit for this session; reload to start over"})
                await ws.close(code=1008)
                return
            try:
                kind = json.loads(raw).get("type") if raw.lstrip().startswith("{") else None
                if kind == "start":
                    start = StartIn.model_validate_json(raw)
                    dms = fresh_dms()  # every call starts from the same clean data
                    call = RescueCall(dms, start.awb, brain)
                    await ws.send_json(
                        {"type": "call", "brain": brain.name, "simulated": brain.simulated, "shipment": call.shipment}
                    )
                    text = None
                else:
                    text = SayIn.model_validate_json(raw).text
                    if call is None or call.done:
                        await ws.send_json({"type": "error", "message": "no call in progress; start one first"})
                        continue
            except (ValidationError, ValueError) as e:
                msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
                await ws.send_json({"type": "error", "message": f"bad message: {msg}"})
                continue
            try:
                turn = await call.turn(text)
            except BudgetExceeded:
                await ws.send_json({"type": "error", "message": "spending cap reached on this server"})
                continue
            except LLMError as e:
                log.warning("rescue model error: %s", e)
                await ws.send_json({"type": "error", "message": "the model did not answer; try again"})
                continue
            await ws.send_json({"type": "agent", "turn": turn.to_dict()})
            await ws.send_json(snapshot(dms, call.awb))
    except WebSocketDisconnect:
        return


EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"


@router.get("/api/rescue/results")
def rescue_results() -> list[dict[str, Any]]:
    """Every saved eval run (eval/rescue_*.json), summaries only: transcripts stay in the files."""
    out = []
    for path in sorted(EVAL_DIR.glob("rescue_*.json")):
        if path.name == "rescue_scenarios.json":
            continue
        data = json.loads(path.read_text())
        runs = [{k: v for k, v in r.items() if k != "rows"} for r in data["runs"]]
        for r, full in zip(runs, data["runs"], strict=True):
            r["failed"] = [x["id"] for x in full["rows"] if not x["outcome_ok"]]
        out.append({"file": path.name, **{k: v for k, v in data.items() if k != "runs"}, "runs": runs})
    return out


# ---- hearing: pass the browser's recording to the speech service (Maya Transcribe) --------------------

SPEECH_DOWN = "speech service is not running: cd speech && uv run uvicorn speech.server:app --port 8100"


@router.get("/api/rescue/speech")
async def speech_status() -> dict[str, Any]:
    """Is the speech service up? The browser uses Maya Transcribe if yes, Chrome's recognition if not."""
    try:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=5.0, headers=settings.speech_headers()) as client:  # 5 s: may be RunPod
            r = await client.get(f"{settings.speech_url}/health")
        return {"ok": r.status_code == 200, **r.json()}
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "error": SPEECH_DOWN}


@router.post("/api/rescue/stt")
async def speech_to_text(request: Request) -> dict[str, Any]:
    """Body: a WAV recording. Returns the transcript plus how long hearing took, end to end."""
    data = await request.body()
    if not data or len(data) > 4_000_000:
        raise HTTPException(400, "send one recording (a WAV body, at most 4 MB)")
    start = time.perf_counter()
    try:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=30.0, headers=settings.speech_headers()) as client:
            r = await client.post(f"{settings.speech_url}/stt", params={"style": "mixed"}, content=data)
    except httpx.HTTPError as e:
        raise HTTPException(503, SPEECH_DOWN) from e
    if r.status_code != 200:
        raise HTTPException(r.status_code, r.json().get("detail", "speech service error"))
    return {**r.json(), "round_trip_ms": round((time.perf_counter() - start) * 1000, 1)}
