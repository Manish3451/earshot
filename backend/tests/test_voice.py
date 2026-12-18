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


def test_two_speakers_and_nothing_else():
    assert SPEAKERS == {"female": "Nivedita", "male": "Abhay"}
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
