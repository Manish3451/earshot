"""HTTP for settings and results; a WebSocket for the conversation itself.

Why a WebSocket? A turn is many small messages in both directions (text in; deltas, sentences and
timings out). One long-lived connection avoids a new HTTP request per piece and keeps per-session memory.

Client -> server   {"type": "turn", "text": "...", "mode": "stream" | "full", "memory": true}
Server -> client   {"type": "start"}  {"type": "delta", "text"}  {"type": "sentence", "text", "at_ms"}
                   {"type": "done", "timings": {...}}  {"type": "error", "message"}
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError

from app.core.llm import BudgetExceeded, LLMError
from app.voice.turn import run_turn

log = logging.getLogger(__name__)
router = APIRouter()
HERE = Path(__file__).resolve().parents[2]
MAX_TURNS_PER_CONNECTION = 60


class TurnIn(BaseModel):
    type: Literal["turn"]
    text: str = Field(min_length=1, max_length=500)
    mode: Literal["stream", "full"] = "stream"
    memory: bool = True  # False: answer without (and without adding to) this session's history


@router.get("/api/config")
def config(request: Request) -> dict[str, Any]:
    model = request.app.state.model
    return {"model": model.name, "simulated": model.simulated, "languages": ["en-IN", "hi-IN"]}


@router.get("/api/results")
def results() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ("results", "splitter", "load"):
        path = HERE / "eval" / f"{name}.json"
        out[name] = json.loads(path.read_text()) if path.exists() else None
    return out


@router.websocket("/ws/talk")
async def talk(ws: WebSocket) -> None:
    await ws.accept()
    model = ws.app.state.model
    history: list[dict[str, str]] = []  # this connection's memory; gone when it closes
    turns = 0
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = TurnIn.model_validate_json(raw)
            except ValidationError as e:
                await ws.send_json({"type": "error", "message": f"bad message: {e.errors()[0]['msg']}"})
                continue
            turns += 1
            if turns > MAX_TURNS_PER_CONNECTION:
                await ws.send_json({"type": "error", "message": "turn limit for this session; reload to start over"})
                await ws.close(code=1008)
                return
            await ws.send_json({"type": "start", "mode": msg.mode})
            try:
                turn_history = history if msg.memory else []
                timings = await run_turn(model, turn_history, msg.text, msg.mode, ws.send_json)
            except BudgetExceeded:
                await ws.send_json({"type": "error", "message": "spending cap reached on this server"})
                continue
            except LLMError as e:
                log.warning("model error: %s", e)
                await ws.send_json({"type": "error", "message": "the model did not answer; try again"})
                continue
            await ws.send_json({"type": "done", "timings": timings.to_dict()})
    except WebSocketDisconnect:
        return
