# A Hindi voice agent that rescues failed deliveries, and the day I made it answer in half a second

*Draft write-up for the blog. Every number below is measured (sources: EVAL.md, sections 7g–7l). Samples are small: read them as direction, not a benchmark.*

## The problem

A courier knocks, nobody is home, and the parcel goes back to the warehouse. Someone has to call the customer, in their language, find out what happened and book a new slot. That call is short and repetitive, which makes it a good job for a voice agent, as long as the agent sounds like a person and does not leave silences.

## What I built

A phone-style call in the browser. You play the customer; the agent calls about your missed parcel.

```
mic ══ WebSocket, nonstop ══► endpointer ─► Maya Transcribe (hear) ─► DeepSeek + tools (think) ─► Maya 2 (speak)
```

- It checks who you are before it changes anything. The rule lives in code, not in the prompt: every tool that writes to the delivery system needs `customer_confirmed_identity=true`.
- It books a slot, fixes an address, records a refusal or hands over to a person, through tools on a mock delivery database.
- Hearing and speaking run on one rented GPU (an RTX 4090 on RunPod). Thinking is DeepSeek through OpenRouter, about $0.0002 a turn.

## Making it fast

My first measured turns took **2.0–2.1 s** (median) from the moment the customer stopped talking to the agent's first sound. On a phone, that silence feels long. What I changed (measured together, not one by one):

| change | what it does |
|---|---|
| speak the first sentence while the AI is still writing | the voice starts on the first comma, not the last full stop |
| keep the connection to the model open | no new TLS handshake per turn |
| an instant "जी।" | the caller knows they were heard at ~0.4 s, while the work goes on |
| transcribe early | start STT at 200 ms of silence, use it only if the customer really stopped at 400 ms |
| filler when a tool starts | "बस एक सेकंड।" covers the booking |

Result on the pod: the answer now starts **0.33–0.72 s** after the customer stops (first reply) and **0.58–0.73 s** on the booking turn, plus about 0.3 s of network to the US machine.

## What broke

- **It sounded flat and English.** My own prompt asked for Hindi "in Roman script". The voice model guesses the language from the letters, so it read Hindi with an English accent. Asking for Devanagari (and feminine forms, since the voice is a woman's) fixed it in one line.
- **It booked before the customer said yes**, in 3 of 5 test calls: "shall I book it?" and the booking in the same breath. A prompt rule did not hold. A code rule did: once the agent has asked a question in a turn, write tools are refused until the customer answers. 0 of 10 afterwards.
- **I misread my own timings.** Two numbers looked like a hidden 0.4 s gap. They had different start points. Lesson: always check where each timer starts.

## Talking over it

Real callers interrupt. After 300 ms of real speech (a cough does not count) the agent stops talking, and its memory is cut to the words that had actually come out of the speaker, worked out from the playback clock, since audio leaves the server far faster than it plays. The AI's turn is never cancelled halfway, because a booking request without its result would break the next call; only the voice stops.

## Running it without burning money

A GPU bills every hour it is on. So the deploy is a free, always-on launcher page with a **Start GPU** button: it wakes the pod, shows a warm-up screen while the models load (the cold-start time is not measured yet), then opens the app. The pod stops itself after 15 minutes without a call.

## What's next

- A speech-to-text shoot-out on real recordings (it misheard "पाँच छः साल" once).
- Smart turn detection: knowing "कल… शाम को" is not finished.
- More calls of the same shape: cash-on-delivery confirmation, clinic appointments, address checks.
