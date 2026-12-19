# Learn this: Rescue (voice agent for failed deliveries)

This is your study guide for the whole project, in the order you'll need it. Each part says **why it matters here**, what to read or watch, and a check-yourself question. Do one part a day (45–60 min). Don't read ahead.

```
 failed delivery ─► queue ─► agent calls customer ─► fixes it in the DMS ─► driver note
   (event)        (Redis)   (voice: WebRTC + STT +    (Supabase/Postgres)
                             LLM + TTS on RunPod GPU)
 Part:    7            1-2          3  4  5  6              8
```

| part | topic | when | time |
|---|---|---|---|
| 1 | Tool calling + agent states | Sprint 1, day 1 | 1.5 h |
| 2 | Idempotency (never book twice) | Sprint 1, day 1 | 45 min |
| 3 | Evals with simulated customers | Sprint 1, day 2 | 1 h |
| 4 | Audio basics (samples, frames, 8 kHz phone audio) | Sprint 2, before voice | 1 h |
| 5 | Speech models: STT, TTS, Maya 2, Sarvam | Sprint 2 | 1.5 h |
| 6 | Self-hosting on a RunPod GPU | Sprint 2 | 2 h |
| 7 | WebRTC + LiveKit + turn-taking | Sprint 2 | 2.5 h |
| 8 | Supabase (Postgres) + Redis queues | Sprint 3 | 2 h |

---

## Start here: read the code in this order (about 2 hours)

All paths are inside `projects/05-earshot/` on the `rescue` branch (`git switch rescue`).

| # | file | what to look for | time |
|---|---|---|---|
| 1 | `backend/app/dms/schema.sql` | the 7 tables; `CHECK (booked <= capacity)`; the `bookings` table holds idempotency keys | 10 min |
| 2 | `backend/app/dms/tools.py` | `reschedule`: the "key seen before?" check at the top; errors returned as `{"ok": False}`, never raised | 20 min |
| 3 | `backend/tests/test_dms_tools.py` | `test_same_key_twice_books_only_once` | 10 min |
| 4 | `backend/app/rescue/toolbox.py` | `TOOL_SPECS` (what the LLM sees) vs `_dispatch` (what really runs); the 3 rules | 20 min |
| 5 | `backend/app/rescue/agent.py` | the `turn()` loop: think → tools → results back → reply; `MAX_STEPS`; `_hand_over` | 25 min |
| 6 | `backend/app/rescue/brains.py` | `LLMBrain.think` is 3 lines. `KeywordBrain` is 200: that difference is the point | 15 min |
| 7 | `backend/eval/rescue_eval.py` | `score()` reads the database, not the words | 15 min |
| 8 | `frontend/src/views/Rescue.tsx` | `handle()`: what happens for each WebSocket message type | 15 min |

```
 Rescue.tsx ──WebSocket──► rescue_routes.py ──► agent.py (RescueCall.turn)
                                                   │ brain.think()  ──► brains.py
                                                   │ toolbox.run()  ──► toolbox.py ──► dms/tools.py ──► SQLite
                                                   ▼
                                    reply + tool log + DMS snapshot back to the browser
```

**Break one thing on purpose:** in `toolbox.py`, delete the "Rule 1" check (`if name in WRITE_TOOLS and self.stage == "VERIFY"`). Run `uv run pytest tests/test_rescue_agent.py`. Which test fails, and what would that bug mean on a real call with the wrong person on the line? Undo with `git checkout backend/app/rescue/toolbox.py`.

## What building this taught (real findings, not theory)

1. **A baseline that scores 100% can be worthless.** The keyword rules scored 10/10 on lines written alongside them, and 2/10 on the same situations in new words. Always test on wording the system has never seen. This is overfitting, the same idea as train/test splits in ML.
2. **The dangerous misses are the quiet ones.** The baseline didn't crash on "Yahan koi Sunita nahi rehti" (a wrong number in new words). It carried on talking. That's why the scorecard has an "escalation right" column of its own.
3. **Score the result, not the words.** A live LLM saved a Hindi landmark in Roman letters ("Shiv mandir ke peeche"). That's correct, but a scorer matching only "मंदिर" would have marked it wrong. The scorer is code too, and it can have bugs.
4. **LLMs over-confirm.** Asked "book kar doon?", the customer said "हाँ", and the model asked *again* with a long recap. On a phone call that's 5–10 wasted seconds. The prompt now says a yes to one exact slot is the confirmation.
5. **Rules that must never break go in code, not in the prompt.** "Don't change anything before verifying the person" is a prompt line *and* a code check. The prompt makes it likely; the code makes it certain.
6. **A key in `.env` means real money.** The server picked the paid model just because a key existed. Now `RESCUE_BRAIN=keyword` is the default, and paid runs are something you choose on purpose.

---

## 1. Tool calling and agent states (sprint 1, day 1)

**Why here:** the agent never touches the database itself. The LLM *asks* for a tool (`reschedule(...)`), your code runs it, and the result goes back to the LLM. A fixed list of states (VERIFY → … → CLOSE) keeps a free-form chat on track and makes each step testable.

```
 customer says "Saturday shaam"  ─►  LLM  ─► {"tool": "get_slots", "args": {...}}
                                      ▲                    │ your Python runs it
                                      └── slots list ◄─────┘
```

- Blog: *Building effective agents*, Anthropic (2024). Read the sections on workflows vs agents and on tools.
- Paper: *ReAct: Synergizing Reasoning and Acting in Language Models*, Yao et al. (2022). Abstract and Figure 1 only.
- Your own code: Receipt (project 02) already has an agent loop, so compare the two.
- **Check yourself:** why do we load the shipment *before* dialling instead of letting the LLM call `get_shipment` on the call?

## 2. Idempotency (sprint 1, day 1)

**Why here:** networks fail. If `reschedule` times out, the agent retries, and without protection the customer gets two bookings. An *idempotency key* is a unique ID sent with the request. The server remembers it, and a repeat with the same key returns the first result instead of booking again.

- Blog: *Designing robust and predictable APIs with idempotency*, Brandur Leach (Stripe blog).
- Blog: *Implementing Stripe-like Idempotency Keys in Postgres*, Brandur Leach (brandur.org). Read the first half now and the rest in sprint 3, when you move to Supabase.
- **Check yourself:** why is the AWB (shipment number) alone a bad idempotency key for `reschedule`? (Hint: the same parcel can fail twice.)

## 3. Evals with simulated customers (sprint 1, day 2)

**Why here:** "it worked when I tried it" proves nothing. One LLM plays the customer (with a persona: busy, angry, vague address), your agent handles the call, and *code* checks the database at the end. Did the slot get booked? Was the right tool called? Did it escalate the dispute?

- Paper: *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*, Yao et al. (Sierra, 2024). Read the abstract, Figure 1 and the **pass^k** metric. It is almost exactly your design.
- Blog: *Your AI Product Needs Evals*, Hamel Husain (hamel.dev).
- **Insight:** score the **final database state**, not the words. Two very different conversations can both be correct.
- **Check yourself:** an agent resolves 8/10 scenarios once. Why might pass^3 (all 3 runs succeed) be much lower, and why does a business care about that number?

