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

## Rescue call (branch `rescue`): a voice agent for failed deliveries

**Can an agent rescue a failed delivery in one call, in the customer's language, and leave the delivery system right?**

About 1 in 5 Indian e-commerce orders fail on the first attempt, and most become returns within 24–48 hours. In the **rescue call** tab, you pick a failed parcel, the agent "calls", and you play the customer. It confirms who you are, explains why delivery failed, then books a new slot, fixes the address, records a refusal, or hands over to a human. Every tool it uses and every change to the (mock) delivery system shows up live.

| what | measured |
|---|---|
| keyword baseline (no AI), scripted customers, wording its rules were written for | 10 / 10: a pipeline check, not evidence |
| keyword baseline, the same 10 situations in **unseen wording** | **2 / 10** outcomes right, missed the wrong-number call and the dispute |
| LLM agent (Claude Haiku 5.5) vs LLM-played customers, 10 scenarios × 3 | **28 / 30**, pass^3 80%, $0.089 for all 30 calls |

The scorer checks the **final state of the delivery system** (status, slot, landmark, driver note, escalation), not the words. Plan and study guide: [docs/rescue/](docs/rescue/).

```
 failed parcel ─► get_shipment (before dialling) ─► agent loop ─► tools ─► mock DMS (SQLite)
                                                    ▲   │ brain: LLM (tool calling) or keyword baseline
                                    customer words ─┘   └─► reply, spoken by the browser
```

Run: the same server; open the **rescue call** tab. Free by default (`RESCUE_BRAIN=keyword`). Tests: 45 new (`tests/test_dms_tools.py`, `test_rescue_agent.py`, `test_rescue_ws.py`). Eval: `uv run python -m eval.rescue_eval [--script alt]` (free) or `--brain llm --customer llm` (paid).

### Live voice call (GPU): talk to it like a phone call

The **live call** tab: the microphone streams the whole time, the server hears when you stop, and the agent answers in a Hindi voice made on a GPU (RunPod RTX 4090: Maya Transcribe to hear, DeepSeek to think, Maya 2 to speak, Nivedita at 1.25x).

| what (measured on the pod, scripted real-voice calls; small samples) | before today | now |
|---|---|---|
| answer starts after the customer stops talking, first reply | 2.13 s median (7g, before the speed fix) | **0.33–0.72 s** (7j) |
| answer starts, booking turn | 2.05 s median (7h) | **0.58–0.73 s** (7j) |
| "जी।" acknowledgement | none | **~0.40 s**, every turn |
| talk over the agent (barge-in) | ignored | stops, keeps only what you heard (7k) |
| your words on screen while you talk | only at the end | live, every 0.7 s (7l) |
| AI cost per customer turn | | ~$0.0002 (DeepSeek) |

Times exclude ~0.3 s of network to the US pod. Every call is saved (**past calls** tab: transcript, tools, timings, outcome, cost). Deploy with a **Start GPU** button and auto-stop after 15 idle minutes: [docs/DEPLOY.md](docs/DEPLOY.md). Story: [docs/rescue/STORY.md](docs/rescue/STORY.md).

```
mic ══ WebSocket, nonstop ══► endpointer (Silero, 400 ms; STT starts at 200 ms) ─► Maya Transcribe
      ◄═ voice chunks ══════  Maya 2 (1.25x) ◄─ sentence splitter ◄─ DeepSeek + tools ◄─┘
      ◄═ "जी।" at once ═════  (talk over it: barge-in)
```

## Layout
```
backend/app/voice/sentences.py   streaming sentence splitter (. ! ? । ॥, decimals, abbreviations)
backend/app/voice/turn.py        one timed turn, stream vs full release, short memory, voice checks
backend/app/voice/models.py      OpenRouter model, or the simulated model when no key is set
backend/app/api/routes.py        WebSocket /ws/talk + /api/config + /api/results
backend/eval/                    splitter eval, model eval (20 prompts), WebSocket load test
frontend/src/views/Talk.tsx      microphone, speaker, conversation, waterfalls

backend/app/dms/                 mock delivery system: schema.sql, store.py (the only SQLite file), tools.py (7 tools)
backend/app/rescue/toolbox.py    tools as the LLM sees them + rules enforced in code (verify first, forward-only stages)
backend/app/rescue/agent.py      one rescue call: stages, system prompt, the think → tools → reply loop
backend/app/rescue/brains.py     LLMBrain (OpenRouter tool calling) and KeywordBrain (baseline, no AI)
backend/app/rescue/customer.py   pretend customers: scripted lines, or an LLM playing a persona
backend/app/api/rescue_routes.py WebSocket /ws/rescue, /api/rescue/shipments, /api/rescue/results
backend/eval/rescue_eval.py      10 scenarios (rescue_scenarios.json) → scorecard
frontend/src/views/Rescue.tsx    the text call tab: conversation, tool calls, live delivery system, scorecard

backend/app/duplex/              live call: endpointer.py (turn ends, early STT, barge-in), session.py (hear → think → speak)
backend/app/calllog.py           every live call saved (SQLite: calls + lines)
backend/app/core/gate.py         access code + activity clock for a public deploy
frontend/src/views/Call.tsx      the live call page (orb, captions, what the agent did); logic in lib/useLiveCall.ts
speech/                          the GPU speech service: Maya Transcribe + Maya 2 (+ 1.25x WSOLA), RunPod scripts
launcher/                        "Start GPU" page: wakes the pod, warm-up screen, opens the app
```
