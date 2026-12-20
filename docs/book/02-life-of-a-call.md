← [Chapter 1: What and why](01-what-and-why.md) · [Contents](README.md) · Next → [Chapter 3: Startup and wiring](03-startup-and-wiring.md)

# Chapter 2: Life of one call

> **In one sentence:** we follow one customer sentence, "हाँ, कल शाम को भेज दीजिए" (yes, send it tomorrow evening), from the microphone to the agent's spoken answer, through every file it touches.

This chapter is the **spine of the book**. Every later chapter zooms into one step of this trace. When you get lost later, come back here.

## 2.1 The whole trip on one page

```
 BROWSER                         APP SERVER (backend/app)                                   SPEECH GPU      LLM
 ───────                         ────────────────────────                                   ──────────      ───
 ① click "Call" ──── WS open ──► ② duplex_routes.py: {"type":"start"} → build call + session
                                    └─► ③ greeting (fixed text, no model) ──────── /tts ──────►  voice
 ◄═══════════ audio ═══════════════════════════════════════════════════════════════════════════
 ④ mic frames (every ~40 ms) ══► session.on_audio ─► endpointer
                                    200 ms quiet: start STT early ────────────── /stt ──────►
                                    400 ms quiet: turn is over ─► ⑤ _ended ─► _respond
                                    ⑥ HEAR:  say "जी।" (cached) + get transcript ◄─────────────
                                    ⑦ THINK: call.turn(text) ────────────────────────────────────────► stream
                                             words ─► sentence splitter ─► queue
                                    ⑧ SPEAK: speaker task: sentence ─────────── /tts ──────►  voice
 ◄═══════════ audio chunks ════════ send_bytes
 ⑨ player plays them             ⑩ turn_timings, wait for playback, back to "listening"
```

Keep this open. We go step by step.

## ① The browser opens the line

When you press **Call**, the React hook `useLiveCall` opens a WebSocket and starts the mic. A WebSocket is one connection that stays open, so both sides can send at any time.

