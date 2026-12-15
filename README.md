# Earshot

**A voice agent feels slow when it waits for its whole reply before speaking. How much sooner can it start if it speaks each sentence the moment it's ready?**

Talk to a neighbourhood shop's assistant in Hinglish, Hindi or English. The browser turns speech into text. The server streams the model's reply over a WebSocket, cuts it into sentences as it arrives (including the Hindi danda, ।), and the browser speaks each one. Every turn is drawn as a latency waterfall, and **compare both ways** sends the same words twice: once waiting for the full reply, once sentence by sentence.

## Results so far

| what | measured |
|---|---|
| sentence splitter, 16 hand-written cases × 20 random chunkings each | **14 / 16** right under every chunking (2 known-hard cases kept in on purpose) |
| server overhead, simulated model, 1 → 500 concurrent WebSocket sessions | first sentence p50 **670 → 694 ms**, p95 699 → 732 ms, 0 errors |

The simulated model has fixed delays, so the load test measures **this server**, not a model. Client and server ran on one laptop.

**Pending (needs a key):** time to first sentence vs the full reply for 3 models on 20 prompts, plus voice-style rules (same script as the question, at most 3 sentences, no markdown or emoji). Run `uv run python -m eval.run_eval`: 60 short calls, about $0.01.

## Run it

```bash
cp .env.example .env            # LLM_API_KEY (OpenRouter); without it a simulated model answers, and the UI says so
cd backend && uv sync && uv run uvicorn app.main:app --reload
cd frontend && npm install && npm run dev        # http://localhost:5173, use Chrome or Edge for the microphone
```

Tests (no key, 29 of them): `cd backend && uv run pytest`. Free evals: `uv run python -m eval.splitter_eval`, and with a server running, `uv run python -m eval.load_test --url ws://localhost:8000/ws/talk`.

## How it works

```
 mic ─► browser speech-to-text ─► WebSocket ─► model stream ─► sentence splitter ─┬─► sentence 1 ─► browser speaks
                                                                                 └─► sentence 2 ─► (queued)
 timeline:  you stop ── stt ──► sent ──► first word ──► FIRST SENTENCE (speak now) ─────► whole reply
                                                          ▲ stream mode                    ▲ full mode
```

Diagrams: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Learn: [LEARN.md](LEARN.md). Deploy: [docs/DEPLOY.md](docs/DEPLOY.md).

## Layout
```
backend/app/voice/sentences.py   streaming sentence splitter (. ! ? । ॥, decimals, abbreviations)
backend/app/voice/turn.py        one timed turn, stream vs full release, short memory, voice checks
backend/app/voice/models.py      OpenRouter model, or the simulated model when no key is set
backend/app/api/routes.py        WebSocket /ws/talk + /api/config + /api/results
backend/eval/                    splitter eval, model eval (20 prompts), WebSocket load test
frontend/src/views/Talk.tsx      microphone, speaker, conversation, waterfalls
```
