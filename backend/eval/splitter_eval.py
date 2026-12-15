"""Score the sentence splitter on hand-written cases, each streamed in random-size chunks like real tokens.

uv run python -m eval.splitter_eval      (free, no model)
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from app.voice.sentences import SentenceSplitter

CASES: list[tuple[str, list[str]]] = [
    ("Haan ji. Aapka order aa gaya hai.", ["Haan ji.", "Aapka order aa gaya hai."]),
    ("आपका ऑर्डर कन्फर्म हो गया है। धन्यवाद!", ["आपका ऑर्डर कन्फर्म हो गया है।", "धन्यवाद!"]),
    ("Delivery 2.5 km door hai. Theek hai?", ["Delivery 2.5 km door hai.", "Theek hai?"]),
    ("Price Rs. 250 hai. Add karun?", ["Price Rs. 250 hai.", "Add karun?"]),
    ("Dr. Mehta ki parchi chahiye. Hai aapke paas?", ["Dr. Mehta ki parchi chahiye.", "Hai aapke paas?"]),
    ("Sach mein?! Bahut badhiya.", ["Sach mein?!", "Bahut badhiya."]),
    ("Order no. 4521 ready hai.", ["Order no. 4521 ready hai."]),
    ("Pehli line\nDoosri line", ["Pehli line", "Doosri line"]),
    ("Website www.dukaan.in par dekhiye. Ok?", ["Website www.dukaan.in par dekhiye.", "Ok?"]),
    ("Haan", ["Haan"]),
    ('Unhone kaha "kal aana." Phir chale gaye.', ['Unhone kaha "kal aana."', "Phir chale gaye."]),
    ("e.g. dahi, paneer aur ghee. Sab fresh hai.", ["e.g. dahi, paneer aur ghee.", "Sab fresh hai."]),
    ("मुझे दवाई चाहिए॥ जल्दी भेजिए।", ["मुझे दवाई चाहिए॥", "जल्दी भेजिए।"]),
    (
        "Mr. Sharma ka order 10.30 baje nikla. Woh 11 baje tak pahunchega.",
        ["Mr. Sharma ka order 10.30 baje nikla.", "Woh 11 baje tak pahunchega."],
    ),
    # Known hard cases, kept in on purpose: the rules above get them wrong.
    ("Plan B. Chalega?", ["Plan B.", "Chalega?"]),  # a one-letter word looks like an initial ("A. Sharma")
    ("Total 450 hai.Thank you!", ["Total 450 hai.", "Thank you!"]),  # no space after the full stop
]


def stream_split(text: str, rng: random.Random) -> list[str]:
    s, out, i = SentenceSplitter(), [], 0
    while i < len(text):
        n = rng.randint(1, 6)  # tokens are a few characters long
        out += s.feed(text[i : i + n])
        i += n
    return out + s.flush()


def main() -> None:
    rng = random.Random(0)
    rows = []
    for text, expected in CASES:
        runs = [stream_split(text, rng) for _ in range(20)]  # 20 different chunkings each
        ok = sum(r == expected for r in runs)
        rows.append({"text": text, "expected": expected, "got": runs[0], "chunkings_correct": ok, "of": len(runs)})
    exact = sum(r["chunkings_correct"] == r["of"] for r in rows)
    result = {"cases": len(rows), "all_chunkings_correct": exact, "score": exact / len(rows), "rows": rows}
    Path(__file__).with_name("splitter.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    for r in rows:
        print(
            f"{'ok ' if r['chunkings_correct'] == r['of'] else 'BAD'} {r['chunkings_correct']:>2}/{r['of']} {r['text']}"
        )
    print(f"\nsplitter: {exact}/{len(rows)} cases right under every chunking")


if __name__ == "__main__":
    main()
