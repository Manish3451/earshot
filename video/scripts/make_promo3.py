"""The beat-synced promo (v3): one script plans the timeline AND writes the music for it, so every cut is on a beat.

    promo2.json (voice line lengths) ─► timeline in beats (150 bpm = exactly 12 video frames a beat) ─► src/promo3.json
                                     └► original music, arranged to the same sections ─► public/promo3/music.wav

Sections (each a whole number of bars):
    hook   build: chord stabs + a riser                     "Every call. Every language. Answered."
    roll   drop A: four-on-the-floor, claps, hats, 808      six voices, one by one
    wall   drop A+: hat rolls, arp                          the screen fills with live calls, voices overlap
    break  one bar half-time, filtered + riser              "It doesn't just talk. It gets things done."
    feats  drop C: snare fills, 808 glides                  four real features (interrupt, human hand-off, ...)
    stats  drop B: new groove, faster hats                  numbers slam in
    cta    final chord hit, tail                            Book a demo
All sound is synthesised here (no samples). Run: cd speech && uv run python ../video/scripts/make_promo3.py
"""

import json
import math
from pathlib import Path

import numpy as np
import soundfile as sf

VIDEO = Path(__file__).resolve().parents[1]
SR, BPM, FPS = 48_000, 150, 30
BEAT = 60 / BPM  # 0.4 s
FPB = round(BEAT * FPS)  # 12 frames per beat
assert abs(BEAT * FPS - FPB) < 1e-9

# ---- 1. the timeline -------------------------------------------------------------------------------------

clips = json.loads((VIDEO / "src" / "promo2.json").read_text())
beats_for = lambda cid: math.ceil((clips[cid]["duration"] + 0.08) / BEAT)  # line + start offset fits  # noqa: E731
to_bar = lambda b: math.ceil(b / 4) * 4  # noqa: E731

ROLL = [("ava", "Ava", "US · English"), ("michael", "Michael", "US · English"), ("emma", "Emma", "UK · English"),
        ("george", "George", "UK · English"), ("meera", "Meera", "India · Hindi"), ("kabir", "Kabir", "India · Hindi")]  # fmt: skip
WALL = ["uc_dental", "uc_delivery", "uc_plumbing", "uc_payment", "uc_clinic", "uc_table"]
WALL_EVERY = 2.0  # beats between voices on the wall: they overlap, like many calls at once

t = 0
sections = {}
sections["hook"] = (t, 8)
t += 8
roll, b = [], t
for cid, name, tag in ROLL:
    n = beats_for(cid)
    roll.append({"id": cid, "name": name, "tag": tag, "start": b, "beats": n})
    b += n
roll[-1]["beats"] += to_bar(b - t) - (b - t)  # last card holds until the bar line
sections["roll"] = (t, to_bar(b - t))
t += sections["roll"][1]
wall = [{"id": cid, "start": t + 1 + i * WALL_EVERY} for i, cid in enumerate(WALL)]
wall_len = to_bar(wall[-1]["start"] - t + beats_for(WALL[-1]) + 2)  # + two beats to zoom in
sections["wall"] = (t, wall_len)
t += wall_len
sections["break"] = (t, 4)
t += 4
# id, persona, feature, the tool or behaviour it is in the live agent, what the caller said first (or None)
FEATURES = [
    ("ft_interrupt", "Emma", "Lets you interrupt", "barge-in", "Sorry, quick question —"),
    ("ft_handoff", "Michael", "Hands off to a human", "escalate()", "Can I talk to a person?"),
    ("ft_address", "Meera", "Takes down the details", "update_address()", None),
    ("ft_notify", "Kabir", "Alerts your team", "notify_driver()", None),
]
features = [{"id": cid, "who": who, "title": title, "tool": tool, "caller": caller, "beats": beats_for(cid)}
            for cid, who, title, tool, caller in FEATURES]  # fmt: skip
used = sum(f["beats"] for f in features)
for i in range(to_bar(used) - used):  # fill up to the bar line, one beat per card, not all on the last one
    features[i % len(features)]["beats"] += 1
b = t
for f in features:
    f["start"] = b
    b += f["beats"]
sections["feats"] = (t, b - t)
t += sections["feats"][1]
sections["stats"] = (t, 8)
t += 8
sections["cta"] = (t, 8)
t += 8
TOTAL_BEATS = t

timeline = {"bpm": BPM, "fpb": FPB, "total_beats": TOTAL_BEATS, "total_frames": TOTAL_BEATS * FPB,
            "sections": {k: {"start": s, "beats": n} for k, (s, n) in sections.items()},
            "roll": roll, "wall": wall, "features": features}  # fmt: skip
