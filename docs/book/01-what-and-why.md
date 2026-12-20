[Contents](README.md) · Next → [Chapter 2: Life of one call](02-life-of-a-call.md)

# Chapter 1: What Earshot is, and why it's hard

> **In one sentence:** Earshot is a phone-style voice agent that talks to customers in Hindi and English, takes real actions (reschedule a delivery, fix an address, hand over to a human), and answers fast enough to feel like a person.

## 1.1 The question the project answers

Every project in this workspace starts with one question. Earshot's is in the first line of [README.md](../../README.md):

> *A voice agent feels slow when it waits for its whole reply before speaking. How much sooner can it start if it speaks each sentence the moment it's ready?*

That question grew into a full product: a live call over the internet, models running on a GPU, an agent that uses tools, saved call history, login, and deployment.

## 1.2 Why voice is harder than chat

In a chat app, a 3-second wait is fine: you see "typing…". On a call, **3 seconds of silence feels broken**. People start talking again, or think the line dropped.

How fast are humans? Across many languages, the typical gap between one person stopping and the other starting is around **200 milliseconds** (Stivers et al., 2009, see *Learn this*). We usually start planning our answer *before* the other person finishes.

A voice agent has to do three slow things in a row:

```
 caller stops ──► (1) HEAR: speech → text ──► (2) THINK: LLM writes a reply ──► (3) SPEAK: text → speech ──► caller hears
                     ~0.1–0.2 s                    ~0.5–2 s (+ tools)                  ~0.3 s to first sound
```

Plus two hidden costs:
- **Knowing the caller has stopped.** Silence could be the end of a turn, or a pause to think. You must wait a little to be sure. That wait happens on every single turn.
- **The network.** Browser → server → GPU and back.

All of Earshot's design is about shrinking or hiding these delays.

## 1.3 Two ways to build a voice agent

```
 CASCADE (what Earshot uses)                              SPEECH-TO-SPEECH
 audio ─► STT ─► text ─► LLM ─► text ─► TTS ─► audio      audio ─► one big audio model ─► audio
          ▲               ▲               ▲
       swap any      tools, rules,     any voice
        part          logs as text
```

| | Cascade (STT → LLM → TTS) | Speech-to-speech (one model) |
|---|---|---|
| Latency | Slower: three steps | Faster: one step |
| Control | Every step is text you can log, test and check | Harder to see inside |
| Tools / rules | Easy: the LLM sees text and calls functions | Possible, less mature |
| Languages / voices | Pick the best model for each (Hindi STT, Hindi voice…) | Limited to what the model supports |
| Cost | Can self-host cheap open-source models | Usually a paid API |

Earshot picks **cascade**, for three reasons. Hindi/Hinglish needs specialist models (Maya for Hindi, Whisper and Kokoro for English). The agent must take **actions** that can be checked. And every step must be measurable. Then it fights the latency with tricks (1.5). This is the most important design decision in the project. Chapter 16 comes back to it.

## 1.4 The map

You'll see this picture in every chapter. Learn to draw it from memory.

```
 BROWSER (frontend/)                    APP SERVER (backend/, Modal CPU)                    SPEECH SERVER (speech/, Modal GPU)
 ┌──────────────────┐   WebSocket   ┌───────────────────────────────────────────┐   HTTP   ┌──────────────────────────┐
 │ mic ─► 16 kHz PCM│══════════════►│ endpointer ─► STT call ───────────────────┼─────────►│ /stt  Maya / Whisper     │
 │                  │               │      ▼                                    │          │                          │
 │                  │               │  agent turn ─► LLM (OpenRouter) + tools   │          │                          │
 │                  │               │      │            └─► mock delivery DB    │          │                          │
 │                  │               │      ▼                                    │          │                          │
 │ speaker ◄─ audio │◄══════════════│ sentence splitter ─► TTS call ────────────┼─────────►│ /tts  Maya 2 / Kokoro    │
 └──────────────────┘               │  call log ─► Supabase   auth ◄─ Supabase  │          └──────────────────────────┘
                                    └───────────────────────────────────────────┘
```

