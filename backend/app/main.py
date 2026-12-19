"""Earshot API: a Hinglish voice agent over a WebSocket, timed turn by turn, plus the delivery-rescue agent."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.adapters import make_brain, make_speech
from app.api.calls_routes import router as calls_router
from app.api.duplex_routes import router as duplex_router
from app.api.gpu_routes import router as gpu_router
from app.api.rescue_routes import router as rescue_router
from app.api.routes import router
from app.calllog import CallLog
from app.core.auth import Verifier
from app.core.config import get_settings
from app.core.gate import Activity, Gate
from app.core.llm import LLMClient
from app.core.web import configure, mount_frontend
from app.duplex.endpoint import make_endpointer
from app.handoff.routes import router as handoff_router
from app.supabase_log import SupabaseCallLog
from app.voice.models import OpenRouterModel, SimulatedModel

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.llm = LLMClient(settings)
    # No key: run on the simulated model, and say so everywhere its numbers appear.
    app.state.model = OpenRouterModel(app.state.llm) if app.state.llm.configured else SimulatedModel()
    # The adapters (.env picks them, app/adapters.py builds them): brain, ears, voice.
    app.state.rescue_brain = make_brain(settings, app.state.llm)
    app.state.speech = make_speech(settings)
    # Supabase on: the call log lives in Postgres, one owner per call. Off: the local SQLite file.
    app.state.call_log = (
        SupabaseCallLog(settings.supabase_url, settings.supabase_secret_key.get_secret_value())
        if settings.supabase_on and settings.supabase_secret_key
        else CallLog(settings.call_log_db)
    )
    app.state.make_endpointer = lambda: make_endpointer(settings.endpointer, settings.endpoint_silence_ms)
    yield
    await app.state.call_log.aclose()  # sends any call log writes still queued
    await app.state.speech.aclose()
    await app.state.llm.aclose()


app = FastAPI(title="Earshot", version="0.1.0", lifespan=lifespan)
configure(app, settings)
activity = Activity()
code = settings.access_code.get_secret_value() if settings.access_code else ""
# Supabase on: the Google login replaces the access code (the gate checks each person's token).
verifier = Verifier(settings.supabase_url) if settings.supabase_on else None
app.add_middleware(Gate, code=code, activity=activity, verifier=verifier)


@app.get("/api/auth/config", tags=["meta"])
def auth_config() -> dict[str, str]:
    """How this server wants you to log in. Only public values: the page starts the Google login with them."""
    if settings.supabase_on:
        return {"mode": "supabase", "url": settings.supabase_url, "key": settings.supabase_publishable_key}
    return {"mode": "code" if code else "open"}


@app.get("/api/activity", tags=["meta"])
def last_activity() -> dict[str, object]:
    """For the pod's idle_stop.sh: seconds since anyone used the app, and open live calls."""
    return activity.snapshot()


app.include_router(router)
app.include_router(rescue_router)
app.include_router(duplex_router)
app.include_router(calls_router)
app.include_router(gpu_router)
app.include_router(handoff_router)  # Continuity follow-up calls (app/handoff/)
app.state.activity = activity
mount_frontend(app, settings.static_dir)
