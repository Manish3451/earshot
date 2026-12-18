"""Cut the demo's call highlights out of the real recordings, and write the timeline the video animates from.

    public/material/call_*.wav (+ .json)  ─►  public/edit/delivery.wav, talk.wav   the highlights, joined
                                          └►  src/timeline.json                    captions, speaker, tools,
                                                                                    loudness per video frame
The recordings are real Earshot calls on the live site (2026-12-18). Only the cuts are chosen here: the words, the
voices and the pauses inside each highlight are as recorded. Run: cd speech && uv run python ../video/scripts/make_edit.py
"""

import json
from pathlib import Path

import numpy as np
import soundfile as sf

VIDEO = Path(__file__).resolve().parents[1]
M = VIDEO / "public" / "material"
FPS, SR, JOIN_GAP, FADE = 30, 24_000, 0.22, 0.03

# (start, end) seconds in the recording. Lines: (start, end, who, Hindi as spoken, English translation).
CUTS = {
    "delivery": {
        "segments": [(3.60, 9.85), (24.70, 35.90), (36.45, 40.45), (41.95, 47.60)],  # 40.45–41.95: silence while reschedule() runs
        "lines": [
            (3.83, 6.99, "agent", "नमस्ते, मैं अर्थशॉट डिलीवरी से बोल रही हूँ।", "Hello, this is Earshot Delivery calling."),
            (7.30, 9.65, "agent", "क्या मेरी बात राहुल जी से हो रही है?", "Am I speaking with Rahul?"),
            (24.89, 26.78, "customer", "अच्छा, कल शाम को भेज दीजिए।", "Okay, send it tomorrow evening."),
            (27.89, 28.23, "agent", "जी।", "Sure."),
            (28.66, 30.08, "agent", "ठीक है, देखती हूँ।", "Okay, let me check."),
            (30.54, 35.72, "agent", "कल शाम पाँच से सात का स्लॉट है, या दोपहर दो से चार का भी है, कौन सा ठीक रहेगा?",
             "Tomorrow 5–7 pm, or 2–4 pm. Which works for you?"),
            (36.62, 38.83, "customer", "हाँ, पाँच से सात ठीक है।", "Yes, 5 to 7 is fine."),
            (39.86, 40.22, "agent", "अच्छा।", "Got it."),
            (42.16, 43.58, "agent", "बस एक सेकंड।", "One second."),
            (44.00, 47.41, "agent", "बहुत बढ़िया, कल शाम पाँच से सात का स्लॉट बुक हो गया है।", "Great, tomorrow 5–7 pm is booked."),
        ],
        # what the screen shows besides captions: the tool the agent ran, and the measured "first sound" gaps
        "tools": [(42.43, "reschedule", "Tomorrow · 17:00–19:00", True)],
        "gaps": [(26.78, 27.89), (38.83, 39.86)],  # customer stops → Earshot's first sound, in this recording
    },
    "talk": {
        "segments": [(7.30, 14.60)],
        "lines": [
            (7.51, 9.31, "customer", "आज इंडिया में क्या ख़बर है?", "What's the news in India today?"),
            (10.45, 10.72, "agent", "हम्म।", "Hmm."),
            (11.70, 13.13, "agent", "रुको, देखता हूँ।", "Hold on, let me check."),
            (13.62, 14.49, "agent", "दो बड़ी ख़बरें हैं, सुनो।", "Two big stories. Listen."),
        ],
        "tools": [(12.35, "search_news", "Live headlines · Google News", True)],
        "gaps": [(9.31, 10.45)],
    },
}


def to_edit_time(t: float, segments: list[tuple[float, float]]) -> float | None:
    """Where a moment of the recording lands in the joined highlight (None: it was cut out)."""
    offset = 0.0
    for a, b in segments:
        if a - 0.05 <= t <= b + 0.05:
            return round(offset + max(0.0, t - a), 3)
        offset += (b - a) + JOIN_GAP
    return None


def build(name: str, spec: dict) -> dict:
    x, sr = sf.read(M / f"call_{name}.wav")
    assert sr == SR
    parts, f = [], int(FADE * SR)
    for a, b in spec["segments"]:
        seg = x[int(a * SR) : int(b * SR)].copy()
        seg[:f] *= np.linspace(0, 1, f)
        seg[-f:] *= np.linspace(1, 0, f)
        parts += [seg, np.zeros(int(JOIN_GAP * SR))]
    audio = np.concatenate(parts[:-1])
    (VIDEO / "public" / "edit").mkdir(parents=True, exist_ok=True)
    sf.write(VIDEO / "public" / "edit" / f"{name}.wav", audio, SR)

    lines = []
    for a, b, who, hi, en in spec["lines"]:
        s, e = to_edit_time(a, spec["segments"]), to_edit_time(b, spec["segments"])
        assert s is not None and e is not None, (name, hi)
        lines.append({"start": s, "end": e, "who": who, "hi": hi, "en": en})
    tools = [{"at": to_edit_time(t, spec["segments"]), "name": n, "detail": d, "ok": ok} for t, n, d, ok in spec["tools"]]
    gaps = [{"at": to_edit_time(b, spec["segments"]), "seconds": round(b - a, 2)} for a, b in spec["gaps"]]

    # loudness per video frame (0..1), for the orb
    hop = SR // FPS
    rms = np.array([np.sqrt((audio[i : i + hop] ** 2).mean()) for i in range(0, len(audio) - hop + 1, hop)])
    level = np.clip(rms / (np.percentile(rms[rms > 0.006], 95) if (rms > 0.006).any() else 1), 0, 1)
    return {
        "duration": round(len(audio) / SR, 3),
        "lines": lines,
        "tools": tools,
        "gaps": gaps,
        "level": [round(float(v), 3) for v in level],
    }


if __name__ == "__main__":
    timeline = {name: build(name, spec) for name, spec in CUTS.items()}
    cost = {}
    for name in ("delivery", "talk"):
        events = json.load(open(M / f"call_{name}.json"))["events"]
        cost[name] = round(sum(e.get("cost_usd") or 0 for e in events if e["type"] == "turn"), 5)
    timeline["measured"] = {
        "recorded": "2026-12-18, live site (Modal us-east), DeepSeek V4.1 Flash",
        "ai_cost_usd": cost,
        "gpu_usd_per_min": round(0.000553 * 60, 4),  # Modal list price, L40S
    }
    out = VIDEO / "src" / "timeline.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(timeline, ensure_ascii=False))
    for name in ("delivery", "talk"):
        t = timeline[name]
        print(f"{name}: {t['duration']} s, {len(t['lines'])} lines, gaps {[g['seconds'] for g in t['gaps']]}")
    print("measured:", timeline["measured"])
