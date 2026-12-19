"""The speech service: one process that holds the speech models in memory and answers over HTTP.

    uv run uvicorn speech.server:app --port 8100

    POST /stt     body = an audio file (WAV best; any rate, mono or stereo) → {"text", "ms", "audio_s", "device"}
    POST /tts     {"text", "language"} → raw PCM, 16-bit mono 24 kHz, streamed (X-Sample-Rate header)
    GET  /health  {"ok", "stt": model id, "tts": voice name, "device"} once the model is loaded

If SPEECH_TOKEN is set (always, on RunPod: its URLs are public), every request must carry the header
X-Speech-Token with the same value. Without it, anyone who finds the URL could use your GPU.

Why a separate process from the main app? The models need torch (~2 GB of libraries) and a GPU.
The main app stays small and deployable; this service runs wherever the GPU is (your Mac now, RunPod later),
and the main app only needs its URL (SPEECH_URL).
"""

from __future__ import annotations

import hmac
import io
import logging
import os
from contextlib import asynccontextmanager

import numpy as np
import soundfile as sf
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from speech.ports import TTS_RATE
from speech.stt import MAX_SECONDS, SAMPLE_RATE, make_ears
from speech.tts import KOKORO_VOICES, make_voice
from speech.turn import make_turn

log = logging.getLogger("speech")
MAX_BYTES = 4_000_000  # ~2 minutes of 16 kHz WAV; far more than one utterance


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Which models: STT_BACKEND and TTS_BACKEND (see ports.py). Loaded once (seconds), not per request.
    # On Modal the transcriber is loaded earlier, at the same time as Maya 2 (modal_app.py): reuse it if so.
    app.state.stt = getattr(app.state, "stt", None) or make_ears()
    app.state.voice = getattr(app.state, "voice", None) or make_voice()  # Modal makes (and warms) it earlier
    app.state.turn = make_turn()  # TURN_BACKEND=smart|fake|off: has the speaker finished?
    stt = app.state.stt
    log.warning("%s ready on %s (load %.1f s, warm-up %.1f s)", stt.name, stt.device, stt.load_s, stt.warm_s)
    yield


app = FastAPI(title="Earshot speech", lifespan=lifespan)
TOKEN = os.environ.get("SPEECH_TOKEN", "")


@app.middleware("http")
async def check_token(request: Request, call_next):
    given = request.headers.get("x-speech-token", "")
    if TOKEN and not hmac.compare_digest(given, TOKEN):  # compare_digest: no timing hints about the secret
        return JSONResponse({"detail": "missing or wrong X-Speech-Token"}, status_code=401)
    return await call_next(request)


def decode(data: bytes) -> np.ndarray:
    """Bytes of an audio file → float32 mono samples at 16 kHz."""
    try:
        audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    except Exception as e:  # not a format soundfile reads
        raise HTTPException(415, f"could not read the audio: {e}") from e
    audio = audio.mean(axis=1)  # stereo → mono
    if rate != SAMPLE_RATE:
        import librosa

        audio = librosa.resample(audio, orig_sr=rate, target_sr=SAMPLE_RATE)
    return audio.astype(np.float32)


@app.get("/health")
def health(request: Request) -> dict:
    stt = request.app.state.stt
    turn = request.app.state.turn
    return {
        "ok": True,
        "stt": stt.name,
        "tts": request.app.state.voice.name,
        "device": stt.device,
        "turn": turn.name if turn else None,
    }


@app.post("/stt")
async def stt(request: Request, style: str = "mixed", language: str = "Hindi") -> dict:
    data = await request.body()
    if not data:
        raise HTTPException(400, "send the audio file as the request body")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "audio too large")
    audio = decode(data)
    if len(audio) / SAMPLE_RATE > MAX_SECONDS:
        audio = audio[: MAX_SECONDS * SAMPLE_RATE]  # the model takes at most 30 s; keep the start
    if style not in ("mixed", "native"):
        raise HTTPException(400, "style must be mixed or native")
    # The model blocks for ~0.5-1.5 s; run it in a worker thread so the server can still answer /health.
    t = await run_in_threadpool(request.app.state.stt.transcribe, audio, style, language)
    return {"text": t.text, "ms": t.ms, "audio_s": t.audio_s, "device": t.device}


@app.post("/turn")
async def turn(request: Request) -> dict:
    """The audio of the turn so far (WAV) in; the probability that the speaker has finished out."""
    if request.app.state.turn is None:
        raise HTTPException(404, "turn detection is off on this server (TURN_BACKEND=smart turns it on)")
    data = await request.body()
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(400, "send the audio of the turn as a WAV body")
    j = await run_in_threadpool(request.app.state.turn.judge, decode(data))
    return {"complete": j.complete, "ms": j.ms}


# The speakers a request may ask for (Maya 2 and Kokoro names). Anything else is refused, so a caller can't pick voices we never
# listened to. None = the service's default voice (MAYA2_VOICE).
SPEAKERS = {"Nivedita", "Abhay"} | set(KOKORO_VOICES)  # Maya 2 (Hindi + English) and Kokoro (US/UK English)


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    language: str = "hinglish"  # hinglish | hi | en
    voice: str | None = None  # Nivedita | Abhay


@app.post("/tts")
async def tts(body: SpeakIn, request: Request) -> StreamingResponse:
    """One sentence in, audio out as it is made. The caller plays chunks as they arrive."""
    voice = request.app.state.voice
    if body.voice is not None and body.voice not in SPEAKERS:
        raise HTTPException(400, f"voice: choose one of {sorted(SPEAKERS)}")
    return StreamingResponse(
        voice.stream(body.text, body.language, body.voice),
        media_type="audio/L16",
        headers={"X-Sample-Rate": str(TTS_RATE), "X-Voice": voice.name},
    )
