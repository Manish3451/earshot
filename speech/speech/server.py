"""The speech service: one process that holds the speech models in memory and answers over HTTP.

    uv run uvicorn speech.server:app --port 8100

    POST /stt     body = an audio file (WAV best; any rate, mono or stereo) → {"text", "ms", "audio_s", "device"}
    GET  /health  {"ok", "stt": model id, "device"} once the model is loaded

Why a separate process from the main app? The models need torch (~2 GB of libraries) and a GPU.
The main app stays small and deployable; this service runs wherever the GPU is (your Mac now, RunPod later),
and the main app only needs its URL (SPEECH_URL).
"""

from __future__ import annotations

import io
import logging
from contextlib import asynccontextmanager

import numpy as np
import soundfile as sf
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from speech.stt import MAX_SECONDS, MODEL_ID, SAMPLE_RATE, MayaTranscriber

log = logging.getLogger("speech")
MAX_BYTES = 4_000_000  # ~2 minutes of 16 kHz WAV; far more than one utterance


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.stt = MayaTranscriber()  # load once (seconds), not per request
    log.warning("Maya Transcribe ready on %s (loaded in %.1f s)", app.state.stt.device, app.state.stt.load_s)
    yield


app = FastAPI(title="Earshot speech", lifespan=lifespan)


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
    return {"ok": True, "stt": MODEL_ID, "device": stt.device}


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
