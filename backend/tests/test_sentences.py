import pytest

from app.voice.sentences import SentenceSplitter, split_all


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Haan ji. Aapka order aa gaya hai.", ["Haan ji.", "Aapka order aa gaya hai."]),
        ("आपका ऑर्डर कन्फर्म हो गया है। धन्यवाद!", ["आपका ऑर्डर कन्फर्म हो गया है।", "धन्यवाद!"]),
        ("Delivery 2.5 km door hai. Theek hai?", ["Delivery 2.5 km door hai.", "Theek hai?"]),
        ("Price Rs. 250 hai. Add karun?", ["Price Rs. 250 hai.", "Add karun?"]),
        ("Sach mein?! Bahut badhiya.", ["Sach mein?!", "Bahut badhiya."]),
        ("Pehli line\nDoosri line", ["Pehli line", "Doosri line"]),
        ("", []),
    ],
)
def test_split(text, expected):
    assert split_all(text) == expected


def test_streaming_one_character_at_a_time_gives_the_same_answer():
    text = "Dr. Mehta ki parchi chahiye. Hai aapke paas? Haan।"
    s = SentenceSplitter()
    streamed = [x for ch in text for x in s.feed(ch)] + s.flush()
    assert streamed == split_all(text) == ["Dr. Mehta ki parchi chahiye.", "Hai aapke paas?", "Haan।"]


def test_a_sentence_is_released_as_soon_as_the_next_word_starts():
    s = SentenceSplitter()
    assert s.feed("Haan ji.") == []  # could still be "ji.com"
    assert s.feed(" Aap") == ["Haan ji."]


def test_long_text_without_punctuation_is_cut_at_a_comma():
    text = "aapka order " * 10 + ", " + "aur baaki saaman " * 10
    s = SentenceSplitter(max_chars=160, soft_after=90)
    first = s.feed(text)
    assert first and first[0].endswith(",") and len(first[0]) <= 160
