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


# ---- live calls: the first chunk may end early, so the voice starts sooner ------------------------------


def stream(splitter, text):
    out = []
    for word in text.split(" "):
        out += splitter.feed(word + " ")
    return out + splitter.flush()


def test_the_first_chunk_ends_at_a_comma_once_it_is_long_enough():
    s = SentenceSplitter(early_first=True)
    assert stream(s, "Ji Rahul ji, aapka parcel kal shaam aa jayega. Theek hai?") == [
        "Ji Rahul ji,",  # 11 characters before the comma: enough (it was 25, and the pod showed a 1 s wait)
        "aapka parcel kal shaam aa jayega.",
        "Theek hai?",
    ]
    s = SentenceSplitter(early_first=True)
    assert stream(s, "Aapka parcel aaj nahi pahuncha, kyunki ghar par koi nahi tha. Kab bhejein?") == [
        "Aapka parcel aaj nahi pahuncha,",
        "kyunki ghar par koi nahi tha.",
        "Kab bhejein?",
    ]


def test_the_first_chunk_ends_before_kyunki_and_only_the_first_chunk_ends_early():
    s = SentenceSplitter(early_first=True)
    text = "Aapka parcel aaj deliver nahi ho paya kyunki koi ghar par nahi tha. Kal ke slot hain, subah ya shaam?"
    assert stream(s, text) == [
        "Aapka parcel aaj deliver nahi ho paya",
        "kyunki koi ghar par nahi tha.",
        "Kal ke slot hain, subah ya shaam?",  # second chunk: no early cut at the comma
    ]


def test_without_early_first_nothing_changes():
    text = "Aapka parcel aaj deliver nahi ho paya kyunki koi ghar par nahi tha. Kab bhejein?"
    assert stream(SentenceSplitter(), text) == [
        "Aapka parcel aaj deliver nahi ho paya kyunki koi ghar par nahi tha.",
        "Kab bhejein?",
    ]


def test_a_short_greeting_before_a_comma_is_spoken_at_once():
    s = SentenceSplitter(early_first=True)
    assert s.feed("जी राहुल जी, आपका पार्सल आज") == ["जी राहुल जी,"]  # found on the pod: waited 1 s for the full stop


def test_a_tiny_word_before_a_comma_still_waits():
    assert SentenceSplitter(early_first=True).feed("जी, आपका") == []  # "जी," alone is too short to sound natural
