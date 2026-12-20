← [Chapter 3: Startup and wiring](03-startup-and-wiring.md) · [Contents](README.md) · Next → [Chapter 5: Talking to the LLM](05-talking-to-the-llm.md)

# Chapter 4: Streaming, or speak the first sentence first

> **In one sentence:** an LLM writes its reply a few characters at a time; instead of waiting for all of it, Earshot cuts the stream into sentences the moment each one is complete and starts speaking the first while the rest is still being written.

This is the project's original question (from [Chapter 1](01-what-and-why.md)), and the splitter you meet here is the same one that sits in the middle of the live call ([Chapter 2](02-life-of-a-call.md), step ⑦).

## 4.1 The picture

```
 FULL mode (wait for everything)
 LLM:     ▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁│ done
 speaker:                                     │▶ sentence 1 ▶ sentence 2 ▶ sentence 3
                                              ▲ speak_at = total time

 STREAM mode (sentence by sentence)
 LLM:     ▁▁▁▁▁▁▁▁│▁▁▁▁▁▁▁▁▁▁│▁▁▁▁▁▁▁▁▁▁▁▁│ done
 speaker:         │▶ sentence 1 ▶ sentence 2 ▶ sentence 3
                  ▲ speak_at = first sentence
```

The win equals the time the model spends writing sentences 2, 3… For a 3-sentence reply, the caller hears the voice roughly when sentence 1 is done instead of sentence 3.

## 4.2 Three times worth knowing

