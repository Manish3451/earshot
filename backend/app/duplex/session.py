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
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.core.llm import BudgetExceeded, LLMError
from app.duplex.endpoint import Endpointer, make_endpointer
from app.ports import Speech
from app.rescue.agent import RescueCall
from app.voice.sentences import SentenceSplitter
from app.voice.speakable import speakable

log = logging.getLogger(__name__)
SendJson = Callable[[dict[str, Any]], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]
PLAYBACK_MARGIN_S = 0.25  # the browser's own buffering before sound comes out
# Short lines that come back again and again (the greeting's first sentence, "बस एक सेकंड।") are made once and
# replayed from memory. Keyed by speech adapter, text and language, so a new voice never replays an old one's audio.
AUDIO_CACHE: OrderedDict[tuple[str, str, str], list[bytes]] = OrderedDict()
AUDIO_CACHE_SIZE, CACHE_MAX_CHARS = 64, 60
# Said the instant the customer stops (from the cache: ~3 ms), while hearing and thinking still run: the caller knows
# they were heard. It hides the wait, it does not remove it. INSTANT_ACK=false turns it off.
ACK = {"en": "Okay.", "hi": "जी।"}


@dataclass
class _Voice:
    """What has been spoken in this reply: when the first sound left, and how many seconds were sent."""

    started_at: float | None = None
    audio_s: float = 0.0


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
        instant_ack: bool = False,
    ):
        self.call, self.speech = call, speech
        self.send_json, self.send_bytes = send_json, send_bytes
        self.endpointer = endpointer or make_endpointer()
        self.reply: asyncio.Task[None] | None = None  # the agent's current reply, if any
        self.early: tuple[int, asyncio.Task[dict]] | None = None  # (pause number, transcript started at 200 ms)
        self.language = call.shipment["language"]
        self.ack = ACK["en" if self.language == "en" else "hi"] if instant_ack else None

    @property
    def responding(self) -> bool:
        return self.reply is not None and not self.reply.done()

    async def start(self) -> None:
        """The call connects: the agent speaks first (a fixed greeting), and the model connection opens meanwhile."""
        warm = getattr(self.call.brain, "warm", None)
        if warm is not None:
            asyncio.create_task(warm())  # TCP + TLS to the model provider now, not on the customer's first turn
        await self.set_state("thinking")
        self.reply = asyncio.create_task(self._respond(None, time.perf_counter()))

    # ---- LISTENING: called for every chunk of mic audio --------------------------------------------

    async def on_audio(self, pcm: bytes) -> None:
        if len(pcm) % 2:
            pcm = pcm[:-1]  # 16-bit samples are 2 bytes; never split one
        for ev in self.endpointer.feed(pcm):
            if ev.kind == "maybe_end":  # 200 ms quiet: start transcribing now, decide at 400 ms
                if not self.responding and not self.call.done:
                    self._drop_early()
                    self.early = (ev.pause, asyncio.create_task(self.speech.stt(ev.audio)))
                continue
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
            early = None
            if self.early and self.early[0] == ev.pause:  # same pause: nothing was said since the early start
                early, self.early = self.early[1], None
            self._drop_early()
            self.reply = asyncio.create_task(self._respond(ev.audio, time.perf_counter(), early))

    def _drop_early(self) -> None:
        if self.early:
            self.early[1].cancel()  # they kept talking: that transcript is of half a sentence
            self.early = None

    # ---- RESPONDING: hear → think → speak, timed --------------------------------------------------

    async def _respond(
        self, audio: bytes | None, heard_at: float | None, early_stt: asyncio.Task[dict] | None = None
    ) -> None:
        """heard_at = when the endpointer decided the customer had finished (after the silence window)."""
        timings: dict[str, Any] = {"endpoint_wait_ms": self.endpointer.silence_ms if audio else 0}
        ack: asyncio.Task[None] | None = None
        try:
            text = None
            if audio is not None and self.ack:
                ack = asyncio.create_task(self._say_ack(heard_at, timings))  # plays while we hear and think
            if audio is not None:
                await self.set_state("hearing")
                stt = await early_stt if early_stt else await self.speech.stt(audio)
                timings["early_stt"] = early_stt is not None
                text = (stt.get("text") or "").strip()
                timings["stt_ms"] = ms_since(heard_at)
                await self.send_json({"type": "transcript", "text": text, "model_ms": stt.get("ms")})
                if not text:
                    await self.set_state("listening")
                    return
            await self.set_state("thinking")
            # The pipeline: AI words ─► sentence splitter ─► queue ─► speaker task (TTS ─► browser).
            # The speaker starts on the FIRST finished sentence while the AI is still writing the rest.
            t0 = time.perf_counter()
            splitter, queue = SentenceSplitter(early_first=True), asyncio.Queue[str | None]()
            voice = _Voice()

            def emit(sentences: list[str]) -> None:
                for sentence in sentences:
                    timings.setdefault("first_sentence_ms", ms_since(t0))  # brain time until a speakable sentence
                    queue.put_nowait(sentence)

            async def on_say(piece: str) -> None:
                emit(splitter.feed(piece))

            speaker = asyncio.create_task(self._speak(queue, voice, heard_at, timings, ack))
            try:
                turn = await self.call.turn(text, on_say)
                emit(splitter.flush())
            except BaseException:
                speaker.cancel()
                raise
            finally:
                queue.put_nowait(None)  # "no more sentences"
            timings["agent_ms"] = ms_since(t0)
            if turn.first_text_ms is not None:
                timings["llm_first_text_ms"] = turn.first_text_ms
            await self.send_json({"type": "agent", "turn": turn.to_dict()})
            await self.send_json(self._dms())
            await speaker
            await self.send_json({"type": "turn_timings", "timings": timings})
            # Audio is SENT much faster than it PLAYS (3 s of speech leaves in ~0.1 s). Stay "speaking" until the
            # browser has played it, or the agent's own voice from the speakers could be heard as the customer.
            if voice.started_at is not None:
                await asyncio.sleep(
                    max(0.0, voice.started_at + voice.audio_s + PLAYBACK_MARGIN_S - time.perf_counter())
                )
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

    async def _say_ack(self, heard_at: float | None, timings: dict[str, Any]) -> None:
        assert self.ack is not None
        await self.send_json({"type": "audio_start", "text": self.ack, "rate": 24_000, "ack": True})
        async for chunk in self._audio(self.ack):
            if heard_at is not None:
                timings.setdefault("ack_audio_ms", ms_since(heard_at))
            await self.send_bytes(chunk)
        await self.send_json({"type": "audio_end", "text": self.ack, "ack": True})

    async def _speak(
        self,
        queue: asyncio.Queue[str | None],
        voice: _Voice,
        heard_at: float | None,
        timings: dict[str, Any],
        ack: asyncio.Task[None] | None = None,
    ) -> None:
        """Speak sentences as they arrive, in order, until the None that says the reply is complete."""
        while (sentence := await queue.get()) is not None:
            if ack is not None:
                await ack  # the "जी।" goes out first, whole: two voices must never interleave on the line
                ack = None
            if voice.started_at is None:
                await self.set_state("speaking")
            await self.send_json({"type": "audio_start", "text": sentence, "rate": 24_000})
            async for chunk in self._audio(sentence):
                if voice.started_at is None:
                    voice.started_at = time.perf_counter()  # playback starts about now
                    if heard_at is not None:
                        timings["first_audio_ms"] = ms_since(heard_at)  # customer done → first agent sound sent
                voice.audio_s += len(chunk) / 2 / 24_000
                await self.send_bytes(chunk)
            await self.send_json({"type": "audio_end", "text": sentence})

    async def _audio(self, sentence: str) -> AsyncIterator[bytes]:
        """The voice for one sentence: from the cache if this short line was made before, else made now."""
        sentence = speakable(sentence)
        key = (type(self.speech).__name__, sentence, self.language)
        if key in AUDIO_CACHE:
            AUDIO_CACHE.move_to_end(key)
            for chunk in AUDIO_CACHE[key]:
                yield chunk
            return
        chunks: list[bytes] = []
        if not sentence:
            return  # only an emoji or a dash: nothing to say
        async for chunk in self.speech.tts(sentence, self.language):
            chunks.append(chunk)
            yield chunk
        if len(sentence) <= CACHE_MAX_CHARS:  # only short, likely-to-repeat lines; whole replies stay fresh
            AUDIO_CACHE[key] = chunks
            while len(AUDIO_CACHE) > AUDIO_CACHE_SIZE:
                AUDIO_CACHE.popitem(last=False)

    async def set_state(self, state: str) -> None:
        await self.send_json({"type": "state", "state": state})

    def _dms(self) -> dict[str, Any]:
        from app.api.rescue_routes import snapshot  # the same snapshot the text call uses

        return snapshot(self.call.dms, self.call.awb)

    async def close(self) -> None:
        self._drop_early()
        if self.responding and self.reply:
            self.reply.cancel()
