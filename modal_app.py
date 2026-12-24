"""The Earshot app (FastAPI backend + the built React UI) on Modal, next to the speech GPU.

Why here and not on Render: the speech GPU runs on Modal in us-east. With the app on your Mac in India, every turn
crossed the ocean twice more (hearing, then speaking): about 2.3 s of the 4.4 s to first sound (EVAL 7r, 2026-12-18).

    browser ─(passcode)─► earshot-app (this file: CPU, sleeps when idle) ─► earshot-speech (GPU, speech/modal_app.py)
                                   │                                    └► OpenRouter (the AI brain)
                                   ├► Supabase: Google login + the call log, one owner per call
                                   └ Volume earshot-app-data: /data/calls.db (only if Supabase is off)

Deploy (from the repo root):
    cd frontend && npm run build && cd ..        # the UI is served from frontend/dist
    ~/.local/bin/modal deploy modal_app.py
Secrets live in the Modal secrets "earshot-app" (LLM_API_KEY, SPEECH_TOKEN, SUPABASE_SECRET_KEY, ACCESS_CODE)
and "continuity-handoff" (HANDOFF_SECRET, shared with Continuity), never in this file.
With SUPABASE_SECRET_KEY set, the Google login replaces the passcode.
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

HERE = Path(__file__).parent
DIST = HERE / "frontend" / "dist"
SPEECH_URL = "https://manishmandal192--earshot-speech-speech-web.us-east.modal.run"  # speech/modal_app.py
IDLE_SECONDS = int(os.environ.get("EARSHOT_APP_IDLE_S", "300"))  # a CPU container is cheap; 5 min awake after use

app = modal.App("earshot-app")
data = modal.Volume.from_name("earshot-app-data", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("uv")
    # The backend's libraries, exactly the versions in uv.lock (no dev tools).
    .add_local_file(HERE / "backend" / "pyproject.toml", "/app/pyproject.toml", copy=True)
    .add_local_file(HERE / "backend" / "uv.lock", "/app/uv.lock", copy=True)
    .run_commands(
        "cd /app && uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt"
        " && uv pip install --system -r requirements.txt"
    )
    .env(
        {
            "ENVIRONMENT": "production",
            "RESCUE_BRAIN": "llm",
            "SPEECH_URL": SPEECH_URL,
            "CALL_LOG_DB": "/data/calls.db",
            # Hard stop on AI spending for one running copy of the app (it starts again from 0 after the app sleeps).
            # Your OpenRouter key's own credit limit is the real cap.
            "LLM_MAX_COST_USD": "0.50",
            # Supabase login + call log (M3). These two are public by design; SUPABASE_SECRET_KEY is in the secret.
            "SUPABASE_URL": "https://ivjsidifuakmjybeewnv.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_7btE7J9qgXrgXPVT3pSqVQ_T9_1zhku",
            "DAILY_CALL_LIMIT": "20",
            # Continuity handoff (07-continuity/docs/EARSHOT_HANDOFF.md); HANDOFF_SECRET is in "continuity-handoff".
            "CONTINUITY_URL": "https://manishmandal192--continuity.us-east.modal.run",
            "PYTHONUNBUFFERED": "1",
        }
    )
    # Code and UI last: changing them rebuilds only these thin layers. static/ is where config.static_dir() looks.
    .add_local_dir(HERE / "backend" / "app", "/app/app", ignore=["__pycache__"])
    .add_local_dir(HERE / "backend" / "eval", "/app/eval", ignore=["__pycache__", "*.py"])  # saved eval results
    .add_local_dir(DIST, "/app/static")
)


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("earshot-app"), modal.Secret.from_name("continuity-handoff")],
    volumes={"/data": data},
    cpu=1.0,
    memory=1024,
    scaledown_window=IDLE_SECONDS,
    min_containers=0,  # sleeps when nobody uses it: costs nothing then
    max_containers=1,  # one copy: the spending cap and the call log live in it
    timeout=3600,  # a live call is one long WebSocket
)
@modal.concurrent(max_inputs=50)  # many requests at once (page, API, calls) in the one copy
@modal.asgi_app(label="earshot")  # the URL: https://manishmandal192--earshot.us-east.modal.run
def web():
    import sys

    sys.path.insert(0, "/app")
    os.chdir("/app")
    from app.main import app as fastapi_app

    return fastapi_app
