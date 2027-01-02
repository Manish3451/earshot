"""The rescue call over a WebSocket: pick a failed shipment, the agent "calls", you play the customer.

Every connection gets its OWN fresh mock DMS, so visitors never see or change each other's data.

Client -> server   {"type": "start", "awb": "AWB1001", "case": "failed_delivery"}   the agent dials, speaks first
                                                              (case: optional; see GET /api/rescue/cases)
                   {"type": "say", "text": "..."}             what the customer said
Server -> client   {"type": "call", "brain", "simulated", "shipment"}
                   {"type": "agent", "turn": {say, stage, tools, think_ms, total_ms, done, ...}}
                   {"type": "dms", "shipment", "notes", "escalations"}   the delivery system after the turn
                   {"type": "error", "message"}
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError

from app.adapters import brain_for, model_menu
from app.core.config import get_settings
from app.core.llm import BudgetExceeded, LLMError
from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.handoff.store import JOBS
from app.rescue.agent import RescueCall
from app.rescue.cases import CASES, MAX_PROMPT, Case, case_for, with_instructions

log = logging.getLogger(__name__)
router = APIRouter()
MAX_MESSAGES = 80


class StartIn(BaseModel):
    type: Literal["start"]
    awb: str = Field(min_length=1, max_length=20)  # the record: an AWB, or an appointment id
    case: str | None = Field(default=None, max_length=40)
    instructions: str = Field(default="", max_length=MAX_PROMPT)  # milestone 2: the operator's own steps
    tools: list[str] | None = Field(default=None, max_length=20)  # with instructions: which of the case's tools
    model: str | None = Field(default=None, max_length=80)  # the page's model pick (adapters.MODEL_CHOICES)
    voice: Literal[
        "female", "male", "us_female", "us_male", "us_female_2", "us_male_2", "uk_female", "uk_male"
    ] = "female"  # who speaks; US voices speak American English


class SayIn(BaseModel):
    type: Literal["say"]
    text: str = Field(min_length=1, max_length=500)


def fresh_dms() -> DMS:
    conn = connect()
    seed(conn)
    return DMS(conn)


def _hr(h: int) -> str:
    return f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"


def snapshot(dms: DMS, awb: str, case: Case | None = None) -> dict[str, Any]:
    """The record after a turn, plus the outcome so far in words (the case decides what counts as one)."""
    case = case or case_for(None, awb)
    conn = dms.conn
    if case.kind == "chat":  # free talk: no record, nothing to settle
        person = {"id": awb, "customer_name": "You", "language": "hinglish", "status": "TALKING", "slot": None}
        return {"type": "dms", "shipment": person, "status": "TALKING", "outcome": None, "notes": [], "escalations": []}
    if case.kind == "freight":
        return freight_snapshot(awb, case)
    if case.kind == "appointment":
        s = dms.get_appointment(awb)["appointment"]
        slot: dict[str, Any] | None = {"day": s["day"], "hour": s["hour"]}
        when = f"{s['day']}, {_hr(s['hour'])}"
        amount = ""
    else:
        s = dms.get_shipment(awb)["shipment"]
        row = conn.execute("SELECT day, start_hr, end_hr FROM slots WHERE id = ?", (s["slot_id"],)).fetchone()
        slot = dict(row) if row else None
        when = f"{row['day']}, {_hr(row['start_hr'])}–{_hr(row['end_hr'])}" if row else ""
        amount = f"₹{s['cod_amount']:,}"
    found = case.outcomes.get(s["status"])
    outcome = None
    if found:
        title, text, tone = found
        outcome = {"title": title, "text": text.format(slot=when, amount=amount), "tone": tone}
    return {
        "type": "dms",
        "shipment": {**s, "slot": slot},
        "status": s["status"],
        "outcome": outcome,
        "notes": [dict(r) for r in conn.execute("SELECT driver_id, message, created_at FROM driver_notes")],
        "escalations": [dict(r) for r in conn.execute("SELECT reason, summary FROM escalations WHERE awb = ?", (awb,))],
    }


class _Blank(dict):
    """str.format_map helper: a field the confirmation's value does not have reads as "" instead of failing."""

    def __missing__(self, key: str) -> str:
        return ""