Three programs:
1. **Browser** ([frontend/](../../frontend/)): React. Sends the microphone nonstop, plays the agent's voice, shows the transcript and tool calls. → [Chapter 13](13-frontend.md)
2. **App server** ([backend/](../../backend/)): FastAPI in Python. Decides when you stopped talking, runs the agent, calls the speech server and the LLM, saves the call. → Chapters [2](02-life-of-a-call.md)–[11](11-barge-in.md), [14](14-users-data-handoff.md)
3. **Speech server** ([speech/](../../speech/)): FastAPI on a GPU. Runs the speech models: `/stt` turns audio into text, `/tts` turns text into audio. → [Chapter 12](12-speech-server.md)

The LLM itself is **not** self-hosted: it's DeepSeek (or another model) via OpenRouter's API. → [Chapter 5](05-talking-to-the-llm.md)

## 1.5 The tricks that make it fast

These five ideas are the heart of the project. Each gets a chapter.

| Trick | What it does | Where |
|---|---|---|
| **Speak the first sentence first** | Start the voice as soon as one sentence is written, while the LLM writes the rest | [Ch 4](04-streaming-sentences.md) |
| **Start hearing early** | After 200 ms of quiet, start speech-to-text already. Decide at 400 ms whether the turn really ended | [Ch 9](09-listening.md) |
| **Instant acknowledgement** | Say "जी।" / "Okay." the moment the caller stops, while hearing and thinking still run | [Ch 10](10-duplex-session.md) |
| **Warm connections + audio cache** | Keep connections to the LLM open, replay short repeated lines from memory | [Ch 5](05-talking-to-the-llm.md), [Ch 10](10-duplex-session.md) |
| **Barge-in** | The caller can interrupt; the agent stops and remembers only what was actually heard | [Ch 11](11-barge-in.md) |

The result, measured on real-voice test calls (README, "Live voice call"): the answer started **0.33–0.72 s** after the server decided the caller had finished, down from **2.13 s** before these fixes. [Chapter 2](02-life-of-a-call.md) explains exactly what that number includes and what it doesn't. That's a classic interview question.

## 1.6 How the project grew (why there are three "modes")

The code has layers because the project was built in steps. Knowing the order makes the folders make sense:

```
 v1  /ws/talk     text in → LLM streams → sentences → the BROWSER speaks them      voice/  api/routes.py
      "Can sentence streaming beat waiting for the whole reply?"
 v2  /ws/rescue   a real agent with tools for failed deliveries, typed turns        rescue/  dms/  api/rescue_routes.py
      "Can an agent fix a failed delivery in one call, and leave the system right?"
 v3  /ws/duplex   a live call: mic nonstop, GPU speech, barge-in                    duplex/  api/duplex_routes.py  speech/
      "Can it feel like a real phone call?"
```

v3 reuses v1's sentence splitter and v2's agent. So the book reads them in that order too.

## 1.7 Tour of the repo

| Folder / file | What's inside | Chapter |
|---|---|---|
| [backend/app/main.py](../../backend/app/main.py) | Starts the app, builds the shared objects | [3](03-startup-and-wiring.md) |
| [backend/app/core/](../../backend/app/core/) | Settings, LLM client, login check, access gate | [3](03-startup-and-wiring.md), [5](05-talking-to-the-llm.md), [14](14-users-data-handoff.md) |
| [backend/app/voice/](../../backend/app/voice/) | v1: sentence splitter, streaming turn | [4](04-streaming-sentences.md) |
| [backend/app/rescue/](../../backend/app/rescue/) | The agent: prompt, loop, brains, cases, tools | [6](06-agent-loop.md), [7](07-tools-and-dms.md) |
| [backend/app/dms/](../../backend/app/dms/) | Mock delivery system (SQLite) the tools change | [7](07-tools-and-dms.md) |
| [backend/app/duplex/](../../backend/app/duplex/) | The live call: endpointer, session, speech client | [9](09-listening.md)–[11](11-barge-in.md) |
| [backend/app/api/](../../backend/app/api/) | The URLs and WebSockets | throughout |
| [backend/app/calllog.py](../../backend/app/calllog.py), [supabase_log.py](../../backend/app/supabase_log.py) | Saving every call | [14](14-users-data-handoff.md) |
| [backend/eval/](../../backend/eval/), [backend/tests/](../../backend/tests/) | Evaluations and 244 tests | [8](08-tests-and-evals.md) |
| [speech/](../../speech/) | The GPU speech server | [12](12-speech-server.md) |
| [frontend/](../../frontend/) | The React app | [13](13-frontend.md) |
| [modal_app.py](../../modal_app.py), [speech/modal_app.py](../../speech/modal_app.py), [.github/workflows/ci.yml](../../.github/workflows/ci.yml) | Deployment | [15](15-deployment-and-cost.md) |