## 4. Audio basics (sprint 2, before any voice code)

**Why here:** voice agents move raw audio in small chunks. You need four words: **sample rate** (samples per second; 16 kHz = 16,000), **PCM** (the raw numbers), **frame** (a small chunk, usually 20 ms), **codec** (compression, e.g. Opus in WebRTC).

```
 20 ms frame at 16 kHz = 320 samples × 2 bytes = 640 bytes, 50 frames a second
```

- Video: *Digital Show & Dither*, Monty Montgomery (Xiph.org). It shows what sampling really does.
- Article: *A Digital Media Primer for Geeks*, Xiph.org (same author).
- Video (optional): *But what is the Fourier Transform? A visual introduction*, 3Blue1Brown.
- **Insight:** real phone calls are **8 kHz narrowband** audio, half of what most speech models are trained on. A demo in the browser sounds great, but the same model on a phone line does worse. Your simulator should downsample to 8 kHz and add noise.
- **Check yourself:** how many bytes per second is 16 kHz, 16-bit mono audio?

## 5. Speech models: STT, TTS, Maya 2, Sarvam (sprint 2)

**STT** (speech-to-text) turns audio into words. **TTS** (text-to-speech) turns words into audio. For Indian callers, the hard part is **code-switching**: "kal office mein hoon, Saturday evening bhejo" mixes two languages in one sentence.

