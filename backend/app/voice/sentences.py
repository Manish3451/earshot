"""Cut a stream of tokens into sentences, so speech can start before the reply is finished.

    tokens:     "Haan" " ji" "," " aapka" " order" " 10" " minute" " mein" " aa" " jayega" "." " Kuch" ...
    sentences:  "Haan ji, aapka order 10 minute mein aa jayega."   <- speak this now
                "Kuch aur chahiye?"                                 <- then this

A boundary is . ! ? or the Hindi danda । (and ॥), but only once we see what comes next:
    "Rs. 250"   abbreviation, not an end
    "2.5 km"    decimal, not an end
    "order."    end, if followed by a space or a new line (or the stream ends)

If no boundary comes for a long time, cut at the last comma so the speaker is not kept waiting.
"""

from __future__ import annotations

ENDERS = ".!?।॥"
ABBREVIATIONS = set("dr mr mrs ms rs no vs etc e.g i.e approx st sr jr min hrs".split())


class SentenceSplitter:
    def __init__(self, max_chars: int = 160, soft_after: int = 90):
        self.buf = ""
        self.max_chars = max_chars  # force a cut beyond this many characters
        self.soft_after = soft_after  # when forcing, prefer a comma after this many

    def feed(self, piece: str) -> list[str]:
        """Add text; return every sentence that is now complete."""
        self.buf += piece
        out = []
        while True:
            cut = self._boundary()
            if cut is None:
                break
            sentence, self.buf = self.buf[:cut].strip(), self.buf[cut:]
            if sentence:
                out.append(sentence)
        return out

    def flush(self) -> list[str]:
        """The stream ended: whatever is left is the last sentence."""
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []

    def _boundary(self) -> int | None:
        b = self.buf
        for i, ch in enumerate(b):
            if ch == "\n" and b[:i].strip():
                return i + 1
            if ch not in ENDERS:
                continue
            j = i + 1
            while j < len(b) and b[j] in ENDERS + "\"')”’":
                j += 1  # "Sach?!" or a closing quote belongs to this sentence
            if j >= len(b):
                return None  # we cannot know yet: "2." might become "2.5"
            if not b[j].isspace():
                continue  # "2.5", "e.g.", "www.site.in"
            if ch == "." and self._is_abbreviation(b[:i]):
                continue
            return j
        if len(b) > self.max_chars:
            comma = b.rfind(",", self.soft_after, self.max_chars)
            space = b.rfind(" ", 0, self.max_chars)
            return (comma + 1) if comma != -1 else (space + 1 if space > 0 else self.max_chars)
        return None

    @staticmethod
    def _is_abbreviation(before: str) -> bool:
        word = before.rsplit(None, 1)[-1].lower() if before.split() else ""
        return word in ABBREVIATIONS or (len(word) == 1 and word.isalpha())  # "A. Sharma"


def split_all(text: str) -> list[str]:
    s = SentenceSplitter()
    return s.feed(text) + s.flush()