(VIDEO / "src" / "promo3.json").write_text(json.dumps(timeline, indent=1))

# ---- 2. the music ----------------------------------------------------------------------------------------

N = int(TOTAL_BEATS * BEAT * SR) + SR  # one extra second for the last tail
rng = np.random.default_rng(11)
hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
CHORDS = [[53, 56, 60], [49, 53, 56], [56, 60, 63], [51, 55, 58]]  # Fm, Db, Ab, Eb: one per bar


def band(x: np.ndarray, lo: float | None = None, hi: float | None = None) -> np.ndarray:
    f = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1 / SR)
    if lo:
        f *= 1 / (1 + (lo / np.maximum(fr, 1)) ** 4)
    if hi:
        f *= 1 / (1 + (fr / hi) ** 4)
    return np.fft.irfft(f, len(x))


def env(n: int, a: float, d: float) -> np.ndarray:
    tt = np.arange(n) / SR
    return np.minimum(1, tt / max(a, 1e-4)) * np.exp(-tt / d)


def kick() -> np.ndarray:
    """A hard kick: pitch drop 180 → 42 Hz, a long low body, a sharp click, driven into saturation."""
    n = int(0.42 * SR)
    tt = np.arange(n) / SR
    freq = 42 + 140 * np.exp(-tt / 0.025)
    body = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-tt / 0.16)
    click = band(rng.standard_normal(n), 2500, 9000) * np.exp(-tt / 0.003) * 0.55
    return np.tanh(2.6 * (body + click)) * 1.1


def clap() -> np.ndarray:
    """Clap layered on a snare: three noise bursts + a 190 Hz body + bright noise, so it cracks."""
    n = int(0.28 * SR)
    tt = np.arange(n) / SR
    out = np.zeros(n)
    for k, delay in enumerate((0, 0.010, 0.021)):
        a = int(delay * SR)
        out[a:] += rng.standard_normal(n - a) * np.exp(-np.arange(n - a) / SR / (0.011 if k < 2 else 0.10))
    snare = np.sin(2 * np.pi * 190 * tt) * np.exp(-tt / 0.05) * 0.9 + band(rng.standard_normal(n), 4000) * np.exp(-tt / 0.07) * 0.5
    return np.tanh(1.8 * (band(out, 800, 4000) + snare))


def hat(open_: bool = False) -> np.ndarray:
    n = int((0.16 if open_ else 0.035) * SR)
    return band(rng.standard_normal(n), 7000) * np.exp(-np.arange(n) / SR / (0.05 if open_ else 0.008)) * 0.5


def saw(f: float, n: int, detune: float = 0.0) -> np.ndarray:
    phase = np.cumsum(np.full(n, f * (1 + detune))) / SR
    return 2 * (phase % 1) - 1


def stab(chord: list[int], dur: float, bright: float = 4500) -> np.ndarray:
    n = int(dur * SR)
    x = sum(saw(hz(m + 12), n, d) for m in chord for d in (-0.006, 0, 0.006))
    return band(x, 150, bright) * env(n, 0.003, dur / 3) / 6


def pad(chord: list[int], dur: float) -> np.ndarray:
    n = int(dur * SR)
    x = sum(saw(hz(m), n, d) for m in chord for d in (-0.004, 0.004))
    e = np.minimum(1, np.arange(n) / SR / 0.3) * np.minimum(1, (n - np.arange(n)) / SR / 0.3)
    return band(x, 100, 900) * e / 6


def sub(m: int, dur: float, glide_from: int | None = None) -> np.ndarray:
    n = int(dur * SR)
    tt = np.arange(n) / SR
    f = np.full(n, hz(m - 24))
    if glide_from is not None:
        f = hz(m - 24) + (hz(glide_from - 24) - hz(m - 24)) * np.exp(-tt / 0.06)
    return np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * env(n, 0.005, dur * 0.8) * 0.6


def riser(dur: float) -> np.ndarray:
    n = int(dur * SR)
    tt = np.arange(n) / SR
    noise = band(rng.standard_normal(n), 400) * (tt / dur) ** 2
    tone = np.sin(2 * np.pi * np.cumsum(200 + 1400 * (tt / dur) ** 2) / SR) * (tt / dur) ** 3 * 0.3
    return (noise * 0.25 + tone) * 0.8


def impact() -> np.ndarray:
    n = int(1.6 * SR)
    tt = np.arange(n) / SR
    boom = np.sin(2 * np.pi * np.cumsum(30 + 60 * np.exp(-tt / 0.08)) / SR) * np.exp(-tt / 0.5)
    return np.tanh(1.5 * boom) + band(rng.standard_normal(n), 1500) * np.exp(-tt / 0.15) * 0.25


