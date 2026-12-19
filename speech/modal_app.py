"""The speech service on Modal: a GPU that sleeps when nobody calls, and wakes up on the first request.

Same code as on the RunPod pod (speech/server.py + Maya 2's own server); only the box around it changes.

    the app (Render or your Mac) ──HTTPS + X-Speech-Token──► https://<you>--earshot-speech-speech-web.modal.run
                                                                │  one container, one GPU
                                                                ├─ our speech service (FastAPI): /stt /tts /health
                                                                │    └─ Maya Transcribe, in this process
                                                                └─► 127.0.0.1:8080 Maya 2 server (a subprocess)
    models live on a Modal Volume ("earshot-hf-cache"): downloaded once, read at every wake-up

Life of the container:
    asleep (costs nothing) ─► first request ─► wake: start Maya 2, load Maya Transcribe (cold start, not timed yet)
        ─► serves calls ─► no request for IDLE_SECONDS ─► asleep again

Commands (run from the speech/ folder; see docs/DEPLOY.md section C):
    modal run modal_app.py::download     once: models → the Volume (CPU only)
    modal deploy modal_app.py            publish the endpoint (a GPU bills only while a container is awake)
    modal app stop earshot-speech        take it down
"""

from __future__ import annotations

import os
import subprocess
import time
import urllib.request
from pathlib import Path

import modal

HERE = Path(__file__).parent

# Which GPU. Both models together used 11.7 GB on the RTX 4090 (EVAL.md section 7), so any 24 GB card fits.
# L40S is closest to the 4090 we measured on; "L4" or "A10G" are cheaper but slower (not measured yet).
GPU = os.environ.get("EARSHOT_GPU", "L40S")
# How long an idle container stays awake. Longer = fewer cold starts, more GPU minutes billed.
IDLE_SECONDS = int(os.environ.get("EARSHOT_IDLE_S", "600"))

MAYA2_REPO = "https://github.com/MayaResearch/maya2-native"
MAYA2_COMMIT = "c6b376868e268551d065c4206193e96257bef4a1"  # pinned: a later change upstream cannot break a build
MODELS = (
    "maya-research/maya-transcribe",
    "maya-research/maya2-native",
    "hexgrad/Kokoro-82M",
    "openai/whisper-large-v3-turbo",
)
SPACY_EN = (  # Kokoro's English pronunciation step needs this small spaCy model; installed at build, not at first call
    "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
)
HF = "/hf"  # where the Volume is mounted; HF_HOME points here so both venvs find the same weights
MAYA2_PORT = 8080

app = modal.App("earshot-speech")
hf_cache = modal.Volume.from_name("earshot-hf-cache", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "curl", "libsndfile1", "espeak-ng")  # espeak-ng: Kokoro's fallback for unknown words
    .pip_install("uv")
    # 1. Maya 2 in its OWN venv: it pins older torch/transformers than Maya Transcribe needs (as in runpod/setup.sh).
    .run_commands(
        f"git clone {MAYA2_REPO} /opt/maya3 && cd /opt/maya3 && git checkout {MAYA2_COMMIT}",
        "cd /opt/maya3 && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e '.[server]'"
        " --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match",
    )
    # 2. Our speech service's libraries, exactly the versions in uv.lock, into the container's main Python.
    .add_local_file(HERE / "pyproject.toml", "/opt/speech/pyproject.toml", copy=True)
    .add_local_file(HERE / "uv.lock", "/opt/speech/uv.lock", copy=True)
    .run_commands(
        "cd /opt/speech && uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt"
        " && uv pip install --system -r requirements.txt"
        f" && uv pip install --system {SPACY_EN}"
    )
    .env(
        {
            "HF_HOME": HF,
            "STT_BACKEND": "mixed",  # Maya Transcribe for Hindi calls, Whisper large-v3-turbo for US/UK English calls
            "TTS_BACKEND": "mixed",  # Maya 2 for Hindi voices, Kokoro-82M for US/UK English (speech/tts.py)
            "KOKORO_DEVICE": "cuda",
            "MAYA2_URL": f"http://127.0.0.1:{MAYA2_PORT}",
            "MAYA2_VOICE": "Nivedita",  # the voice you picked (EVAL 7p)
            "TTS_SPEED": "1.25",  # Maya 2 only (Kokoro keeps its own pace)
        }
    )
    # 3. Our code last: editing it rebuilds only this thin layer, not the big installs above.
    .add_local_dir(HERE / "speech", "/root/speech", ignore=["__pycache__"])
)


