# Deploy

Two ways to run Earshot:

| | What runs where | Voice |
|---|---|---|
| **A. Rescue on a GPU (main)** | launcher on Render (free, always on) + everything else on one RunPod GPU pod | real: Maya Transcribe + Maya 2 |
| B. Text-only demo | one Docker image on Render (`render.yaml`) | none (simulated or text) |

## A. Rescue on a GPU, with a "Start GPU" button

```
you ─► launcher (Render, free) ── access code ──► RunPod API: resume pod ──► "warming up" screen
                                                                              │ cold start: not timed yet
pod (RTX 4090, network volume at /workspace):                                 ▼
  boot.sh ─► Maya 2 :8080 ─► speech :8100 ─► app :8000 ◄── https://<pod>-8000.proxy.runpod.net/?code=…
         └─► idle_stop.sh: no call for 15 min ─► the pod stops itself (only the disk bills)
  off switch: "Turn off GPU now" in the app, or "Stop GPU" on the launcher
```

**What it costs.** Check RunPod's pricing page before you start (GPU per hour while ON; a network volume per GB per month, also while OFF). AI turns: DeepSeek, measured ~$0.0002 per turn (EVAL 7i–7l), capped by `LLM_MAX_COST_USD` in `.llm_env`.

### One-time setup (you, in the RunPod and Render dashboards)

1. **Network volume.** RunPod → Storage → New network volume, ~60 GB, in a datacenter that has RTX 4090s. *Why:* this pod's `/workspace` lives on the container disk, which RunPod wipes when a pod stops (checked on the current pod: `/workspace` is not a separate mount). On a network volume the models (~30 GB), venvs, code and secrets survive a stop.
2. **New pod on that volume.** Same template as now (PyTorch, CUDA 12), the volume mounted at `/workspace`, **expose HTTP port 8000** (that makes `https://<pod id>-8000.proxy.runpod.net`), keep TCP 22 for SSH.
3. **Install once** (SSH into the new pod): `bash /workspace/speech/runpod/setup.sh` after copying the code (the rsync commands below), exactly as for the first pod.
4. **Secrets on the volume** (mode 600, never in git; type them over SSH, they never pass through chat):
   - `/workspace/.speech_token`: `export SPEECH_TOKEN=<long random>`
   - `/workspace/.llm_env`: `LLM_API_KEY=<OpenRouter key with a credit limit>` and `LLM_MAX_COST_USD=0.50`
   - `/workspace/.app_env`: `ACCESS_CODE=<long random, the one you share with testers>` and `GPU_SWITCH=true` (the app's "Turn off GPU now" button; leave it out on a pod without a network volume). Optional: `IDLE_MINUTES=15`, `MAYA2_VOICE=Nivedita`, `TTS_SPEED=1.25`
5. **Start everything at every pod start.** Pod → Edit → *Container start command*:
   `bash -c "/start.sh & sleep 5; bash /workspace/speech/runpod/boot.sh; sleep infinity"`
   (`/start.sh` is the template's own script: it runs SSH. `boot.sh` logs to `/workspace/logs/boot.log`.) Not yet tried on a real pod: check `boot.log` after the first start.
6. **Launcher on Render** (needs your OK: it is public). Render → New → Blueprint → `launcher/render.yaml`. Set `RUNPOD_API_KEY` (RunPod → Settings → API keys), `RUNPOD_POD_ID` (the new pod's id) and `ACCESS_CODE` (same as in `.app_env`) in the dashboard.

### Every update

```bash
# from projects/05-earshot on the Mac
rsync -az -e "ssh -p <port>" --exclude .venv --exclude __pycache__ --exclude '.env*' --exclude '*.db' backend/ root@<ip>:/workspace/earshot/backend/
rsync -az -e "ssh -p <port>" --exclude .venv --exclude __pycache__ --exclude '.env*' speech/ root@<ip>:/workspace/speech/
(cd frontend && npm run build) && rsync -az --delete -e "ssh -p <port>" frontend/dist/ root@<ip>:/workspace/earshot/frontend/dist/
ssh -p <port> root@<ip> 'bash /workspace/speech/runpod/boot.sh'
```

### Check it (free: no AI call)

```bash
uv run --project backend python scripts/smoke_test.py https://<pod id>-8000.proxy.runpod.net <ACCESS_CODE>
```
It checks health, that the code is required, the voice service, a live call with the greeting audio, and the call log.

### Safety

- The app is public only behind `ACCESS_CODE` (`backend/app/core/gate.py`); `start_app.sh` refuses to bind `0.0.0.0` without one. The launcher locks an address out after 10 wrong codes in 10 minutes.
- The AI budget is capped on the server (`LLM_MAX_COST_USD`); the call log keeps the cost of every call (`past calls` tab).
- Stop vs terminate: **stop** keeps the network volume (and its bill, small); **terminate** deletes the pod. The volume is deleted only by hand.

### Not done yet (later)

- Serverless GPU (no pod at all between calls) and a Docker image with the models baked in.
- A cold pod can fail to resume when its machine has no free GPU; then the launcher shows RunPod's message. The fix is a new pod on the same network volume (another machine in the datacenter).

## B. Text-only demo on Render

One Docker image; `render.yaml` describes it. Render supports WebSockets on web services.

1. Push to GitHub. render.com → **New → Blueprint** → this repo.
2. Set `LLM_API_KEY` (OpenRouter, with a credit limit on the key). Without it, the site runs on the simulated model and says so.
3. Open the site over **https**: browsers only allow the microphone on secure pages, and the app then connects with `wss://`.

Local check: `docker build -t earshot . && docker run -p 8000:8000 --env-file .env earshot`.