[frontend/src/lib/useLiveCall.ts:146-163](../../frontend/src/lib/useLiveCall.ts#L146-L163)
```ts
player.current = new Player();
await player.current.resume();
const sock = new WebSocket(wsUrl("/ws/duplex"));
sock.binaryType = "arraybuffer";
sock.onmessage = onMessage;
// ... wait for the socket to open ...
mic.current = new MicStreamer();
await mic.current.start((pcm) => sock.readyState === WebSocket.OPEN && sock.send(pcm)); // nonstop
sock.send(JSON.stringify({ type: "start", ...start }));
```

Notice two kinds of messages on the same socket:
- **binary** = raw audio (the mic going out, the agent's voice coming in)
- **text** = JSON events (`start`, `state`, `transcript`, `agent`, …)

The mic sends audio **nonstop**, even while the agent talks. That's what makes interrupting possible ([Chapter 11](11-barge-in.md)). The browser records at 44.1 or 48 kHz, so `MicStreamer` downsamples to **16 kHz, 16-bit mono** ([duplexAudio.ts:22](../../frontend/src/lib/duplexAudio.ts#L22)), the format speech models expect. → Details in [Chapter 13](13-frontend.md).

## ② The server builds the call

The whole protocol is written at the top of [backend/app/api/duplex_routes.py:1-12](../../backend/app/api/duplex_routes.py#L1-L12). Read it once: it's the contract between browser and server.

The route loops over incoming messages. Audio goes straight to the session. A `start` message builds a new call:

[backend/app/api/duplex_routes.py:56-63](../../backend/app/api/duplex_routes.py#L56-L63)
```python
while True:
    msg = await ws.receive()
    if msg["type"] == "websocket.disconnect":
        break
    if msg.get("bytes") is not None:
        if session is None or len(msg["bytes"]) > MAX_FRAME_BYTES:
            continue  # audio before "start", or an oversized frame: drop it
        await session.on_audio(msg["bytes"])
        continue
```

On `start` ([lines 70-134](../../backend/app/api/duplex_routes.py#L70-L134)) it puts together four things:

```
 case     = which situation (failed delivery, COD, clinic…)     case_for(...)            → Chapter 6
 brain    = which model thinks (LLM or free keyword rules)      brain_for(...)           → Chapter 3
 call     = the agent for this conversation                     RescueCall(...)          → Chapter 6
 session  = the live-audio machine around the agent             DuplexSession(...)       → Chapter 10
```

It also checks the **daily call limit** for the signed-in user ([line 96](../../backend/app/api/duplex_routes.py#L96)), starts a **call log** row ([line 112](../../backend/app/api/duplex_routes.py#L112)) and a `Recorder` that saves every message ([line 121](../../backend/app/api/duplex_routes.py#L121)). → [Chapter 14](14-users-data-handoff.md).

One small line that matters, [line 39](../../backend/app/api/duplex_routes.py#L39):
```python
lock = asyncio.Lock()  # listening and responding both send; one message at a time on the wire
```
Two parts of the session send at the same time (listening events and the agent's voice). The lock makes sure two messages never get mixed on the socket.

## ③ The agent speaks first

On a phone call the caller expects to hear a greeting. `session.start()` kicks off the first reply with **no customer audio**:

[backend/app/duplex/session.py:134-140](../../backend/app/duplex/session.py#L134-L140)
```python
async def start(self) -> None:
    warm = getattr(self.call.brain, "warm", None)
    if warm is not None:
        asyncio.create_task(warm())  # TCP + TLS to the model provider now, not on the customer's first turn
    await self.set_state("thinking")
    self.reply = asyncio.create_task(self._respond(None, time.perf_counter()))
```

Two tricks hide here:
- `warm()` opens the connection to the LLM **now**, during the greeting, so the first real question doesn't pay for the handshake. → [Chapter 5](05-talking-to-the-llm.md)
- The greeting is a **fixed text**: no model call at all ([rescue/agent.py:524-542](../../backend/app/rescue/agent.py#L524-L542)). It's fast and predictable, and it always says who's calling.

## ④ Listening: every 40 ms of audio

Each mic chunk arrives at `on_audio`. The **endpointer** looks at the audio and returns *events*:

[backend/app/duplex/session.py:144-167](../../backend/app/duplex/session.py#L144-L167)
```python
async def on_audio(self, pcm: bytes) -> None:
    if len(pcm) % 2:
        pcm = pcm[:-1]  # 16-bit samples are 2 bytes; never split one
    for ev in self.endpointer.feed(pcm):
        if ev.kind == "maybe_end":        # 200 ms quiet: start transcribing now, decide at 400 ms
            ...  self.early = (ev.pause, asyncio.create_task(self._timed_stt(ev.audio)))
            continue
        if ev.kind == "speech_confirmed": # 300 ms of real speech
            if self.barge_in and self.responding and not self.call.done:
                await self._interrupt()   # the caller talks over the agent → Chapter 11
            continue
        if ev.kind == "speech_start":
            await self.send_json({"type": "user_speech_start", ...})
            continue
        await self._ended(ev)             # "speech_end": the turn is over
```

The four events, on a timeline:

```
 audio:   ....▁▃▇▇▅▇▆▇▅▃▁..........................
          speech_start   │        ▲ 200 ms quiet: "maybe_end" → STT starts EARLY (in the background)
             │ +300 ms: "speech_confirmed" (only matters if the agent is talking: barge-in)
                                  ▲ 400 ms quiet: "speech_end" → answer now
```

The trick: STT starts at **200 ms**, but the turn only ends at **400 ms**. If the caller stays quiet, the transcript is often **already done** when we decide. If they speak again, the early transcript is thrown away (`_drop_early`). → [Chapter 9](09-listening.md)

## ⑤ The turn is over: start a reply

[backend/app/duplex/session.py:188-203](../../backend/app/duplex/session.py#L188-L203)
```python
async def _ended(self, ev: Event) -> None:
    self._stop_live()
    if not ev.audio:
        await self.send_json({"type": "user_speech_end", "ignored": "too short"})
        return
    if self.responding or self.call.done:
        await self.send_json({"type": "user_speech_end", "ignored": "agent was busy"})
        return
    ...
    early = ...  # reuse the transcript that started at 200 ms, if it's for this same pause
    self.reply = asyncio.create_task(self._respond(ev.audio, time.perf_counter(), early, ev.quiet_ms))
```

Note `time.perf_counter()` here. This moment is called **`heard_at`**: "the server decided the caller had finished". All reply timings are measured **from this point**. Remember it for 2.4.

The reply runs as a separate **asyncio task** (`self.reply`). Listening keeps running at the same time. That's the "duplex" in the name: hear and speak at once. → [Chapter 10](10-duplex-session.md)

## ⑥ Hear: acknowledgement + transcript

[backend/app/duplex/session.py:253-265](../../backend/app/duplex/session.py#L253-L265)
```python
if audio is not None and self.ack:
    ack = self.ack_task = asyncio.create_task(self._say_ack(heard_at, timings))  # plays while we hear and think
if audio is not None:
    await self.set_state("hearing")
    stt = await early_stt if early_stt else await self.speech.stt(audio, self.stt_language)
    ...
    text = (stt.get("text") or "").strip()
    timings["stt_ms"] = ms_since(heard_at)
    await self.send_json({"type": "transcript", "text": text, "model_ms": stt.get("ms")})
```

- `_say_ack` plays "जी।" / "अच्छा।" / "Okay." **immediately**, from a memory cache (about 3 ms to fetch). The caller knows they were heard while the real work continues. It hides the wait; it doesn't remove it.
- `self.speech.stt(...)` calls the GPU's `/stt` ([speech_client.py:44-54](../../backend/app/duplex/speech_client.py#L44-L54)). `stt_language` is `"English"` for US voices (Whisper) and `"Hindi"` otherwise (Maya Transcribe). → [Chapter 12](12-speech-server.md)

## ⑦ Think: the agent writes, the splitter cuts

This is the most important block in the whole project:

[backend/app/duplex/session.py:277-301](../../backend/app/duplex/session.py#L277-L301)
```python
splitter, queue = SentenceSplitter(early_first=True), asyncio.Queue[str | None]()

def emit(sentences: list[str]) -> None:
    for sentence in sentences:
        timings.setdefault("first_sentence_ms", ms_since(t0))
        queue.put_nowait(sentence)

async def on_say(piece: str) -> None:
    emit(splitter.feed(piece))          # every new piece of the LLM's text goes through the splitter

speaker = asyncio.create_task(self._speak(queue, voice, heard_at, timings, ack))
try:
    self.thinking = asyncio.create_task(self.call.turn(text, on_say))
    turn = await asyncio.shield(self.thinking)
    emit(splitter.flush())
...
finally:
    queue.put_nowait(None)  # "no more sentences"
```

Read it as a pipeline with three workers running **at the same time**:

```
 call.turn  (the agent, Chapter 6)        writes words: "जी, " "मैं " "कल " "शाम " "का " "स्लॉट " "बुक " "कर " "देता " "हूँ।" ...
      │ on_say(piece)
      ▼
 SentenceSplitter (Chapter 4)             "जी," ──────────────► queue          ← speakable already!
      │                                  "मैं कल शाम का स्लॉट बुक कर देता हूँ।" ──► queue
      ▼
 speaker task (_speak, Chapter 10)        takes from the queue → TTS → audio → browser
```

The speaker starts on the **first finished sentence** while the agent is still writing the rest. Inside `call.turn`, the agent may also call tools (e.g. `reschedule`). That's [Chapters 6](06-agent-loop.md) and [7](07-tools-and-dms.md).

Why `asyncio.shield`? If the caller interrupts, this reply task is cancelled, but the agent's turn must **not** be cut in half (it could leave a tool call without its result). The shield lets the model finish quietly in the background. → [Chapter 11](11-barge-in.md)

## ⑧ Speak: sentence → audio → socket

[backend/app/duplex/session.py:359-376](../../backend/app/duplex/session.py#L359-L376)
```python
while not finished and (sentence := await queue.get()) is not None:
    ...
    if ack is not None:
        await ack  # the "जी।" goes out first, whole: two voices must never interleave on the line
    await self.send_json({"type": "audio_start", "text": sentence, "rate": 24_000})
    async for chunk in self._audio(sentence):
        if voice.started_at is None:
            voice.started_at = time.perf_counter()
            timings["first_audio_ms"] = ms_since(heard_at)   # ← THE latency number
        voice.audio_s += len(chunk) / 2 / 24_000
        await self.send_bytes(chunk)
    await self.send_json({"type": "audio_end", "text": sentence})
```

`_audio` ([lines 395-416](../../backend/app/duplex/session.py#L395-L416)) either replays the sentence from the **audio cache** (short repeated lines) or streams it from the GPU's `/tts` **chunk by chunk** ([speech_client.py:62-68](../../backend/app/duplex/speech_client.py#L62-L68)). The first chunk goes to the browser before the rest of the sentence is even made.

## ⑨ The browser plays it

[frontend/src/lib/useLiveCall.ts:70-73](../../frontend/src/lib/useLiveCall.ts#L70-L73)
```ts
const onMessage = (m: MessageEvent) => {
  if (m.data instanceof ArrayBuffer) {
    player.current?.push(m.data); // the agent's voice
    return;
  }
```
Binary = voice → into the `Player`, which schedules chunks back to back so there are no gaps. Text = JSON → update the screen (state, transcript, tools, timings).

## ⑩ After the reply

[backend/app/duplex/session.py:313-320](../../backend/app/duplex/session.py#L313-L320)
```python
await self.send_json({"type": "turn_timings", "timings": timings})
# Audio is SENT much faster than it PLAYS (3 s of speech leaves in ~0.1 s). Stay "speaking" until the
# browser has played it, or the agent's own voice from the speakers could be heard as the customer.
if voice.started_at is not None:
    await asyncio.sleep(max(0.0, voice.started_at + voice.audio_s + PLAYBACK_MARGIN_S - time.perf_counter()))
await self.set_state("ended" if self.call.done else "listening")
```

The server sends 3 seconds of audio in about 0.1 s, but the browser needs 3 s to *play* it. If the server went back to "listening" immediately, the agent's own voice coming out of the speakers could count as the customer speaking. So it waits until playback should be finished.

## 2.4 What does "0.33–0.72 s" actually measure?

This is the most likely interview question about your numbers. Look at where the clock starts and stops:

```
 caller's last word
   │◄── silence window: 400 ms ──►│ heard_at (step ⑤)                 first_audio_ms (step ⑧)
   │                              │◄──── STT + LLM first sentence + TTS first chunk ────►│
   │                              │              0.33–0.72 s (measured)                  │──► network ──► speaker
```

- `first_audio_ms` starts at **`heard_at`**, after the 400 ms silence window ([session.py:203](../../backend/app/duplex/session.py#L203) → [line 373](../../backend/app/duplex/session.py#L373)).
- It stops when the **first audio chunk is sent**, not when it's heard.
- The README also says the times exclude ~0.3 s of network to the GPU server.

So what the caller actually experiences ≈ **400 ms silence + 0.33–0.72 s + network**, roughly **1 to 1.4 s**. That matches the "1.1 s" reply time shown in the promo, which was measured on live calls.

Saying this clearly in an interview is a strength, not a weakness: it shows you know exactly what your metric means. (Also: on your resume, say "after end-of-speech is detected" rather than "after the caller stops talking".)

The `turn_timings` message breaks every turn down into `endpoint_wait_ms`, `stt_ms`, `first_sentence_ms`, `llm_first_text_ms`, `first_audio_ms` and `ack_audio_ms`. Every call saves them, so you can see where the time went.

## 2.5 What went wrong (real bugs)

| Problem | Cause | Fix | Where |
|---|---|---|---|
| The agent "heard itself" and answered its own voice | Server went back to listening when audio was *sent*, not *played* | Wait for playback + a 0.25 s margin | [session.py:314-319](../../backend/app/duplex/session.py#L314-L319) |
| The first turn after a pause was slow | A fresh TCP + TLS handshake to the LLM every turn (httpx closes idle connections after 5 s) | Keep connections alive 2 minutes; `warm()` during the greeting | [llm.py:86-88](../../backend/app/core/llm.py#L86-L88), [session.py:136-138](../../backend/app/duplex/session.py#L136-L138) |
| Garbled messages | Two tasks writing to the socket at once | One `asyncio.Lock` around every send | [duplex_routes.py:39](../../backend/app/api/duplex_routes.py#L39) |
| "जी।" and the answer overlapped | Ack and first sentence both playing | Speaker waits for the ack to finish first | [session.py:362-364](../../backend/app/duplex/session.py#L362-L364) |

## 2.6 Interview corner

**Q: Walk me through what happens when the user says one sentence.**
> Use the ten steps: the mic streams 16 kHz PCM over a WebSocket. An endpointer detects end of speech; STT starts early at 200 ms of quiet and the turn ends at 400 ms. An instant acknowledgement plays from cache while the transcript comes back. The agent streams its reply through a sentence splitter into a queue. A speaker task turns each sentence into audio and streams it back. The browser plays the chunks in order.

**Q: Why WebSockets and not HTTP requests?**
> Audio flows both ways continuously, and the server must push events (state, transcript, voice) whenever they happen. One long-lived two-way connection does that. HTTP would mean a new request for every 40 ms of audio.

**Q: How do listening and speaking run at the same time in Python?**
> asyncio. Listening is the main loop handling each audio frame. Each reply is its own task, and inside it the speaker is another task fed by a queue. Nothing blocks, so a frame that arrives while the agent talks is still processed, which is what lets the caller interrupt.

**Q: What does your latency number measure?**
> See 2.4: from end-of-speech detected to first audio sent. Add 400 ms of silence and the network for what the caller feels.

## 2.7 Check yourself

1. Which two kinds of messages share the WebSocket, and how does the browser tell them apart?
2. What is `heard_at`, and why does it matter for honest latency numbers?
3. Why does the speaker task wait for the "जी।" to finish?
4. What would go wrong if the server sent `state: listening` right after the last audio chunk was sent?

**Exercise (free, no GPU):** open [backend/tests/test_duplex.py](../../backend/tests/test_duplex.py) and run it:
```bash
cd backend && unset VIRTUAL_ENV && uv run pytest tests/test_duplex.py -q
```
Pick one test and find, in this chapter's diagram, which steps it exercises. The tests use a fake speech service, so no GPU and no cost.

## Learn this

1. **WebSocket:** one open two-way connection; both sides send anytime.
2. **PCM audio:** raw samples. 16 kHz × 16-bit = 32,000 bytes per second.
3. **asyncio tasks and queues:** run things "at the same time" in one thread; a queue hands work from one task to another.
4. **Measure from a defined point:** every latency number needs a clear start and end.

- Docs: MDN, *"WebSockets API"*. Read the overview and "Writing WebSocket client applications".
- Docs: Python, *"asyncio: Tasks"* and *"Queues"*. Read the first example in each.
- Video: search YouTube for "asyncio explained" by ArjanCodes or mCoding. Pick one, about 20 minutes.

**Insight:** the order of the code in `_respond` *is* the latency budget. Every `await` on the main path adds to what the caller waits. The tricks in this project move slow work *off* that path: early STT, the ack task, the speaker task.

⏱ About 60 minutes, with the code open.

---
← [Chapter 1: What and why](01-what-and-why.md) · [Contents](README.md) · Next → [Chapter 3: Startup and wiring](03-startup-and-wiring.md)
