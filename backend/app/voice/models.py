"""Where reply tokens come from: a real model through OpenRouter, or a clearly labelled simulation.

The simulation exists so the demo and the load test run with no key and no cost. Its timings are
made up on purpose (fixed first-token delay, fixed speed), so it measures OUR server, never a model.
"""

from __future__ import annotations

import asyncio
import hashlib
import random
from collections.abc import AsyncIterator
from typing import Any, Protocol

from app.core.llm import LLMClient


class ReplyModel(Protocol):
    name: str
    simulated: bool

    def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]: ...


class OpenRouterModel:
    simulated = False

    def __init__(self, llm: LLMClient, model: str | None = None, max_tokens: int = 220):
        self.llm, self.max_tokens = llm, max_tokens
        self.name = model or llm.settings.llm_model

    def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        return self.llm.stream(messages, model=self.name, temperature=0.4, max_tokens=self.max_tokens)


SCRIPTED = [
    "Haan ji, bilkul. Aapka order abhi pack ho raha hai aur lagbhag 20 minute mein pahunch jayega. Kuch aur chahiye?",
    "Theek hai, main check karti hoon. Paracetamol 500 mg stock mein hai, ek strip 30 rupaye ki hai. Add kar doon?",
    "Sorry, yeh item abhi available nahi hai. Main aapko iska alternative suggest kar sakti hoon. Batayein?",
    "आपका ऑर्डर कन्फर्म हो गया है। डिलीवरी शाम सात बजे तक हो जाएगी। धन्यवाद!",
    "Of course. Your refund of 450 rupees has been started. It usually reaches your account in 3 to 5 days.",
]


class SimulatedModel:
    """Streams a canned reply word by word: first token after first_token_s, then one word every word_s."""

    name = "simulated (no key)"
    simulated = True

    def __init__(self, first_token_s: float = 0.45, word_s: float = 0.035, jitter: float = 0.2):
        self.first_token_s, self.word_s, self.jitter = first_token_s, word_s, jitter

    async def stream(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        text = messages[-1]["content"]
        digest = hashlib.sha256(text.encode()).digest()
        reply = SCRIPTED[digest[0] % len(SCRIPTED)]
        rng = random.Random(digest)
        await asyncio.sleep(self.first_token_s * (1 + rng.uniform(-self.jitter, self.jitter)))
        words = reply.split(" ")
        for i, word in enumerate(words):
            yield word if i == 0 else " " + word
            await asyncio.sleep(self.word_s * (1 + rng.uniform(-self.jitter, self.jitter)))