def freight_snapshot(job_id: str, case: Case) -> dict[str, Any]:
    """A freight call's "records, live": the Continuity job, its confirmations, and the latest one as the outcome.
    Same message shape as a delivery call, so the pages draw it without a special case (plus "confirmations")."""
    job = JOBS.get(job_id) or {"job_id": job_id, "status": "missing", "confirmations": []}
    confirmations = job.get("confirmations", [])
    latest = confirmations[-1] if confirmations else None
    status = latest["type"] if latest else str(job.get("status", "waiting")).upper()
    outcome = None
    if latest and latest["type"] in case.outcomes:
        title, text, tone = case.outcomes[latest["type"]]
        outcome = {"title": title, "text": text.format_map(_Blank(latest.get("value") or {})), "tone": tone}
    contact = job.get("contact") or {}
    record = {
        "id": job_id,
        "customer_name": contact.get("name", ""),
        "company": contact.get("company", ""),
        "language": "en",
        "status": status,
        "load_id": job.get("load_id"),
        "exception_code": job.get("exception_code"),
        "ask": job.get("ask"),
        "slot": None,
    }
    escalations = [
        {"reason": c["value"].get("reason", ""), "summary": c["value"].get("summary", c["quote"])}
        for c in confirmations
        if c["type"] == "ESCALATE"
    ]
    return {
        "type": "dms",
        "shipment": record,
        "status": status,
        "outcome": outcome,
        "notes": [],
        "escalations": escalations,
        "confirmations": confirmations,
        "job_status": job.get("status"),
    }


def case_info(case: Case, brain: Any = None) -> dict[str, Any]:
    """What the call page needs to draw a case: its name, its records, and the "what the agent did" steps."""
    info: dict[str, Any] = {
        "id": case.id,
        "title": case.title,
        "blurb": case.blurb,
        "kind": case.kind,
        "tools": [t for t in case.tools if t not in ("set_stage", "escalate")],  # the ones an operator may untick
        "steps": [{"label": label, "tools": list(tools)} for label, tools in case.panel],
        "custom": case.custom,
    }
    if case.custom and brain is not None and brain.simulated:
        info["warning"] = "The keyword brain cannot read instructions: it follows the case's own script."
    if case.kind == "chat" and brain is not None and brain.simulated:
        info["warning"] = "Free talk needs an AI brain: the keyword rules only know fixed sentences."
    return info


@router.get("/api/rescue/brain")
def brain_info(request: Request) -> dict[str, Any]:
    """Which brain answers calls here: the page warns that the keyword brain cannot read your instructions."""
    brain = request.app.state.rescue_brain
    return {"name": brain.name, "simulated": brain.simulated, **model_menu(brain, request.app.state.llm)}


@router.get("/api/rescue/cases")
def cases() -> list[dict[str, Any]]:
    dms = fresh_dms()
    out = []
    for case in CASES.values():
        records = []
        if case.kind == "freight":  # the records are the follow-up jobs Continuity created, newest first
            records = [
                {
                    "ref": j["job_id"],
                    "name": (j.get("contact") or {}).get("name", ""),
                    "line": f"{j.get('load_id')} · {j.get('exception_code')} · {j.get('status')}",
                }
                for j in JOBS.recent()
            ]
        for ref in case.refs:
            if case.kind == "chat":
                records.append({"ref": ref, "name": "You", "line": "just talk"})
                continue
            if case.kind == "appointment":
                a = dms.get_appointment(ref)["appointment"]
                line = f"{a['doctor']}, {a['day']} {_hr(a['hour'])}"
            else:
                sh = dms.get_shipment(ref)["shipment"]
                line = f"COD ₹{sh['cod_amount']:,}" if sh["cod_amount"] else "prepaid"
            records.append(
                {"ref": ref, "name": (a if case.kind == "appointment" else sh)["customer_name"], "line": line}
            )
        out.append({**case_info(case), "records": records})
    return out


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
                    case = with_instructions(case_for(start.case, start.awb), start.instructions, start.tools)
                    brain = brain_for(start.model, ws.app.state.rescue_brain, ws.app.state.llm)
                    if call is not None:
                        call.finish()  # a new call on the same socket: the old one is over
                    call = RescueCall(dms, start.awb, brain, case=case, voice=start.voice, channel="text")
                    await ws.send_json(
                        {
                            "type": "call",
                            "brain": brain.name,
                            "simulated": brain.simulated,
                            "shipment": call.shipment,
                            "case": case_info(call.case, brain),
                        }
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
            await ws.send_json(snapshot(dms, call.awb, call.case))
    except WebSocketDisconnect:
        return
    finally:
        if call is not None:
            call.finish()  # freight: "ended" once, even if the agent already ended it (finish() runs only once)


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


WAKE_S = 50.0  # one wake request; the page asks again until the GPU is up (a cold start can take minutes)


@router.get("/api/rescue/speech")
async def speech_status(request: Request, wake: bool = False) -> dict[str, Any]:
    """Is the speech side up? wake=true waits longer: on Modal the request itself wakes the sleeping GPU."""
    sleeps = ".modal.run" in get_settings().speech_url  # a Modal GPU sleeps when idle: the page wakes it on open
    try:
        # whichever adapter .env picked (app/adapters.py)
        return {**await request.app.state.speech.health(WAKE_S if wake else 5.0), "sleeps": sleeps}
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "sleeps": sleeps, "error": "the GPU is asleep" if sleeps else SPEECH_DOWN}