drums, music, fx = np.zeros(N), np.zeros(N), np.zeros(N)
pump = np.ones(N)  # side-chain: the synths duck after every kick, the "pumping" of modern dance music


def put(buf: np.ndarray, x: np.ndarray, beat: float, gain: float = 1.0) -> None:
    a = int(beat * BEAT * SR)
    b = min(N, a + len(x))
    if a < N:
        buf[a:b] += gain * x[: b - a]


K, CL, H, OH = kick(), clap(), hat(), hat(True)
for name, (start, beats) in sections.items():
    for b in range(start, start + beats):
        bar = b // 4
        chord = CHORDS[bar % 4]
        beat_in_bar = b % 4
        last_bar = b >= start + beats - 4
        if name == "hook":
            put(music, stab(chord, 0.25, 3000), b, 0.9)
            if b == start + beats - 4:
                put(fx, riser(4 * BEAT), b, 0.9)
        elif name in ("roll", "wall", "stats", "feats"):
            put(drums, K, b)
            pump[int(b * BEAT * SR) : int(b * BEAT * SR) + int(0.22 * SR)] *= np.linspace(0.2, 1, int(0.22 * SR))
            if beat_in_bar in (1, 3):
                put(drums, CL, b, 0.8)
            for e in (0, 0.5):
                put(drums, OH if (name == "stats" and e == 0.5) else H, b + e, 0.6)
            if name == "wall" and beat_in_bar == 3:  # hat roll into each bar
                for k in range(4):
                    put(drums, H, b + 0.5 + k * 0.125, 0.45)
            if name == "feats" and beat_in_bar == 3 and (b // 4) % 2 == 1:  # drop C: a snare fill every 2 bars
                for k in range(4):
                    put(drums, CL, b + k * 0.25, 0.35 + 0.12 * k)
            if name == "stats":  # drop B: triplet hats on top
                for k in (1 / 3, 2 / 3):
                    put(drums, H, b + k, 0.35)
            put(music, stab(chord, 0.18, 5000 if name != "roll" else 4000), b + 0.5, 0.8)  # off-beat stab
            if beat_in_bar == 0:
                prev = CHORDS[(bar - 1) % 4][0] if name in ("stats", "feats") else None
                put(music, sub(chord[0], 4 * BEAT, prev), b, 0.9)
            if name == "wall":  # arp: chord tones in 16ths, an octave up
                for k in range(4):
                    m = chord[(b * 4 + k) % 3] + 24
                    n = int(0.1 * SR)
                    put(music, np.sin(2 * np.pi * hz(m) * np.arange(n) / SR) * env(n, 0.002, 0.05) * 0.18, b + k * 0.25)
            if name in ("wall",) and last_bar and beat_in_bar == 0:
                put(fx, riser(4 * BEAT), b, 0.7)
        elif name == "break":
            if beat_in_bar == 0:
                put(drums, K, b)
                put(music, pad(chord, 4 * BEAT), b, 1.0)
                put(music, sub(chord[0], 4 * BEAT), b, 0.6)
            if beat_in_bar == 2:
                put(drums, CL, b, 0.9)
            put(drums, H, b + 0.5, 0.35)
            if b == start + beats - 2:
                put(fx, riser(2 * BEAT), b, 0.8)
        elif name == "cta":
            if b == start:
                put(fx, impact(), b, 0.9)
                put(music, stab(chord, 2.4, 6000) * 2, b, 0.8)
                put(music, sub(chord[0], 3.0), b, 0.9)
    if name in ("roll", "feats", "stats"):
        put(fx, impact(), start, 0.6)

drums = drums + np.tanh(3.0 * drums / np.abs(drums).max()) * 0.35 * np.abs(drums).max()  # parallel drive: punch
mix = drums * 1.15 + music * pump * 0.7 + fx * 0.8
mix = np.tanh(mix / np.abs(mix).max() * 1.4) * 0.8  # glue + limit
stereo = np.stack([mix, np.roll(mix, int(0.006 * SR)) * 0.97 + mix * 0.03], axis=1)
out = VIDEO / "public" / "promo3"
out.mkdir(parents=True, exist_ok=True)
sf.write(out / "music.wav", stereo.astype(np.float32), SR)
secs = TOTAL_BEATS * BEAT
print(f"timeline: {TOTAL_BEATS} beats = {secs:.1f} s; sections " + ", ".join(f"{k} {n // 4} bars" for k, (s, n) in sections.items()))
print(f"music.wav: {N / SR:.1f} s")
