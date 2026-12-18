# Eval

## 1. Correctness: `uv run pytest` (29 tests, no model calls)
Splitter cases (danda, decimals, `Rs.`, `?!`, new lines, empty input); one-character streaming equals splitting the whole text; a sentence is released only once the next word starts; long text without punctuation is cut at a comma. Turn timing: stream mode releases sentences before the reply ends, full mode holds them; memory keeps the last 8 messages; `memory: false` sends only system + user. WebSocket: event order, bad JSON and over-long messages get an error and the session survives.

## 2. Splitter: `uv run python -m eval.splitter_eval` (free)
16 cases × 20 random chunkings. Measured: **14 / 16**. Fails, kept on purpose: `Plan B. Chalega?` (a one-letter word looks like an initial) and `Total 450 hai.Thank you!` (no space after the full stop).

## 3. Model latency and voice style: `uv run python -m eval.run_eval` (key, about $0.01)
20 prompts (`eval/prompts.json`: 14 Roman-script Hinglish or English, 6 Devanagari). Per model: first token, first sentence, full reply (p50/p95), time saved, and 4 voice rules. Pending.

## 4. Load: `uv run python -m eval.load_test` (free with the simulated model)
1, 20, 100 and 500 concurrent sessions × 3 turns. Measured: p50 first sentence 670, 671, 671, 694 ms; 0 errors.

## 5. Rescue agent: `uv run python -m eval.rescue_eval` (branch `rescue`)
10 failed-delivery scenarios (`eval/rescue_scenarios.json`): simple reschedule, customer changes the day, Hindi address fix with a landmark, COD refusal, COD accepted later, wrong person, dispute, driver instruction, slot full, out of the 3-day window. Each runs on a fresh database. **Scored on the final database state**: outcome right (status, slot, landmark, driver note, escalation reason), escalation right (escalated if and only if it should have), no forbidden writes (e.g. nothing booked for a wrong number), and pass^k with `--repeats k`.

| agent | customers | outcome right | escalation right | no forbidden writes | cost |
|---|---|---|---|---|---|
| keyword baseline (no AI) | scripted, wording the rules were written for | 10 / 10 | 10 / 10 | 10 / 10 | $0 |
| keyword baseline (no AI) | scripted, **unseen wording** (`--script alt`) | **2 / 10** | 8 / 10 | 10 / 10 | $0 |
| LLM (`anthropic/claude-haiku-5.5`) | LLM-played personas (Haiku), 10 × 3 repeats | **28 / 30 (93%)**, pass^3 **80%** | 28 / 30 | 30 / 30 | **$0.089** total |

The first row is a pipeline check: the rules and those lines were written together. The second row is the honest baseline. The two escalation misses (wrong number said as "Yahan koi Sunita nahi rehti", a dispute said as "Maine kuch mangaya hi nahi tha") are the costly kind.

Unit tests (free): 17 for the DMS tools (idempotency: the same key twice books once; full slot, wrong pincode, bad AWB fail cleanly), 22 for the agent (code-enforced rules, loop limit → human, empty reply → fallback, a fake OpenRouter for the LLM brain, the baseline on all 10 scripts, the scorer catching a wrong-number booking), 6 for the WebSocket.

Found with one accidental live call (about 10 small Haiku calls, 2026-12-16): the model wrote a Devanagari landmark in Roman script ("Shiv mandir ke peeche"), so the scorer now accepts either script; and it asked for confirmation twice, so the prompt now says a yes to one exact slot is the confirmation (not yet re-measured).

**Paid run, 2026-12-16** (`--brain llm --customer llm --repeats 3`): agent "thinking" per round p50 **1.42 s**, p95 **2.39 s** (OpenRouter, from India). The two failures, read from the transcripts:
1. s03, run 1: on the opening turn the model called `escalate` with no arguments, got an error, then escalated *its own mistake*. Now **Rule 4**: no escalation before the customer has spoken.
2. s04, run 2: the refusal was recorded correctly, then the LLM customer demanded a supervisor and the escalation **overwrote** REFUSED. Now an escalation sits next to an outcome instead of erasing it. The same call sent the driver a note before anything was agreed, so **Rule 5**: no driver note before a booking or address fix.
Not re-measured after these fixes yet.

