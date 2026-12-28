# Deploy

Two ways to run Earshot:

| | What runs where | Voice |
|---|---|---|
| **A. Rescue on a GPU (main)** | launcher on Render (free, always on) + everything else on one RunPod GPU pod | real: Maya Transcribe + Maya 2 |
| B. Text-only demo | one Docker image on Render (`render.yaml`) | none (simulated or text) |
| **C. Speech on Modal (Phase 2)** | app on Render or your Mac + speech on a Modal GPU that sleeps when idle | real: Maya Transcribe + Maya 2 |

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

## C. Speech on Modal (Phase 2): a GPU that sleeps

```
app (Render or Mac) ──HTTPS + X-Speech-Token──► Modal: earshot-speech (L40S, 1 container max)
                                                  Maya 2 :8080 (inside) + speech service (/stt /tts /health)
asleep ($0) ─► first request wakes it (cold start: not timed yet) ─► sleeps after 10 idle min
```

**What it costs.** GPU seconds only while a container is awake (check Modal's pricing page for your GPU), a few cents for the image build and the one-time download, plus the Volume. The free monthly credit covers testing. Spending caps: `max_containers=1`; also set a budget limit in the Modal dashboard (Settings → Usage).

### One time (you, on the Mac, from `projects/05-earshot/speech`)

```bash
uv tool install modal            # the CLI (tested with modal 1.7.1)
modal setup                      # opens the browser to log in
# the same token the app already uses; read from .env, never printed or typed into chat
modal secret create earshot-speech SPEECH_TOKEN="$(grep '^SPEECH_TOKEN=' ../.env | cut -d= -f2-)"
modal run modal_app.py::download # models → the Volume "earshot-hf-cache" (CPU only, minutes)
modal deploy modal_app.py        # prints the URL: https://<workspace>--earshot-speech-speech-web.modal.run
```

Then in `../.env`: `SPEECH_URL=<that URL>`. Restart the app and open the live call tab: it sees a `.modal.run` URL and starts waking the GPU by itself ("waking the voice… N s"). That costs GPU minutes even if nobody calls, until 10 idle minutes pass.

Options (set before `modal deploy`): `EARSHOT_GPU=L4` (cheaper, slower, not measured), `EARSHOT_IDLE_S=300` (sleep sooner).

### Check it

```bash
modal app logs earshot-speech      # "Maya 2 up after N s" and "speech service imported after N s" = the cold start
curl -s -H "x-speech-token: $(grep '^SPEECH_TOKEN=' ../.env | cut -d= -f2-)" <URL>/health
```

### Off

`modal app stop earshot-speech` takes the endpoint down. The Volume stays (delete it with `modal volume delete earshot-hf-cache`).

## D. The app on Modal, behind a passcode (2026-12-18)

The backend + UI run on Modal (us-east), next to the speech GPU: `modal_app.py` at the repo root. A small CPU container
that sleeps after 5 idle minutes (no cost then) and starts in about 5 s. Measured: first real sentence 1.96 s (median)
instead of 4.76 s from the Mac (EVAL 7s).

Live URL: https://manishmandal192--earshot.us-east.modal.run (passcode screen first).

### One time
1. The passcode: `.env.deploy` (git-ignored, mode 600) holds `ACCESS_CODE=...`. Share it only with testers.
2. The Modal secret `earshot-app` holds `LLM_API_KEY`, `SPEECH_TOKEN` (from `.env`) and `ACCESS_CODE`. It was made from a
   temporary file that was deleted right after: `modal secret create earshot-app --from-dotenv <file>`.
   New passcode: edit `.env.deploy`, make the secret again with `--force`, and redeploy.

### Every update
```bash
cd frontend && npm run build && cd ..
~/.local/bin/modal deploy modal_app.py
```
If you changed `speech/`, also: `cd speech && ~/.local/bin/modal deploy modal_app.py`.

### Safety
- Without the passcode, every `/api/*` and `/ws/*` request is refused (401, or the socket closes with 4401). The page
  itself and `/api/health` are open: nothing secret or costly there.
- Spending: `DAILY_CALL_LIMIT=20` live calls per person per day, `LLM_MAX_COST_USD=0.50` per running copy (it resets when the app sleeps and wakes), at most one copy
  (`max_containers=1`), and your OpenRouter key's own credit limit on top. The GPU: at most one container, 10 idle
  minutes, and your $10 Modal budget.
- Call log: `/data/calls.db` on the Modal Volume `earshot-app-data` (the "Past calls" tab).

### Off
`~/.local/bin/modal app stop earshot-app` (the URL stops working; deploy again to bring it back).

### Auto-deploy from GitHub
Every push to `main` runs the checks in `.github/workflows/ci.yml`; if they pass, the `deploy` job runs `modal deploy`
for the app (and for the speech service when `speech/` changed), then checks `/api/health`. It needs the repo
secrets `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` (GitHub → Settings → Secrets and variables → Actions). Other
branches only run the checks.

## E. Google login with Supabase (M3, 2026-12-18): replaces the passcode

Google sign-in, open to anyone since 2026-12-18 (each person: 20 live calls a day), and every live call saved in
Supabase Postgres under the person who made it. (It started invite-only; to go back, turn sign-ups off again.)
Tables and rules: `supabase/migrations/0001_calls.sql` (run once in the SQL Editor). Code: `backend/app/core/auth.py`
(checks the login token), `backend/app/supabase_log.py` (the call log), `frontend/src/components/Lock.tsx` (the login).

### Settings (where each value lives)
| value | where | public? |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | `.env` and `modal_app.py` | yes, by design |
| `SUPABASE_SECRET_KEY` | `.env` and the Modal secret `earshot-app` | **no**: it can read and write everything |
| `DAILY_CALL_LIMIT` (20) | `modal_app.py` | n/a |

All three Supabase values set: the login replaces the passcode. Any one missing: the old passcode / open mode.

### Supabase dashboard (done once)
- Authentication → Sign In / Providers → **Google** on (Client ID + secret from Google Cloud → Google Auth Platform → Clients;
  redirect URI `https://ivjsidifuakmjybeewnv.supabase.co/auth/v1/callback`), **"Allow new users to sign up" on**.
- Google Cloud → Google Auth Platform → Audience → **Publish app** (in "Testing", only listed test users can sign in).
- Authentication → URL Configuration: Site URL = the live app; Redirect URLs = the live app and `http://localhost:8020`.

### Invite someone (only needed if sign-ups are off again)
1. Supabase → Authentication → Users → Add user → **Create new user**: their Gmail, any long password, Auto Confirm.
   ("Send invitation" also works, but Supabase's free email allows only a few emails an hour.)
2. Google Cloud → Google Auth Platform → Audience → **Test users**: add the same Gmail (while the app is in "Testing").
3. They open the app and click "Continue with Google".

## Waitlist (the site's sign-up form)

The site (`site/`) is the Cloudflare Worker "earshot". It serves the pages as static files, and `waitlist/worker.js` takes
`POST /api/waitlist` from the forms on `/` and `/india` and saves each sign-up in the D1 database `earshot-waitlist`.

```
browser ─form─► POST /api/waitlist ─► waitlist/worker.js ─► D1 "earshot-waitlist", table waitlist (one row per email)
```

One-time setup (free tier), before the first push that includes the Worker:

```bash
npx wrangler@4 login
npx wrangler@4 d1 create earshot-waitlist                       # paste the database_id into wrangler.jsonc
npx wrangler@4 d1 migrations apply earshot-waitlist --remote    # creates the table
```

Read the sign-ups (newest first):

```bash
npx wrangler@4 d1 execute earshot-waitlist --remote --command "select created_at, name, email, company, use_case, volume, market, utm_source, utm_campaign from waitlist order by id desc"
```

Test locally: `npx wrangler@4 d1 migrations apply earshot-waitlist --local`, then `npx wrangler@4 dev`, open http://localhost:8787.
Ad links: add `?utm_source=facebook&utm_campaign=us-test&utm_content=video-1` so each sign-up says which ad it came from.
