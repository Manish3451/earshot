import pytest

from app.voice.models import SimulatedModel
from app.voice.turn import HISTORY_MESSAGES, messages_for, run_turn, script_of, voice_checks

FAST = SimulatedModel(first_token_s=0.01, word_s=0.002, jitter=0.0)


class Recorder:
    def __init__(self):
        self.events = []

    async def __call__(self, event):
        self.events.append(event)


async def test_stream_mode_releases_sentences_before_the_reply_ends():
    rec, history = Recorder(), []
    t = await run_turn(FAST, history, "Mera order kab aayega?", "stream", rec)
    sentences = [e for e in rec.events if e["type"] == "sentence"]
    assert t.sentences == len(sentences) >= 2
    assert t.ttft_ms <= t.first_sentence_ms < t.total_ms
    assert sentences[0]["at_ms"] < t.total_ms
    assert t.speak_at_ms == t.first_sentence_ms


async def test_full_mode_holds_everything_until_the_end():
    rec = Recorder()
    t = await run_turn(FAST, [], "Mera order kab aayega?", "full", rec)
    sentences = [e for e in rec.events if e["type"] == "sentence"]
    last_delta = max(i for i, e in enumerate(rec.events) if e["type"] == "delta")
    first_sentence = min(i for i, e in enumerate(rec.events) if e["type"] == "sentence")
    assert first_sentence > last_delta
    assert all(e["at_ms"] == t.total_ms for e in sentences)
    assert t.speak_at_ms == t.total_ms


async def test_memory_keeps_only_the_last_exchanges():
    history = []
    for i in range(10):
        await run_turn(FAST, history, f"sawaal {i}", "stream", Recorder())
    assert len(history) == HISTORY_MESSAGES
    assert history[-2] == {"role": "user", "content": "sawaal 9"}
    msgs = messages_for(history, "naya sawaal")
    assert msgs[0]["role"] == "system" and msgs[-1]["content"] == "naya sawaal"


async def test_unknown_mode():
    with pytest.raises(ValueError):
        await run_turn(FAST, [], "hi", "later", Recorder())


def test_script_detection():
    assert script_of("आपका ऑर्डर आ गया") == "devanagari"
    assert script_of("Aapka order aa gaya") == "latin"
    assert script_of("123") == "none"


def test_voice_checks():
    good = voice_checks("Haan ji, aapka order 20 minute mein aayega. Kuch aur?", "latin")
    assert all(good.values())
    bad = voice_checks("**Order status:**\n- Packed\n- Shipped 🚚", "latin")
    assert not bad["no_markdown"] and not bad["no_emoji"]
    assert not voice_checks("Order aa gaya.", "devanagari")["script_matches"]
    assert voice_checks("Total 30. Okay?", "latin")["no_markdown"]  # a number before a full stop is not a list
