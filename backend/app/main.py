"""Earshot API: a Hinglish voice agent over a WebSocket, timed turn by turn, plus the delivery-rescue agent."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.duplex_routes import router as duplex_router
from app.api.rescue_routes import router as rescue_router
from app.api.routes import router
from app.core.config import get_settings
from app.core.llm import LLMClient
from app.core.web import configure, mount_frontend
from app.duplex.endpoint import make_endpointer
from app.duplex.speech_client import SpeechClient
from app.rescue.brains import KeywordBrain, LLMBrain
from app.voice.models import OpenRouterModel, SimulatedModel

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.llm = LLMClient(settings)
    # No key: run on the simulated model, and say so everywhere its numbers appear.
    app.state.model = OpenRouterModel(app.state.llm) if app.state.llm.configured else SimulatedModel()
    # Rescue agent: free keyword baseline unless RESCUE_BRAIN asks for the LLM (paid) and a key exists.
    use_llm = settings.rescue_brain == "llm" or (settings.rescue_brain == "auto" and app.state.llm.configured)
    app.state.rescue_brain = LLMBrain(app.state.llm) if use_llm and app.state.llm.configured else KeywordBrain()
    app.state.make_endpointer = lambda: make_endpointer(settings.endpointer, settings.endpoint_silence_ms)
    app.state.speech = SpeechClient(
        settings.speech_url, settings.speech_headers()
    )  # hearing + voice (Mac now, RunPod later)
    yield
    await app.state.speech.aclose()
    await app.state.llm.aclose()


app = FastAPI(title="Earshot", version="0.1.0", lifespan=lifespan)
configure(app, settings)
app.include_router(router)
app.include_router(rescue_router)
app.include_router(duplex_router)
mount_frontend(app, settings.static_dir)
