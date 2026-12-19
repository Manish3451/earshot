"""Make the film's background music from code: a soft pad, a sub bass and a light arpeggio. No samples, no licence.

    chords (Am9 → Fmaj7 → C → G6, one bar each, 100 bpm)  ─►  pad + bass + arp  ─►  public/edit/music.wav

The video decides how loud it plays (quiet under the calls, fuller between them): see Video.tsx.
Run: cd speech && uv run python ../video/scripts/make_music.py           (calm, for the demo film)
     cd speech && uv run python ../video/scripts/make_music.py promo     (120 bpm + drums, for the 45 s promo)
     cd speech && uv run python ../video/scripts/make_music.py promo2    (128 bpm, drums from bar one, + whoosh.wav)
"""

import sys
from pathlib import Path

import numpy as np
import soundfile as sf

PRESET = sys.argv[1] if len(sys.argv) > 1 else "film"
PROMO = PRESET in ("promo", "promo2")
FOLDER = {"film": "edit", "promo": "promo", "promo2": "promo2"}[PRESET]
OUT = Path(__file__).resolve().parents[1] / "public" / FOLDER / "music.wav"
SR, BPM, SECONDS = {"film": (48_000, 100, 64), "promo": (48_000, 120, 50), "promo2": (48_000, 128, 36)}[PRESET]
DRUMS_FROM = 1 if PRESET == "promo2" else 2  # bars of music before the drums come in
BAR = 4 * 60 / BPM  # 2.4 s
CHORDS = [  # MIDI notes
    [57, 60, 64, 67, 71],  # Am9
    [53, 57, 60, 64, 67],  # Fmaj7
    [48, 55, 60, 64, 67],  # C
    [55, 59, 62, 64, 67],  # G6
]
hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
t = np.arange(int(SECONDS * SR)) / SR


def envelope(n: int, attack: float, release: float) -> np.ndarray:
    e = np.ones(n)
    a, r = int(attack * SR), int(release * SR)
    e[:a] = np.linspace(0, 1, a) ** 2
    e[-r:] *= np.linspace(1, 0, r) ** 2
    return e


def lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    f = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    f *= 1 / (1 + (freqs / cutoff) ** 4)
    return np.fft.irfft(f, len(x))


def pad(detune: float) -> np.ndarray:
    out = np.zeros_like(t)
    span = 2 * BAR  # each chord lasts two bars, overlapping the next a little
    for i, start in enumerate(np.arange(0, SECONDS, span)):
        chord = CHORDS[i % len(CHORDS)]
        a, b = int(start * SR), min(len(t), int((start + span + 0.8) * SR))
        tt = t[a:b] - start
        voice = sum(np.sin(2 * np.pi * hz(m) * (1 + detune) * k * tt) / k**1.6 for m in chord for k in (1, 2, 3))
        out[a:b] += voice * envelope(b - a, 1.2, 1.0)
    return lowpass(out, 1400)


def bass() -> np.ndarray:
    out = np.zeros_like(t)
    for i, start in enumerate(np.arange(0, SECONDS, 2 * BAR)):
        root = CHORDS[i % len(CHORDS)][0] - 12
        a, b = int(start * SR), min(len(t), int((start + 2 * BAR) * SR))
        tt = t[a:b] - start
        out[a:b] += np.sin(2 * np.pi * hz(root) * tt) * envelope(b - a, 0.3, 0.6)
    return out


def arp() -> np.ndarray:
    out = np.zeros_like(t)
    step = BAR / 8  # eighth notes
    for j, start in enumerate(np.arange(0, SECONDS, step)):
        chord = CHORDS[int(start // (2 * BAR)) % len(CHORDS)]
        m = chord[[0, 2, 4, 3, 1, 3, 4, 2][j % 8]] + 12
        a, b = int(start * SR), min(len(t), int((start + 0.9) * SR))
        tt = t[a:b] - start
        out[a:b] += (np.sin(2 * np.pi * hz(m) * tt) + 0.25 * np.sin(4 * np.pi * hz(m) * tt)) * np.exp(-tt / 0.22)
    return lowpass(out, 3000)


def drums() -> np.ndarray:
    """Promo only: a soft kick on every beat and a closed hi-hat on the off-beats."""
    out = np.zeros_like(t)
    beat = 60 / BPM
    rng = np.random.default_rng(7)
    for k, start in enumerate(np.arange(DRUMS_FROM * BAR, SECONDS - BAR, beat / 2)):
        a = int(start * SR)
        if k % 2 == 0:  # kick: a falling sine, 60 → 40 Hz
            n = int(0.25 * SR)
            tt = np.arange(n) / SR
            out[a : a + n] += np.sin(2 * np.pi * (60 - 80 * tt) * tt) * np.exp(-tt / 0.07)
        else:  # hat: short high noise
            n = int(0.04 * SR)
            out[a : a + n] += 0.12 * rng.standard_normal(n) * np.exp(-np.arange(n) / SR / 0.012)
    return out


if __name__ == "__main__":
    a = arp()
    d = (0.8 if PRESET == "promo2" else 0.6) * drums() if PROMO else 0
    left = 0.55 * pad(-0.003) + 0.5 * bass() + 0.22 * a + d
    right = 0.55 * pad(+0.003) + 0.5 * bass() + 0.22 * np.roll(a, int(0.012 * SR)) + d  # tiny delay: width
    mix = np.stack([left, right], axis=1)
    mix *= envelope(len(t), 2.0, 3.0)[:, None]
    mix = np.tanh(mix / np.abs(mix).max() * 1.2) * 0.7  # gentle limit
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sf.write(OUT, mix.astype(np.float32), SR)
    print(f"{OUT.name}: {SECONDS} s, peak {np.abs(mix).max():.2f}")
    if PRESET == "promo2":  # the cut sound: a short noise sweep, high to low, panned slightly
        n = int(0.32 * SR)
        tt = np.arange(n) / SR
        noise = np.random.default_rng(3).standard_normal(n)
        sweep = lowpass(noise, 6000) * np.sin(np.pi * tt / tt[-1]) ** 2
        w = np.stack([sweep, np.roll(sweep, int(0.004 * SR))], axis=1)
        sf.write(OUT.parent / "whoosh.wav", (w / np.abs(w).max() * 0.5).astype(np.float32), SR)
        print("whoosh.wav: 0.32 s")
