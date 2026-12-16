# Architecture

## System

```mermaid
flowchart LR
  MIC[microphone] --> STT[browser speech-to-text]
  STT --> UI[React app]
  UI <-->|WebSocket /ws/talk| API[FastAPI]
  API --> M{key set?}
  M -->|yes| OR[OpenRouter stream]
  M -->|no| SIM[simulated model]
  UI --> TTS[browser text-to-speech] --> SPK[speaker]
```

Speech recognition and speech synthesis run in the browser: no audio is sent to the server, and they cost nothing.

## Backend flow: one turn

```mermaid
sequenceDiagram
  participant B as Browser
  participant S as Server
  participant M as Model
  B->>S: {"type":"turn","text":"Paracetamol hai?","mode":"stream"}
  S-->>B: {"type":"start"}
  S->>M: system + last 4 exchanges + text (stream)
  loop every few words
    M-->>S: tokens
    S-->>B: {"type":"delta"}
    S->>S: splitter.feed(tokens)
    opt a sentence just ended
      S-->>B: {"type":"sentence","at_ms":497}   (stream mode: now; full mode: held)
    end
  end
  S-->>B: held sentences (full mode only)
  S-->>B: {"type":"done","timings":{ttft_ms, first_sentence_ms, total_ms}}
```

## AI flow

```mermaid
flowchart TD
  H[last 8 messages of this connection] --> P[system prompt: speak, 1-3 sentences, mirror the language, never invent order facts]
  T[user text] --> P
  P --> L[model, streamed] --> SP[sentence splitter] --> OUT[sentences]
```

## Frontend flow

```mermaid
flowchart LR
  A[speak or type] --> W[ws.send turn]
  W --> D[delta: append text, mark first word]
  W --> S[sentence: speak it, mark first sentence]
  S --> O[utterance onstart: mark speaking started]
  W --> E[done: mark whole reply, draw waterfall]
```

## Why these choices
- **WebSocket, not HTTP polling or SSE:** messages flow both ways for the whole conversation, and the session's memory lives with the connection.
- **Sentences, not words:** speech engines need a phrase to sound natural; a sentence is the smallest piece that sounds right.
- **Monotonic clocks** (`time.perf_counter`, `performance.now`): wall-clock time can jump; durations must not.
- **Limits:** 500 characters per message, 60 turns per connection, a per-process spending cap.

## Rescue agent (branch `rescue`)

```mermaid
flowchart LR
  UI[Rescue tab] <-->|WebSocket /ws/rescue| R[rescue_routes]
  R --> C[RescueCall: one per call]
  C -->|think| B{RESCUE_BRAIN}
  B -->|llm| L[LLMBrain: OpenRouter + tool specs]
  B -->|keyword, default| K[KeywordBrain: rules, no AI]
  C -->|tool calls| T[Toolbox: rules in code]
  T --> D[(mock DMS, SQLite, fresh per connection)]
```

One turn: the customer's words go into `messages`; the brain either answers (turn ends) or asks for tools; the toolbox runs them and their results go back into `messages`; at most 6 rounds, then a human takes over.

```
 VERIFY → EXPLAIN → DIAGNOSE → RESOLVE → CONFIRM → UPDATE → CLOSE        any stage → ESCALATE
```

Rules enforced in code, whatever the model asks: no write before VERIFY is passed; stages only move forward; no CLOSE until something was booked, fixed, refused or escalated; the AWB, driver id and idempotency key are filled in by code, never by the model.

Why plain Python and not LangGraph: one straight path with one exit, and every layer between the customer and the model adds latency. LangGraph fits the slower after-call workflow (escalation → human decision → retry tomorrow) later.