@app.function(image=image, volumes={HF: hf_cache}, timeout=3600)
def download() -> None:
    """Once: put the model weights on the Volume, so a wake-up reads them instead of downloading them.

    Also a cheap safety check: it imports the speech service here, on a CPU. A missing library then fails in
    this run, not in a GPU container that crash-loops (that happened once: httpx was only a dev dependency).
    """
    from huggingface_hub import snapshot_download

    import speech.server  # noqa: F401

    for repo in MODELS:
        print("downloading", repo)
        snapshot_download(repo)
    hf_cache.commit()
    print("done: the weights are on the Volume earshot-hf-cache")


@app.cls(
    image=image,
    gpu=GPU,
    volumes={HF: hf_cache},
    secrets=[modal.Secret.from_name("earshot-speech")],  # holds SPEECH_TOKEN (same value as in the app's .env)
    scaledown_window=IDLE_SECONDS,
    min_containers=0,  # 0 = sleeps when idle. 1 = always awake: no cold starts, but the GPU bills all day
    max_containers=1,  # one GPU at most: a spending cap, and our test traffic fits in one
    timeout=600,
)
@modal.concurrent(max_inputs=16)  # one call makes several requests at once (early STT, TTS): serve them together
class Speech:
    @modal.enter()
    def load_models(self) -> None:
        """Once per wake-up, before any request. Both models load AT THE SAME TIME:

        t=0 ─┬─ Maya 2 (its own process) loading ............ ready
             └─ Maya Transcribe (this process) loading .. ready
                cold start ≈ the slower of the two, not both added up
        """
        if not os.environ.get("SPEECH_TOKEN"):
            # The URL is public. Without a token, anyone who found it could use the GPU (server.py checks it).
            raise RuntimeError("SPEECH_TOKEN is missing: create the Modal secret earshot-speech first")
        self.t0 = time.perf_counter()
        self.log = open("/tmp/maya2.log", "w")  # noqa: SIM115 (stays open: Maya 2 writes to it while it runs)
        self.maya2 = subprocess.Popen(
            ["/opt/maya3/.venv/bin/python", "-m", "maya3.server", "--ckpt", MODELS[1],
             "--host", "127.0.0.1", "--port", str(MAYA2_PORT), "--max-seats", "8"],
            stdout=self.log, stderr=subprocess.STDOUT, cwd="/opt/maya3",
        )  # fmt: skip

        from speech.server import app as speech_app  # only the container has these libraries
        from speech.stt import make_ears
        from speech.tts import make_voice

        speech_app.state.stt = make_ears()  # Maya Transcribe + Whisper, loaded (and warmed) while Maya 2 loads
        print(f"cold start: Maya Transcribe ready at {self.since()} s")
        voice = make_voice()
        if hasattr(voice, "warm"):
            voice.warm()  # Kokoro: both accents and all 6 voices, ~1 s on the GPU
        speech_app.state.voice = voice
        print(f"cold start: Kokoro ready at {self.since()} s")
        while True:
            if self.maya2.poll() is not None:  # it crashed: show why instead of waiting forever
                raise RuntimeError("Maya 2 stopped while starting:\n" + Path("/tmp/maya2.log").read_text()[-3000:])
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{MAYA2_PORT}/health", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        print(f"cold start: Maya 2 ready at {self.since()} s")
        self.speech_app = speech_app

    def since(self) -> float:
        return round(time.perf_counter() - self.t0, 1)

    @modal.asgi_app()
    def web(self):
        # server.py's start-up step reuses the transcriber loaded above; Modal sends requests only after this.
        print(f"cold start: serving at {self.since()} s (plus the GPU and container start before t=0)")
        return self.speech_app

    @modal.exit()
    def stop_maya2(self) -> None:
        self.maya2.terminate()
