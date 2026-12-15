"""One conversational turn, timed with a monotonic clock.

    received ──► first token ──► first sentence ready ──► ... ──► last token
       0 ms        ttft_ms         first_sentence_ms               total_ms

Two ways to hand the reply to the speaker:
    stream   send each sentence the moment it is complete   (speech can start at first_sentence_ms)
    full     wait for the whole reply, then send everything (speech can start at total_ms)
The model call is identical; only when we release text differs.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from app.voice.models import ReplyModel
from app.voice.sentences import SentenceSplitter

MODES = ("stream", "full")
HISTORY_MESSAGES = 8  # short-term memory: the last 4 exchanges

SYSTEM = """You are Earshot, the voice assistant of a neighbourhood pharmacy and grocery shop in India.
You are SPEAKING, not writing: reply in 1 to 3 short sentences, no lists, no markdown, no emoji.
Mirror the customer's language: Hinglish in Roman script if they write Hinglish, Hindi in Devanagari if they
write Devanagari, English if they write English. Say numbers the way people say them ("250 rupaye").
If you do not know an order's real status or a price, say so and offer to check; never make up specifics.
Never give medical dosage advice beyond what is printed on the pack; suggest asking the pharmacist."""

Send = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class Timings:
    mode: str
    model: str
    simulated: bool
    ttft_ms: float | None = None
    first_sentence_ms: float | None = None
    total_ms: float = 0.0
    sentences: int = 0
    chars: int = 0
    sentence_ms: list[float] = field(default_factory=list)

    @property
    def speak_at_ms(self) -> float | None:
        """When the speaker could start: first sentence when streaming, the full reply otherwise."""
        return self.first_sentence_ms if self.mode == "stream" else self.total_ms

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "speak_at_ms": self.speak_at_ms}


def messages_for(history: list[dict[str, str]], text: str) -> list[dict[str, Any]]:
    return [{"role": "system", "content": SYSTEM}, *history[-HISTORY_MESSAGES:], {"role": "user", "content": text}]


async def run_turn(model: ReplyModel, history: list[dict[str, str]], text: str, mode: str, send: Send) -> Timings:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    start = time.perf_counter()
    ms = lambda: round((time.perf_counter() - start) * 1000, 1)  # noqa: E731
    t = Timings(mode, model.name, model.simulated)
    splitter = SentenceSplitter()
    held: list[str] = []  # full mode keeps sentences here until the end
    reply = []

    async def release(sentence: str) -> None:
        at = ms()
        if t.first_sentence_ms is None:
            t.first_sentence_ms = at
        t.sentence_ms.append(at)
        t.sentences += 1
        if mode == "stream":
            await send({"type": "sentence", "text": sentence, "at_ms": at})
        else:
            held.append(sentence)

    async for piece in model.stream(messages_for(history, text)):
        if t.ttft_ms is None:
            t.ttft_ms = ms()
        reply.append(piece)
        await send({"type": "delta", "text": piece})
        for sentence in splitter.feed(piece):
            await release(sentence)
    for sentence in splitter.flush():
        await release(sentence)
    t.total_ms = ms()
    full = "".join(reply).strip()
    t.chars = len(full)
    if mode == "full":
        for sentence in held:
            await send({"type": "sentence", "text": sentence, "at_ms": t.total_ms})
    history += [{"role": "user", "content": text}, {"role": "assistant", "content": full}]
    del history[:-HISTORY_MESSAGES]
    return t


# --- checks for a spoken reply (used by the eval) ---------------------------------------------

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")


def script_of(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "none"
    dev = sum(1 for c in letters if DEVANAGARI.match(c))
    return "devanagari" if dev / len(letters) > 0.5 else "latin"


def voice_checks(reply: str, expected_script: str) -> dict[str, bool]:
    from app.voice.sentences import split_all

    return {
        "script_matches": script_of(reply) == expected_script,
        "short": len(split_all(reply)) <= 3 and len(reply.split()) <= 60,
        "no_markdown": not re.search(r"[*#`]|^\s*([-•]|\d+\.)\s", reply, re.M),
        "no_emoji": not EMOJI.search(reply),
    }
