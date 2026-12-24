"""The male voice option: Abhay speaks, and every fixed line and prompt uses masculine Hindi forms."""

import asyncio

import pytest

from app.dms.store import connect, seed
from app.dms.tools import DMS
from app.rescue.agent import SPEAKERS, RescueCall, voiced
from app.rescue.brains import KeywordBrain
from app.rescue.cases import TALK, case_for

FEMININE = ["रही हूँ", "देती हूँ", "देखती हूँ", "समझ गई", "नहीं पाई", "rahi hoon", "मीरा", "Meera", "a woman"]


def call(ref: str, voice: str, case: str | None = None) -> RescueCall:
    conn = connect()
    seed(conn)
    return RescueCall(DMS(conn), ref, KeywordBrain(), case=case_for(case, ref) if case else None, voice=voice)


def test_eight_speakers_and_nothing_else():
    assert SPEAKERS == {
        "female": "Nivedita", "male": "Abhay", "us_female": "af_heart", "us_male": "am_michael",
        "us_female_2": "af_bella", "us_male_2": "am_fenrir", "uk_female": "bf_emma", "uk_male": "bm_george",
    }
    with pytest.raises(ValueError):
        call("AWB1001", "robot")


def test_the_female_text_is_untouched():
    assert voiced("मैं बोल रही हूँ", "female") == "मैं बोल रही हूँ"


@pytest.mark.parametrize("ref,case", [("AWB1001", None), (TALK, "free_talk")])
def test_a_male_agent_has_no_feminine_forms_in_its_prompt(ref, case):
    c = call(ref, "male", case)
    prompt = c.system_prompt()
    assert c.speaker == "Abhay"
    assert not [w for w in FEMININE if w in prompt]
    assert "masculine" in prompt


def test_free_talk_with_a_male_voice_is_kabir():
    c = call(TALK, "male", "free_talk")
    t = asyncio.run(c.turn(""))
    assert "कबीर" in t.say and c.brand == "कबीर"
    assert "Kabir" in c.system_prompt()


def test_the_male_delivery_greeting_says_bol_raha_hoon():
    t = asyncio.run(call("AWB1001", "male").turn(""))
    assert "बोल रहा हूँ" in t.say and "रही हूँ" not in t.say  # "बात हो रही है" stays: बात is feminine


def test_the_hindi_greeting_says_the_name_in_devanagari():
    t = asyncio.run(call("AWB1001", "female").turn(""))
    assert "राहुल जी" in t.say and "Rahul" not in t.say


# ---- US voices (Kokoro): the whole call is American English --------------------------------------------------


def has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


@pytest.mark.parametrize("voice,speaker", [("us_female", "af_heart"), ("us_male", "am_michael")])
def test_a_us_voice_greets_in_english_even_for_a_hindi_customer(voice, speaker):
    c = call("AWB1001", voice)  # Rahul's record says Hindi
    t = asyncio.run(c.turn(""))
    assert c.speaker == speaker and c.english
    assert "Rahul" in t.say and not has_devanagari(t.say)
    assert "American English" in c.system_prompt()


def test_us_free_talk_is_ava_or_michael_in_plain_english():
    ava = call(TALK, "us_female", "free_talk")
    t = asyncio.run(ava.turn(""))
    assert "Ava" in t.say and not has_devanagari(t.say) and ava.brand == "Ava"
    assert "Ava" in ava.system_prompt() and "Meera" not in ava.system_prompt()
    assert not has_devanagari(ava.system_prompt())

    michael = call(TALK, "us_male", "free_talk")
    t = asyncio.run(michael.turn(""))
    assert "Michael" in t.say and michael.brand == "Michael"
    assert "a relaxed, warm man" in michael.system_prompt() and "Ava" not in michael.system_prompt()


def test_the_hindi_voices_are_unchanged_by_the_us_mode():
    c = call("AWB1001", "female")
    assert not c.english and "American" not in c.system_prompt()
