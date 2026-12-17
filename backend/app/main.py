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
from app.core.config import get_settings
from app.core.gate import Activity, Gate
from app.core.llm import LLMClient
from app.core.web import configure, mount_frontend
from app.duplex.endpoint import make_endpointer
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
    app.state.call_log = CallLog(settings.call_log_db)
    app.state.make_endpointer = lambda: make_endpointer(settings.endpointer, settings.endpoint_silence_ms)
    yield
    await app.state.speech.aclose()
    await app.state.llm.aclose()


app = FastAPI(title="Earshot", version="0.1.0", lifespan=lifespan)
configure(app, settings)
activity = Activity()
code = settings.access_code.get_secret_value() if settings.access_code else ""
app.add_middleware(Gate, code=code, activity=activity)


@app.get("/api/activity", tags=["meta"])
def last_activity() -> dict[str, object]:
    """For the pod's idle_stop.sh: seconds since anyone used the app, and open live calls."""
    return activity.snapshot()


app.include_router(router)
app.include_router(rescue_router)
app.include_router(duplex_router)
app.include_router(calls_router)
app.include_router(gpu_router)
app.state.activity = activity
mount_frontend(app, settings.static_dir)
