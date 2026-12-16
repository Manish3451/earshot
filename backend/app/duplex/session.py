"""One live call: audio in all the time, audio out when the agent talks. The heart of duplex.

Two things run AT THE SAME TIME (that is what makes it duplex, not walkie-talkie):

    LISTENING  (on_audio, for every mic frame)         RESPONDING (a separate asyncio Task per reply)
    frames ─► endpointer ─► speech_end ─┐               utterance ─► STT ─► agent turn ─► per sentence: TTS ─► audio out
                                        └──── starts ──►
    keeps running WHILE the agent speaks  ◄──────────── so in D4 a new speech_start can CANCEL this task (barge-in)

D1 (now): speech that arrives while the agent is replying is reported to the browser but not acted on.
D4: it will cancel the reply (barge-in) and trim the history to what the customer actually heard.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.llm import BudgetExceeded, LLMError
from app.duplex.endpoint import Endpointer, make_endpointer
from app.duplex.speech_client import Speech
from app.rescue.agent import RescueCall
from app.voice.sentences import split_all

log = logging.getLogger(__name__)
SendJson = Callable[[dict[str, Any]], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]
PLAYBACK_MARGIN_S = 0.25  # the browser's own buffering before sound comes out


def ms_since(t: float) -> float:
    return round((time.perf_counter() - t) * 1000, 1)


class DuplexSession:
    def __init__(
        self,
        call: RescueCall,
        speech: Speech,
        send_json: SendJson,
        send_bytes: SendBytes,
        endpointer: Endpointer | None = None,
    ):
        self.call, self.speech = call, speech
        self.send_json, self.send_bytes = send_json, send_bytes
        self.endpointer = endpointer or make_endpointer()
        self.reply: asyncio.Task[None] | None = None  # the agent's current reply, if any
        self.language = call.shipment["language"]

    @property
    def responding(self) -> bool:
        return self.reply is not None and not self.reply.done()

    async def start(self) -> None:
        """The call connects: the agent speaks first."""
        await self.set_state("thinking")
        self.reply = asyncio.create_task(self._respond(None, None))

    # ---- LISTENING: called for every chunk of mic audio --------------------------------------------

    async def on_audio(self, pcm: bytes) -> None:
        if len(pcm) % 2:
            pcm = pcm[:-1]  # 16-bit samples are 2 bytes; never split one
        for ev in self.endpointer.feed(pcm):
            if ev.kind == "speech_start":
                await self.send_json({"type": "user_speech_start", "while_agent_busy": self.responding})
                continue
            # speech_end
            if not ev.audio:
                await self.send_json({"type": "user_speech_end", "ignored": "too short"})
                continue
            if self.responding or self.call.done:
                # D1: one thing at a time. D4 turns this into barge-in.
                await self.send_json({"type": "user_speech_end", "ignored": "agent was busy"})
                continue
            await self.send_json({"type": "user_speech_end", "speech_ms": ev.speech_ms})
            self.reply = asyncio.create_task(self._respond(ev.audio, time.perf_counter()))

    # ---- RESPONDING: hear → think → speak, timed --------------------------------------------------

    async def _respond(self, audio: bytes | None, heard_at: float | None) -> None:
        """heard_at = when the endpointer decided the customer had finished (after the silence window)."""
        timings: dict[str, Any] = {"endpoint_wait_ms": self.endpointer.silence_ms if audio else 0}
        try:
            text = None
            if audio is not None:
                await self.set_state("hearing")
                stt = await self.speech.stt(audio)
                text = (stt.get("text") or "").strip()
                timings["stt_ms"] = ms_since(heard_at)
                await self.send_json({"type": "transcript", "text": text, "model_ms": stt.get("ms")})
                if not text:
                    await self.set_state("listening")
                    return
            await self.set_state("thinking")
            t0 = time.perf_counter()
            turn = await self.call.turn(text)
            timings["agent_ms"] = ms_since(t0)
            await self.send_json({"type": "agent", "turn": turn.to_dict()})
            await self.send_json(self._dms())
            await self.set_state("speaking")
            started_at: float | None = None  # when the first audio byte left: playback starts about then
            audio_s = 0.0  # seconds of agent audio sent so far
            for sentence in split_all(turn.say) or [turn.say]:
                await self.send_json({"type": "audio_start", "text": sentence, "rate": 24_000})
                async for chunk in self.speech.tts(sentence, self.language):
                    if started_at is None:
                        started_at = time.perf_counter()
                        if heard_at is not None:
                            timings["first_audio_ms"] = ms_since(heard_at)  # customer done → first agent sound sent
                    audio_s += len(chunk) / 2 / 24_000
                    await self.send_bytes(chunk)
                await self.send_json({"type": "audio_end", "text": sentence})
            await self.send_json({"type": "turn_timings", "timings": timings})
            # Audio is SENT much faster than it PLAYS (3 s of speech leaves in ~0.1 s). Stay "speaking" until the
            # browser has played it, or the agent's own voice from the speakers could be heard as the customer.
            if started_at is not None:
                await asyncio.sleep(max(0.0, started_at + audio_s + PLAYBACK_MARGIN_S - time.perf_counter()))
            await self.set_state("ended" if self.call.done else "listening")
        except asyncio.CancelledError:
            raise  # D4: a barge-in cancels this task
        except BudgetExceeded:
            await self.send_json({"type": "error", "message": "spending cap reached on this server"})
        except LLMError as e:
            log.warning("duplex model error: %s", e)
            await self.send_json({"type": "error", "message": "the model did not answer; say it again"})
            await self.set_state("listening")
        except Exception as e:  # the speech service is down, or similar: tell the browser, keep the call alive
            log.warning("duplex reply failed: %s", e)
            await self.send_json({"type": "error", "message": f"speech service problem: {type(e).__name__}"})
            await self.set_state("listening")

    async def set_state(self, state: str) -> None:
        await self.send_json({"type": "state", "state": state})

    def _dms(self) -> dict[str, Any]:
        from app.api.rescue_routes import snapshot  # the same snapshot the text call uses

        return snapshot(self.call.dms, self.call.awb)

    async def close(self) -> None:
        if self.responding and self.reply:
            self.reply.cancel()
