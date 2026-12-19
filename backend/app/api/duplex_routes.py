"""The live (duplex) call: one WebSocket carrying audio both ways.

Client -> server   text   {"type": "start", "awb": "AWB1001"}      then the agent speaks first
                   binary raw mic audio: 16-bit PCM, mono, 16 kHz, any chunk size, nonstop
Server -> client   text   {"type": "state", "state": listening|hearing|thinking|speaking|ended}
                          {"type": "user_speech_start"} / {"type": "user_speech_end", ...}
                          {"type": "transcript", "text", "model_ms"}
                          {"type": "agent", "turn": {...}}  {"type": "dms", ...}
                          {"type": "audio_start", "text", "rate": 24000} ... {"type": "audio_end"}
                          {"type": "turn_timings", "timings": {endpoint_wait_ms, stt_ms, agent_ms, first_audio_ms}}
                   binary the agent's voice: 16-bit PCM, mono, 24 kHz, in the order it should play
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.adapters import brain_for
from app.api.rescue_routes import case_info, fresh_dms
from app.calllog import Recorder
from app.core.config import get_settings
from app.duplex.session import DuplexSession
from app.rescue.agent import RescueCall
from app.rescue.cases import MAX_PROMPT, case_for, with_instructions

log = logging.getLogger(__name__)
router = APIRouter()
MAX_FRAME_BYTES = 64_000  # one message of mic audio: 2 s at most (the browser sends ~40 ms at a time)


@router.websocket("/ws/duplex")
async def duplex(ws: WebSocket) -> None:
    await ws.accept()
    lock = asyncio.Lock()  # listening and responding both send; one message at a time on the wire

    recorder: Recorder | None = None

    async def send_json(msg: dict[str, Any]) -> None:
        async with lock:
            await ws.send_json(msg)
        if recorder is not None:
            recorder.see(msg)  # the call log listens to the same messages the browser gets

    async def send_bytes(data: bytes) -> None:
        async with lock:
            await ws.send_bytes(data)

    session: DuplexSession | None = None
    current: RescueCall | None = None  # the call on this socket (freight: told when it ends)
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                if session is None or len(msg["bytes"]) > MAX_FRAME_BYTES:
                    continue  # audio before "start", or an oversized frame: drop it
                await session.on_audio(msg["bytes"])
                continue
            try:
                data = json.loads(msg.get("text") or "{}")
            except json.JSONDecodeError:
                await send_json({"type": "error", "message": "bad message"})
                continue
            if data.get("type") == "start":
                if session:
                    await session.close()
                if current is not None:
                    current.finish()  # a new call on the same socket: the old one is over
                    current = None
                if recorder:
                    recorder.finish()
                    recorder = None
                try:
                    ref = str(data.get("awb", ""))
                    case = case_for(str(data["case"]) if data.get("case") else None, ref)
                    tools = data.get("tools")
                    if tools is not None and not (isinstance(tools, list) and all(isinstance(t, str) for t in tools)):
                        raise ValueError("tools must be a list of tool names")
                    case = with_instructions(case, str(data.get("instructions") or "")[: MAX_PROMPT + 1], tools)
                    model = data.get("model")
                    brain = brain_for(str(model)[:80] if model else None, ws.app.state.rescue_brain, ws.app.state.llm)
                    voice = str(data.get("voice") or "female")  # RescueCall refuses a name not in SPEAKERS
                    call = RescueCall(fresh_dms(), ref, brain, case=case, voice=voice, channel="live")
                except ValueError as e:
                    await send_json({"type": "error", "message": str(e)})
                    continue
                current = call
                user = getattr(ws.state, "user", None)  # Supabase login on: who this is (the gate checked it)
                limit = get_settings().daily_call_limit
                if user is not None and await ws.app.state.call_log.calls_today(user.id) >= limit:
                    await send_json({"type": "error", "message": f"daily limit reached: {limit} live calls a day"})
                    continue
                session = DuplexSession(
                    call,
                    ws.app.state.speech,
                    send_json,
                    send_bytes,
                    ws.app.state.make_endpointer(),
                    instant_ack=get_settings().instant_ack,
                    barge_in=get_settings().barge_in,
                    live_words=get_settings().live_words,
                    smart_turn=get_settings().smart_turn,
                )
                s = call.shipment
                log_ = ws.app.state.call_log
                call_id = log_.start(
                    call.awb,
                    s["customer_name"],
                    s["language"],
                    brain.name,
                    user_id=user.id if user else None,
                    case_id=call.case.id if call.case else None,
                    voice=call.voice,  # freight turns a Hindi voice into its US twin
                )
                recorder = Recorder(log_, call_id)
                await send_json(
                    {
                        "type": "call",
                        "brain": brain.name,
                        "simulated": brain.simulated,
                        "shipment": call.shipment,
                        "endpointer": type(session.endpointer).__name__.removesuffix("Endpointer").lower(),
                        "silence_ms": session.endpointer.silence_ms,
                        "call_id": recorder.call_id,
                        "case": case_info(case, brain),
                    }
                )
                await session.start()
    except WebSocketDisconnect:
        pass
    finally:
        if session:
            await session.close()
        if current is not None:
            current.finish()  # freight: "ended" once, even if the agent already ended it
        if recorder:
            recorder.finish()
