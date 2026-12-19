"""Telling Continuity what happened on a follow-up call: one POST per confirmation, and one when the call ends.

    toolbox records a confirmation ──► CallLink.confirmation(c) ──┐
    the agent closes the call      ──► CallLink.finish() ─┐       │   (finish runs ONCE: later calls do nothing)
    the socket closes              ──► CallLink.finish() ─┴──────►├─► spawn(deliver(...))   in the background
                                                                  │
    deliver: POST callback_url, header X-Handoff-Secret, 3 s timeout, up to 3 tries; a failure is LOGGED, never
    raised, so a slow or dead Continuity can never break the call the customer is on.

Continuity is the source of truth: it re-checks every quote against the party turns we send in "call.turns".
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings
from app.handoff.store import JOBS, now

log = logging.getLogger(__name__)
TIMEOUT_S = 3.0
ATTEMPTS = 3  # the first try + 2 retries
BACKOFF_S = 0.5  # wait 0.5 s, then 1 s, between tries
TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests put an httpx.MockTransport here: no real network
_tasks: set[asyncio.Task[Any]] = set()  # running sends (kept so the event loop does not drop them half way)


async def deliver(url: str, payload: dict[str, Any]) -> bool:
    """POST one event. True = Continuity took it. Never raises."""
    secret = get_settings().handoff_secret
    if not secret or not secret.get_secret_value():
        log.warning("handoff event not sent: HANDOFF_SECRET is not set")
        return False
    headers = {"X-Handoff-Secret": secret.get_secret_value()}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=TRANSPORT) as client:
                r = await client.post(url, json=payload, headers=headers)
            if r.status_code < 400:
                return True
            if r.status_code < 500:  # 401, 404, 422: trying again will not help
                log.warning("handoff event %s refused: %s %s", payload.get("event"), r.status_code, r.text[:200])
                return False
            log.warning("handoff event %s: Continuity said %s (try %d)", payload.get("event"), r.status_code, attempt)
        except httpx.HTTPError as e:
            log.warning("handoff event %s: %s (try %d)", payload.get("event"), type(e).__name__, attempt)
        if attempt < ATTEMPTS:
            await asyncio.sleep(BACKOFF_S * attempt)
    return False


def spawn(url: str, payload: dict[str, Any]) -> None:
    """Fire and forget: the call goes on while the event travels."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # no event loop (a plain unit test): nothing can be sent
        log.warning("handoff event %s not sent: no event loop", payload.get("event"))
        return
    task = loop.create_task(deliver(url, payload))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


INTERRUPTED = re.compile(r"\s*…?\s*\[the customer interrupted you[^\]]*\]")


def transcript(messages: list[dict[str, Any]], opening_marker: str) -> list[dict[str, str]]:
    """The call as Continuity wants it: [{"speaker": "agent"|"party", "text"}], from the agent's message history.
    Tool calls and tool results are left out; so is the "[call connected]" marker that starts every call."""
    turns = []
    for m in messages:
        text = m.get("content")
        if not isinstance(text, str) or not text.strip() or text == opening_marker:
            continue
        if m["role"] == "user":
            turns.append({"speaker": "party", "text": text.strip()})
        elif m["role"] == "assistant":
            text = INTERRUPTED.sub("", text).strip()  # barge-in notes are for the model, not the transcript
            if text:
                turns.append({"speaker": "agent", "text": text})
    return turns


@dataclass
class CallLink:
    """One call about one job: knows where to report, and makes sure "ended" goes out exactly once."""

    job: dict[str, Any]
    mode: str  # "earshot:live" (duplex socket) or "earshot:text" (/ws/rescue)
    brain: str  # "keyword" or "llm:<model id>"
    voice: str
    turns: Callable[[], list[dict[str, str]]]  # the transcript so far, read at the moment an event is sent
    started_at: str = field(default_factory=now)
    ended_at: str | None = None
    sent: list[str] = field(default_factory=list)  # event names sent, in order (the tests read this)

    def __post_init__(self) -> None:
        JOBS.set_status(self.job["job_id"], "in_call")

    @property
    def finished(self) -> bool:
        return self.ended_at is not None

    def confirmation(self, confirmation: dict[str, Any]) -> None:
        self._send("confirmation", confirmation)

    def finish(self) -> None:
        """The call is over (the agent closed it, or the socket closed). Safe to call any number of times."""
        if self.finished:
            return
        self.ended_at = now()  # set BEFORE sending: a second finish() sees it and stops here
        JOBS.set_status(self.job["job_id"], "ended")
        self._send("ended")

    def _send(self, event: str, confirmation: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {
            "job_id": self.job["job_id"],
            "task_id": self.job.get("task_id"),
            "load_id": self.job.get("load_id"),
            "event": event,
            "call": {
                "mode": self.mode,
                "brain": self.brain,
                "voice": self.voice,
                "turns": self.turns(),
                "started_at": self.started_at,
                "ended_at": self.ended_at,
            },
        }
        if confirmation is not None:
            payload["confirmation"] = confirmation
        self.sent.append(event)
        url = self.job.get("callback_url")
        if not url:
            log.warning("handoff job %s has no callback_url: %s not sent", self.job["job_id"], event)
            return
        spawn(url, payload)