## 6. Hearing: Maya Transcribe on the speech service (`speech/`)
`maya-research/maya-transcribe` (0.8B, Apache-2.0), Apple M4, MPS, float32, warm. Test clips are **synthetic** (macOS voices), so this is a smoke test, not accuracy:

| clip | audio | transcribe time (steady) | result |
|---|---|---|---|
| Hindi, Devanagari | 3.7 s | ~1.46–1.52 s (first after idle: 2–6 s) | exact |
| English | 4.5 s | ~0.55 s | one word off ("order" for "ordered") |
| Hinglish read by the Hindi Mac voice | 4.5 s | ~1.1 s | wrong, but the synthetic voice mispronounced the Roman text |

Hindi is slower because the model writes the transcript token by token, and Devanagari takes more tokens. On a laptop, transcribing alone uses more than the 1 s budget, so latency is measured on a RunPod GPU in M3.

## 7. Speech on a RunPod GPU (2026-12-16)
RTX 4090 (24 GB), driver 595 (CUDA 13.2), Maya Transcribe in bf16 + Maya 2 Native (voice Nivedita), both resident: 11.7 GB of GPU memory. Same **synthetic** clips as section 6. Median of 4 warm runs (first run dropped). Script: `measure.py` run on the pod, then from the Mac through an SSH tunnel.

| | on the pod | from the Mac (tunnel) | Mac M4 (section 6) |
|---|---|---|---|
| Transcribe, English 4.5 s | 571 ms | 1,100 ms | ~550 ms |
| Transcribe, Hindi 3.7 s | 1,679 ms | 2,293 ms | ~1,500 ms |
| Transcribe, Hinglish 4.5 s | 1,286 ms | 1,837 ms | ~1,100 ms |
| Maya 2 first audio (hi / hinglish / en) | 32 / 33 / 30 ms | 246 / 250 / 273 ms | n/a (Linux + NVIDIA only) |
| Maya 2 whole sentence (~4.5 s of audio) | 680–825 ms | 1,030–1,110 ms | |

Ping Mac → pod: 198 ms min, 243 ms average.

- **Voice is solved:** 30 ms to first audio, and a 4.5 s sentence is made in under 1 s (about 6× faster than real time).
- **Hearing is not:** the GPU transcribes no faster than the M4. The time grows with the number of tokens written (Hindi > English), which points at the token-by-token `generate` loop (per-step overhead), not raw GPU power. That is the next thing to fix: faster decoding (static KV cache + torch.compile, or a vLLM server), or streaming recognition.
- **Distance costs ~250 ms per round trip.** In production the app server runs next to the GPU, and only the caller's audio crosses the distance once.

### 7b. Faster hearing: CUDA graphs (same day)
Profiling the transcriber on the pod: listening to the audio + the first token took ~60 ms, then **36.5 ms for every further token** (Hindi clip: 48 tokens). The GPU was waiting on Python between hundreds of tiny jobs per token. A static KV cache lets transformers `torch.compile` each step into a CUDA graph (`STT_COMPILE=1`, on by default on CUDA; warm-up at startup ~90 s).

| clip | plain `generate` | CUDA graphs | text |
|---|---|---|---|
| Hindi 3.7 s | 1,780 ms | **303 ms** | identical |
| English 4.5 s | 661 ms | **150 ms** | identical |
| Hinglish 4.5 s | 1,383 ms | **239 ms** | identical |

Clip lengths not seen in warm-up (1.7–14 s): 130–750 ms, no recompile spikes (first call at most ~60 ms slower).

### 7c. Whole turn, app next to the GPU (D6, first numbers)
Backend + speech service + Maya 2 on the same pod (`speech/runpod/start_app.sh`), keyword brain (no AI), Hindi clip streamed in real time over the WebSocket, 5 calls. Times after the 700 ms silence window:

