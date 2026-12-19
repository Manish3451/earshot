"""Voices for the fast promo (v2): short scripted lines in six voices, each trimmed tight for quick cuts.

    English voices (Ava, Michael, Emma, George) ─► Kokoro-82M, here on the Mac
    Hindi voices (Meera, Kabir), Hindi AND English ─► Maya 2 on the live speech service (same voices as the app)
        ─► public/promo2/<id>.wav (silence trimmed, same peak)  +  src/promo2.json (lengths, loudness per frame)

All lines are scripted (the video says so). Run: cd speech && uv run python ../video/scripts/make_promo2_audio.py
Lines already made are kept (a new Maya 2 take would sound different); --all makes every line again.
"""

import json
import sys
from pathlib import Path

import httpx
import numpy as np
import soundfile as sf
from kokoro import KPipeline

VIDEO = Path(__file__).resolve().parents[1]
ROOT = VIDEO.parent
OUT = VIDEO / "public" / "promo2"
FPS, SR = 30, 24_000
SPEECH_URL = "https://manishmandal192--earshot-speech-speech-web.us-east.modal.run"

# id, voice, language, text
LINES = [
    # the voice roll
    ("ava", "af_heart", "en", "Hi, I'm Ava."),
    ("michael", "am_michael", "en", "Hey, Michael here."),
    ("emma", "bf_emma", "en", "Hello, I'm Emma."),
    ("george", "bm_george", "en", "George, at your service."),
    ("meera", "Nivedita", "hi", "नमस्ते, मैं मीरा हूँ।"),
    ("kabir", "Abhay", "hi", "नमस्ते, मैं कबीर हूँ।"),
    # same voice, English
    ("meera_en", "Nivedita", "en", "And yes, I speak English too."),
    ("kabir_en", "Abhay", "en", "Hindi or English, your call."),
    # use cases
    ("uc_dental", "af_heart", "en", "Tomorrow at ten? You're booked!"),
    ("uc_plumbing", "am_michael", "en", "A technician is on the way."),
    ("uc_clinic", "bf_emma", "en", "Moved to Thursday at three."),
    ("uc_delivery", "Nivedita", "hi", "कल शाम पाँच से सात, बुक हो गया!"),
    ("uc_payment", "Abhay", "hi", "पेमेंट लिंक भेज दिया है।"),
    ("uc_table", "bm_george", "en", "Table for four at eight. Done."),
    # features (the beat cut): each one a real tool or behaviour of the live agent
    ("ft_interrupt", "bf_emma", "en", "Of course, go ahead."),
    ("ft_handoff", "am_michael", "en", "Let me get a manager on the line for you."),
    ("ft_address", "Nivedita", "hi", "लैंडमार्क नोट कर लिया, मंदिर के पास।"),
    ("ft_notify", "Abhay", "hi", "ड्राइवर को अभी बता देता हूँ।"),
]


def token() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("SPEECH_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("SPEECH_TOKEN missing in .env")


def trim(x: np.ndarray, pad_s: float = 0.04) -> np.ndarray:
    """Cut the silence before and after the words, so each cut lands right on the voice."""
    loud = np.where(np.abs(x) > 0.02 * np.abs(x).max())[0]
    a, b = max(0, loud[0] - int(pad_s * SR)), min(len(x), loud[-1] + int(pad_s * SR))
    return x[a:b]


def level(x: np.ndarray) -> list[float]:
    hop = SR // FPS
    rms = np.array([np.sqrt((x[i : i + hop] ** 2).mean()) for i in range(0, len(x) - hop + 1, hop)])
    ref = np.percentile(rms[rms > 0.006], 95) if (rms > 0.006).any() else 1
    return [round(float(v), 3) for v in np.clip(rms / ref, 0, 1)]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    pipes = {lang: KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M") for lang in ("a", "b")}
    http = httpx.Client(headers={"x-speech-token": token()}, timeout=900)
    index = VIDEO / "src" / "promo2.json"
    clips = {} if "--all" in sys.argv or not index.exists() else json.loads(index.read_text())
    for cid, voice, lang, text in LINES:
        if cid in clips and clips[cid]["text"] == text and (OUT / f"{cid}.wav").exists():
            continue
        if voice in ("Nivedita", "Abhay"):  # Maya 2 on the GPU: streams 16-bit PCM at 24 kHz
            r = http.post(f"{SPEECH_URL}/tts", json={"text": text, "language": lang, "voice": voice})
            r.raise_for_status()
            x = np.frombuffer(r.content, dtype=np.int16).astype(np.float32) / 32768
            model = "Maya 2"
        else:
            x = np.concatenate([a.numpy() for _, _, a in pipes[voice[0]](text, voice=voice, speed=1.12)])
            model = "Kokoro-82M"
        x = trim(x)
        x = x / max(1e-6, np.abs(x).max()) * 0.89
        sf.write(OUT / f"{cid}.wav", x.astype(np.float32), SR)
        clips[cid] = {"voice": voice, "lang": lang, "text": text, "model": model, "duration": round(len(x) / SR, 3), "level": level(x)}
        print(f"{cid:<12} {voice:<10} {lang}  {len(x) / SR:4.2f} s  {text}")
    (VIDEO / "src" / "promo2.json").write_text(json.dumps(clips, ensure_ascii=False))
