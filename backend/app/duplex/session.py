"""One live call: audio in all the time, audio out when the agent talks. The heart of duplex.

Two things run AT THE SAME TIME (that is what makes it duplex, not walkie-talkie):

    LISTENING  (on_audio, for every mic frame)         RESPONDING (a separate asyncio Task per reply)
    frames ─► endpointer ─► speech_end ─┐               utterance ─► STT ─► agent turn ─► per sentence: TTS ─► audio out
                                        └──── starts ──►
    keeps running WHILE the agent speaks  ◄──────────── so 300 ms of customer speech can CANCEL this task (barge-in)

Barge-in: the reply task is cancelled (no more audio leaves), the browser drops what it has queued, and the agent's
history is cut to what the customer actually heard. The model's turn itself is never cut in half (that could leave a
tool call without its result): it finishes quietly in the background, and the next turn waits for it.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.llm import BudgetExceeded, LLMError
from app.duplex.endpoint import Endpointer, Event, make_endpointer
from app.duplex.turn import WAIT_MS, wait_for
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
ACK = {"en": ["Okay.", "Right.", "Mm-hm."], "hi": ["अच्छा।", "हम्म।", "जी।"]}  # rotated: one "जी।" every turn grated
CHAT_ACK = ["हम्म।", "अच्छा!", "ओह।"]  # free talk: a friend, so no formal "जी।"
CHAT_ACK_EN = ["Hmm.", "Oh!", "Right."]  # free talk with a US voice
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Live words: while the customer talks, the audio so far is transcribed again every LIVE_EVERY_S and shown in grey.
# Only one at a time, and none during a pause, so the final transcript (which the answer waits for) gets the GPU.
LIVE_EVERY_S, LIVE_MIN_S = 1.2, 0.6  # 0.7 s queued live requests ahead of the early transcript (pod, 2026-12-17)
# The early transcript decides how long to wait (smart turn). If it is not back by this much silence, stop waiting:
# measured 240 ms alone, 510-870 ms with 3 transcriptions at once, and some real turns waited the whole 1.2 s.
JUDGE_LIMIT_MS = 700
# After the first sentence, keep joining new sentences while at least this much audio is still left to play: Maya 2
# needs about 0.2 s to start a new piece, so 0.5 s leaves room and the customer hears no gap.
GATHER_SPARE_S = 0.5


@dataclass
class _Voice:
    """What has been spoken in this reply: when the first sound left, how many seconds were sent, and where each
    sentence starts in that audio (so a barge-in can tell how much the customer heard)."""

    started_at: float | None = None
    audio_s: float = 0.0
    parts: list[tuple[str, float]] = field(default_factory=list)  # (sentence, its start in seconds of audio)

    def heard(self, now: float) -> str:
        """The words that had come out of the speaker by `now`: whole sentences, then part of the one cut off."""
        if self.started_at is None:
            return ""
        played = now - self.started_at - PLAYBACK_MARGIN_S
        out = []
        for i, (text, at) in enumerate(self.parts):
            if at >= played:
                break
            end = self.parts[i + 1][1] if i + 1 < len(self.parts) else self.audio_s
            if end <= played:
                out.append(text)
            else:  # cut off in the middle: keep the share of words that fits the time played
                words = text.split()
                out.append(" ".join(words[: int(len(words) * (played - at) / max(end - at, 1e-6))]))
        return " ".join(w for w in out if w)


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
        barge_in: bool = False,
        live_words: bool = False,
        smart_turn: bool = False,
    ):
        self.call, self.speech = call, speech
        self.send_json, self.send_bytes = send_json, send_bytes
        self.endpointer = endpointer or make_endpointer()
        self.reply: asyncio.Task[None] | None = None  # the agent's current reply, if any
        self.early: tuple[int, asyncio.Task[dict]] | None = None  # (pause number, transcript started at 200 ms)
        self.barge_in = barge_in
        self.live_words = live_words
        self.smart_turn = smart_turn
        self.judging: asyncio.Task[None] | None = None
        self.live_task: asyncio.Task[None] | None = None
        self.utterance = 0  # counts utterances, so a late live result never lands on the next one
        self.voice: _Voice | None = None  # the current reply's spoken audio
        self.thinking: asyncio.Task[Any] | None = None  # the current reply's model turn
        self.ack_task: asyncio.Task[None] | None = None
        self.settling: asyncio.Task[None] | None = None  # after a barge-in: waits for the turn, then trims history
        self.carry: str | None = None  # half a sentence taken back: joined to the customer's next words
        self.language = call.shipment["language"]
        self.stt_language = "English" if call.english else "Hindi"  # a US voice: transcribe English only
        self.chat = call.case is not None and call.case.kind == "chat"
        if self.chat:
            acks = CHAT_ACK_EN if call.english else CHAT_ACK
        else:
            acks = ACK["en" if self.language == "en" else "hi"]
        self.acks = acks if instant_ack else []
        self.ack: str | None = self.acks[0] if self.acks else None
        self.acks_said = 0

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
                    self.early = (ev.pause, asyncio.create_task(self._timed_stt(ev.audio)))
                    if self.smart_turn:  # don't end at 400 ms by the clock: the words decide (see _judge)
                        self.endpointer.hold(JUDGE_LIMIT_MS)
                        self.judging = asyncio.create_task(self._judge(ev.pause, self.early[1]))
                continue
            if ev.kind == "speech_confirmed":  # 300 ms of real speech
                if self.barge_in and self.responding and not self.call.done:
                    await self._interrupt()
                continue
            if ev.kind == "speech_start":
                await self.send_json({"type": "user_speech_start", "while_agent_busy": self.responding})
                self.utterance += 1
                if self.live_words and not self.call.done:
                    self._stop_live()
                    self.live_task = asyncio.create_task(self._live(self.utterance))
                continue
            await self._ended(ev)

    async def _judge(self, pause: int, early: asyncio.Task[dict]) -> None:
        """Smart turn: once the early transcript is in, keep listening if it sounds unfinished; else the 400 ms rule."""
        try:
            text = ((await early).get("text") or "").strip()
        except Exception:  # noqa: BLE001 - no transcript: fall back to ending the turn now
            text = ""
        if self.endpointer.pause != pause or self.responding:
            return  # they spoke again (a new pause will be judged), or the turn already ended
        verdict = wait_for(text) if text else "finished"
        if verdict != "finished":  # "…कल शाम को और" (1.2 s) or "hello आप कौन" (0.8 s): keep listening
            self.endpointer.hold(WAIT_MS[verdict])
            await self.send_json({"type": "turn_hold", "text": text, "verdict": verdict, "max_ms": WAIT_MS[verdict]})
            return
        # Sounds finished: back to the normal 400 ms rule. Never sooner: a real call showed "…बोल रहा हूँ" (a whole
        # sentence) followed by "कल शाम को भेज दीजिए" after a 0.3 s pause. Only an audio model may answer sooner.
        ev = self.endpointer.release()
        if ev is not None:
            await self._ended(ev)

    async def _ended(self, ev: Event) -> None:
        """The customer's turn is over (by the clock, or because smart turn decided): answer it."""
        self._stop_live()
        if not ev.audio:
            await self.send_json({"type": "user_speech_end", "ignored": "too short"})
            return
        if self.responding or self.call.done:
            # one reply at a time (talking over the agent is handled by speech_confirmed → barge-in)
            await self.send_json({"type": "user_speech_end", "ignored": "agent was busy"})
            return
        await self.send_json({"type": "user_speech_end", "speech_ms": ev.speech_ms})
        early = None
        if self.early and self.early[0] == ev.pause:  # same pause: nothing was said since the early start
            early, self.early = self.early[1], None
        self._drop_early()
        self.reply = asyncio.create_task(self._respond(ev.audio, time.perf_counter(), early, ev.quiet_ms))

    async def _live(self, utterance: int) -> None:
        """Words on screen while the customer is still talking."""
        while True:
            await asyncio.sleep(LIVE_EVERY_S)
            if self.responding or self.endpointer.quiet_ms > 0 or self.early:
                continue  # agent talking (maybe echo), a pause (the final transcript is coming), or STT busy
            audio = self.endpointer.so_far()
            if len(audio) / 2 / 16_000 < LIVE_MIN_S:
                continue
            try:
                text = ((await self.speech.stt(audio, self.stt_language)).get("text") or "").strip()
            except Exception:  # noqa: BLE001 - live words are a nicety; the real transcript still comes
                continue
            if text and utterance == self.utterance and self.endpointer.speaking:
                await self.send_json({"type": "partial", "text": text})

    def _stop_live(self) -> None:
        if self.live_task is not None:
            self.live_task.cancel()
            self.live_task = None

    async def _timed_stt(self, audio: bytes) -> dict:
        t = time.perf_counter()
        out = dict(await self.speech.stt(audio, self.stt_language))
        out["took_ms"] = ms_since(t)  # in the call log: is the GPU keeping up?
        return out

    def _drop_early(self) -> None:
        if self.early:
            self.early[1].cancel()  # they kept talking: that transcript is of half a sentence
            self.early = None

    # ---- RESPONDING: hear → think → speak, timed --------------------------------------------------

    async def _respond(
        self,
        audio: bytes | None,
        heard_at: float | None,
        early_stt: asyncio.Task[dict] | None = None,
        waited_ms: float | None = None,
    ) -> None:
        """heard_at = when the endpointer decided the customer had finished (after the silence window)."""
        wait = waited_ms if waited_ms is not None else self.endpointer.silence_ms
        timings: dict[str, Any] = {"endpoint_wait_ms": round(wait) if audio else 0}  # silence before we answered
        ack: asyncio.Task[None] | None = None
        self.thinking, self.voice, self.agent_shown = None, None, False  # nothing of THIS reply exists yet
        try:
            text = None
            if audio is not None and self.ack:
                ack = self.ack_task = asyncio.create_task(
                    self._say_ack(heard_at, timings)
                )  # plays while we hear and think
            if audio is not None:
                await self.set_state("hearing")
                stt = await early_stt if early_stt else await self.speech.stt(audio, self.stt_language)
                timings["early_stt"] = early_stt is not None
                if "took_ms" in stt:
                    timings["early_stt_took_ms"] = stt["took_ms"]
                text = (stt.get("text") or "").strip()
                timings["stt_ms"] = ms_since(heard_at)
                await self.send_json({"type": "transcript", "text": text, "model_ms": stt.get("ms")})
                if self.settling is not None:
                    await self.settling
                if self.carry and text:  # they were still talking: ONE turn, both halves
                    text, self.carry = f"{self.carry} {text}", None
                    await self.send_json({"type": "transcript_merged", "text": text})
                if not text:
                    await self.set_state("listening")
                    return
            await self.set_state("thinking")
            # The pipeline: AI words ─► sentence splitter ─► queue ─► speaker task (TTS ─► browser).
            # The speaker starts on the FIRST finished sentence while the AI is still writing the rest.
            t0 = time.perf_counter()
            splitter, queue = SentenceSplitter(early_first=True), asyncio.Queue[str | None]()
            voice = self.voice = _Voice()

            def emit(sentences: list[str]) -> None:
                for sentence in sentences:
                    timings.setdefault("first_sentence_ms", ms_since(t0))  # brain time until a speakable sentence
                    queue.put_nowait(sentence)

            async def on_say(piece: str) -> None:
                emit(splitter.feed(piece))

            if self.settling is not None:
                await self.settling  # an interrupted turn must finish (and be trimmed) before the next one starts
            speaker = asyncio.create_task(self._speak(queue, voice, heard_at, timings, ack))
            try:
                # shield: a barge-in cancels THIS task (and the speaker), but the model's turn runs to its end
                self.thinking = asyncio.create_task(self.call.turn(text, on_say))
                turn = await asyncio.shield(self.thinking)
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
            self.agent_shown = True
            await self.send_json(self._dms())
            try:
                await speaker
            except asyncio.CancelledError:
                speaker.cancel()
                raise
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
        self.ack = self.acks[self.acks_said % len(self.acks)]  # अच्छा → हम्म → जी → अच्छा …
        self.acks_said += 1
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
        """Speak sentences as they arrive, in order, until the None that says the reply is complete.

        The first sentence goes alone (the voice starts at once). After that, sentences are joined and voiced in one
        piece, so the tune flows across them instead of restarting at every full stop (the user's pick, 2026-12-17:
        voice_try/B_first_alone_rest_together.wav). We gather only while the audio already sent covers the wait.
        """
        finished = False
        while not finished and (sentence := await queue.get()) is not None:
            if voice.started_at is not None:
                sentence, finished = await self._gather(sentence, queue, voice)
            if ack is not None:
                await ack  # the "जी।" goes out first, whole: two voices must never interleave on the line
                ack = None
            if voice.started_at is None:
                await self.set_state("speaking")
            await self.send_json({"type": "audio_start", "text": sentence, "rate": 24_000})
            voice.parts.append((sentence, voice.audio_s))
            async for chunk in self._audio(sentence):
                if voice.started_at is None:
                    voice.started_at = time.perf_counter()  # playback starts about now
                    if heard_at is not None:
                        timings["first_audio_ms"] = ms_since(heard_at)  # customer done → first agent sound sent
                voice.audio_s += len(chunk) / 2 / 24_000
                await self.send_bytes(chunk)
            await self.send_json({"type": "audio_end", "text": sentence})

    @staticmethod
    async def _gather(first: str, queue: asyncio.Queue[str | None], voice: _Voice) -> tuple[str, bool]:
        """Join the sentences that arrive while the customer is still hearing earlier audio. (text, reply finished?)"""
        parts = [first]
        while True:
            assert voice.started_at is not None
            left = voice.started_at + voice.audio_s - time.perf_counter()  # audio still playing for the customer
            try:
                nxt = queue.get_nowait() if left <= GATHER_SPARE_S else None
                if nxt is None and left > GATHER_SPARE_S:
                    nxt = await asyncio.wait_for(queue.get(), timeout=left - GATHER_SPARE_S)
            except (asyncio.QueueEmpty, TimeoutError):
                return " ".join(parts), False  # nothing more yet: speak what we have, before a gap opens
            if nxt is None:
                return " ".join(parts), True  # the reply is complete
            parts.append(nxt)

    async def _audio(self, sentence: str) -> AsyncIterator[bytes]:
        """The voice for one sentence: from the cache if this short line was made before, else made now."""
        sentence = speakable(sentence)
        # Free talk follows the caller's language, so each sentence is voiced in its own script's language: an
        # English reply in English letters must not be read by the Hindi voice. The cases keep the record's language.
        lang = ("hi" if DEVANAGARI.search(sentence) else "en") if self.chat else self.language
        key = (type(self.speech).__name__, sentence, lang, self.call.speaker)
        if key in AUDIO_CACHE:
            AUDIO_CACHE.move_to_end(key)
            for chunk in AUDIO_CACHE[key]:
                yield chunk
            return
        chunks: list[bytes] = []
        if not sentence:
            return  # only an emoji or a dash: nothing to say
        async for chunk in self.speech.tts(sentence, lang, self.call.speaker):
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

        return snapshot(self.call.dms, self.call.awb, self.call.case)

    async def _interrupt(self) -> None:
        """Barge-in: stop talking NOW, and remember only what the customer heard."""
        assert self.reply is not None
        heard = self.voice.heard(time.perf_counter()) if self.voice else ""
        still_talking = heard == "" and self.thinking is not None  # not a word of the answer reached them yet
        self.reply.cancel()
        if self.ack_task is not None:
            self.ack_task.cancel()
        # The browser drops the audio it has queued. shown: the agent's line is already on screen (mark it, not add it)
        await self.send_json(
            {"type": "barge_in", "heard": heard, "shown": self.agent_shown, "continued": still_talking}
        )
        await self.set_state("listening")
        self.settling = asyncio.create_task(self._settle(self.thinking, heard, self.agent_shown, still_talking))

    async def _settle(
        self, thinking: asyncio.Task[Any] | None, heard: str, shown: bool, continued: bool = False
    ) -> None:
        try:
            if thinking is None:
                return  # cut off while still hearing: the model never saw this turn, there is nothing to trim
            try:
                turn = await thinking
            except Exception:  # noqa: BLE001 - the old reply's error; the call goes on
                return
            if continued and (half := self.call.take_back()) is not None:
                self.carry = half  # the next transcript is joined to it: "hello आप कौन" + "कहाँ से बोल रहे हैं"
                await self.send_json({"type": "turn_taken_back", "text": half})
                return
            self.call.interrupted(heard)
            if not shown:
                await self.send_json({"type": "agent", "turn": turn.to_dict(), "interrupted": True, "heard": heard})
            await self.send_json(self._dms())
        finally:
            self.settling = None

    async def close(self) -> None:
        if self.judging is not None:
            self.judging.cancel()
        self._drop_early()
        self._stop_live()
        if self.responding and self.reply:
            self.reply.cancel()
