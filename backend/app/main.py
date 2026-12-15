"""Earshot API: a Hinglish voice agent over a WebSocket, timed turn by turn."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import get_settings
from app.core.llm import LLMClient
from app.core.web import configure, mount_frontend
from app.voice.models import OpenRouterModel, SimulatedModel

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.llm = LLMClient(settings)
    # No key: run on the simulated model, and say so everywhere its numbers appear.
    app.state.model = OpenRouterModel(app.state.llm) if app.state.llm.configured else SimulatedModel()
    yield
    await app.state.llm.aclose()


app = FastAPI(title="Earshot", version="0.1.0", lifespan=lifespan)
configure(app, settings)
app.include_router(router)
mount_frontend(app, settings.static_dir)
