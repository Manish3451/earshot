# Learn this: Earshot

**What this project is about:** latency engineering for a real-time AI product. The model's total speed matters less than when the user first hears something. You'll learn streaming, WebSockets, measuring latency properly (percentiles, monotonic clocks, waterfalls), load testing, and the details of handling Indian languages.

**Time:** about 4 hours.

## Concepts, most important first
1. **Time to first useful output.** Users judge speed by the first sound, not the last word. Streaming plus sentence splitting moves the first sound from "whole reply" to "first sentence". (`app/voice/turn.py`)
2. **Streaming (server-sent tokens).** The model sends words as it writes them; `LLMClient.stream` reads them line by line. (`app/core/llm.py`)
3. **WebSockets.** One connection, messages both ways, state per connection. (`app/api/routes.py`)
4. **Percentiles.** p50 is the typical case; p95 is what 1 in 20 users suffers. Averages hide that tail. With 20 samples, p95 is just the second-slowest one, so treat it as rough.
5. **Latency waterfalls.** Break one request into stages so you can see which one to fix.
6. **Load testing.** Concurrency reveals what one request can't: event-loop blocking, connection limits, slow writes. (`eval/load_test.py`)
7. **Script and language handling.** Hinglish is usually written in Roman script; Hindi uses Devanagari and ends sentences with । (danda). A splitter made only for English would never cut a Hindi sentence.

## Read
- **Anthropic docs:** *Streaming Messages* (how streamed responses arrive as events).
- **Blog:** *Server-Sent Events vs WebSockets* on MDN, plus MDN's *Writing WebSocket client applications*.
- **MDN:** *Web Speech API* (SpeechRecognition and SpeechSynthesis).
- **Book chapter:** *Designing Data-Intensive Applications* (Kleppmann), chapter 1, the section on describing performance (percentiles and tail latency).
- **Talk/essay:** Gil Tene, *How NOT to Measure Latency* (talk, on YouTube), about coordinated omission and why averages lie.

## Watch
- *WebSockets in 100 Seconds* (Fireship, YouTube).
- Gil Tene, *How NOT to Measure Latency* (YouTube).

## Insights you won't easily find
- With the simulated model, first sentence p50 stayed about 670 ms from 1 to 100 sessions and rose only to 694 ms at 500. Async Python handles waiting well; what would hurt it is CPU work in the event loop.
- One streamed call gives both answers: when "stream" could speak (first sentence) and when "full" could (end). That makes the comparison fair, because the same tokens arrived over the same network.
- The splitter has to wait one character after a full stop to know whether it's "2." or "2.5". That one-token delay is the price of not cutting decimals.

## Check yourself
1. Why does `SentenceSplitter.feed("Haan ji.")` return nothing, but `feed(" Aap")` then returns the sentence?
2. Why is `time.perf_counter()` used instead of `time.time()`?
3. If the server did a 50 ms CPU-heavy step on every token, what would the load test show at 500 sessions?

**Tiny exercise:** fix the `Plan B. Chalega?` case in `sentences.py` without breaking `Mr. Sharma` or `A. Sharma`, then re-run `uv run python -m eval.splitter_eval`.
