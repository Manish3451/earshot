"""Smart turn (text version): does the customer's sentence so far sound UNFINISHED?

    "कल शाम को और"      → unfinished ("और" = and: more is coming)  → wait up to 1.2 s
    "मैं सोच रहा था कि"   → unfinished ("कि" = that)                  → wait
    "हाँ, कर दीजिए"       → finished                                  → answer now
    "कल"                → finished: a one-word answer to "कब भेजें?" is complete, so time words never hold

A Hindi sentence rarely ends on a joining word, a postposition or a filler: those are the only words that hold.
The words come from the early transcript (started at 200 ms of silence), so this costs no extra model call.
An audio model (Pipecat Smart Turn, speech/speech/turn.py) can join later, once it is checked on real recordings.
"""

from __future__ import annotations

import re

JOINERS = "और या कि तो लेकिन पर मगर क्योंकि कयोंकि जैसे मतलब यानी फिर अगर जब ताकि वरना बल्कि".split()
POSTPOSITIONS = "के की का को में से पे तक वाला वाली वाले लिए बाद पहले साथ".split()
FILLERS = "उम्म उम अं हम्म हम्मम एम ऊं".split()
ENGLISH = "and or but because so that the to of with if when like um uh umm hmm".split()
ROMAN = "aur ya ki to toh lekin par magar kyunki kyonki jaise matlab yaani phir agar jab ke ka ko mein se tak".split()
HOLD = set(JOINERS + POSTPOSITIONS + FILLERS + ENGLISH + ROMAN)
WORD = re.compile(r"[\wऀ-ॿ]+")


def sounds_unfinished(text: str) -> bool:
    """True if the text so far ends on a word that cannot end a sentence (or trails off with "...")."""
    text = text.strip()
    if not text:
        return False
    if text.endswith(("...", "…", ",")):
        return True
    if text[-1] in "।.?!":
        return False
    words = WORD.findall(text.lower())
    return bool(words) and words[-1] in HOLD