| hearing | agent | first audio sent |
|---|---|---|
| 282–353 ms | 1–6 ms | **313–390 ms (median 330)** |

So about **1.03 s** from the end of speech to the first audio leaving the server, of which 700 ms is the fixed silence window (D2 target). With the backend on the Mac instead, hearing took 1.6–5 s: uploading each recording in one burst over a 240 ms link. Production keeps the app next to the GPU.

### 7d. D2: Silero VAD ends the turn sooner (same day)
`SileroEndpointer` (Silero VAD v5, ONNX, 2.2 MB, CPU): **0.077 ms per 32 ms chunk** on the M4. It ignores loud noise that the loudness detector takes for speech (test: `test_noise_fools_the_loudness_detector_but_not_silero`), so the silence window drops from 700 to **400 ms**. Why not 300 ms: in the Hindi test clip the speaker pauses **288 ms mid-sentence**, and real speakers pause longer than synthetic voices. Tune with `ENDPOINT_SILENCE_MS` after tests with real callers.

Same setup as 7c (app on the pod, keyword brain, 5 calls):

| silence window | hearing | agent | first audio sent | end of speech → first audio |
|---|---|---|---|---|
| 400 ms | 296–585 ms | 2–4 ms | 342–629 ms (median 377) | **~780 ms median** (was ~1,030) |

One of the five runs was slow (hearing 571 ms in the model); not yet explained.

### 7e. Streaming the AI's answer, with a real AI (DeepSeek V4.1 Flash 1214, same day)
App on the pod, `RESCUE_BRAIN=llm`, reasoning off, Silero 400 ms. Scripted calls: the synthetic Hindi clip "हाँ जी मैं राहुल बोल रहा हूँ कल शाम को भेज दीजिए" (`hi_reschedule.wav`), streamed in real time. 5 calls, 3 of them on the matching shipment (AWB1001). Measured cost **about $0.0013 in total**.

| customer turn | AI tool rounds before speaking | hearing | AI's first words | first audio sent (after the 400 ms window) |
|---|---|---|---|---|
| wrong person → escalate (AWB1002) | 0 (text first, then `escalate`) | 312 ms | 494 ms | **942 ms** |
| reschedule (AWB1001), run 1 | 2 (`set_stage`, `set_stage`) then `get_slots` | 313 ms | 1,851 ms | **2,218 ms** |
| reschedule, run 2 | 1 (`set_stage`) then `get_slots` | 339 ms | 1,668 ms | **2,290 ms** |
| reschedule, run 3 | 1 (`set_stage`) then `get_slots` | 396 ms | 1,520 ms | **1,966 ms** |
| greeting (no customer audio, 4 calls) | 0 | – | 480–1,061 ms | – |

What it shows:
- Streaming works: the first sentence is spoken while the AI is still writing the rest (in the 3-tool turn, first audio 2,218 ms, whole answer 2,562 ms).
- The real cost is **tool rounds**. Each round is a full trip to OpenRouter (~0.5–0.8 s), and the AI may not speak before its tools return. The `set_stage` bookkeeping call alone costs one round per turn.
- With the keyword brain (7d) the same turn sent its first audio after ~380 ms; with DeepSeek, after ~2.0–2.3 s. Next fixes: track the stage in code (no round), give the slots to the AI up front, and test a faster model or provider.
- DeepSeek writes Hindi in Latin script and uses the male "bol raha hoon" with a female voice (Nivedita). That is part of the deferred voice-quality work.

### 7f. Speed fix, first try (2026-12-17)
Same setup as 7e (app on the pod, DeepSeek V4.1 Flash 1214, Silero 400 ms, the synthetic Hindi reschedule clip, AWB1001), 5 calls. Changes: the free slots go into the model's starting info (no `get_slots` round), the prompt asks for words in the same reply as `set_stage`, and the loop no longer adds a fallback line after a tool round. Measured cost **$0.0014**.

