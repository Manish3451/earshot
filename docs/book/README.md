# The Earshot Book: how a real-time voice agent works, chapter by chapter

Goal: understand Earshot well enough to explain any part of it in an interview: the flow, the key code,
the trade-offs and the bugs. Not every line: the 20% of the code that explains 80% of the system.

## How each chapter is built
1. **Why this part exists**: the problem it solves, in plain words
2. **Picture**: one ASCII diagram
3. **Code walk**: 3–6 key snippets with exact `file:line`, read in the order the data flows
4. **What went wrong**: real bugs we hit and how they were fixed
5. **Interview corner**: 3–5 questions an interviewer would ask, with short answers
6. **Check yourself**: questions + one tiny exercise (sometimes: break something on purpose and fix it)
7. **Learn this**: 1 paper, 1–2 blogs, 1 video

Each chapter: about 45–60 minutes. Read it with the code open beside it.

## The map (keep coming back to this)

```
 BROWSER (frontend/)                    APP SERVER (backend/, Modal CPU)                    SPEECH SERVER (speech/, Modal GPU)
 ┌──────────────────┐   WebSocket   ┌───────────────────────────────────────────┐   HTTP   ┌──────────────────────────┐
 │ mic ─► 16 kHz PCM│══════════════►│ endpointer ─► STT call ───────────────────┼─────────►│ /stt  Maya / Whisper     │
 │                  │               │      │                                    │          │                          │
 │                  │               │      ▼                                    │          │                          │
 │                  │               │  agent turn ─► LLM (OpenRouter) + tools   │          │                          │
 │                  │               │      │            └─► mock delivery DB    │          │                          │
 │                  │               │      ▼                                    │          │                          │
 │ speaker ◄─ audio │◄══════════════│ sentence splitter ─► TTS call ────────────┼─────────►│ /tts  Maya 2 / Kokoro    │
 └──────────────────┘               │  call log ─► Supabase   auth ◄─ Supabase  │          └──────────────────────────┘
                                    └───────────────────────────────────────────┘
```

## Contents

Start here → **[Chapter 1: What Earshot is and why it's hard](01-what-and-why.md)**. Chapters 1–5 are written; the rest are coming.

### Part I: The big picture
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 1 | **[What Earshot is and why it's hard](01-what-and-why.md)** | The latency problem, the cascade (STT → LLM → TTS) vs speech-to-speech, a tour of the repo | `README.md`, `docs/ARCHITECTURE.md` |
| 2 | **[Life of one call](02-life-of-a-call.md)** (the spine of the book) | One customer sentence traced end to end, with real timings at each hop | `frontend/src/lib/useLiveCall.ts`, `backend/app/api/duplex_routes.py`, `backend/app/duplex/session.py` |

### Part II: The backend core
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 3 | **[Startup and wiring](03-startup-and-wiring.md)** | How the app boots, settings from `.env`, ports & adapters (swap a model without touching the code), fakes for tests | `backend/app/main.py`, `core/config.py`, `ports.py`, `adapters.py` |
| 4 | **[Streaming: speak the first sentence first](04-streaming-sentences.md)** | Why waiting for the whole reply is slow, the sentence splitter (incl. Hindi ।), time-to-first-sentence | `voice/turn.py`, `voice/sentences.py`, `voice/speakable.py`, `api/routes.py` |
| 5 | **[Talking to the LLM](05-talking-to-the-llm.md)** | Streaming responses, the tool-calling protocol, cost meter and budget guard, errors and timeouts | `core/llm.py` |

### Part III: The agent
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 6 | **The agent loop *(coming)*** | One turn: prompt → model → tool calls → results → reply; call stages; cases; LLM brain vs keyword baseline | `rescue/agent.py`, `rescue/brains.py`, `rescue/cases.py` |
| 7 | **Tools and the delivery system *(coming)*** | Tool specs, validation and refusals, idempotency (no double booking), the SQLite mock delivery system | `rescue/toolbox.py`, `dms/tools.py`, `dms/store.py`, `dms/schema.sql` |
| 8 | **Proving it works: tests and evals *(coming)*** | Scoring the final state not the words, LLM-played customers, pass^3, baseline 2/10 vs agent 28/30, load test, 244 tests with fakes | `eval/rescue_eval.py`, `eval/load_test.py`, `tests/` |

### Part IV: Real-time voice (the hard part)
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 9 | **Listening: when has the caller stopped? *(coming)*** | Audio basics (PCM, 16 kHz, frames), voice activity detection (Silero vs energy), the 400 ms rule, starting STT early | `duplex/endpoint.py`, `duplex/turn.py` |
| 10 | **The duplex session: hear → think → speak *(coming)*** | Two paths at once (listening vs responding), the speaker queue, instant "जी।", the audio cache | `duplex/session.py` (first half) |
| 11 | **Barge-in and concurrency *(coming)*** | Cancelling a reply mid-sentence, `asyncio` tasks and `shield`, keeping only what the caller heard, echo | `duplex/session.py` (second half) |
| 12 | **The speech server *(coming)*** | Serving 4 speech models on one GPU, routing by language, streaming TTS from a thread, speed-up | `speech/speech/server.py`, `stt.py`, `tts.py`, `speed.py`, `backend/app/duplex/speech_client.py` |

### Part V: The browser
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 13 | **The frontend *(coming)*** | Mic capture and playback with Web Audio, the live-call hook, dropping queued audio on barge-in, the screens | `lib/duplexAudio.ts`, `lib/useLiveCall.ts`, `views/Call.tsx`, `views/Rescue.tsx`, `components/CaseSetup.tsx` |

### Part VI: Production
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 14 | **Users, data and hand-off *(coming)*** | Supabase login and token checks, invite-only gate and daily limits, saving calls without slowing them, Row Level Security, hand-off to a human | `core/auth.py`, `core/gate.py`, `calllog.py`, `supabase_log.py`, `supabase/migrations/`, `handoff/` |
| 15 | **Deployment and cost *(coming)*** | Modal (CPU app + GPU speech), cold starts and idle timeout, model cache volume, CI/CD on push, cost per minute (estimated) | `modal_app.py`, `speech/modal_app.py`, `.github/workflows/ci.yml`, `docs/DEPLOY.md` |

### Part VII: Interview ready
| Ch | Title | You'll be able to explain | Main files |
|---|---|---|---|
| 16 | **Decisions and trade-offs *(coming)*** | Why cascade, why self-host, why sentence streaming, why final-state scoring, why Modal; what you'd do next (phone calls, many clients, scaling to 1,000 calls) | all of the above |
| 17 | **Interview question bank *(coming)*** | Your 2-minute pitch, 30 questions with answers linked to chapters, one system-design walkthrough | all of the above |

## Reading plan (fits your 3-day sprints)
| Sprint | Chapters | Milestone |
|---|---|---|
| A | 1–5 | You can draw the map and trace one call from memory |
| B | 6–8 | You can explain the agent and how you proved it works |
| C | 9–12 | You can explain real-time audio, barge-in and the speech server |
| D | 13–17 | You can explain the browser and production, and do a mock interview |

After each part: a short mock interview with me on that part.

After the matching chapters, write the blog post for them: the plan is in [../blog/README.md](../blog/README.md).
