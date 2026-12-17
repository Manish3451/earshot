"""The text cleaner: what the voice model receives must be sayable."""

from app.voice.speakable import speakable


def test_strips_markdown_and_emoji():
    assert speakable("**ठीक है** 🙂") == "ठीक है"


def test_dashes_become_pauses():
    assert speakable("कल — शाम") == "कल, शाम"


def test_codes_are_spelled_out():
    assert "A W B 1 0 0 1" in speakable("आपका AWB1001 पार्सल")


def test_plain_text_unchanged():
    assert speakable("जी राहुल जी।") == "जी राहुल जी।"
