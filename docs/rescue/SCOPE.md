# Rescue scope (now part of Earshot, branch `rescue`)

- **Problem:** about 1 in 5 Indian e-commerce orders fail on the first delivery attempt, and most of those turn into a return to origin (RTO) within 24–48 hours. Many could be saved by one quick call in the customer's language, but ops teams can't make those calls fast enough.
- **Who it is for:** D2C brands, 3PLs and courier aggregators.
- **The ONE core feature (sprint 1):** when a failed-delivery event (NDR) arrives, an agent talks to the customer and leaves the delivery system in the right state: rescheduled, address fixed, refusal recorded, or escalated to a human with a summary. It is text only for now.
- **Done means (a check anyone could run):**
  1. `uv run pytest` passes: every tool against the mock DMS, and the same `reschedule` idempotency key sent twice books only once.
  2. The agent moves through VERIFY → EXPLAIN → DIAGNOSE → RESOLVE → CONFIRM → UPDATE → CLOSE, and any state can jump to ESCALATE.
  3. 10 text scenarios run with an LLM-played customer and produce a scorecard: resolved, correct tools, correct escalation.
- **Out of scope (not this sprint):** voice (STT, TTS, VAD, barge-in), WebRTC/LiveKit, RunPod GPU, Supabase, Redis, real phone calls, dashboards.
- **Plan:**
  - Day 1: mock DMS (SQLite) + 7 tools + unit tests (free). Then the agent loop + state machine.
  - Day 2: LLM-played customer + 10 scenarios + scorecard (small paid run, ask first). Simple UI to watch a conversation and the DMS change.
  - Day 3: README, write-up, LEARN.md filled in.
- **Next sprints:** S2 voice (Maya 2 on a RunPod GPU, Silero VAD, LiveKit WebRTC, barge-in, latency waterfall). S3 Supabase + Redis queue, simulated voice calls at scale, 3 LLMs compared, demo video, pitch.

## Status (2026-12-16)
- Done: mock DMS + 7 tools; agent loop with stages and code-enforced rules; LLM brain and keyword baseline; scripted and LLM customers; 10 scenarios + scorecard; WebSocket + rescue call tab; 74 tests in Earshot (29 old + 45 new).
- Done means 1 and 2: met. Done means 3: met for the keyword baseline (free). The LLM run is pending your OK.
- Moved here from `projects/06-rescue` (kept as an archive).