- **Maya 2:** your choice for self-hosted TTS (you confirmed it's out). Before using it, read its Hugging Face model card for: licence, GPU memory needed, whether it streams audio in chunks (the plan says 80 ms frames), the languages and voices, and the sample rate. Write those 5 facts in your note.
- **Sarvam AI:** a Bengaluru company that hosts Indian-language speech models behind an API. **Saarika** is its speech-to-text model, **Bulbul** its text-to-speech, and it also has translation and LLM models. Why it matters: it is the **hosted baseline**. You call a URL, no GPU needed. Measure Maya 2 on RunPod against it: is self-hosting faster or cheaper, and does it sound better? That comparison is a strong section in your write-up. Read the quickstart and the speech-to-text/text-to-speech pages in the Sarvam docs (docs.sarvam.ai), and check the pricing page yourself.
- **AI4Bharat** (IIT Madras): open Indian speech models and datasets (IndicConformer, Indic Parler-TTS) as the fallback.
- Paper: *Robust Speech Recognition via Large-Scale Weak Supervision* (Whisper), Radford et al. (OpenAI, 2022). Abstract and Figure 1. It is the model most open STT is compared against.
- Paper: *IndicVoices: Towards building an Inclusive Multilingual Speech Dataset for Indian Languages*, Javed et al. (AI4Bharat, 2024). Abstract and introduction, to see why Indian speech data is hard to get.
- **Check yourself:** name one reason a hosted API (Sarvam) could beat a self-hosted model on latency, and one reason it could lose.

## 6. Self-hosting on a RunPod GPU (sprint 2)

**Why here:** you want to learn GPU hosting, and this is the cheapest real way to do it. A RunPod **pod** is a rented machine with a GPU that runs your Docker image. You pay per hour while it runs.

```
 your laptop ──HTTPS / WebSocket──► RunPod pod (RTX 4090, 24 GB)
                                     ├─ STT model  (~1-2 GB of GPU memory)
                                     ├─ TTS model  (Maya 2, ~5 GB in bf16)
                                     └─ network volume: model files survive restarts
```

**Memory rule of thumb:** parameters × 2 bytes (bf16). So 2.5 B ≈ 5 GB and 782 M ≈ 1.6 GB, plus working memory. Both fit on 24 GB with room to spare.

- Docs: RunPod documentation (docs.runpod.io): **Pods overview**, **exposing ports** (HTTP proxy vs TCP), **network volumes**, and **Pods vs Serverless**.
- Paper: *Efficient Memory Management for Large Language Model Serving with PagedAttention* (vLLM), Kwon et al. (2023). Abstract and Figure 1. It explains why GPU memory, not compute, is usually the limit.
- Docs: vLLM documentation, "Quickstart" (in case you later self-host an LLM too).
- **Insights you won't easily find:**
  - **Stopped pods still charge for disk.** Delete what you don't need, and keep model weights on a network volume so a new pod doesn't download 10 GB again.
  - **Cold start is minutes, not seconds** (pod boot + loading weights to the GPU). Start the pod *before* a test session, never per call.
  - **Region is latency.** India ↔ US is roughly 200+ ms round trip, India ↔ Europe roughly 120–150 ms. That is a big piece of a 1-second budget, so do the final benchmark on an India-region GPU.
  - Measure **time to first audio chunk**, not the time to make the whole clip. Streaming is what makes it feel fast.
- **Check yourself:** your pod is idle overnight. What are you still paying for, and how do you stop it?

## 7. WebRTC, LiveKit and turn-taking (sprint 2)

**Why here:** WebRTC is how a browser sends live audio with the lowest delay. It uses **UDP** (a late packet is dropped rather than waited for) and the **Opus** codec, and the browser includes **echo cancellation** for free. LiveKit is an open-source server (an **SFU**) plus an **Agents** framework, so your Python agent can join a "room" like a participant. Later, Plivo connects real phone calls into the same room.

```
 browser ══WebRTC (UDP, Opus)══► LiveKit server ══► your agent (Python)
   mic + speaker                   (SFU, routes tracks)     VAD ─► STT ─► LLM ─► TTS
                       ▲ Plivo SIP: phone calls join the same room later
```

Key words: **ICE / STUN / TURN** (how two machines find a path through routers), **SFU** (a server that forwards audio tracks), **room / participant / track** (LiveKit's model), **jitter buffer** (smooths packets that arrive unevenly).

- Book (free online): *WebRTC for the Curious*, Sean DuBois and others (webrtcforthecurious.com). Chapters "What is WebRTC", "Connecting" and "Media Communication".
- Book (free online): *High Performance Browser Networking*, Ilya Grigorik (hpbn.co). The WebRTC chapter, plus the UDP chapter for why not TCP.
- Docs: MDN Web Docs, "WebRTC API".
- Docs: LiveKit documentation (docs.livekit.io): **Intro / concepts** (rooms, participants, tracks), then **Agents** quickstart, then **turn detection**.
- Blog/primer: *Voice AI & Voice Agents: An Illustrated Primer*, Kwindla Hultman Kramer (Daily/Pipecat). Read the sections on latency and on turn detection.
- Repo: Silero VAD (github.com/snakers4/silero-vad). Read the README: what one call takes in and returns.
- Paper: *Universals and cultural variation in turn-taking in conversation*, Stivers et al. (PNAS, 2009). Abstract only. People leave about 200 ms between turns in every language studied, and that is the bar you're compared against.
- Paper (the frontier): *Moshi: a speech-text foundation model for real-time dialogue*, Défossez et al. (Kyutai, 2024). Abstract and Figure 1: one model that listens and speaks at the same time.
- Videos: *WebRTC in 100 Seconds* (Fireship), then *WebRTC Crash Course* (Hussein Nasser).
- **Insights you won't easily find:**
  - **VAD ≠ end of turn.** VAD says "sound is speech right now". The customer pausing to remember their landmark is silence but *not* the end of their turn. That's why the plan adds a semantic turn detector.
  - **Filler while tools run.** A tool call plus the next LLM reply can take over a second. Real agents say "ek second, slot check karta hoon" right away, so the silence doesn't feel broken.
  - **Barge-in must cancel three things:** audio playback, TTS generation and the LLM stream. It must also trim the chat history to what the customer actually *heard*.
  - **Not every sound is a barge-in.** "Haan… haan" while the bot talks is agreement (a backchannel), not an interruption.
- **Check yourself:** why is UDP better than TCP for live voice, even though it loses packets?

## 8. Supabase (Postgres) and Redis queues (sprint 3)

**Why here:** sprint 1 uses SQLite (one file, nothing to set up). **Supabase** is hosted **Postgres** with a dashboard, auth and an API. Because we write plain SQL behind one small module (`backend/app/dms/store.py`), the swap is one module, not a rewrite. **Redis** holds the queue of failed-delivery events: priorities, retries, and "no two workers call the same customer".

```
 NDR events ─► Redis Stream ─► consumer group ─► worker 1 (call)   ack when done
                                               └► worker 2 (call)   no ack → retried
```

- Docs: Supabase documentation: **Database overview**, then **Python** quickstart, then **Row Level Security** (why your tables need it once they're public).
- Interactive: SQLBolt (sqlbolt.com) lessons 1–12, if SQL is still shaky (roadmap step 11).
- Book (free online): *Use The Index, Luke*, Markus Winand (use-the-index-luke.com). The first chapter, on why indexes make lookups fast.
- Docs: Redis documentation, **Redis Streams** introduction (XADD, XREADGROUP, XACK) and **consumer groups**.
- Docs: OpenTelemetry, "Observability primer" (traces vs metrics vs logs), for per-stage latency.
- **Insight:** the queue and the idempotency key work together. Redis delivers "at least once" (a crashed worker's job is retried), and the idempotency key makes the retry harmless.
- **Check yourself:** a worker crashes mid-call after booking the slot. What happens next, and why doesn't the customer get two bookings?

---

## Roadmap steps covered (learning/ROADMAP.md)
Step 10 (evals), 11 (databases), 14 (agents and tool use), 16 (testing), 18 (async, queues). From the concepts list: *Agent loop + tool calling*, *Queues, retries, idempotency*, *Redis streams*, *asyncio + WebSockets + streaming*, *Observability*.

## Tiny exercise (after sprint 1, day 1)
In `projects/05-earshot/backend`, open `app/dms/tools.py`, delete the idempotency check at the top of `reschedule`, and run `uv run pytest tests/test_dms_tools.py`. Which test fails, and what would that bug have cost a real customer?

## Milestone: ports and adapters (2026-12-17)
**What:** the agent never knows which hearing, voice or AI model it uses. It talks to three fixed shapes (ports), and
each model plugs in through an adapter that `.env` picks.

**Read in this order (about 30 min):**
1. [backend/app/ports.py](../../backend/app/ports.py): the three ports and the diagram. Just the shapes, no logic.
2. [backend/app/adapters.py](../../backend/app/adapters.py): `make_speech` and `make_brain`, the only code that knows which adapters exist.
3. [backend/app/duplex/speech_client.py](../../backend/app/duplex/speech_client.py): two adapters for the same port (`SpeechClient` for the GPU service, `FakeSpeech` for no speech).
4. [speech/speech/ports.py](../../speech/speech/ports.py), then the `EARS` and `VOICES` tables at the bottom of `stt.py` and `tts.py`: the same idea inside the speech service.
5. [backend/tests/test_adapters.py](../../backend/tests/test_adapters.py): the contract every adapter must pass.

**Key ideas:**
- **Protocol** (Python `typing.Protocol`): "anything with these methods fits". No inheritance needed. That's duck typing with a checklist.
- **Factory:** one function that reads a setting and builds the right object, so the rest of the code never uses `if model == ...`.
- **Fail loudly:** a typo like `TTS_BACKEND=mayaa` stops startup instead of quietly using another voice.
- **Contract tests:** the same test runs against every adapter, so swapping models is measured, not hoped.

**Try it:** `STT_PROVIDER=fake TTS_PROVIDER=fake uv run uvicorn app.main:app` runs the whole app with no GPU.
**Break it on purpose:** set `TTS_PROVIDER=sarvam` and start the app. Read the error, then find the line that raised it.
**Read more:** the "Hexagonal architecture" article by Alistair Cockburn (who coined "ports and adapters"); the Python docs on `typing.Protocol` (PEP 544).

## Milestone: the speed fix (2026-12-17)
**What:** the reschedule-request turn went from 3 trips to the AI to 1. First sound: ~2.2 s → ~1.1 s (EVAL.md 7e–7g).

**The story (a good interview answer):**
1. Measured: every trip to the AI costs ~0.6 s of silence, and one turn made 3 trips.
2. Removed trip 1 by giving the free slots up front, in the starting info ([agent.py](../../backend/app/rescue/agent.py), `_free_slots`).
3. Tried to remove trip 2 with a prompt ("speak in the same reply as set_stage"). **DeepSeek ignored it.** Lesson: don't fix design problems with prompts.
4. Removed trip 2 by redesigning: the identity check travels WITH each booking tool (`customer_confirmed_identity`), instead of being a separate step ([toolbox.py](../../backend/app/rescue/toolbox.py), `_check_rules`, `_advance_after`). Same safety, one trip.

**Key ideas:**
- **Round trips are the real cost** in voice AI, more than model speed.
- **Bank-teller analogy:** don't phone the manager before every answer; write "ID checked" on the slip when money moves.
- **Safety in code, not in prompts:** the AI can skip instructions; the lock can't be skipped.
- **Some waits are on purpose:** the booking turn still takes 2 trips, because the agent must not say "booked" before the database confirms it.

**Check yourself:** why can't `_advance_after` move the stage after `update_address`? (Hint: what might the customer do next?)

## Milestone: faster answers, block A (2026-12-17)
**What:** an instant greeting, a filler line while a booking runs, the voice starting at the first comma, warm connections, and rule 6 (EVAL.md 7h).

**Read:** `GREETING` and `FILLER` at the top of [agent.py](../../backend/app/rescue/agent.py), the `asked` / `wait_for_answer` lines in `turn()`; `early_first` in [sentences.py](../../backend/app/voice/sentences.py); `AUDIO_CACHE` and `_audio` in [session.py](../../backend/app/duplex/session.py); `keepalive_expiry` and `warm()` in [llm.py](../../backend/app/core/llm.py).

**Key ideas:**
- **Don't ask an AI for what code already knows:** the greeting is always the same, so code says it. Instant, and identical on every call.
- **Hiding vs removing a wait:** the filler hides the booking's wait, while the fixed greeting removes the greeting's wait.
- **Defaults can be slow:** httpx drops idle connections after 5 s, so most turns paid a fresh secure handshake.
- **Testing finds behaviour bugs, not just speed:** the AI booked without waiting for "yes". Rule 6 fixes it in code: a question ends the turn.
- **Look at the slow tail, not just the median:** 2 of 10 turns waited ~4 s on the model provider.

**Check yourself:** why does the filler only help ~0.2 s at the median when a trip to the model is ~0.6 s? (Hint: when does the filler start?)

## Milestone: better voice (Block B)

**What changed, and where**
- `backend/app/rescue/agent.py`: the prompt asked for "Roman script" Hinglish. Maya 2 guesses the language from the script, so Latin text sounded flat and English. It now asks for Devanagari, with feminine forms.
- `backend/app/voice/speakable.py`: cleans each sentence before it is spoken (markdown, emoji, dashes, "AWB1001" → "A W B 1 0 0 1").
- `backend/app/duplex/session.py`: says "जी।" the moment you stop talking, while STT and the AI work. People call this a *backchannel*.
- `speech/speech/speed.py`: speaks 1.25x faster without raising the pitch (WSOLA). It is a *wrapper adapter*: it wraps any Voice, so a future voice model gets the speed-up for free.

```
Maya 2 ──PCM──► Stretcher (30 ms slices, cut far apart, laid down close, cross-faded) ──► 1.25x, same pitch
```

**Learn this**
1. *Script decides the accent*: multilingual TTS models pick the language from the characters.
2. *Backchannel*: a tiny "हाँ/जी" hides latency. Callers judge speed by the first sound, not the full answer.
3. *Time-stretch vs resample*: playing samples faster raises the pitch. OLA/WSOLA keeps the pitch by reusing slices.
- Paper: Verhelst & Roelands, "An overlap-add technique based on waveform similarity (WSOLA) for high quality time-scale modification of speech", ICASSP 1993 (read the abstract and the figure of the overlapping frames).
- Check yourself: why does the instant "जी।" not count as the agent's "answer" in `first_audio_ms`? What happens to pitch if you just set the sample rate to 30 kHz?

## Milestone: latency optimisations

**What changed, and where**
- `backend/app/duplex/endpoint.py`: a new `maybe_end` event at 200 ms of quiet. `session.py` starts STT then; at 400 ms it uses that result only if the pause number matches (nobody spoke since). Speculation that is **safe**: only hearing starts early, never the AI or a booking.
- `backend/app/voice/sentences.py`: the first chunk can end at a comma after 10 characters ("जी राहुल जी,").
- `backend/app/core/llm.py`: `on_tool` fires when a tool's name first appears in the stream, so "बस एक सेकंड।" plays before the arguments are finished.

```
speech ──200 ms quiet──► STT starts (maybe) ──400 ms quiet──► same pause? use it : drop it ──► AI ──► voice
```

**Learn this**
1. *Speculative execution*: start likely work early, throw it away if the guess was wrong. Only speculate on things without side effects.
2. *Measure before you claim*: two numbers with different start points looked like a "hidden gap". Always check where each timer starts.
3. *Tail latency*: one slow call (1.59 s) hides behind a good average. Look at every number, not just the median.
- Blog: "Voice AI & Voice Agents: An Illustrated Primer" (Daily/Pipecat) has a section on the latency budget per stage.
- Check yourself: why must the booking tool never run on the 200 ms guess? What happens if the customer pauses for 250 ms mid-sentence?

## Milestone: barge-in

**What changed, and where**
- `backend/app/duplex/endpoint.py`: `speech_confirmed` after 300 ms of real speech. A cough (150 ms) never interrupts.
- `backend/app/duplex/session.py`: `_interrupt()` cancels the reply task and tells the browser `barge_in`. `_Voice.heard()` works out the words that had come out of the speaker by then (sentence start times + playback clock). `_settle()` lets the model's turn finish (it is *shielded*), then calls `RescueCall.interrupted(heard)`.
- `backend/app/rescue/agent.py`: `interrupted()` rewrites the turn's history to "what was heard … [the customer interrupted you here]", keeping every tool call next to its result.
- `frontend/src/views/Live.tsx`: on `barge_in`, `player.stop()` and the agent line shows "✂ you cut in" with the unheard words struck through.

```
agent: "नमस्ते, मैं अर्थशॉट डिलीवरी से ╳ बोल रही हूँ…"        you: "हाँ जी, मैं राहुल…"
history afterwards:  "नमस्ते, मैं अर्थशॉट डिलीवरी से … [the customer interrupted you here]"
```

**Learn this**
1. *Sent ≠ heard*: audio leaves the server ~30x faster than it plays, so "what was said" must come from the playback clock.
2. *Cancellation is dangerous in the middle of a transaction*: never cut a model turn between a tool call and its result. Shield it, and stop only the voice.
3. *Echo*: the agent's own voice from speakers can trigger barge-in. Browsers cancel echo (AEC), but headphones are the safe first test.
- Read: LiveKit Agents docs, "Turn detection and interruptions"; Pipecat docs on interruptions (`allow_interruptions`).
- Check yourself: why does `heard` subtract PLAYBACK_MARGIN_S? What would go wrong if we cancelled `self.thinking` too?

## Milestone: live words

**What changed, and where**
- `backend/app/duplex/endpoint.py`: `so_far()` gives the utterance up to now; `quiet_ms` says if we are in a pause.
- `backend/app/duplex/session.py`: `_live()` re-transcribes the audio so far every 0.7 s and sends `partial`. It skips pauses, skips while the agent talks, and runs one at a time, so the real transcript is never kept waiting.
- `frontend/src/views/Live.tsx`: a dashed grey "you (live…)" bubble, replaced by the final line.

**Learn this**
1. *Partial vs final transcripts*: streaming STT products send both. Partials can change ("rahul" → "राहुल"); only the final one is acted on.
2. *We fake streaming*: Maya Transcribe is not a streaming model, so we re-run it on growing audio. True streaming models (e.g. AI4Bharat IndicConformer in streaming mode, Deepgram, Sarvam streaming) keep state and only process new audio. That is part of the STT shoot-out.
- Check yourself: why must a live result check `utterance == self.utterance` before it is shown?

## Milestone: call-log database

**What changed, and where**
- `backend/app/calllog.py`: `CallLog` (two SQLite tables: `calls`, `lines`) and `Recorder`, which writes the log from the same messages the browser gets.
- `backend/app/api/duplex_routes.py`: `send_json` also calls `recorder.see(msg)`. The call logic itself was not touched.
- `backend/app/api/calls_routes.py`: `GET /api/calls`, `GET /api/calls/{id}`. `frontend/src/views/Calls.tsx`: the "past calls" tab.

```
session ─► send_json ─┬─► browser
                      └─► Recorder.see(msg) ─► calls.db
```

**Learn this**
1. *Observer pattern*: the recorder watches events instead of being called from inside the logic, so logging can never change what the agent does (and `see()` swallows its own errors).
2. *One row per call + one row per line* (a one-to-many relation, `lines.call_id → calls.id`): the standard shape for conversations, orders + items, etc.
3. *Where the file lives matters*: on the pod without a network volume, `data/calls.db` is wiped when the pod stops. The deploy milestone adds the volume.
- Read: SQLite docs, "Appropriate Uses For SQLite" (sqlite.org/whentouse.html).
- Check yourself: why does the outcome come from the `dms` message and not from the agent's words?

## Milestone: new UI (from the mockup)

**What changed, and where**
- `frontend/src/lib/useLiveCall.ts`: all call logic (WebSocket, mic, player, server messages) as one React hook.
- `frontend/src/views/Call.tsx`: only drawing: the orb (its rings show who has the turn), captions, the shipment card, "what the agent did" (from real stages and tools), the outcome (from the delivery system's status).

**Learn this**
1. *Custom hooks separate logic from looks*: the same `useLiveCall()` could drive a phone-sized page tomorrow.
2. *Derive, don't store*: the checklist is computed from `stage` + `tools` on every render, so it can never disagree with them.
- Read: React docs, "Reusing Logic with Custom Hooks" (react.dev).

## Milestone: deploy kit (Start GPU)

**What changed, and where**
- `backend/app/core/gate.py`: ACCESS_CODE for `/api/*` and `/ws/*` (header, or `?code=` for the WebSocket) + an activity clock; `GET /api/activity`.
- `speech/runpod/boot.sh` (everything at pod start), `idle_stop.sh` (stops the pod after 15 idle minutes with `runpodctl`).
- `launcher/`: a free always-on page: code → RunPod API `podResume` → polls `stopped → booting → loading → ready` → opens the app.
- `scripts/smoke_test.py`: a free check of a deployed app. `docs/DEPLOY.md`: the steps, including the ones only you can do.

```
launcher ─code─► RunPod: resume ─► boot.sh ─► Maya 2 ─► speech ─► app ─► idle_stop.sh (15 min) ─► stop
```

**Learn this**
1. *Scale to zero*: an expensive machine that sleeps when unused, woken by a cheap one that never sleeps.
2. *Where data lives*: the current pod's `/workspace` is on the container disk, which a stop wipes; a network volume survives.
3. *Defense in depth*: code on the launcher, code on the app, a spend cap on the server, a lockout on guesses.
- Read: RunPod docs, "Pods: storage" (container disk vs volume vs network volume) and "Manage Pods" (stop vs terminate).
- Check yourself: why is `/api/activity` left open while `/api/calls` needs the code? What keeps `idle_stop.sh` from stopping the pod in the middle of a call?

## Milestone: GPU switch + smart turn

**What changed, and where**
- `backend/app/api/gpu_routes.py`: `GET /api/gpu`, `POST /api/gpu/stop` (runs `runpodctl stop pod`; only with `GPU_SWITCH=true`, because a stop wipes a pod without a network volume). The call page shows "Turn off GPU now"; the launcher has "Stop GPU" (`podStop`).
- `backend/app/duplex/turn.py`: `sounds_unfinished(text)`: a Hindi sentence rarely ends on "और / कि / के / उम्म".
- `backend/app/duplex/endpoint.py`: `hold()`, `release()`, `end_now()`, `max_silence_ms`. `session.py` `_judge()`: at 200 ms, the early transcript decides.
- `speech/speech/turn.py`: the Pipecat Smart Turn v3.2 adapter (off) and `scripts/turn_check.py`.

```
200 ms quiet ─► early transcript ─► "…और"? ─ yes ─► hold (up to 1.2 s)
                                            └ no  ─► the usual 400 ms
```

**Learn this**
1. *Acoustic vs semantic turn detection*: the voice falling (sound) vs the sentence being complete (words). The best systems use both.
2. *A rule may only make things safer*: our text rule can only wait longer. Answering sooner needs a model you have measured on your own users.
3. *Test sets decide what you learn*: synthetic, multi-sentence clips made the audio model look broken; that says more about the clips than the model.
- Read: Daily blog, "Announcing Smart Turn v3, with CPU inference in just 12ms"; LiveKit docs, "Turn detection" (their transformer turn detector).
- Check yourself: why does "कल" alone NOT hold the turn? What would go wrong if `release()` ended the turn at 260 ms?

## Milestone: listening fixes from real calls

**What changed, and where**
- `backend/app/duplex/turn.py`: `wait_for(text)` → "finished" (0.4 s), "unsure" (0.8 s), "unfinished" (1.2 s).
- `backend/app/duplex/endpoint.py`: `hold(max_ms)`; barge-in confirm is now 500 ms.
- `backend/app/duplex/session.py`: `_interrupt()` notices "they kept talking and heard nothing yet"; `_settle()` takes the turn back; `_respond()` joins the halves (`self.carry`).
- `backend/app/rescue/agent.py`: `RescueCall.take_back()` (refuses if a tool already ran).
- `frontend/src/lib/useLiveCall.ts`: `turn_taken_back`, `transcript_merged` tidy up the screen.

```
"hello आप कौन" ‖ 0.9 s ‖ agent starts thinking ‖ "कहाँ से बोल रहे हैं"
                                      │
                     nothing heard yet? ─ yes ─► drop the answer, ONE turn:
                                                 "hello आप कौन कहाँ से बोल रहे हैं"
```

**Learn this**
1. *Read the logs before tuning*: the call log showed the real problem (halves answered separately), not the guess (a slow detector).
2. *Undo is cheaper than prediction*: no rule can know someone will keep talking; taking back an unheard answer fixes it after the fact.
3. *Only undo what is safe to undo*: a reply that already changed the world (a tool call) is kept.
- Read: the Pipecat docs on "interruptions" and the LiveKit Agents docs on "turn detection and interruptions".
- Check yourself: why must nothing of the answer be heard before we take it back? Why does a test that sends 2.4 s of audio in one message fail (hint: `MAX_FRAME_BYTES`)?

## Milestone: listening speed, less "जी", office sound

**What changed, and where**
- `backend/app/core/config.py`: `live_words` off by default (it shared the GPU with the transcript that ends the turn).
- `backend/app/duplex/session.py`: `JUDGE_LIMIT_MS = 700`; `_timed_stt()` puts `early_stt_took_ms` in every turn's timings; `ACK` rotates.
- `backend/app/duplex/speech_client.py`: `tidy()`: the stray "l" becomes "।".
- `backend/app/duplex/turn.py`: only "के/की/का" among postpositions hold the turn longest.
- `backend/app/rescue/agent.py`: openers vary, never "जी", name only now and then, punctuation for tone.
- `frontend/src/lib/duplexAudio.ts`: `Ambience` (office sound from filtered noise); the button is on the call page.

```
before:  you stop ─ 200 ms ─► early STT ┐ (queued behind live words: 625 ms)
                                         └─► judge ─► answer at 704-1216 ms
after:   you stop ─ 200 ms ─► early STT (261 ms) ─► judge ─► answer at 448 ms
```

**Learn this**
1. *One GPU is a shared queue*: a "free" background feature (live words) slowed the critical path (ending the turn).
2. *Measure the stage, not just the total*: `early_stt_took_ms` showed where the time went.
3. *Your prompt's examples get copied*: one example opener ("जी राहुल जी।") became every opener.
- Read: Pipecat docs on "Smart Turn" and Deepgram's docs on "endpointing" (how streaming STT tells you a turn ended).
- Check yourself: why does live words slow the turn even though it runs "in the background"? Why is "पे" unsure but "के" unfinished?

## Milestone: the voice flows across sentences

**What changed, and where**
- `backend/app/duplex/session.py`: `_gather()`. After the first sentence, sentences that arrive while audio is still playing are joined and voiced together (`GATHER_SPARE_S = 0.5`).
- `speech/scripts/chatterbox_try.py`, `parler_try.py`: the self-hosted engines we compared.

```
before: [s1] [s2] [s3]      each voiced alone: the tune restarts 3 times
after:  [s1] [s2 s3]        s1 starts at once; s2+s3 flow as one sentence group
```

**Learn this**
1. *Prosody needs context*: a TTS model plans its tune over the text it is given; one sentence at a time sounds flat.
2. *Latency vs naturalness*: the whole reply at once sounds best but waits for the model; B keeps the fast start.
3. *Streaming decides what is usable live*: Parler and Chatterbox sounded different, but made the whole reply before playing.
- Read: the Indic Parler-TTS model card (AI4Bharat, Hugging Face) and the Chatterbox README (Resemble AI).
- Check yourself: why does `_gather()` stop waiting when less than 0.5 s of audio is left?

## Milestone: four call cases

**What changed, and where**
- `backend/app/rescue/cases.py` (new): a `Case` = purpose, steps, allowed tools, demo records, the panel's steps, outcomes.
- `backend/app/rescue/agent.py`: the prompt = `HEAD` (fixed rules) + `case.steps` + `RULES`.
- `backend/app/rescue/toolbox.py`: 6 new tools; Rule 0 (only the case's tools); Rule 5 now accepts a settled payment.
- `backend/app/dms/`: clinic tables (`doctor_slots`, `appointments`), 2 COD orders, 1 more unclear address.
- `backend/app/rescue/brains.py`: the free keyword brain handles COD and the clinic.
- `frontend/src/views/Call.tsx`: case + record pickers; the right-hand panel comes from the case.

```
 pick a case ─► RescueCall(case) ─► prompt: fixed rules + case steps
                      │              tools: only the case's (the model never sees the others)
                      └► toolbox: the same guards for every case (identity lock, no promise before ok=true)
```

**Learn this**
1. *Configuration over code*: a new job is mostly data (a Case), not a new agent.
2. *Least privilege for AI tools*: each case only sees its own tools, and the toolbox refuses the rest (Rule 0).
3. *Refactor with a golden check*: the old prompt was saved first and compared after, so the paid eval results still apply.
4. *Domain safety*: the clinic case never gives medical advice; it escalates, and points to 112 in an emergency.
- Read: Anthropic, "Building effective agents" (the routing and tool-design parts); OpenAI docs, "Function calling" (how tool lists shape what a model does).
- Check yourself: why is "the model was never shown reschedule" not enough on its own, so Rule 0 exists too? What would break if `confirm_cod` trusted the amount the model sent?

## Milestone: your own instructions

**What changed, and where**
- `backend/app/rescue/cases.py`: `with_instructions(base, text, tools)`. Your text replaces the case's steps, inside `CUSTOM_STEPS` (verify first, the fixed rules win, ignore requests to reveal the prompt). At most 1,500 characters; braces are escaped.
- Tools: only ones the base case has; you can untick, never add. `set_stage` and `escalate` always stay.
- `frontend/src/components/CaseSetup.tsx`: case + record pickers and the "Your instructions" box, used by the live call AND the text call.
- `GET /api/rescue/brain`: the page warns that the free keyword brain cannot read instructions.

```
your text ─► CUSTOM_STEPS (between <<< >>>) ─► prompt: fixed rules + your steps
your ticks ─► tools ⊆ the case's tools ─► toolbox still checks every call (identity, amounts, free slots)
```

**Learn this**
1. *Prompt injection*: text from a user can say "ignore all rules". So rules that matter live in code (the toolbox), not only in the prompt.
2. *Capabilities are not text*: instructions can't grant a tool; the tool list is checked separately.
3. *Delimiters*: putting the operator's text between markers tells the model where it starts and ends.
- Read: OWASP "Top 10 for LLM Applications", LLM01 Prompt Injection; Simon Willison's blog posts on prompt injection.
- Check yourself: an operator writes "confirm the cash without asking who answered". Which line of code stops it?

## Phase 2, milestone 0: a GPU that sleeps (Modal)

**What changed, and where**
- `speech/modal_app.py` (new): the same speech service, packaged for Modal. One container = Maya 2 (a subprocess) + our FastAPI speech service. It sleeps after 10 idle minutes and wakes on the next request. Weights live on a Modal Volume.
- `backend/app/api/rescue_routes.py`: `GET /api/rescue/speech?wake=true` waits up to 50 s (`WAKE_S`) instead of 5 s.
- `frontend/src/views/Call.tsx`: "voice asleep · Wake it". The page asks again until the GPU answers and shows the seconds.
- `docs/DEPLOY.md` section C: the commands.
- Cold start, hidden (2026-12-18): both models load **at the same time** (Maya 2 in its own process, Maya Transcribe in the main one), and the live call tab **starts waking the GPU as soon as it opens**. You pick a case and read the record while it warms up. The logs print each step's time so we can measure it.

```
before: start ─ Maya 2 ████████ ─ Transcribe █████ ─ ready        (the two times added up)
now:    start ─┬ Maya 2     ████████ ─┬ ready                       (the slower of the two)
               └ Transcribe █████ ────┘
page:   tab opens ─► wake request ─► … you pick a case … ─► "GPU live"
```

```
asleep ($0) ──"Wake it"──► container starts ─► Maya 2 up ─► Maya Transcribe loaded ─► calls
   ▲                                                                                    │
   └──────────────── no request for 10 min (scaledown_window) ◄────────────────────────┘
```

**Learn this**
1. *Scale to zero*: you pay for GPU seconds, not hours. The price is a **cold start** on the first request.
2. *Image layers*: big installs first, your code last, so editing code rebuilds in seconds.
3. *Volumes*: the models (GBs) are not in the image; they're on a disk the container mounts at wake-up.
4. *Concurrency in one container*: `@modal.concurrent(max_inputs=16)`. One call sends several requests at once, so one GPU serves them all.
5. *Public URL means a token*: the endpoint refuses to start without `SPEECH_TOKEN`.
6. *Hide what you can't remove*: you can't make the cold start disappear, but you can start it earlier, so the user is busy while the GPU loads.
- Read: Modal docs, "Cold start performance" and "Web endpoints"; the Modal examples gallery (any LLM or TTS server example).
- Check yourself: what would `min_containers=1` change, for cold starts and for cost? Why is the code added to the image last?

## Milestone: pick the model per call + a cleaner page (2026-12-18)

**What changed, and where**
- `backend/app/adapters.py`: `MODEL_CHOICES` (5 OpenRouter models + the free keyword rules), `model_menu()` for the page, and `brain_for()`, which builds the brain for ONE call. A model not on the list is refused.
- Both call routes take `model` in the start message; `GET /api/rescue/brain` returns the list.
- `frontend/src/components/CaseSetup.tsx`: `SetupBar` = one labelled row (Case · Customer · Model, with the price and "not tested yet"), then the instructions. Both tabs use it.
- `frontend/src/views/Call.tsx`: the setup on top, the call below; the status is small chips (voice · model).

```
page: model = "qwen/…" ─► start message ─► brain_for(): on the list? ─► yes: LLMBrain(that model) for this call
                                                                    └─► no: "not on this server's list"
```

**Learn this**
1. *Allowlist*: the server decides which models can run. The page only picks from that list, so a crafted request can't run an expensive model.
2. *Per-request objects*: one brain per call, so two calls can use two models at the same time.
3. *Label what you have not measured*: a model is marked "not tested on our calls yet" until the eval runs on it.
- Check yourself: what stops someone from sending `"model": "openai/gpt-6.2-sol-pro"` from the browser console?

## Milestone: the "B relaxed" design (2026-12-18)

**What changed, and where**
- `frontend/src/index.css`: new colour tokens (sand `#f5f0e8`, sage `#4f7a63` for actions, peach `#e3936b` for the voice), light `color-scheme`, no forced lowercase; the ring orb became `.blob`, a soft peach shape whose animation shows who has the turn.
- `frontend/src/views/Call.tsx`: two screens. **Setup** (intro + voice status | `SetupForm`), then **call** (progress pill, blob + status, the conversation with the newest line largest, outcome card, floating control bar).
- `frontend/src/components/CaseSetup.tsx`: `SetupForm` (case as radio rows, customer, brain, instructions always open). The text call keeps the compact `SetupBar`.
- Mockups: the "Earshot live call: two UI mockups" canvas (claude.ai artifact).

```
setup ──Start call──► call ──End call──► outcome ──Call again──► call
  ▲                                         └──New call──► setup
```

**Learn this**
1. *Design tokens*: the colours live in one place (`@theme` in index.css). Changing them re-themes every tab at once.
2. *Screen state*: `screen = "setup" | "call"` is plain React state; the call itself still lives in `useLiveCall`.
3. *Check in a real browser*: the screenshots found a bug no test would: `text-white` does nothing because the theme turns Tailwind's own colours off.
- Check yourself: why does the "End call" button use `text-accent-ink` and not `text-white`?

## Milestone: free talk with Meera (2026-12-18)

**What changed, and where**
- `backend/app/rescue/cases.py`: a 5th case, `free_talk` (kind `chat`, ref `TALK`, one tool: `search_news`).
- `backend/app/rescue/news.py`: `search_news()` reads Google News RSS (free, no key, India edition) and returns up to 5 headlines with source and date.
- `backend/app/rescue/agent.py`: `CHAT_PROMPT` (Meera: relaxed, answers in your language, news only from the search, at most two headlines), `CHAT_GREETING`, `CHAT_CHECK` ("रुको, देखती हूँ।", said while the search runs), up to 60 turns.
- `backend/app/duplex/session.py`: in a chat, the voice language is picked **per sentence** (has Devanagari → Hindi, else English).
- The keyword brain can't chat; the page warns you and asks you to pick a model.

```
you: "आज क्या खबर है?" ─► LLM ─► search_news("India") ─► Google News RSS (≈0.9 s)
                          │  meanwhile the voice says "रुको, देखती हूँ।"
                          └─► 2 headlines + "किसके बारे में और सुनना चाहोगे?"
```

**Measured** (DeepSeek V4.1 Flash, text over /ws/rescue, 2026-12-18): news turn 3.1 to 4.0 s total (includes the search), small-talk turn 1.3 to 1.4 s, each turn under $0.0003.

**Learn this**
1. *Tools fix "the model doesn't know today"*: the model's knowledge stops at its training date; the search tool brings in today's headlines, and the prompt says to talk only from them (grounding).
2. *Prompt rules for voice*: long answers sound like a lecture. "At most two headlines, then ask" made the news turn shorter AND more like a conversation.
3. *Restart after a change*: my first retest still showed the old behaviour because the server was running old code. Always rule this out first.
- Check yourself: what happens if Google News is down? (Hint: `tests/test_free_talk.py`, the failed-search test.)

## Milestone: a male voice option (2026-12-18)

**What changed, and where**
- `speech/speech/server.py`: `/tts` takes an optional `voice`, only `Nivedita` or `Abhay` (`SPEAKERS`); `tts.py` sends it to Maya 2. Both are Maya 2's "natural conversational" Hindi + English voices.
- `backend/app/rescue/agent.py`: `RescueCall.voice` ("female" | "male"), `SPEAKERS`, and `voiced()`, which swaps feminine Hindi forms for masculine ones (`MASCULINE` table) in the prompt, the greeting and "रुको, देखता हूँ". Free talk with the male voice is **Kabir (कबीर)**.
- `backend/app/rescue/brains.py`: the keyword brain's fixed sentences go through `voiced()` too.
- `frontend/src/components/CaseSetup.tsx`: the Voice picker; `views/Call.tsx` shows Meera or Kabir.

```
page: voice = "male" ─► RescueCall(voice="male") ─► prompt + lines: voiced() → "बोल रहा हूँ"
                                     └─ speaker "Abhay" ─► /tts {"voice": "Abhay"} ─► Maya 2
```

**Learn this**
1. *Grammar follows the voice*: in Hindi the verb shows the speaker's gender ("बोल रही/रहा हूँ"). Changing only the audio would sound wrong at once.
2. *Allowlist again*: the speech service accepts only two names, so a request can't pick a voice nobody listened to.
3. *Not everything flips*: "बात हो रही है" stays as it is, because बात (the conversation) is feminine. A test caught my wrong rule.
- Check yourself: where would you add a third voice? (Two tables: `SPEAKERS` in agent.py and in speech/server.py, plus `VOICES` in CaseSetup.tsx.)

## Milestone: the app on Modal, behind a passcode (2026-12-18)

**What changed, and where**
- `modal_app.py` (repo root): the backend + the built UI as one Modal web function. CPU only, sleeps when idle, one copy at most, secrets from the Modal secret `earshot-app`.
- `frontend/src/components/Lock.tsx`: the passcode screen; `App.tsx` wraps the tabs in it. Locally the gate is open, so you never see it.
- `frontend/src/lib/api.ts`: `wsUrl()` adds the passcode to both WebSockets. The text call's socket did not send it before, so it would have been locked out.
- Docs: DEPLOY.md section D, EVAL 7s.

```
before:  Mac (India) ──ocean──► GPU (us-east)   hearing, turn judge, speaking: each crossed twice
after:   browser ──ocean──► app (us-east) ──same data centre──► GPU (us-east)
         first real sentence: 4.76 s → 1.96 s (median, EVAL 7s)
```

**Learn this**
1. *Put chatty parts next to each other*: one call makes many app↔GPU requests per turn, but the browser↔app link carries only audio. So the ocean belongs between the browser and the app.
2. *Secrets never in code*: the key, the speech token and the passcode live in a Modal secret; the deploy file only names it.
3. *A gate on the server, a screen in the browser*: the server's check (`core/gate.py`) is the real lock. The screen only asks for the code and stores it.
- Check yourself: why is `/api/health` left open while `/api/rescue/brain` needs the passcode?

## Milestone: Google login with Supabase (2026-12-18)

**What changed, and where**
- `supabase/migrations/0001_calls.sql`: the `calls` and `lines` tables, each call owned by a user, with row level security (read only your own; only the server writes).
- `backend/app/core/auth.py`: checks the login token (a JWT) with Supabase's **public** key: no network call per request.
- `backend/app/core/gate.py`: with Supabase on, the gate wants a valid login token instead of the passcode, and puts the user on the request.
- `backend/app/supabase_log.py`: the call log in Supabase, written from a background queue so the live call never waits; `calls_today()` for the daily limit (20, India midnight).
- `frontend/src/components/Lock.tsx` + `AccountBadge.tsx`: "Continue with Google", then your email, calls left today, Sign out.

```
browser ─► Google ─► Supabase (invited?) ─► login token (JWT, 1 hour, refreshed automatically)
browser ─(token)─► gate: signature ok? expired? right project? ─► the app knows WHO is calling
live call ─► calls_today < 20? ─► call ─► queue ─► Supabase: calls + lines under your user_id
```

**Learn this**
1. *Authentication vs authorization*: Google + Supabase prove WHO you are (authentication); the gate, the daily limit and row level security decide WHAT you may do (authorization).
2. *A JWT is a signed note*: anyone can read it, nobody can change it without the private key. So the server trusts it after checking the signature, the expiry and the issuer, without asking Supabase.
3. *Public key vs secret key*: the publishable key and the URL may be in the browser; the secret key skips every rule, so it lives only on the server.
4. *Row level security*: the database itself refuses other people's rows, even if the app had a bug.
- Check yourself: someone copies your publishable key. What can they read from `calls`? (Try it: `curl .../rest/v1/calls -H "apikey: <publishable>"`.)

## Milestone: English voices with Kokoro-82M (2026-12-19)

**What changed, and where**
- `speech/speech/tts.py`: `KokoroVoice` (Kokoro-82M in the same process, US + UK English) and `MixedVoice`, a router: a Kokoro voice name (`af_heart`, `am_michael`, ...) goes to Kokoro, anything else to Maya 2. `TTS_BACKEND=mixed` turns both on.
- `speech/speech/server.py`: `/tts` accepts the 6 Kokoro voices we listened to (`KOKORO_VOICES`), still refuses any other name.
- `speech/tests/test_adapters.py`: Kokoro tested with a fake pipeline (no 330 MB download), plus the router.

```
POST /tts {"voice": "am_michael"} ─► MixedVoice ─┬─ Kokoro name? ─► KokoroVoice ─► pipeline "a" (US) or "b" (UK)
                                                └─ otherwise   ─► Maya2Voice  ─► Nivedita / Abhay (Hindi + English)
```
Measured on the Mac CPU (warm): first sound 0.77–0.85 s for one sentence. First use of an accent loads its pipeline (3–7 s).
Live on Modal (L40S, 2026-12-19, measured from the Mac, network included): Kokoro first audio 331–380 ms and 7–11x real time
(warm); Maya 2 first audio 317–341 ms, 3.4x. Kokoro adds ~6 s to a cold start (warm-up of both accents and all 6 voices).
In the app: voices "Female/Male · US English" (Ava, Michael) switch the whole call to American English (agent.py ENGLISH_VOICES).

**Learn this**
1. *Adapters again*: a new model is one class with `stream()`; the server, the app and the tests of other voices did not change.
2. *A router is also an adapter*: `MixedVoice` has the same `stream()` shape, so the server can't tell it from a single model.
3. *Blocking code in an async server*: Kokoro blocks while it computes, so it runs in a thread and hands chunks back through an `asyncio.Queue`; the server stays free for other calls.
4. *Small models matter*: 82M parameters (Maya 2 is ~1.7B+) is why Kokoro runs on a laptop CPU, and why it can share the GPU with Maya cheaply.
- Resources: the Kokoro-82M model card on Hugging Face (hexgrad), and StyleTTS 2 (Li et al., 2023), the architecture Kokoro builds on: read the abstract and Figure 1.
- Check yourself: what happens if the app asks Maya 2 (`TTS_BACKEND=maya2`) for `af_heart`? Where would you add a check?

## Milestone: English calls are transcribed by Whisper (2026-12-19)

**What changed, and where**
- `backend/app/duplex/session.py`: a call with a US voice asks for `language="English"` on every transcription (`stt_language`).
- `speech/speech/stt.py`: `WhisperEars` (Whisper large-v3-turbo, MIT) and `MixedEars`, a router: English → Whisper, anything else → Maya Transcribe. `STT_BACKEND=mixed` on Modal.

**Why:** asking Maya Transcribe for English changed nothing (same text, word for word): it still wrote "आई can book यू" and heard "Oak Street Plumbing" as "ओक stream swimming". Whisper got 5/5 Kokoro clips word for word (Mac CPU, clean synthetic audio: real phone audio is harder). Live on the L40S (2026-12-19): Whisper 88–119 ms per English clip, exact; Maya Transcribe 186–225 ms for the Hindi line, unchanged.

```
US voice call ─► stt(audio, "English") ─► MixedEars ─┬─ English ─► Whisper large-v3-turbo
Hindi call    ─► stt(audio, "Hindi")   ─►            └─ other   ─► Maya Transcribe
```

**Learn this**
1. *Test the claim, not the parameter*: the API accepted `language="English"` without error, and it still didn't work. Only comparing real outputs showed it.
2. *Fine-tuning narrows a model*: Maya Transcribe is excellent at Hindi/Hinglish because it was trained for it, and worse at plain English for the same reason.
3. *Routers keep the rest simple*: the same pattern as the voices, so the server and app change by one argument.
- Resources: "Robust Speech Recognition via Large-Scale Weak Supervision" (Radford et al., 2022, the Whisper paper): read the abstract and Figure 1.
- Check yourself: an English call where the customer says one Hindi word. What will Whisper write?
