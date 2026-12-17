"""Pretend customers, so the agent can be tested on hundreds of calls without a single real person.

ScriptedCustomer  says fixed lines in order, whatever the agent says. Free and repeatable, but it can't
                  react: if the agent asks something unexpected, the script doesn't notice.
LLMCustomer       a language model plays a persona ("busy, wants Saturday evening, will interrupt").
                  It reacts like a person would, which is closer to real calls, and it costs money.
Both end the call by returning None.
"""

from __future__ import annotations

from typing import Any

from app.core.llm import LLMClient

LANG = {"hinglish": "Hinglish in Roman script", "hi": "Hindi in Devanagari script", "en": "Indian English"}


class ScriptedCustomer:
    simulated = True

    def __init__(self, lines: list[str]):
        self.lines = list(lines)

    async def reply(self, agent_said: str) -> str | None:
        return self.lines.pop(0) if self.lines else None


class LLMCustomer:
    simulated = False

    PROMPT = """You are {name}, an Indian customer answering a phone call about {topic}.
Your situation and goal: {persona}
Speak like a real person on the phone: 1 or 2 short sentences, mostly in {language}. Don't volunteer everything
at once; answer what you are asked, and push for your goal. Never mention that you are an AI or that this is a test.
When the agent has confirmed what will happen, or says goodbye, reply with exactly: [END]"""

    def __init__(
        self,
        llm: LLMClient,
        model: str,
        name: str,
        persona: str,
        language: str,
        max_turns: int = 8,
        topic: str = "your parcel from a delivery company",
    ):
        self.llm, self.model, self.max_turns = llm, model, max_turns
        self.system = self.PROMPT.format(
            name=name, topic=topic, persona=persona, language=LANG.get(language, LANG["en"])
        )
        self.history: list[dict[str, Any]] = []  # from the CUSTOMER's point of view: the agent is "user"
        self.turns = 0

    async def reply(self, agent_said: str) -> str | None:
        self.turns += 1
        if self.turns > self.max_turns:
            return None
        self.history.append({"role": "user", "content": agent_said})
        r = await self.llm.chat(
            [{"role": "system", "content": self.system}, *self.history],
            model=self.model,
            temperature=0.7,
            max_tokens=120,
        )
        text = r.content.strip()
        self.history.append({"role": "assistant", "content": text})
        return None if not text or "[END]" in text else text
