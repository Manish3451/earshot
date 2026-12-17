"""Sanity check for smart turn detection on our clips: whole clips should score "finished", the same clips cut
in the middle should score "not finished". Free (CPU). Cut clips only approximate a real mid-sentence pause.

    uv run python scripts/turn_check.py clip.wav [more.wav ...]
"""

import sys
import time

import librosa
import numpy as np

from speech.turn import SmartTurn

t = time.perf_counter()
model = SmartTurn()
print(f"model loaded in {time.perf_counter() - t:.1f} s")
rows, right = [], 0
for path in sys.argv[1:]:
    audio, _ = librosa.load(path, sr=16_000, mono=True)
    audio, _ = librosa.effects.trim(audio, top_db=35)  # drop leading/trailing silence, as the endpointer would
    for cut in (1.0, 0.6, 0.4):
        piece = audio[: int(len(audio) * cut)]
        piece = np.concatenate([piece, np.zeros(int(0.2 * 16_000))])  # 200 ms of quiet: what the endpointer sees
        j = model.judge(piece.astype(np.float32))
        expect_done = cut == 1.0
        ok = (j.complete >= 0.5) == expect_done
        right += ok
        rows.append((path.split("/")[-1], f"{int(cut * 100)}%", j.complete, j.ms, "ok" if ok else "WRONG"))
for r in rows:
    print(f"{r[0]:28s} {r[1]:>5s}  p(finished)={r[2]:.3f}  {r[3]:5.1f} ms  {r[4]}")
print(f"{right}/{len(rows)} as expected (whole = finished, cut = not finished)")