# ---- pre-wake (public): start the GPU the moment anyone opens Earshot, before they log in ----------------
#   page load ─► POST /api/speech/prewake (open in app/core/gate.py, answers at once)
#             ─► background health request ─► the sleeping Modal GPU starts (~80-100 s) while they log in
# Anyone can call it, and each wake-up keeps the L40S up ~10 min (≈ $0.33), so two guards cap the spend:
#   cooldown: one wake request per PREWAKE_COOLDOWN_S · daily cap: PREWAKE_PER_DAY per UTC day
# Earshot runs one app copy (max_containers=1), so the cap is exact: strangers can spend at most ≈ $9 a day.
PREWAKE_COOLDOWN_S = 300.0
PREWAKE_PER_DAY = 24
PREWAKE_WAIT_S = 120.0  # long enough for a cold start; nobody waits on it


class Prewake:
    def __init__(self) -> None:
        self.last = 0.0  # time.monotonic() of the last wake request
        self.day = ""
        self.count = 0

    def allow(self, now: float, today: str) -> str | None:
        """None = go ahead; otherwise why not."""
        if today != self.day:
            self.day, self.count = today, 0
        if self.last and now - self.last < PREWAKE_COOLDOWN_S:
            return "cooldown"
        if self.count >= PREWAKE_PER_DAY:
            return "daily_cap"
        self.last, self.count = now, self.count + 1
        return None


PREWAKE = Prewake()
_tasks: set[asyncio.Task[None]] = set()  # keep a reference, or the task can be collected mid-flight


async def _wake_gpu(speech: Any) -> None:
    t0 = time.perf_counter()
    try:
        await speech.health(PREWAKE_WAIT_S)
        log.info("prewake: speech GPU ready after %.1f s", time.perf_counter() - t0)
    except (httpx.HTTPError, ValueError) as exc:  # best effort: the call page wakes it again
        log.warning("prewake: GPU not ready (%s)", type(exc).__name__)


@router.post("/api/speech/prewake", status_code=202)
async def prewake(request: Request) -> dict[str, Any]:
    if ".modal.run" not in get_settings().speech_url:
        return {"started": False, "reason": "not_needed"}  # local speech: nothing sleeps
    why = PREWAKE.allow(time.monotonic(), time.strftime("%Y-%m-%d", time.gmtime()))
    if why:
        return {"started": False, "reason": why}
    task = asyncio.create_task(_wake_gpu(request.app.state.speech))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"started": True, "reason": None}


@router.post("/api/rescue/stt")
async def speech_to_text(request: Request) -> dict[str, Any]:
    """Body: a WAV recording. Returns the transcript plus how long hearing took, end to end."""
    data = await request.body()
    if not data or len(data) > 4_000_000:
        raise HTTPException(400, "send one recording (a WAV body, at most 4 MB)")
    start = time.perf_counter()
    try:
        heard = await request.app.state.speech.stt_file(data)
    except httpx.HTTPStatusError as e:  # the service answered, with an error (bad audio, wrong token...)
        detail = e.response.json().get("detail", "speech service error") if e.response.content else str(e)
        raise HTTPException(e.response.status_code, detail) from e
    except httpx.HTTPError as e:  # no answer at all
        raise HTTPException(503, SPEECH_DOWN) from e
    return {**heard, "round_trip_ms": round((time.perf_counter() - start) * 1000, 1)}
