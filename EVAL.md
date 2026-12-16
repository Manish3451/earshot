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
| LLM (`anthropic/claude-haiku-5.5`) | LLM-played personas | pending | pending | pending | est. under $0.50, capped |

The first row is a pipeline check: the rules and those lines were written together. The second row is the honest baseline. The two escalation misses (wrong number said as "Yahan koi Sunita nahi rehti", a dispute said as "Maine kuch mangaya hi nahi tha") are the costly kind.

Unit tests (free): 17 for the DMS tools (idempotency: the same key twice books once; full slot, wrong pincode, bad AWB fail cleanly), 22 for the agent (code-enforced rules, loop limit → human, empty reply → fallback, a fake OpenRouter for the LLM brain, the baseline on all 10 scripts, the scorer catching a wrong-number booking), 6 for the WebSocket.

Found with one accidental live call (about 10 small Haiku calls, 2026-12-16): the model wrote a Devanagari landmark in Roman script ("Shiv mandir ke peeche"), so the scorer now accepts either script; and it asked for confirmation twice, so the prompt now says a yes to one exact slot is the confirmation (not yet re-measured).
