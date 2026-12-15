# Eval

## 1. Correctness: `uv run pytest` (29 tests, no model calls)
Splitter cases (danda, decimals, `Rs.`, `?!`, new lines, empty input); one-character streaming equals splitting the whole text; a sentence is released only once the next word starts; long text without punctuation is cut at a comma. Turn timing: stream mode releases sentences before the reply ends, full mode holds them; memory keeps the last 8 messages; `memory: false` sends only system + user. WebSocket: event order, bad JSON and over-long messages get an error and the session survives.

## 2. Splitter: `uv run python -m eval.splitter_eval` (free)
16 cases × 20 random chunkings. Measured: **14 / 16**. Fails, kept on purpose: `Plan B. Chalega?` (a one-letter word looks like an initial) and `Total 450 hai.Thank you!` (no space after the full stop).

## 3. Model latency and voice style: `uv run python -m eval.run_eval` (key, about $0.01)
20 prompts (`eval/prompts.json`: 14 Roman-script Hinglish or English, 6 Devanagari). Per model: first token, first sentence, full reply (p50/p95), time saved, and 4 voice rules. Pending.

## 4. Load: `uv run python -m eval.load_test` (free with the simulated model)
1, 20, 100 and 500 concurrent sessions × 3 turns. Measured: p50 first sentence 670, 671, 671, 694 ms; 0 errors.
