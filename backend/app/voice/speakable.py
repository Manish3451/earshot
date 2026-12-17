"""Text → what the voice should actually read. Runs on every sentence just before it is spoken.

    "**Ho gaya** 🎉 — kal 5-7"    →  "Ho gaya , kal 5-7"
    "AWB1001"                     →  "A W B 1 0 0 1"   (said character by character, like a person reads a code)

Numbers, ₹ amounts, times and dates are left alone: Maya 2's own normaliser turns them into words in the right
language ("₹499" → "चार सौ निन्यानवे रुपये"), and does it better than a regex here could.
"""

from __future__ import annotations

import re

MARKDOWN = re.compile(r"[*_#`~>|]+")
EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿️‍]+")
DASH = re.compile(r"\s+[—–]\s+|[—–]")  # an em/en dash is a pause; "5-7" (a plain hyphen) stays a range
CODE = re.compile(r"\b([A-Z]{2,4})(\d{3,})\b")  # AWB1001, ORD12345


def _spell(m: re.Match[str]) -> str:
    return " ".join(m.group(1)) + " " + " ".join(m.group(2))


# A model sometimes narrates the call ("The call has ended."): never say that to the customer.
NARRATION = re.compile(r"\s*\(?\b(the )?call (has )?(now )?ended\b[.!]?\)?", re.I)


def speakable(text: str) -> str:
    text = NARRATION.sub("", text)
    text = MARKDOWN.sub("", text)
    text = EMOJI.sub("", text)
    text = DASH.sub(", ", text)
    text = CODE.sub(_spell, text)
    return re.sub(r"\s+", " ", text).strip(" ,")