| | 7e (before) | 7f (after) |
|---|---|---|
| model rounds in the reschedule turn | 3 (`set_stage`, `get_slots`, words) | **2** (`set_stage`, words) |
| first audio after the 400 ms window | 1,966 / 2,218 / 2,290 ms | **1,739 / 1,966 / 2,134 / 2,137 / 2,165 ms** (median 2,134) |
| the AI's first words | 1,520–1,851 ms | 1,242–1,655 ms |

The slots change worked (one round fewer). The prompt change did not: DeepSeek still sends `set_stage` alone, waits for its result, and only then writes the words, so the median gain is only ~85 ms. The other costs that remain in the turn: the first sentence is long, so it takes ~250–400 ms to finish writing it before the voice can start, and hearing takes ~245 ms.

### 7g. Speed fix, second try: the identity lock moves onto the booking tools (2026-12-17)
Change: `set_stage` is no longer needed to unlock bookings. Every tool that changes something carries
`customer_confirmed_identity=true` (code also checks the customer has spoken), and stages move by themselves when tools
run. Same setup as 7f, 5 calls, now with TWO customer turns each: the reschedule clip, then a second synthetic Maya 2
clip, "हाँ, शाम पाँच से सात वाला कर दीजिए" (made with the agent's own voice, Nivedita). Measured cost **$0.0011**.

| customer turn | model rounds | first audio after the 400 ms window | 7f (before) |
|---|---|---|---|
| "हाँ जी मैं राहुल… कल शाम को भेज दीजिए" | **1** (no tool) | **1,042 / 1,107 / 1,138 / 1,195 / 1,252 ms** (median 1,138) | median 2,134 ms |
| "हाँ, 5 से 7 वाला कर दीजिए" (booking) | 2 (`reschedule`, then words) | 1,652 / 1,891 / 2,046 / 2,048 / 2,467 ms (median 2,046) | not measured |

- The reschedule-request turn is **~1.0 s faster** (median 2,134 → 1,138 ms).
- **5/5 bookings went through**, and DeepSeek set the identity flag every time. All 5 calls offered real free slots, and none asked "is this Rahul?" a second time.
- The booking turn still takes 2 rounds, and must: the agent may not say "booked" before the database confirms it. A short "ठीक है, बुक कर रही हूँ…" before the tool call could hide that wait.

### 7h. Faster answers, block A (2026-12-17)
Changes: a fixed greeting from code (no model; female form, Devanagari) with short lines cached as audio; "जी, एक
सेकंड।" said at once when the model's first reply is a booking tool with no words; the first voice chunk may end at a
comma or before "kyunki"/"lekin"; the OpenRouter connection stays open for 120 s (httpx default: 5 s) and opens when the
call connects. Plus **rule 6**: once the agent asks the customer a question in a turn, nothing is booked and the call
cannot close until the customer answers.

**Why rule 6:** the first run (5 calls) showed DeepSeek asking "wahi book kar deti hoon?" and booking in the same
breath in 3 of 5 calls, then in 2 of them asking "driver ko koi instruction?", answering itself ("theek hai,
dhanyavaad") and hanging up. After rule 6 (10 calls): **0 of 10**. Every call asked, waited, and booked on the
customer's yes (10/10 bookings ok).

Same setup as 7g, **10 calls** after rule 6, measured cost **$0.0009**:

| turn | first audio (sorted, ms) | median | before |
|---|---|---|---|
| greeting (from call start) | 1.4, 2.6, 2.6, 2.6, 2.7, 2.8, 2.8, 2.9, 3.6, 42.6 | **~3 ms** (cache) | model: 0.5–1.6 s before the words existed |
| "…कल शाम को भेज दीजिए" (after the 400 ms window) | 1,080 · 1,165 · 1,166 · 1,174 · 1,181 · 1,188 · 1,189 · 1,608 · 1,612 · 2,756 | **~1,185** | 7g: 1,138 (5 calls) |
| "हाँ, 5 से 7 वाला कर दीजिए" (booking, filler first) | 1,470 · 1,559 · 1,673 · 1,804 · 1,855 · 1,891 · 2,163 · 2,579 · 4,089 · 4,255 | **~1,873** | 7g: 2,046 (5 calls) |

Read honestly:
- The greeting is the big win: instant instead of waiting for the model.
- The middle turn is unchanged within noise. Its first sentence is short ("Theek hai Rahul ji."), so the early cut has nothing to cut, and warm connections did not show up in the median.
- The filler saves ~0.2 s at the median. It plays only after the model's FIRST reply arrives, and that reply (a tool call) took 1.3–4.1 s.
- **The slow tail is the model provider:** in 2 of 10 booking turns DeepSeek's first reply took 3.8–4.1 s. Next to try: OpenRouter's latency-based provider routing, and an instant "जी।" acknowledgement as soon as the customer stops (it would cover that first reply too).

### 7i. Better voice + instant "जी।" (2026-12-17, RTX 4090 pod, DeepSeek, 2 scripted calls, $0.0009)

Measured from the moment the customer stops talking (includes the 400 ms silence window):

| | turn 1 (reschedule ask) | turn 2 (booking) |
|---|---|---|
| "जी।" starts playing | ~0.40 s | ~0.40 s |
| real answer starts | 0.84 / 0.88 s | 1.29 / 1.31 s |

- Replies now come in Devanagari with feminine forms ("बोल रही हूँ"), so Maya 2 speaks with Hindi prosody.
- Voice: Nivedita at 1.25x (WSOLA, pitch kept), chosen by the user's listening test.
- Plus ~300 ms of network each way to the US pod, not in these numbers.

### 7j. Latency optimisations (2026-12-17, pod, DeepSeek, 2+2 scripted calls, $0.0016)

Real answer start, after the 400 ms silence window (the instant "जी।" still plays at ~0.40 s):

| | before (7i) | early STT only | + comma cut, filler on tool start |
|---|---|---|---|
| turn 1 (reschedule ask) | 0.84 / 0.88 s | 0.50 / 1.59 s | **0.33 / 0.72 s** |
| turn 2 (booking) | 1.29 / 1.31 s | 1.33 / 1.45 s | **0.58 / 0.73 s** |

- Early STT: transcription now finishes 0.1–20 ms after the window (was 200–400 ms).
- 1.59 s outlier: the first chunk waited for a full stop (comma cut needed 25 chars). Fixed.
- Small samples, and the provider varies a lot from call to call (first words 0.24–0.64 s). Read these as direction, not a benchmark.

### 7k. Barge-in (2026-12-17, pod, 1 scripted call talking over the greeting)

| moment | what happened |
|---|---|
| 0.00 s | greeting audio starts |
| 0.80 s | scripted customer starts talking (real recording, sent in real time) |
| 2.50 s | `barge_in`: agent silenced; heard = "नमस्ते, मैं अर्थशॉट डिलीवरी से" (shown line marked, not duplicated) |
| end of speech + 0.38 s | normal answer to what the customer said |

Tests: 129 backend, including talking over the agent, BARGE_IN=false, a cough not interrupting, and the history keeping a tool call with its result. Not yet tested with a real person and speakers (echo): use headphones for the first live tries.

### 7l. Live words (2026-12-17, pod, 1 real-time customer turn)

| time since the customer started | screen |
|---|---|
| 1.52 s | live: "हाँ जी" |
| 2.37 s | live: "हाँ जी मैं rahul बोल रहा हूँ" |
| 4.90 s | final: "हाँ जी मैं राहुल बोल रहा हूँ कल शाम को भेज दीजिए" |

The answer was not slowed: STT finished 31 ms after the silence window (7j: 0.1–20 ms) and first audio came at 0.42 s. One call only.

### 7m. Smart turn (2026-12-17)

**Audio model, Pipecat Smart Turn v3.2** (published: Hindi 90.1% accuracy on their test set). Our check, `speech/scripts/turn_check.py`, 13 clips × (whole, cut at 60%, cut at 40%), 200 ms of trailing silence: **12 / 39** as expected, ~20 ms per call on a Mac CPU. Most clips are synthetic (Maya 2) agent lines of several sentences, so a "cut" clip can end on a real full stop: this test is weak, not a verdict. Kept OFF (`TURN_BACKEND=off`) until checked on real recordings with natural pauses.

**Text rule, on** (`SMART_TURN=true`): the early transcript ending on a joining word, postposition or filler ("और", "कि", "के", "उम्म") holds the turn up to 1.2 s. Real-voice clip with a 0.3 s mid-sentence pause, on the pod:

| version | result |
|---|---|
| first try (could also END early when the words looked finished) | **split into 2 turns** at "…बोल रहा हूँ" |
| fixed (may only WAIT longer, never answer before 400 ms) | **1 turn**, whole sentence; waited 416 ms, answer 0.45 s later |

### 7n. Listening fixes from real calls (2026-12-17)

**What a real test session's call log showed** (pod, `/api/calls`): the customer paused mid-thought for more than 0.4 s, the agent started answering, and the customer's next words cut it off at once (barge-in with nothing yet heard). The two halves were then answered as two separate turns. The log also had echo or background speech transcribed as the customer, and the brand "अर्थशॉट" misheard as "अर्थशाला".

**Fixes, checked by tests only (no live measurement yet):**

| fix | test |
|---|---|
| graded patience: finished 0.4 s, unsure 0.8 s, unfinished 1.2 s | 8 sentence verdicts (`test_how_long_to_wait`) |
| keeps talking before any word of the answer is heard → the answer is dropped and both halves become ONE turn | WebSocket test: "hello आप कौन" + "कहाँ से बोल रहे हैं" → one merged transcript |
| never takes back a turn that already ran a tool (rescheduling, etc.) | `test_take_back_refuses_a_turn_that_already_did_something` |
| barge-in needs 0.5 s of speech (was 0.3 s): fewer cut-offs from short noises | endpointer test: 0.4 s burst does not confirm |

Tests: 161 backend. Echo is not fixed in code: use headphones.

### 7o. Listening speed and "जी" (2026-12-17, pod, keyword brain: no model cost)

Speech-to-text alone on the pod: 240 ms for a 3.7 s clip; 510–870 ms when 3 run at once. Real calls had turns that waited the whole 1.2 s, because live-words transcriptions slowed the one that decides the turn.

Two real clips streamed at real-time speed into a second copy of the app (same GPU, same speech service):

| clip | before | after |
|---|---|---|
| "हाँ जी मैं राहुल बोल रहा हूँ कल शाम को भेज दीजिए" | waited 704 ms (early transcript 625 ms) | **448 ms** (early transcript 261 ms) |
| "…दे देना living gate पे" | 1216 ms ("पे" counted as unfinished) | **800 ms** ("unsure") |

Changes: live words off by default; the judge waits at most 0.7 s for its transcript; "को/में/से/पे/पर/तक" are "unsure", not "unfinished"; the transcriber's stray "l" (for "।") becomes a full stop again. "जी": the prompt no longer tells the model to start with "जी राहुल जी।", and the quick acknowledgement rotates अच्छा → हम्म → जी. The prompt change is not measured yet (it needs paid model calls). Two clips only.

### 7p. Voice: which engine, and sentence joining (2026-12-17, pod, self-hosted only)

Same reply made by three self-hosted engines (files in `voice_try/`, not in git). Time to make the whole ~8–9 s reply on the RTX 4090 (shared with Maya 2):

| engine | time to make it | starts playing | user's verdict |
|---|---|---|---|
| Maya 2 (Nivedita) | streams | ~0.2 s | **picked, as "B"** |
| Chatterbox Multilingual (exaggeration 0.8–1.1) | 7.6 s | after the whole reply (not streamed) | not picked |
| Indic Parler-TTS (style in words) | 11.4–13.9 s | after the whole reply (not streamed) | not picked |

"B" = first sentence alone, the rest voiced in one piece, so the tune does not restart at every full stop. Now live: `_speak()` / `_gather()` in `session.py`. Timing probe unchanged (turn end 448 ms, first sound 242 ms).

### 7q. Four call cases (2026-12-17, local, keyword brain: free)

One agent, four jobs (`backend/app/rescue/cases.py`): failed delivery, cash on delivery, unclear address, clinic reminder. New scenario set `eval/case_scenarios.json` (11 calls), each in two wordings:

| set | main wording | alt wording |
|---|---|---|
| new cases (11: 3 COD, 3 address, 5 clinic) | **11/11** | **11/11** |
| original 10 failed deliveries (unchanged check) | 10/10 (as before) | 2/10 (as before) |

The keyword rules and the new scripts were written together, so 11/11 shows the plumbing works (tools, rules, database, scorer), not that the cases are robust. The real test is an LLM run (`--set cases --brain llm`), not done: it needs paid model calls. The failed-delivery prompt was checked word for word against the one the paid evals used (only line breaks moved).

### 7r. Speech on Modal (2026-12-18, L40S, region us-east, measured from a Mac in India)

`speech/modal_app.py`, deployed with `modal deploy`. Same models, voice Nivedita at 1.25x. Clip: `speech/samples/hi_reschedule.wav` (3.7 s). TTS: one 13-word Hindi sentence. 3 runs each, the client reusing one connection (as the app does).

| | measured |
|---|---|
| cold start (asleep → first `/health` answer) | **80.4 s** (1 run) |
| round trip, `/health` | 345–357 ms |
| STT total / GPU only | 678–1592 ms / **235–248 ms** (GPU same as the 4090) |
| TTS first audio / all | **382–387 ms** / 1212–1356 ms for 3.6–4.1 s of audio |
| a fresh connection per request (curl) | ~1.0–1.1 s extra per request (TLS handshake across the ocean) |

Reading: the GPU is as fast as the pod, but each request crosses India ↔ US (~350 ms). From the Mac a turn pays that twice (STT, then TTS). Fix for production: run the app in the same region as the GPU (Render US East), so only the browser's audio stream crosses the ocean, once per direction. Not measured yet.

One failed start first: `httpx` was a dev-only dependency, containers crash-looped for ~10 min (backed off; stopped by hand). Fixed in `pyproject.toml`; `download()` now imports the server on a CPU first, so a missing library fails there.

### 7s. App on Modal next to the GPU (2026-12-18, DeepSeek V4.1 Flash, voice Nivedita)

Same live call (failed delivery, AWB1001), same clip streamed at real speed over `/ws/duplex` from the Mac in India: `speech/samples/hi_reschedule.wav`, a **synthetic** clip (made with Nivedita). 3 turns each, one run each, so treat these as a first measurement, not a benchmark. Script: `latency.py` (scratchpad, not in the repo). Server timings are from the `turn_timings` message.

| where the app runs | end of words → first sound heard (the instant "अच्छा।/हम्म।") | silence wait | speech → text | first real sentence sent (server) |
|---|---|---|---|---|
| Mac (India), GPU in us-east | 0.76 / 1.72 / 1.80 s | 704 ms | 1.57 to 1.85 s | 4.76 / 6.56 / 4.09 s (median **4.76 s**) |
| **Modal us-east**, next to the GPU | 0.95 / 0.88 / 0.91 s | 416 to 480 ms | ~0 (the early transcript finished before the turn ended) | 1.68 / 3.82 / 1.96 s (median **1.96 s**) |

- Turn 2 is the booking turn (a tool that changes the record): "बस एक सेकंड।" plays while it runs, so the caller is not in silence, but the answer itself comes later.
- The caller hears the server's audio about one India→US trip later (~0.2 s, from the 345 to 357 ms round trip in 7r): about 2.2 s for a normal turn.
- Why it is faster: the app's calls to the GPU (hearing, the turn judge, speaking) now stay inside us-east, instead of crossing the ocean each time.
- Cost of these runs: a fraction of a cent (DeepSeek); the app's own spending cap is $0.50 per running copy.