## 1.8 Interview corner

**Q: Walk me through your project in two minutes.**
> "Earshot is a real-time voice agent for Indian businesses. It speaks Hindi and English. The use case I built is failed deliveries: the agent calls the customer, finds out why the delivery failed, and fixes it with tools: it reschedules, updates the address, or hands over to a human. It's a cascade: speech-to-text, an LLM with tool calling, text-to-speech. The speech models are open-source and self-hosted on a GPU on Modal. The hard part was latency. I got the reply to start 0.33 to 0.72 seconds after end-of-speech, from 2.1 seconds, with sentence streaming, early transcription, an instant acknowledgement and barge-in. I evaluated the agent on the *final state* of the delivery system: 28 of 30 scenarios passed, against 2 of 10 for a keyword baseline."

**Q: Why not use a speech-to-speech model like a realtime API?**
> Control and language. I need Hindi-specialist models, tool calls I can verify, and every step as text I can log and test. Cascade costs latency, so I won back time with streaming and early STT. If a speech-to-speech model handled Hindi tools well, I'd measure it against the same eval.

**Q: What's the single biggest latency knob?**
> The silence window: how long the agent waits to decide the caller has finished. Every turn pays it. Earshot uses a neural voice detector (Silero) so it can use 400 ms instead of ~700 ms ([Chapter 9](09-listening.md)).

## 1.9 Check yourself

1. Name the three slow steps of a cascade and one trick that hides or shrinks each.
2. Why does the silence window cost time on *every* turn, even when the LLM is fast?
3. Which folder would you open to change what the agent *says*? To change what it *sounds* like?

**Tiny exercise:** draw the map from 1.4 on paper without looking. Then check it.

## Learn this

**Key concepts (most important first)**
1. **Cascade pipeline:** STT → LLM → TTS. Each step is replaceable and inspectable.
2. **Turn-taking latency:** the gap between turns. Humans: ~200 ms. Agents: usually 1 s or more.
3. **Endpointing:** deciding the speaker has finished. It costs a wait on every turn.
4. **Streaming:** don't wait for a whole result when the first part is already useful.

**Read**
- Paper: Stivers et al., *"Universals and cultural variation in turn-taking in conversation"*, PNAS 2009. Read the abstract and the first figure (gap times across 10 languages).
- Paper: Skantze, *"Turn-taking in conversational systems and human-robot interaction: a review"*, Computer Speech & Language, 2021. Read the introduction and the section on end-of-turn detection.
- Docs: **Pipecat** (open-source voice agent framework by Daily). Read the overview of its pipeline. It's the same cascade idea, as a framework.
- Docs: **LiveKit Agents**. Read the "voice pipeline" overview, to compare with Earshot's hand-built version.

**Watch:** talks by Kwindla Hultman Kramer (Daily, Pipecat) on voice-agent latency. Search YouTube for "Pipecat voice AI latency".

**Insight you won't easily find:** most "fast" voice-agent demos report latency from a convenient starting point. Always ask: *from when to when?* Chapter 2 shows how.

⏱ About 45 minutes.

---
[Contents](README.md) · Next → [Chapter 2: Life of one call](02-life-of-a-call.md)
