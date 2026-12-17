"""Smart turn (text version): how long to wait in this pause, judged from the customer's words so far.

    "कल शाम को और"       ends on a joining word  → 1.2 s   (more is surely coming; also के/की/का, fillers)
    "hello आप कौन"        ends mid-sentence       → 0.8 s   (found in real calls: people pause after any word)
    "हाँ, कर दीजिए"        sounds finished         → 0.4 s   (a verb ending, हाँ/नहीं/जी, or a 1-2 word answer)
    "कल"                 a short answer          → 0.4 s   (a one-word reply to "कब भेजें?" is complete)

A Hindi sentence rarely ends on a joining word, "के/की/का" or a filler (those wait longest), and usually ends
on a verb ("है", "दीजिए") or a yes/no word (those answer at once). Anything else is "unsure".
The words come from the early transcript (started at 200 ms of silence), so this costs no extra model call.
An audio model (Pipecat Smart Turn, speech/speech/turn.py) can join later, once it is checked on real recordings.
"""

from __future__ import annotations

import re

JOINERS = "और या कि तो लेकिन मगर क्योंकि कयोंकि जैसे मतलब यानी फिर अगर जब ताकि वरना बल्कि".split()
# Only "के / की / का" here: "को, में, से, पे, पर, तक…" often END a spoken sentence ("दे देना gate पे": pod test,
# 2026-12-17, waited 1.2 s). Those now count as "unsure" (0.8 s): not FINAL, not HOLD.
POSTPOSITIONS = "के की का".split()
FILLERS = "उम्म उम अं हम्म हम्मम एम ऊं".split()
ENGLISH = "and or but because so that the to of with if when like um uh umm hmm".split()
ROMAN = "aur ya ki to toh lekin magar kyunki kyonki jaise matlab yaani phir agar jab ke ka".split()
HOLD = set(JOINERS + POSTPOSITIONS + FILLERS + ENGLISH + ROMAN)
WORD = re.compile(r"[\wऀ-ॿ]+")


# Words a Hindi (or Hinglish) sentence usually ENDS on: verb endings, yes/no, politeness, "okay".
FINAL = set(
    "है हैं हूँ हूं हो था थी थे गा गी गे दीजिए दीजिये दो दें करो कीजिए करिए करें चाहिए सकते सकती जाइए रहिए "
    "जी हाँ हां हम्म नहीं ना ठीक बस अच्छा धन्यवाद शुक्रिया बिल्कुल ओके "
    "hai hain hoon ho tha thi the ga gi ge dijiye do karo chahiye ji haan han nahi na theek thik bas accha "
    "ok okay yes no yeah thanks sure right".split()
)
WAIT_MS = {"unfinished": 1200, "unsure": 800, "finished": 0}  # 0 = the usual silence (400 ms)


def wait_for(text: str) -> str:
    """unfinished | unsure | finished: how sure we are that the customer has said all they want to."""
    if sounds_unfinished(text):
        return "unfinished"
    text = text.strip()
    words = WORD.findall(text.lower())
    if not words or text[-1:] in "।.?!" or len(words) <= 2 or words[-1] in FINAL:
        return "finished"
    return "unsure"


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