[backend/app/voice/turn.py:37-51](../../backend/app/voice/turn.py#L37-L51)
```python
class Timings:
    mode: str
    ttft_ms: float | None = None            # time to first token: first piece of text arrives
    first_sentence_ms: float | None = None  # first COMPLETE sentence: the voice can start
    total_ms: float = 0.0                   # the whole reply is done

    @property
    def speak_at_ms(self) -> float | None:
        """When the speaker could start: first sentence when streaming, the full reply otherwise."""
        return self.first_sentence_ms if self.mode == "stream" else self.total_ms
```

```
 request ──► ttft (first token) ──► first_sentence (speakable) ──────────► total (done)
```
**TTFT** (time to first token) is the number everyone quotes, but you can't *speak* half a word. **first_sentence_ms** is what matters for voice: when there's something worth saying.

## 4.3 v1: the streaming turn

The v1 WebSocket `/ws/talk` ([api/routes.py:52-84](../../backend/app/api/routes.py#L52-L84)) takes typed text and a `mode` ("stream" or "full"), and calls `run_turn`:

[backend/app/voice/turn.py:61-99](../../backend/app/voice/turn.py#L61-L99)
```python
async def run_turn(model, history, text, mode, send) -> Timings:
    t = Timings(mode, model.name, model.simulated)
    splitter = SentenceSplitter()
    held: list[str] = []  # full mode keeps sentences here until the end

    async def release(sentence: str) -> None:
        at = ms()
        if t.first_sentence_ms is None:
            t.first_sentence_ms = at
        if mode == "stream":
            await send({"type": "sentence", "text": sentence, "at_ms": at})   # speak NOW
        else:
            held.append(sentence)                                              # wait

    async for piece in model.stream(messages_for(history, text)):
        if t.ttft_ms is None:
            t.ttft_ms = ms()
        await send({"type": "delta", "text": piece})
        for sentence in splitter.feed(piece):
            await release(sentence)
    for sentence in splitter.flush():
        await release(sentence)
    t.total_ms = ms()
    if mode == "full":
        for sentence in held:
            await send({"type": "sentence", "text": sentence, "at_ms": t.total_ms})
```

Notice that **both modes run the same code**. The only difference is *when* sentences are released. That makes the comparison fair: the "compare both ways" button sends the same words twice and draws both timelines.

`history` keeps the last 8 messages ([turn.py:24](../../backend/app/voice/turn.py#L24)), a short memory. In v1 the **browser** speaks each sentence with its built-in voice. In the live call (v3) the server sends sentences to the GPU instead ([Chapter 10](10-duplex-session.md)).

## 4.4 The splitter: harder than it looks

"Split on full stops" sounds like one line of code. Real text says no:

```
 "Rs. 250"          dot, but not an end (abbreviation)
 "2.5 km"           dot, but not an end (decimal)
 "www.dukaan.in"    dots, not ends
 "Sach mein?!"      two enders, ONE sentence
 "है। धन्यवाद"       Hindi full stop: the danda ।
```

And the text arrives **in random pieces**. `"2."` might become `"2.5"` when the next token arrives. The splitter must never cut too early.

### The interface: feed and flush

[backend/app/voice/sentences.py:42-59](../../backend/app/voice/sentences.py#L42-L59)
```python
def feed(self, piece: str) -> list[str]:
    """Add text; return every sentence that is now complete."""
    self.buf += piece
    out = []
    while True:
        cut = self._boundary()
        if cut is None:
            break
        sentence, self.buf = self.buf[:cut].strip(), self.buf[cut:]
        if sentence:
            out.append(sentence)
            self.emitted += 1
    return out

def flush(self) -> list[str]:
    """The stream ended: whatever is left is the last sentence."""
    rest, self.buf = self.buf.strip(), ""
    return [rest] if rest else []
```
A buffer collects pieces. `_boundary()` answers "is there a complete sentence at the front?". `flush()` handles the last sentence when the stream ends. This **feed/flush** shape is common for any streaming parser.

### The key rule: wait to see what comes next

[sentences.py:74-85](../../backend/app/voice/sentences.py#L74-L85)
```python
if ch not in ENDERS:                       # ENDERS = ".!?।॥"
    continue
j = i + 1
while j < len(b) and b[j] in ENDERS + "\"')”’":
    j += 1  # "Sach?!" or a closing quote belongs to this sentence
if j >= len(b):
    return None  # we cannot know yet: "2." might become "2.5"
if not b[j].isspace():
    continue  # "2.5", "e.g.", "www.site.in"
if ch == "." and self._is_abbreviation(b[:i]):
    continue
return j
```

Read it as three questions for every `.`, `!`, `?`, `।`:
1. **Is it the last character in the buffer?** Then we can't know yet → wait (`return None`).
2. **Is the next character a space?** No → it's `2.5` or `www.site.in` → not an end.
3. **Is the word before it an abbreviation** (`Rs`, `Dr`, `no`, `e.g`…, [line 21](../../backend/app/voice/sentences.py#L21))? → not an end.

Otherwise: cut. The price of rule 1 is tiny: one more token, a few milliseconds.

### Live calls: an even earlier first chunk

Every ~10 characters the voice waits for is about 50 ms of silence on the line ([docstring, line 16](../../backend/app/voice/sentences.py#L16)). So the live call uses `SentenceSplitter(early_first=True)` ([session.py:278](../../backend/app/duplex/session.py#L278)). For the **first** chunk only, it may also cut at:

[sentences.py:63-71](../../backend/app/voice/sentences.py#L63-L71)
```python
early = self.early_first and self.emitted == 0
...
    if ch in PAUSES and i >= self.pause_min_chars:
        return i + 1  # "जी राहुल जी, आपका पार्सल…" → speak "जी राहुल जी," now (a comma is a real pause)
    ...
        if b[word_start : i + 1].lower() in JOINERS and word_start > self.first_min_chars:
            return word_start  # "…nahi ho paya kyunki …" → speak "…nahi ho paya" now
```
A comma, a dash, or a joining word like *kyunki / lekin / because* marks a natural pause. Speaking there sounds normal, and the voice starts sooner.

### Safety valve: no endless wait

[sentences.py:86-89](../../backend/app/voice/sentences.py#L86-L89): if 160 characters pass with no ending, cut at the last comma (or space). The model sometimes writes one very long sentence, and the caller shouldn't wait for all of it.

## 4.5 Cleaning text before it's spoken

Just before speaking, each sentence goes through `speakable()` ([voice/speakable.py](../../backend/app/voice/speakable.py)):
```
 "**Ho gaya** 🎉 — kal 5-7"   →  "Ho gaya , kal 5-7"      (no markdown, no emoji; dash = pause)
 "AWB1001"                    →  "A W B 1 0 0 1"          (codes read letter by letter)
```
LLMs love markdown and emoji, and a TTS model would read `**` aloud or choke on 🎉. Numbers and ₹ amounts are left alone, because Maya 2 turns them into words in the right language better than a regex could.

## 4.6 How we know it works

**Unit tests** ([tests/test_sentences.py](../../backend/tests/test_sentences.py)). The cleverest one feeds text **one character at a time** and checks the result equals splitting it all at once:

[test_sentences.py:22-26](../../backend/tests/test_sentences.py#L22-L26)
```python
def test_streaming_one_character_at_a_time_gives_the_same_answer():
    text = "Dr. Mehta ki parchi chahiye. Hai aapke paas? Haan।"
    ...
    assert streamed == split_all(text) == ["Dr. Mehta ki parchi chahiye.", "Hai aapke paas?", "Haan।"]
```
This tests the property that matters: **chunking must not change the answer**.

**The eval** ([eval/splitter_eval.py](../../backend/eval/splitter_eval.py)): 16 hand-written cases, each streamed in **20 random chunkings**, like real tokens. Result (run it yourself, it's free):
```
splitter: 14/16 cases right under every chunking
BAD  0/20 Plan B. Chalega?            ← "B." looks like an initial ("A. Sharma"), so no cut
BAD  0/20 Total 450 hai.Thank you!    ← no space after the dot, so it looks like "2.5"
```
The two failures are **kept on purpose**. They're real trade-offs: fixing "Plan B." would break "A. Sharma". An eval that shows its known failures is more believable than a perfect score.

**Load test** ([eval/load_test.py](../../backend/eval/load_test.py)): 1 → 500 concurrent WebSocket sessions with a **simulated** model (fixed delays). First-sentence p50 went 670 → 694 ms, p95 699 → 732 ms, 0 errors. Because the model is simulated, this measures **the server's overhead**, not a real model.

## 4.7 Why sentences and not single words?

You might think: why not speak each *word* as it comes? Two reasons:
1. **TTS needs context.** Intonation depends on the whole sentence: a question rises at the end. Word-by-word speech sounds robotic.
2. **Each TTS request has a startup cost.** Tiny pieces mean many startups and gaps between them.

Earshot goes one step further. After the first sentence, the speaker **joins** the sentences that are ready into one TTS request, so the tune flows across them ([session.py:352-356](../../backend/app/duplex/session.py#L352-L356), `_gather`). The first sentence goes alone for speed; the rest go together for sound. → [Chapter 10](10-duplex-session.md)

## 4.8 Interview corner

**Q: How does streaming reduce perceived latency?**
> The caller hears the first sentence as soon as it exists instead of after the whole reply. Perceived latency becomes time-to-first-sentence plus TTS start, not total generation time.

**Q: What's the difference between TTFT and time-to-first-sentence?**
> TTFT is when the first token arrives. For voice, you need a speakable unit, so first-sentence time is the real metric. A model with a great TTFT can still be slow to finish its first sentence.

**Q: How do you test a streaming parser?**
> Property: the output must not depend on how the input is chunked. Feed it one character at a time and in random chunks, and compare with all-at-once. Plus hand-written edge cases (decimals, abbreviations, the Hindi danda), and keep the known failures in the eval.

**Q: Why did your load test use a simulated model?**
> To isolate the server. A real model adds its own variable latency and cost; with fixed delays, any slowdown at 500 sessions is my server's fault.

## 4.9 Check yourself

1. Why does the splitter return `None` when a `.` is the last character in the buffer?
2. In `run_turn`, what's the *only* difference between stream and full mode?
3. Why is "Plan B. Chalega?" hard, and what would break if you "fixed" it?
4. Why does the first chunk get special rules in live calls, but later chunks don't?

**Exercise (free, break it on purpose, 10 minutes):**
1. In [sentences.py:20](../../backend/app/voice/sentences.py#L20), change `ENDERS = ".!?।॥"` to `ENDERS = ".!?"` (remove the Hindi enders).
2. Predict which tests will fail. Write your guess down.
3. Run: `cd backend && unset VIRTUAL_ENV && uv run pytest tests/test_sentences.py -q` and `uv run python -m eval.splitter_eval`
4. Compare with your guess, then put the line back and rerun until all pass.

## Learn this

1. **Streaming:** process data piece by piece as it arrives.
2. **Time to first token vs time to first useful unit:** for voice, a sentence.
3. **Buffer + boundary detection (feed/flush):** the standard shape for streaming parsers.
4. **Property-based thinking:** "chunking must not change the result" catches whole classes of bugs.

- Docs: OpenAI or OpenRouter, *"Streaming"* (server-sent events for chat completions). Read the example.
- Blog: Simon Willison's writing on LLM streaming (simonwillison.net). Search his blog for "streaming".
- Library: **Hypothesis** (Python property-based testing), *"Quick start guide"*. Read it, then imagine the splitter's chunking test written with it.

**Insight:** most voice-agent latency talk focuses on the model. But the *shape* of the pipeline (when you release work downstream) often saves more than switching to a faster model.

⏱ About 50 minutes.

---
← [Chapter 3: Startup and wiring](03-startup-and-wiring.md) · [Contents](README.md) · Next → [Chapter 5: Talking to the LLM](05-talking-to-the-llm.md)
